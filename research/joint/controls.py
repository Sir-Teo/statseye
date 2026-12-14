"""W68–69. Keep postseason games out of all training and compare empirical controls."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from research.arena.data import checksum, require
from research.calibration.teams import prepare
from research.margins.lines import implied
from research.margins.model import compare
from research.universal.adaptive import NAMES, Mixture
from research.universal.data import NFL, Game, football
from research.walkforward.clock import blocks, monday
from statseye import Scope
from statseye.online import Key, evaluate

from .data import HERE, ROOT, nfl_total
from .model import configuration, fit, issue
from .replay import grade


def inputs():
    # Generate results only for regular-season questions. Never resolve a playoff item.
    games = list(football())
    with Path(".data/nfl.csv").open() as f:
        raw = {r["game_id"]: r for r in csv.DictReader(f)}
    aliases = {"OAK": "LV", "STL": "LA", "SD": "LAC"}
    for k, r in raw.items():
        if r["game_type"] == "REG" or not 2016 <= int(r["season"]) <= 2025:
            continue
        tip = (
            datetime.strptime(r["gameday"] + " " + r["gametime"], "%Y-%m-%d %H:%M")
            .replace(tzinfo=ZoneInfo("America/New_York"))
            .astimezone(UTC)
        )
        key = Key(Scope("american-football", NFL, r["season"]), k, "winner-30m")
        h, a = [aliases.get(r[side], r[side]) for side in ("home_team", "away_team")]
        y = int(r["home_score"]) - int(r["away_score"])
        require(
            y == int(r["result"]) and y != 0 and r["game_type"] in ("WC", "DIV", "CON", "SB"),
            "invalid postseason",
        )
        games.append(Game(key, tip, h, a, r["location"] == "Neutral", y, None, None, False))
    games.sort(key=lambda g: (g.tip, g.key))
    ids = [g.key.event for g in games]
    regular = np.array([raw[k]["game_type"] == "REG" for k in ids])
    records = [g.question() for g in games] + [
        g.result() for g, ok in zip(games, regular, strict=True) if ok
    ]
    issued = {}
    evaluate(
        sorted(records, key=lambda r: r.at),
        lambda: Mixture(NFL, issued),
        models=NAMES,
        version="w69",
    )
    d = dict(
        league=NFL,
        ids=ids,
        event=np.array(ids),
        year=np.array([int(g.key.scope.season) for g in games]),
        x=np.array([issued[g.key][2] * 14 for g in games]),
        sides=[(g.home, g.away) for g in games],
        margin=np.array([g.margin for g in games]),
        cut=np.array([g.question().at.timestamp() for g in games]),
        ready=np.array(
            [
                g.result().at.timestamp() if ok else np.inf
                for g, ok in zip(games, regular, strict=True)
            ]
        ),
        total=np.array([int(raw[k]["home_score"]) + int(raw[k]["away_score"]) for k in ids]),
        close_total=np.array([float(raw[k]["total_line"]) for k in ids]),
        regular=regular,
    )
    d["mu"] = nfl_total(d, d["close_total"])
    d["p"] = prepare(d)
    d["p"][~regular, 100] = 0
    d["p"][~regular] /= d["p"][~regular].sum(1, keepdims=True)
    params, weights = fit(d)
    path = ROOT / "nfl.npz"
    require(
        checksum(path) == json.loads((HERE / "report.json").read_text())["nfl"]["forecast"],
        "W67 drift",
    )
    with np.load(path) as f:
        for k, v in dict(d, params=params, weights=weights).items():
            if k in f:
                np.testing.assert_array_equal(f[k], v[regular])
    for year in np.unique(d["year"][~regular]):
        mask = d["year"] == year
        require(max(d["ready"][mask & regular]) < min(d["cut"][mask & ~regular]), "playoff overlap")
    return d, params, weights, raw


def empirical(d, n):
    prior = np.exp(-0.5 * ((np.arange(n) - 22.5) / 10) ** 2)
    counts = 100 * prior / prior.sum()
    out = np.empty((len(d["cut"]), n))
    for _, ix, past in blocks(d["cut"], d["ready"]):
        for i in past:
            t, m = d["total"][i], d["margin"][i]
            counts[(t + m) // 2] += 1
            counts[(t - m) // 2] += 1
        out[ix] = counts / counts.sum()
    return out


def score(d, params, w, raw, mask, playoffs):
    g, _, scale = configuration(NFL)
    hist = empirical(d, g.side_bound + 1)
    lines = d["close_total"][mask]
    prices = implied(
        [[float(raw[k][s]) for s in ("over_odds", "under_odds")] for k in d["event"][mask]]
    )
    over = prices[:, 0] / prices.sum(1)
    data = []
    for j in np.flatnonzero(mask):
        p = d["p"][j]
        base = g.normal(p, d["mu"][j], params[j, 0])
        q = issue(g, p, d["mu"][j], d["x"][j], scale, params[j]).tilt_scores(w[j])
        models = dict(
            base=base,
            empirical=g.product(hist[j], hist[j]).with_margin(p),
            unshifted=base.tilt_scores(w[j]),
            frequency=q,
        )
        t, m = d["total"][j], d["margin"][j]
        line = float(d["close_total"][j])
        row = {}
        for k, f in models.items():
            require(np.max(np.abs(f.pmf("margin") - p)) < 1e-12, "margin drift")
            item = grade(f, m, t, line)
            item["push"] = (
                (f.pmf("total")[int(line)] - int(t == line)) ** 2 if line.is_integer() else np.nan
            )
            item["side_log"] = -0.5 * (
                np.log(f.pmf("home")[(t + m) // 2]) + np.log(f.pmf("away")[(t - m) // 2])
            )
            row[k] = item
        data.append(row)
    values = {
        k: {metric: np.array([item[k][metric] for item in data]) for metric in data[0][k]}
        for k in data[0]
    }
    y = d["year"][mask]
    groups = y if playoffs else monday(d["cut"][mask])
    strata = None if playoffs else y
    pairs = {
        k: compare(groups, a["exact"], values["frequency"]["exact"], 3, strata)
        for k, a in values.items()
        if k != "frequency"
    }
    means = {k: {s: float(np.nanmean(v)) for s, v in a.items()} for k, a in values.items()}
    total = d["total"][mask]
    good = total != lines
    price_loss = (over[good] - (total[good] > lines[good])) ** 2
    return dict(
        pairs=pairs,
        scores=means,
        passed=all(v["interval"][1] < 0 for v in pairs.values()),
        pushes=int((~good).sum()),
        integers=int((lines % 1 == 0).sum()),
        market=compare(
            groups[good],
            price_loss,
            values["frequency"]["over"][good],
            1,
            None if playoffs else strata[good],
        ),
        seasons={
            str(t): {k: float(a["exact"][y == t].mean()) for k, a in values.items()}
            for t in np.unique(y)
        },
    )


def run():
    d, params, w, raw = inputs()
    results = {}
    for playoffs in (False, True):
        use = ~d["regular"] if playoffs else d["regular"] & (d["year"] >= 2021)
        outcome = score(d, params, w, raw, use, playoffs)
        results["postseason" if playoffs else "regular"] = outcome
        print(playoffs, outcome["pairs"], outcome["market"], flush=True)
    (ROOT / "controls.json").write_text(
        json.dumps(
            dict(results, plan=checksum(HERE / "controls.md")),
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        + "\n"
    )


if __name__ == "__main__":
    run()
