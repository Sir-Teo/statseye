"""W598: an early price brought up to date by the line-ups.

The early price is the average in the source files, taken days or hours before the match. The
filter is run with the elevens and without them. The difference is what the line-ups say. The
early price is moved by a share of that, and by a share of the gap between the filter and the
price. The closing price is never read for the game itself.
"""

import json
import sys
from pathlib import Path

import numpy as np

from . import data
from .blend import cuts, interval, stretched
from .extra import enrich
from .model import forecasts, prepared

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen9.json", HERE / "results9.json"
TUNED, HELD = ("D1", "E0", "F1"), ("I1", "SP1", *data.MORE)


def early(league, key=None):
    """The three early chances of each match, away to home, by its name."""
    import csv

    from research import universal  # noqa: F401
    from research.universal.fetch import sources

    files = [(p, s) for _, p, d, s in sources() if d == league] or [
        (p, p.stem.split("-")[1]) for p in sorted(
            (data.ROOT / "extra/leagues").glob(f"{league}-*.csv"))]
    out = {}
    for path, season in files:
        with path.open(encoding="utf-8-sig", errors="replace") as rows:
            for r in csv.DictReader(rows):
                if r.get("FTR") and all(r.get("Avg" + k) for k in "ADH"):
                    raw = [1 / float(r["Avg" + k]) for k in "ADH"]
                    name = f"{season}-{r['HomeTeam']}-{r['AwayTeam']}"
                    if league in data.MORE:
                        name += f"-{r['Date']}"
                    out[name] = tuple(x / sum(raw) for x in raw)
    return out


def middle(p):
    c = cuts(p)
    return -(c[0] + c[1]) / 2  # Larger is better for the home side.


def games(leagues, first, key=None):
    """For each match: the early and closing chances, what the filter says, and what came."""
    body = {n: json.loads((HERE / f"{n}.json").read_text())["settings"]["soccer"]
            for n in ("frozen", "frozen3")}
    out = []
    for k in leagues:
        rows, before = data.soccer(k, key is not None, key), early(k)
        plain = forecasts(prepared(rows), body["frozen"])
        both = forecasts(prepared(rows), body["frozen3"])  # The same settings, nobody named.
        enrich(rows, k)
        named = forecasts(prepared(rows), body["frozen3"])
        for m, a, b, c in zip(rows, plain, both, named, strict=True):
            if m.season >= first and m.event in before and m.close is not None:
                there = any(kind == "player" for _, kind, _ in m.home)
                out.append(dict(
                    early=before[m.event], close=m.close, y=data.outcome(m, 3),
                    plain=a.chances, named=c.chances, there=there,
                    news=(middle(c.chances) - middle(b.chances)) if there else 0.0,
                    gap=middle(a.chances) - middle(before[m.event]),
                    week=(m.league, m.season, int((m.tip / 86400 + 3) // 7))))
    return out


def shifted(p, step):
    """Move only the gap in strength. How wide a draw is stays the price's."""
    c = cuts(p)
    edges = [0.0, *(data.norm.cdf(x - step) for x in c), 1.0]
    return tuple(b - a for a, b in zip(edges, edges[1:], strict=False))


def loss(held, p):
    return np.array([data.logloss(x, g["y"]) for g, x in zip(held, p, strict=True)])


def told(held, v):
    """Every forecast's loss, match by match. ``k`` corrects any price for being too shy."""
    k = v["k"]
    lean = lambda n: [stretched(g[n], k) for g in held]  # noqa: E731
    new = [shifted(stretched(g["early"], k), v["news"] * g["news"] + v["gap"] * g["gap"])
           for g in held]
    return dict(new=loss(held, new), early=loss(held, lean("early")),
                close=loss(held, lean("close")), early_raw=loss(held, [g["early"] for g in held]),
                close_raw=loss(held, [g["close"] for g in held]),
                filter=loss(held, [g["named"] for g in held]))


def fit(held):
    """The two shares by least squares on the move from the early to the closing price."""
    x = np.array([[g["news"], g["gap"]] for g in held])
    y = np.array([middle(g["close"]) - middle(g["early"]) for g in held])
    w = np.linalg.lstsq(x, y, rcond=None)[0]
    left = y - x @ w
    ks = np.arange(-0.1, 0.201, 0.01)
    k = min(ks, key=lambda k: np.mean(loss(held, [stretched(g["early"], k) for g in held])))
    return dict(news=float(w[0]), gap=float(w[1]), k=float(k)), 1 - (left**2).sum() / (y**2).sum()


def report(held, v):
    t = told(held, v)
    pairs = (("new", "early"), ("new", "close"), ("new", "filter"), ("new", "close_raw"),
             ("early", "close"))
    week = [(None, None, None, g["week"]) for g in held]
    return dict(games=len(held), named=sum(g["there"] for g in held),
                loss={k: float(x.mean()) for k, x in t.items()},
                **{f"{a}_vs_{b}": dict(delta=float((t[a] - t[b]).mean()),
                                       interval=interval(week, t[a] - t[b])) for a, b in pairs})


def show(r):
    print(r["games"], "named", r["named"], {k: round(x, 5) for k, x in r["loss"].items()})
    for k, x in r.items():
        if isinstance(x, dict) and "delta" in x:
            print("  ", k, round(x["delta"], 5), [round(i, 5) for i in x["interval"]])


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        held = games(TUNED, 2022)
        v, share = fit(held)
        print(v, "explains", round(share, 3), "of the move from early to close")
        for name, seasons in (("fitted on 2022-23", (2022, 2023)), ("on 2024-26", (2024, 2025, 2026))):
            a = [g for g in held if g["week"][1] in seasons]
            b = [g for g in held if g["week"][1] not in seasons]
            w, _ = fit(a)
            print(name, w)
            show(report(b, w))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(fit(games(TUNED, 2022))[0], indent=1, sort_keys=True) + "\n")
        print(FROZEN.read_text())
    elif sys.argv[1] in ("score", "verify"):
        if sys.argv[1] == "score" and RESULT.exists():
            raise SystemExit("these games were already scored for W598")
        v, held = json.loads(FROZEN.read_text()), games(HELD, 2021, data.KEY)
        moves = np.array([middle(g["close"]) - middle(g["early"]) for g in held])
        steps = np.array([v["news"] * g["news"] + v["gap"] * g["gap"] for g in held])
        body = dict(all=report(held, v), leagues={
            k: report([g for g in held if g["week"][0] == k], v) for k in HELD},
            move_told=float(1 - ((moves - steps) ** 2).sum() / (moves**2).sum()))
        if sys.argv[1] == "score":
            RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
            show(body["all"])
            print("share of the move told", round(body["move_told"], 3))
            for k, r in body["leagues"].items():
                print(k, r["games"], {a: round(x, 4) for a, x in r["loss"].items()},
                      "new less early", round(r["new_vs_early"]["delta"], 5))
        else:
            from .score import _numbers

            kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(body))
            worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
            print("largest difference from the W598 count", worst)
            if worst > 1e-9:
                raise SystemExit("the W598 count is not reproduced")
