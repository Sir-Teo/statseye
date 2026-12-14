"""Conditional pooling across binary and three-way competitions."""

import csv
import json

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.universal import adaptive, tennis, tour
from research.universal.bench import summary
from research.universal.data import FIRST, NBA, SOCCER, load, sources

from .data import HERE, ROOT, save
from .pool import inputs, pool, validate

VARIANTS = ("fixed", "global", "conditional", "close_fit")


def devig(odds):
    if any(x in (None, "") for x in odds):
        return None
    raw = 1 / np.array(odds, dtype=float)
    require(((raw > 0) & (raw < 1)).all(), "invalid odds")
    return raw / raw.sum()


def american(a, b):
    if a is None or b is None:
        return None
    require(abs(a) >= 100 and abs(b) >= 100, "invalid moneyline")
    return devig([1 + x / 100 if x > 0 else 1 - 100 / x for x in (a, b)])


def prices():
    opening = {}
    for _, path, league, season in sources():
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for row in csv.DictReader(f):
                if row.get("FTR") not in ("H", "D", "A"):
                    continue
                k = league, f"{season}-{row['HomeTeam']}-{row['AwayTeam']}"
                require(k not in opening, "duplicate soccer pricing")
                opening[k] = (
                    devig([row["Avg" + s] for s in "ADH"]),
                    devig([row["AvgC" + s] for s in "ADH"]),
                )
    paths = [str(ROOT.parent / "nba" / f"betting_lines-{y}.parquet") for y in range(2022, 2027)]
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(paths, union_by_name=True).create_view("odds")
        for event, a, b, c, d in db.sql("""select game_id,open_away_moneyline,open_home_moneyline,
        close_away_moneyline,close_home_moneyline from odds where provider_id='100' and game_id like '002%'""").fetchall():
            require((NBA, event) not in opening, "duplicate NBA price")
            opening[NBA, event] = american(a, b), american(c, d)
    return opening


def pair(p):
    return None if p is None else (1 - p, p)


def panels():
    games = load()
    odds = prices()
    for league in (NBA, *SOCCER):
        rows = games[league]
        run = adaptive.one(rows)
        yield (
            league,
            [
                (g.question(), g.result(), *odds.get((league, g.key.event), (None, None)))
                for g in rows
            ],
            run,
        )
    for league in tour.TOURS:
        rows = tour.read(league)
        yield league, [v[:4] for v in rows], tennis.play(rows)


def prepare(league, rows, run):
    columns = []
    start = FIRST.get(league, 2026)
    missing = 0
    for q, r, opening, close in rows:
        year = int(q.key.scope.season)
        if opening is None:
            missing += int(year >= start)
            continue
        if league in tour.TOURS:
            opening, close = pair(opening), pair(close)
        blank = np.full(len(q.classes), np.nan)
        y = blank if r.outcome is None else np.eye(len(blank))[q.classes.index(r.outcome)]
        columns.append(
            dict(
                market=opening,
                sports=run.forecasts[q.key].probabilities["price"],
                close=blank if close is None else close,
                cut=q.at.timestamp(),
                ready=r.at.timestamp(),
                year=year,
                keys=tuple(q.data["participants"]),
                target=y,
            )
        )
    d = {k: np.stack([v[k] for v in columns]) for k in columns[0] if k != "keys"}
    d["keys"] = [v["keys"] for v in columns]
    d["test"] = d["year"] >= start
    return d, missing


def run(d, delay=0):
    x, clock = inputs(d, delay)
    pred = dict(market=d["market"], sports=d["sports"], fixed=0.9 * d["market"] + 0.1 * d["sports"])
    weights = {}
    for label, design, target in [
        ("global", x[:, :1], "target"),
        ("conditional", x, "target"),
        ("close_fit", x, "close"),
    ]:
        pred[label], weights[label] = pool(d, clock, design, target)
    return pred, weights


def perturb(d):
    times = np.sort(d["cut"][d["test"]])
    pivot = times[len(times) // 2] + 3600
    after = d["ready"] > pivot
    alt = dict(d)
    for k in ("target", "close"):
        alt[k] = d[k].copy()
        # Deliberately reward the independent forecast to exercise the zero-weight boundary.
        valid = after & np.isfinite(d[k]).all(1)
        best = (d["sports"][valid] - d["market"][valid]).argmax(1)
        alt[k][valid] = np.eye(d[k].shape[1])[best]
    return alt, d["cut"] <= pivot, after


def compare(league, d, missing):
    pred, w = run(d)
    alt, prior, after = perturb(d)
    future, _ = run(alt)
    swapped = {**d, **{k: d[k][:, ::-1] for k in ("market", "sports", "target", "close")}}
    swapped["keys"] = [k[::-1] for k in d["keys"]]
    flipped, _ = run(swapped)
    for k, p in pred.items():
        require(np.array_equal(future[k][prior], p[prior]), "future leak")
        require(np.allclose(flipped[k][:, ::-1], p, atol=1e-12, rtol=0), "asymmetry")
    changes = int((abs(future["conditional"] - pred["conditional"]).max(1) > 1e-12).sum())
    require(changes > 0, "weak control")
    pred["delayed"] = run(d, 48 * 3600)[0]["conditional"]
    scored = d["test"] & validate(d["target"], True)
    priced = scored & validate(d["close"], True)
    audit = dict(
        missing=missing,
        issued=int(d["test"].sum()),
        scored=int(scored.sum()),
        withdrawn=int((d["test"] & ~scored).sum()),
        with_close=int(priced.sum()),
        prior=int(prior.sum()),
        pending=int((prior & after).sum()),
        changed=changes,
        average_weight={k: float(v[scored].mean()) for k, v in w.items()},
    )

    def metrics(prob, y):
        return np.column_stack((0.5 * ((prob - y) ** 2).sum(1), -(np.log(prob) * y).sum(1)))

    def entries(mask, table, target):
        losses = {k: metrics(v[mask], d[target][mask]) for k, v in table.items()}
        return [
            dict(
                league=league,
                season=d["year"][i],
                week=int((d["cut"][i] + 1800 + 259200) // 604800),
                draw=bool(len(d["target"][i]) == 3 and d["target"][i, 1] == 1),
                scores={k: v[j] for k, v in losses.items()},
            )
            for j, i in enumerate(np.flatnonzero(mask))
        ]

    return dict(
        all=entries(scored, pred, "target"),
        quoted=entries(priced, dict(pred, closing=d["close"]), "target"),
        movement=entries(priced, pred, "close"),
    ), audit


def main():
    previous = HERE.parent / "universal"
    result = dict(
        plan=checksum(HERE / "plan.md"),
        metrics=["half_brier", "cross_entropy"],
        upstream={k: checksum(previous / f"{k}.json") for k in ("adaptive", "tennis")},
        audit={},
        results={},
    )
    groups = {}
    for k, rows, baseline in panels():
        groups[k], result["audit"][k] = compare(k, *prepare(k, rows, baseline))
        print(k, result["audit"][k], flush=True)
    groups["soccer"] = {s: [r for k in SOCCER for r in groups[k][s]] for s in groups[SOCCER[0]]}
    for k, group in groups.items():
        result["results"][k] = {
            s: summary(v, [(name, "market") for name in VARIANTS]) for s, v in group.items()
        }
        a = result["results"][k]["all"]
        if k in tour.TOURS:
            pin = json.loads((previous / "tennis.json").read_text())["reports"][k]["priced"]
            quoted = result["results"][k]["quoted"]
            require(
                quoted["n"] == pin["n"]
                and abs(quoted["scores"]["market"][1] - pin["scores"]["opening"][0]) < 1e-12,
                "tour drift",
            )
        elif k != NBA:
            pin = json.loads((previous / "adaptive.json").read_text())["results"][k]["all"]
            require(
                a["n"] == pin["n"]
                and abs(a["scores"]["sports"][1] - pin["scores"]["price"][0]) < 1e-12,
                "team drift",
            )
        print(k, a["n"], a["pairs"]["conditional_vs_market"], flush=True)
    result["gate"] = all(
        result["results"][k]["all"]["pairs"]["conditional_vs_market"]["simultaneous"][1] < 0
        for k in (NBA, "soccer", *tour.TOURS)
    )
    save("games", result)


if __name__ == "__main__":
    main()
