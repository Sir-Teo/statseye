"""W45. Rolling-season margin calibration on independent pregame forecasts."""

import json
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.universal.adaptive import NAMES, Mixture
from research.universal.data import FIRST, NBA, NFL, RULES, SOCCER, load
from research.walkforward.clock import monday
from research.walkforward.longrun import sample
from statseye.core import canonical, digest
from statseye.margin import MarginLaw
from statseye.online import evaluate

from .model import HERE, ROOT, compare, density, fit, save


def basketball():
    g = sample()
    path = Path(".data/impact/forecasts.npz")
    pin = json.loads((HERE.parent / "impact/results.json").read_text())["predictions"]
    require(checksum(path) == pin, "W15 drift")
    with np.load(path) as f:
        require(all(np.array_equal(g[k], f[k]) for k in ("event", "cut")), "pregame join")
        for k in ("full", "lagged"):
            ok = np.isfinite(g["ready"]) & np.isfinite(f[k])
            p = ndtr(f[k][ok] / 13)
            yield (
                k,
                dict(
                    league=NBA,
                    x=f[k][ok],
                    original=np.column_stack((1 - p, p)),
                    **{a: g[a][ok] for a in ("year", "cut", "ready", "margin")},
                ),
            )


def team(rows):
    league = rows[0].key.scope.competition
    events = [i for g in rows for i in (g.question(), g.result())]
    issued = {}
    run = evaluate(
        sorted(events, key=lambda r: r.at),
        lambda: Mixture(league, issued),
        models=NAMES,
        version="w21-" + league,
    )
    pin = json.loads((HERE.parent / "universal/adaptive.json").read_text())["audit"][league]
    require(
        digest(canonical([v.forecast_id for v in run.forecasts.values()])) == pin["forecast_hash"],
        "W21 drift",
    )
    return dict(
        league=league,
        year=np.array([int(g.key.scope.season) for g in rows]),
        x=RULES[league].scale * np.array([issued[g.key][2] for g in rows]),
        original=np.array([run.forecasts[g.key].probabilities["price"] for g in rows]),
        cut=np.array([g.question().at.timestamp() for g in rows]),
        ready=np.array([g.result().at.timestamp() for g in rows]),
        margin=np.array([g.margin for g in rows]),
    )


def law_for(league):
    return MarginLaw(
        RULES[league].scale,
        20 if league in SOCCER else 100,
        (0.0, 1.0) if league == NBA else (1.0,),
    )


def predict(d):
    league = d["league"]
    base = law_for(league)
    year, x, ready, cut = (d[k] for k in ("year", "x", "ready", "cut"))
    require(np.all(ready > cut) and np.all(np.isfinite(cut)), "invalid release")
    use = year >= FIRST[league]
    out = np.empty((int(use.sum()), len(base.support)))
    history = {}
    for y in np.unique(year[use]):
        test = year == y
        past = (year < y) & (ready < cut[test].min())
        law = fit(base, x[past], d["margin"][past])
        out[test[use]] = density(law, x[test])
        history[str(y)] = dict(n=int(past.sum()), weights=law.weights)
    return out, history


def grade(p, y, draw):
    b = p.shape[1] // 2
    require(
        np.all((np.abs(y) <= b) & (y == np.floor(y))) and (draw or not np.any(y == 0)),
        "unsupported score",
    )
    index = y.astype(int) + b
    actual = p[np.arange(len(y)), index]
    pred = np.column_stack((p[:, :b].sum(1), p[:, b], p[:, b + 1 :].sum(1)))
    return dict(
        exact=-np.log(actual),
        rps=np.sum((np.cumsum(p, axis=1) - (np.arange(p.shape[1]) >= index[:, None])) ** 2, axis=1),
        brier=brier(pred if draw else pred[:, [0, 2]], y),
    )


def brier(p, y):
    require(p.shape == (len(y), 2) or p.shape == (len(y), 3), "bad outcomes")
    if p.shape[1] == 2:
        return (p[:, 1] - (y > 0)) ** 2
    return np.sum((p - (np.sign(y)[:, None] == np.array([-1, 0, 1]))) ** 2, axis=1)


def study(d):
    league = d["league"]
    base = law_for(league)
    select = d["year"] >= FIRST[league]
    cut = d["cut"][select]
    y = d["margin"][select]
    pivot = np.sort(cut)[len(cut) // 2]
    altered = d["margin"].copy()
    altered[d["ready"] > pivot] = 1
    p, hist = predict(d)
    counter, _ = predict(dict(d, margin=altered))
    changed = np.any(p != counter, axis=1)
    require(not changed[cut <= pivot].any() and changed.any(), "future label audit")
    flat = density(base, d["x"][select])
    data = dict(year=d["year"][select], week=monday(cut), original=brier(d["original"][select], y))
    for k, pmf in (("flat", flat), ("learned", p)):
        for stat, v in grade(pmf, y, league != NBA).items():
            data[k + "_" + stat] = v
    audit = dict(unchanged=int((cut <= pivot).sum()), changed=int(changed.sum()), history=hist)
    return data, audit


def summary(data, family=3):
    pairs = {
        k: compare(data["week"], data["flat_" + k], data["learned_" + k], family, data["year"])
        for k in ("exact", "rps", "brier")
    }

    def means(use):
        return dict(
            games=int(use.sum()),
            **{k: float(v[use].mean()) for k, v in data.items() if k not in ("year", "week")},
        )

    return dict(
        pairs=pairs,
        all=means(np.ones(len(data["week"]), bool)),
        seasons={str(y): means(data["year"] == y) for y in np.unique(data["year"])},
    )


def run():
    groups, audits = {}, {}
    for k, d in basketball():
        groups[k], audits[k] = study(d)
    rows = load()
    ROOT.mkdir(parents=True, exist_ok=True)
    for league in (NFL, *SOCCER):
        d = team(rows[league])
        np.savez(ROOT / f"{league}.npz", **d)
        groups[league], audits[league] = study(d)
    groups["soccer"] = {
        k: np.concatenate([groups[t][k] for t in SOCCER]) for k in groups[SOCCER[0]]
    }
    stats = {k: summary(v) for k, v in groups.items()}
    for k, s in stats.items():
        print(k, s["all"], s["pairs"]["exact"]["interval"], flush=True)
    save("transfer", dict(audit=audits, reports=stats))


if __name__ == "__main__":
    run()
