"""Count how often what the application tells of somebody's own season came true. See ``plan.md``.

    python -m research.owned.evaluate run       # the whole count. Goes on where it was stopped
    python -m research.owned.evaluate show      # the tables again. --leagues: each league too
    python -m research.owned.evaluate freeze    # before the count: what it is made from, by hash
    python -m research.owned.evaluate freeze --after-mistake "what was wrong"    # see plan.md

Every moment goes the way a user's file goes: ``own.place``, ``Application``, its own selection and
world, from rows without any later score. ``run`` tells no result before all of them are there.
"""

from __future__ import annotations

import os

if __name__ == "__main__":  # Not where it is only imported. The workers have it from the run.
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["STATSEYE_PLAIN"] = "1"  # As it is for whoever has not built the compiled loop.

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from collections.abc import Callable, Iterable, Mapping, Sequence  # noqa: E402
from concurrent.futures import ProcessPoolExecutor, as_completed  # noqa: E402
from datetime import date, timedelta  # noqa: E402
from math import fsum, log  # noqa: E402
from multiprocessing import get_context  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

from research.owned import data  # noqa: E402
from statseye import _fast, any_sport  # noqa: E402
from statseye.engine.season import own, replays, trust, yardstick  # noqa: E402
from statseye.engine.season.application import DRAWS, SEED, Application  # noqa: E402

HERE = Path(__file__).parent
FROZEN, RESULTS = HERE / "frozen.json", HERE / "results.json"
FORECAST, ALIKE, CARRIED = WAYS = ("forecast", "alike", "carried")
CHANCES = ("first", "last", "top")
QUESTIONS = {
    "points": ("How many points each side ends with", "wins"),
    "first": ("Who ends first", "title"),
    "last": ("Who ends last", "title"),
    "top": ("Who ends in the top quarter of the table", "named"),
    "games": ("Who wins the games until the next look", "winner"),
}
"""What is asked, and the question of ``trust`` whose rule it goes by."""
GONE = {0.10: "a tenth", 0.25: "a quarter", 0.50: "half", 0.75: "three quarters",
        0.90: "nine tenths"}  # fmt: skip
WAY = ("home", "draw", "away")
ENOUGH = 4
"""Seasons a sport needs to have a part in what is told of all sports. It is shown by itself."""
AGAIN = 4_000
"""How many times the seasons are drawn again for an interval."""
FEW = 5
"""Seasons without which no interval is given."""


# What is said at one moment. Nothing here is given a later score.


def told(rows: Sequence[dict], season: str, points: str, *, draws: int = DRAWS,
         seed: int = SEED) -> dict:  # fmt: skip
    """What the application says of a file, as the page would open it: of each side the points at
    the end and the chance of each place, and of each game to come how it ends."""
    place = own.place(rows, points=points, season=season)
    app = Application([place])
    asked = app.select({} if (draws, seed) == (DRAWS, SEED) else {"draws": draws, "seed": seed})
    world, league = app.world(asked), place.provider.league
    if world.refused:
        return {"refused": world.refused}
    future, found = world.before, {}
    for name, id in league.names.items():
        side = future.team(id)
        found[name] = {
            "points": _spread(side.points.distribution()),
            "place": {int(k): p for k, p in _spread(side.seed.distribution())},
        }
    ends = {}
    for f in future.plan.games:
        law, r = future.plan.ends(f.id), rows[league.index[f.id]]
        ends[_game(r)] = [float(law.chance[law.winner == w].sum()) for w in (1, 0, -1)]
    return {"refused": "", "cutoff": asked.cutoff.date().isoformat(), "sides": found,
            "games": ends}  # fmt: skip


def _spread(d) -> list[tuple[float, float]]:
    return [(float(v), float(p)) for v, p in zip(d.values, d.probabilities, strict=True)]


def _game(r: Mapping) -> tuple[str, str, str]:
    return r["date"], r["home"], r["away"]


def _margin(r: Mapping) -> float | None:
    return any_sport.score(r)


def plain(rows: Sequence[dict], season: str, points: str, *, draws: int = DRAWS,
          seed: int = SEED) -> dict[str, dict]:  # fmt: skip
    """The two plain guesses, from the same rows. Both begin at the table as it stands.

    ``alike``: every side is as good as every other. Each game to come ends as one drawn by lot from
    all results of the file, home against away. ``carried``: each side goes on as it did. For each
    game it has left it gets the points and the margin of one of its own games of the season, drawn
    by lot, whoever it meets.
    """
    rng = np.random.default_rng([seed, 1])
    worth = [int(x) for x in points.split("-")]
    mine = [r for r in rows if r["season"] == season]
    names = sorted({r[s] for r in mine for s in ("home", "away")})
    at = {t: k for k, t in enumerate(names)}
    done = [(at[r["home"]], at[r["away"]], _margin(r)) for r in mine if _margin(r) is not None]
    left = [(at[r["home"]], at[r["away"]], bool(r.get("neutral")), _game(r)) for r in mine
            if _margin(r) is None]  # fmt: skip
    pool = np.array([_margin(r) for r in rows if _margin(r) is not None], np.int64)
    gives = lambda m: np.where(m > 0, worth[0], np.where(m == 0, worth[1], worth[2]))  # noqa: E731
    stands, margins, went = np.zeros(len(names), np.int64), np.zeros(len(names), np.int64), defaultdict(list)
    for a, b, m in done:
        for k, x in ((a, m), (b, -m)):
            stands[k] += int(gives(np.int64(x)))
            margins[k] += int(x)
            went[k].append(int(x))
    ends: dict[str, dict] = {ALIKE: {}, CARRIED: {}}
    total, size = (np.repeat(x[None, :], draws, 0) for x in (stands, margins))
    each = _shares(pool)
    for a, b, neutral, id in left:
        m = pool[rng.integers(len(pool), size=draws)]
        if neutral:
            m = m * rng.choice((-1, 1), draws)
        total[:, a] += gives(m)
        total[:, b] += gives(-m)
        size[:, a] += m
        size[:, b] -= m
        ends[ALIKE][id] = [(x + y) / 2 for x, y in zip(each, each[::-1], strict=True)] if (
            neutral) else each  # fmt: skip
        one, two = _shares(went[a]), _shares(went[b])
        both = [x for x in (one, two and two[::-1]) if x]
        ends[CARRIED][id] = [fsum(x) / len(both) for x in zip(*both, strict=True)] if both else (
            ends[ALIKE][id])  # fmt: skip
    found = {ALIKE: _ended(names, total, size, rng) | {"games": ends[ALIKE]}}
    total, size = (np.repeat(x[None, :], draws, 0) for x in (stands, margins))
    anybody = [x for some in went.values() for x in some]
    for k in range(len(names)):
        if n := sum(k in (a, b) for a, b, *_ in left):
            own_ = np.array(went[k] or anybody)
            m = own_[rng.integers(len(own_), size=(draws, n))]
            total[:, k] += gives(m).sum(1)
            size[:, k] += m.sum(1)
    return found | {CARRIED: _ended(names, total, size, rng) | {"games": ends[CARRIED]}}


def _shares(margins) -> list[float]:
    """How often a game was won, level and lost."""
    x = np.asarray(margins)
    return [float(np.mean(x > 0)), float(np.mean(x == 0)), float(np.mean(x < 0))] if len(x) else []


def _ended(names, total, size, rng) -> dict:
    """The points and the place of each side in each season: by points, by margins, then by lot."""
    lot = rng.random(total.shape)
    order = np.lexsort((-lot, -size, -total), axis=1)
    place = np.empty_like(order)
    np.put_along_axis(place, order, np.arange(1, len(names) + 1)[None, :], 1)
    count = lambda x: [(float(v), n / len(x)) for v, n in zip(*np.unique(x, return_counts=True), strict=True)]  # noqa: E731
    return {"sides": {t: {"points": count(total[:, k]),
                          "place": {int(v): p for v, p in count(place[:, k])}}
                      for k, t in enumerate(names)}}  # fmt: skip


# What came.


def came(rows: Sequence[dict], season: str, points: str) -> dict[str, dict]:
    """Of each side its points and the share of each place it has, by the table the application
    makes. Sides that are level on points and margins share their places, as a lot parts them."""
    worth, held = [int(x) for x in points.split("-")], data.record(
        r for r in rows if r["season"] == season)  # fmt: skip
    key = {t: (sum(n * w for n, w in zip(x[:3], worth, strict=True)), x[3] - x[4])
           for t, x in held.items()}  # fmt: skip
    found = {}
    for t, k in key.items():
        above, level = sum(x > k for x in key.values()), sum(x == k for x in key.values())
        found[t] = {"points": k[0],
                    "place": {above + j: 1 / level for j in range(1, level + 1)}}  # fmt: skip
    return found


def quarter(n: int) -> int:
    """How many places the top quarter of a table has."""
    return max(1, int(n / 4 + 0.5))


def _of(place: Mapping[int, float], what: str, n: int) -> float:
    if what == "last":
        return place.get(n, 0.0)
    return fsum(p for k, p in place.items() if k <= (1 if what == "first" else quarter(n)))


# One season.


def season(rows: Sequence[dict], name: str, points: str, *, draws: int = DRAWS,
           seed: int = SEED) -> dict:  # fmt: skip
    """Every moment of a season that is over, each from the file as it was then, beside what came."""
    when = data.moments(rows, name)
    final = came(rows, name, points)
    result = {_game(r): WAY[1 - int(np.sign(_margin(r)))] for r in rows if r["season"] == name}
    sides, most = len(final), max(data.each(r for r in rows if r["season"] == name).values())
    found = []
    for i, (share, day) in enumerate(when):
        held = data.then(rows, day)
        said = told(held, name, points, draws=draws, seed=seed)
        one = {"share": share, "refused": said["refused"]}
        found.append(one)
        if said["refused"]:
            continue
        if said["cutoff"] != (day + timedelta(days=1)).isoformat():
            raise ValueError(f"the application stands at {said['cutoff']} and not after {day}")
        ways = {FORECAST: said} | plain(held, name, points, draws=draws, seed=seed)
        still = data.each(r for r in held if r["season"] == name and not r["home_score"])
        one["left"] = sum(still.values()) // 2
        one["points"] = [_points({w: x["sides"][t]["points"] for w, x in ways.items()},
                                 final[t]["points"]) for t in final if still[t]]  # fmt: skip
        for what in CHANCES:
            one[what] = [[*(_of(x["sides"][t]["place"], what, sides) for x in ways.values()),
                          _of(final[t]["place"], what, sides)] for t in final]  # fmt: skip
        until = when[i + 1][1] if i + 1 < len(when) else date.max
        one["games"] = [[*(x["games"][g] for x in ways.values()), result[g]]
                        for g in ways[ALIKE]["games"] if g[0] <= until.isoformat()]  # fmt: skip
    worth = int(points.split("-")[0])
    return {"sides": sides, "most": most * worth, "draws": draws, "seed": seed, "moments": found}


def _points(ways: Mapping[str, Sequence], came: float) -> dict:
    return {"came": came, "said": list(map(float, replays.between(ways[FORECAST]))),
            "score": {w: replays.ranked(x, came) for w, x in ways.items()}}  # fmt: skip


# What seasons come to.


def _loss(p: float, draws: int) -> float:
    """The log loss of a chance that came. None drawn, or all, is taken as half a season off."""
    return -log(min(max(p, 0.5 / draws), 1 - 0.5 / draws))


def cell(one: Mapping, what: str, body: Mapping) -> dict | None:
    """One question at one moment of one season, as ``trust`` has it. None where all is settled."""
    rows = one.get(what)
    if not rows:
        return None
    mean = lambda x: fsum(x) / len(rows)  # noqa: E731
    if what == "points":
        scores = {w: mean(r["score"][w] for r in rows) / body["most"] for w in WAYS}
        # In shares of all the points a side could win, so that sports can be put together.
        return {"answers": len(rows), "score": scores.pop(FORECAST), "beside": scores,
                "said": mean(r["said"][2] for r in rows),
                "held": fsum(r["said"][0] <= r["came"] <= r["said"][1] for r in rows),
                "width": mean(r["said"][1] - r["said"][0] for r in rows) / body["most"]}  # fmt: skip
    draws, scores, losses = body["draws"], {}, {}
    if what == "games":
        for k, w in enumerate(WAYS):
            said = [dict(zip(WAY, r[k], strict=True)) for r in rows]
            scores[w] = mean(yardstick.score(x, r[-1]) for x, r in zip(said, rows, strict=True))
            losses[w] = mean(_loss(x[r[-1]], draws) for x, r in zip(said, rows, strict=True))
        right = mean((1 - fsum(p * p for p in r[0])) / 2 for r in rows)
        pairs = [(r[0][0], float(r[-1] == "home")) for r in rows]
    else:
        if all(p in (0.0, 1.0) for r in rows for p in r[:3]):
            return None
        for k, w in enumerate(WAYS):
            scores[w] = mean((1 - r[k]) ** 2 * r[-1] + r[k] ** 2 * (1 - r[-1]) for r in rows)
            losses[w] = mean(r[-1] * _loss(r[k], draws) + (1 - r[-1]) * _loss(1 - r[k], draws)
                             for r in rows)  # fmt: skip
        right = mean(r[0] * (1 - r[0]) for r in rows)
        pairs = [(r[0], r[-1]) for r in rows]
    return {"answers": len(rows), "score": scores.pop(FORECAST), "beside": scores, "right": right,
            "loss": losses, "pairs": pairs}  # fmt: skip


def weights(ids: Iterable[tuple[str, int]], sport: Callable[[str], str]) -> dict[tuple, float]:
    """What each season counts: every sport the same, in it every league, and in that every season."""
    held: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for id in ids:
        held[sport(id[0])][id[0]].append(id)
    return {id: 1 / len(held) / len(leagues) / len(some)
            for leagues in held.values() for some in leagues.values() for id in some}  # fmt: skip


def line(cells: Mapping[tuple[str, int], dict], what: str, draws: int, sport=None) -> dict:
    """All seasons of one question at one share together, with the word that ``trust`` gives it."""
    sport = sport or (lambda key: data.LEAGUES[key].sport)
    of = weights(cells, sport)
    mean = lambda get: fsum(of[id] * get(c) for id, c in cells.items())  # noqa: E731
    answers = sum(c["answers"] for c in cells.values())
    found = {
        "question": QUESTIONS[what][1], "answers": answers, "score": mean(lambda c: c["score"]),
        "beside": {w: mean(lambda c, w=w: c["beside"][w]) for w in (ALIKE, CARRIED)},
        "seasons": {f"{key} {year}": {k: c[k] for k in ("answers", "score", "beside")}
                    for (key, year), c in sorted(cells.items())},
    }  # fmt: skip
    if what == "points":
        held = mean(lambda c: c["held"] / c["answers"])
        found |= {"said": mean(lambda c: c["said"]), "held": held * answers,
                  "width": mean(lambda c: c["width"])}  # fmt: skip
    else:
        rows = [(of[id] / len(c["pairs"]), p, y) for id, c in cells.items() for p, y in c["pairs"]]
        found |= {"right": mean(lambda c: c["right"]),
                  "loss": {w: mean(lambda c, w=w: c["loss"][w]) for w in WAYS},
                  "slope": slope(rows, draws), "bins": bins(rows)}  # fmt: skip
    word, why = trust.verdict(found)
    return found | {"word": word, "why": why, "apart": _apart(cells, sport),
                    "nearer": sum(map(trust.nearer, cells.values()))}  # fmt: skip


def _apart(cells: Mapping, sport) -> dict[str, list[float | None]]:
    """How much nearer the forecast is than each plain guess, below nothing where it is, with 95%
    intervals from whole seasons drawn again within each league. A mean of n seasons drawn again
    varies too little by n - 1 in n, and that is put right. Fewer than ``FEW`` have no interval."""
    rng, leagues = np.random.default_rng(SEED), defaultdict(list)
    for (key, _), c in sorted(cells.items()):
        leagues[key].append([c["score"] - c["beside"][w] for w in (ALIKE, CARRIED)])
    sports = defaultdict(list)
    for key, some in leagues.items():
        x = np.array(some)
        n = len(x)
        again = x[rng.integers(n, size=(AGAIN, n))].mean(1)
        again = x.mean(0) + (again - x.mean(0)) * (n / max(n - 1, 1)) ** 0.5
        sports[sport(key)].append(np.vstack([x.mean(0), again]))
    every = np.mean([np.mean(x, axis=0) for x in sports.values()], axis=0)
    if len(cells) < FEW:
        return {w: [float(every[0, k]), None, None] for k, w in enumerate((ALIKE, CARRIED))}
    low, high = np.percentile(every[1:], (2.5, 97.5), axis=0)
    return {w: [float(every[0, k]), float(low[k]), float(high[k])]
            for k, w in enumerate((ALIKE, CARRIED))}  # fmt: skip


def slope(rows: Sequence[tuple[float, float, float]], draws: int) -> float | None:
    """How the log odds of what came go with those that were said: 1 where they are as sure as they
    should be, less where too sure. None where the answers do not settle it."""
    of, p, y = (np.array(x) for x in zip(*rows, strict=True))
    p = np.clip(p, 0.5 / draws, 1 - 0.5 / draws)
    x = np.stack([np.ones(len(p)), np.log(p / (1 - p))], 1)
    at = np.array([0.0, 1.0])
    for _ in range(50):
        q = 1 / (1 + np.exp(-np.clip(x @ at, -35, 35)))
        bend = (x * (of * q * (1 - q))[:, None]).T @ x
        if np.linalg.cond(bend) > 1e12:
            return None
        step = np.linalg.solve(bend, x.T @ (of * (y - q)))
        at = at + step
        if not np.isfinite(at).all() or abs(at[1]) > 20:
            return None
        if np.abs(step).max() < 1e-9:
            return float(at[1])
    return None


def bins(rows: Iterable[tuple[float, float, float]]) -> list[dict]:
    """Chances of the same size together: what they were, and how often it came, each weighed."""
    found = defaultdict(list)
    for of, p, y in rows:
        found[min(int(p * trust.BINS + 1e-9), trust.BINS - 1)].append((of, p, y))
    return [{"from": k / trust.BINS, "answers": len(x),
             "said": fsum(w * p for w, p, _ in x) / fsum(w for w, *_ in x),
             "came": fsum(w * y for w, _, y in x) / fsum(w for w, *_ in x)}
            for k, x in sorted(found.items())]  # fmt: skip


def judged(seasons: Mapping[tuple[str, int], dict], sport=None, fresh=data.FRESH) -> dict:
    """Every question at every share: over all sports with enough seasons, in each sport and league, and in the leagues
    that no study here had read before."""
    sport = sport or (lambda key: data.LEAGUES[key].sport)
    keys = list(dict.fromkeys(key for key, _ in seasons))
    many = Counter(sport(key) for key, _ in seasons)
    scopes = {"all": [key for key in keys if many[sport(key)] >= ENOUGH]}
    for key in keys:
        scopes.setdefault(sport(key), []).append(key)
    scopes |= {f"league {key}": [key] for key in keys}
    if set(keys) & set(fresh):
        scopes["fresh"] = [key for key in keys if key in fresh]
    draws, found = next(iter(seasons.values()))["draws"], []
    for scope, some in scopes.items():
        for what in QUESTIONS:
            for share in data.SHARES:
                cells = {}
                for id, body in seasons.items():
                    one = next((m for m in body["moments"] if m["share"] == share), None)
                    if id[0] in some and one and (c := cell(one, what, body)):
                        cells[id] = c
                if cells:
                    found.append({"scope": scope, "what": what, "share": share,
                                  **line(cells, what, draws, sport)})  # fmt: skip
    refused = {f"{key} {year}": [[m["share"], m["refused"]] for m in body["moments"]
                                 if m["refused"]] for (key, year), body in seasons.items()}  # fmt: skip
    return {"seasons": len(seasons), "draws": draws, "seed": SEED, "lines": found,
            "refused": {k: v for k, v in refused.items() if v}}  # fmt: skip


SAYS = {
    "reliable": "Forecasts made this way were nearer to what came than both plain guesses in all "
                "{n} seasons, and about as sure as they should have been.",
    "sure": "Forecasts made this way were nearer to what came than both plain guesses in all {n} "
            "seasons, but they were too sure of themselves.",
    "plain": "Forecasts made this way were nearer to what came than both plain guesses in only "
             "{near} of {n} seasons. By the rule set beforehand that is no better than a plain guess.",
    "untold": "Forecasts made this way were nearer to what came than both plain guesses in {near} "
              "of {n} seasons. By the rule set beforehand it cannot be told yet whether to rely on "
              "them.",
    "never": "Nothing was counted of this.",
}  # fmt: skip
"""What the application could say after each outcome, after ``HEAD`` and before ``TAIL``."""
HEAD = "{asks}, with about {gone} of the season gone. Counted over past seasons of {where}: "
MEAN = {
    "nearer": " On average they were nearer than {guess}",
    "further": " On average they were further off than {guess}",
    "open": " On average they were not clearly nearer or further off than {guess}",
}
"""What is said beside every word of each plain guess, by the interval of the average difference."""
RANGE = " ({a:+.4f}, 95% from {b:+.4f} to {c:+.4f}, and below nothing is nearer)."
BARE = " ({a:+.4f}, and too few seasons for an interval)."
GUESS = {ALIKE: "the guess that all sides are alike",
         CARRIED: "the guess that each goes on as it did"}  # fmt: skip
TAIL = " Your league was not among them, so for it this was never measured."


def average(x: Mapping) -> dict[str, str]:
    """Whether the forecast was nearer on average than each plain guess, by the interval alone."""
    return {w: "open" if b is None or b <= 0 <= c else "nearer" if c < 0 else "further"
            for w, (_, b, c) in x["apart"].items()}  # fmt: skip


def sentence(x: Mapping, where: str) -> str:
    """What the application could say of one line, and no more than that."""
    said = HEAD.format(asks=QUESTIONS[x["what"]][0], gone=GONE[x["share"]], where=where)
    said += SAYS[x["word"]].format(n=len(x["seasons"]), near=x["nearer"])
    for w, how in average(x).items():
        a, b, c = x["apart"][w]
        said += MEAN[how].format(guess=GUESS[w])
        said += BARE.format(a=a) if b is None else RANGE.format(a=a, b=b, c=c)
    return said + TAIL


def page(body: Mapping, leagues: bool = False) -> str:
    """The lines as tables to read: all sports, each sport and the fresh ones, and each league too
    if asked. Those that have the very seasons of others before them are only named."""
    out = [f"{body['seasons']} seasons, {body['draws']:,} drawn at each moment.", ""]
    out += [f"Counted anew after a mistake: {x['why']} What was counted before is in {x['kept']}."
            for x in body.get("mistakes", ())]  # fmt: skip
    odd = [f"{id} at {share:.0%}: {why}" for id, x in body["refused"].items() for share, why in x]
    out += [f"Refused by the application, and in no line: {'; '.join(odd) or 'none'}.", ""]
    seen: dict[tuple, str] = {}
    for scope in dict.fromkeys(x["scope"] for x in body["lines"]):
        if scope.startswith("league ") and not leagues:
            continue
        lines = [x for x in body["lines"] if x["scope"] == scope]
        same = seen.setdefault(tuple((x["what"], x["share"], *x["seasons"]) for x in lines), scope)
        if same != scope:
            out += [f"## {scope}", "", f"The same seasons as {same}.", ""]
            continue
        out += [f"## {scope}", "", "| | Gone | Word | Nearer in | Forecast | Less alike, 95% | "
                "Less carried, 95% | Sureness | Log loss: forecast, alike, carried | Answers |",
                "|---|---|---|---|---:|---|---|---|---|---:|"]  # fmt: skip
        for x in lines:
            loss = ", ".join(f"{x['loss'][w]:.3f}" for w in WAYS) if "loss" in x else ""
            if x["what"] == "points":
                sure = (f"said {x['said']:.0%}, held {x['held'] / x['answers']:.0%}, "
                        f"{x['width']:.1%} wide")  # fmt: skip
            else:
                sure = f"{x['score'] / x['right'] - 1:+.0%} off" if x["right"] else "none open"
                sure += "" if x["slope"] is None else f", slope {x['slope']:.2f}"
            far = {w: f"{a:+.4f} " + ("too few seasons" if b is None else f"[{b:+.4f}, {c:+.4f}]")
                   for w, (a, b, c) in x["apart"].items()}  # fmt: skip
            out.append(f"| {x['what']} | {x['share']:.0%} | {trust.WORDS[x['word']]} | "
                       f"{x['nearer']} of {len(x['seasons'])} | {x['score']:.4f} | "
                       f"{far[ALIKE]} | {far[CARRIED]} | {sure} | {loss} | "
                       f"{x['answers']:,} |")  # fmt: skip
        out.append("")
        if scope == "all":
            out += ["What was said beside how often it came, all sports:", "",
                    "| | Gone | " + " | ".join(f"{k / trust.BINS:.0%} on" for k in range(trust.BINS))
                    + " |", "|---|---|" + "---|" * trust.BINS]  # fmt: skip
            for x in (x for x in lines if "bins" in x):
                held = {round(b["from"] * trust.BINS): f"{b['said']:.0%}, came {b['came']:.0%}"
                        for b in x["bins"]}  # fmt: skip
                out.append(f"| {x['what']} | {x['share']:.0%} | "
                           + " | ".join(held.get(k, "") for k in range(trust.BINS)) + " |")  # fmt: skip
            out.append("")
    return "\n".join(out)


# The run.


def made_of() -> dict[str, str]:
    """By hash, all that the count is made from. The data are named in ``sources.sha256``."""
    sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
    package, held = Path(own.__file__).parents[2], hashlib.sha256()
    for p in sorted(p for p in package.rglob("*") if p.suffix in (".py", ".c")):
        held.update(str(p.relative_to(package)).encode() + b"\0" + bytes.fromhex(sha(p)))
    return {n: sha(HERE / n) for n in ("plan.md", "evaluate.py", "data.py", "sources.sha256")} | {
        "statseye": held.hexdigest(), "numpy": np.__version__}  # fmt: skip


def differs(frozen: Path = FROZEN) -> list[str]:
    """What is not as it was frozen."""
    if not frozen.exists():
        return ["nothing is frozen yet"]
    was, now = json.loads(frozen.read_text("utf-8")), made_of()
    return [k for k in {**was, **now} if k != "mistakes" and was.get(k) != now.get(k)]


def _write(path: Path, body) -> None:
    """Whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(body, sort_keys=True) + "\n", "utf-8")
    part.replace(path)


def _with(parent: int) -> None:
    """End this worker once the run that began it is gone, however that ended."""

    def watch() -> None:
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(1)

    threading.Thread(target=watch, daemon=True).start()


def _one(key: str, year: int, path: Path, frozen: str) -> tuple[str, int, float]:
    if _fast.kernel or _fast.parts:
        raise RuntimeError("the compiled loop is on, and the count goes without it")
    began = time.monotonic()
    body = season(data.file(key, year), str(year), data.LEAGUES[key].points)
    if odd := differs() + data.changed(data.behind(key, year)):
        raise RuntimeError(f"changed while this ran: {', '.join(odd)}")
    took = time.monotonic() - began
    _write(path, body | {"league": key, "season": year, "frozen": frozen, "seconds": took})
    return key, year, took


def run(workers: int, folder: Path | None = None) -> None:
    """Every season that is not there yet, then what all of them come to."""
    if RESULTS.exists():
        raise SystemExit(f"{RESULTS} is there already, and nothing is counted twice")
    if odd := differs():
        raise SystemExit(f"not as it was frozen: {', '.join(odd)}")
    if odd := data.changed():
        raise SystemExit(f"not the files that were recorded: {', '.join(odd)}")
    folder, frozen = folder or data.root() / "results", hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    paths = {id: folder / f"{id[0]}-{id[1]}.json" for id in data.every()}
    for path in paths.values():
        if path.exists() and json.loads(path.read_text("utf-8"))["frozen"] != frozen:
            raise SystemExit(f"{path} was made from something else")
    # The largest first, so that no core is left with a long one at the end.
    left = sorted((id for id, p in paths.items() if not p.exists()),
                  key=lambda id: -len(data.file(*id)))  # fmt: skip
    whole = sum(len(data.file(*id)) for id in left)
    print(f"{len(paths) - len(left)} of {len(paths)} seasons were there", flush=True)
    began, over, failed = time.monotonic(), 0, []
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_with,
                             initargs=(os.getpid(),)) as pool:  # fmt: skip
        jobs = {pool.submit(_one, *id, paths[id], frozen): id for id in left}
        for n, job in enumerate(as_completed(jobs), 1):
            id = jobs[job]
            if why := job.exception():
                failed.append(id)
                print(f"{id[0]} {id[1]} failed: {why!r}", flush=True)
                continue
            over += len(data.file(*id))
            gone = time.monotonic() - began
            print(f"{n} of {len(left)}: {id[0]} {id[1]} took {job.result()[2] / 60:.1f} minutes. "
                  f"About {gone / over * (whole - over) / 60:.0f} minutes left", flush=True)  # fmt: skip
    if failed:
        raise SystemExit(f"{len(failed)} seasons failed. Nothing is told before all are there")
    if odd := differs() + data.changed():
        raise SystemExit(f"changed while this ran, so nothing is told: {', '.join(odd)}")
    body = judged({id: json.loads(p.read_text("utf-8")) for id, p in paths.items()})
    body |= {"frozen": frozen, "mistakes": json.loads(FROZEN.read_text("utf-8")).get("mistakes", [])}
    _write(RESULTS, body)
    print(page(body))


def show(leagues: bool = False) -> None:
    """The tables of a count that is over."""
    if not RESULTS.exists():
        raise SystemExit("nothing was counted yet")
    print(page(json.loads(RESULTS.read_text("utf-8")), leagues))


def freeze(mistake: str = "") -> None:
    """Record what the count is made from. Once a season has been counted, only after a mistake in
    the code: what was counted is put aside, and the mistake is kept with what is frozen."""
    folder = data.root() / "results"
    many = len(list(folder.glob("*.json")))
    if (many or RESULTS.exists()) and not mistake:
        raise SystemExit("seasons were counted already, so nothing can be frozen anew. If the code "
                         "had a mistake, see plan.md and --after-mistake")  # fmt: skip
    if mistake and not (many or RESULTS.exists()):
        raise SystemExit("no season was counted yet, so there is nothing to put aside")
    if odd := data.changed():
        raise SystemExit(f"not the files that were recorded: {', '.join(odd)}")
    told = json.loads(FROZEN.read_text("utf-8")).get("mistakes", []) if FROZEN.exists() else []
    if mistake:
        kept = folder.with_name(f"results-before-{len(told) + 1}")
        if kept.exists():
            raise SystemExit(f"{kept.name} is there already")
        told.append({"why": mistake, "seasons": many, "kept": kept.name,
                     "was": hashlib.sha256(FROZEN.read_bytes()).hexdigest()})  # fmt: skip
        folder.mkdir(exist_ok=True)
        folder.rename(kept)
        if RESULTS.exists():
            (kept / "all").mkdir()
            (kept / "all" / RESULTS.name).write_bytes(RESULTS.read_bytes())
            RESULTS.unlink()
    body = made_of() | ({"mistakes": told} if told else {})
    FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", "utf-8")
    print("frozen", hashlib.sha256(FROZEN.read_bytes()).hexdigest())


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    ask.add_argument("what", choices=("run", "show", "freeze"))
    ask.add_argument("--workers", type=int, default=4)
    ask.add_argument("--leagues", action="store_true", help="show: each league too")
    ask.add_argument("--after-mistake", default="", metavar="WHY",
                     help="freeze: what was wrong. Puts aside what was counted")  # fmt: skip
    given = ask.parse_args()
    if given.what == "freeze":
        freeze(given.after_mistake)
    elif given.what == "show":
        show(given.leagues)
    else:
        run(given.workers)


if __name__ == "__main__":
    main()
