"""W663: what is steady in the numbers of a side is left out, on games never used for either. See plan61.md.

    python -m research.climb.steady counts
    python -m research.climb.steady freeze
    python -m research.climb.steady score     # once
    python -m research.climb.steady verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt, scores
from statseye.scores import Scored

from . import enough, seen
from .counted import _ahead
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game, _num

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen61.json", HERE / "results69.json"
SIZES, AFTER, WINDOWS = enough.SIZES, enough.AFTER, enough.WINDOWS
STEADY = scores.STEADY


def _bat(first, last):
    """``did.baseball`` wants to know who started, which is not known of all games as old as these. The numbers are those of the sides."""
    names = {"pa": "b_pa", "h": "b_h", "d": "b_d", "t": "b_t", "hr": "b_hr", "bb": "b_w", "k": "b_k", "sb": "b_sb"}
    from .did import _zero

    held = {}
    for game, sides, *numbers in duckdb.sql(f"""select gid, count(distinct team), {', '.join(f'sum({_zero(c)})' for c in names.values())}
            from read_csv('{seen._retrosheet('batting')}', all_varchar=true)
            where stattype = 'value' and date between '{first}0101' and '{last}1231' group by gid""").fetchall():
        if sides == 2:
            held[game] = dict(zip(names, map(float, numbers), strict=True))
    out = []
    for game, date, home, away, h, a in duckdb.sql(f"""select gid, date, hometeam, visteam, try_cast(hruns as int), try_cast(vruns as int)
            from read_csv('{seen._retrosheet('gameinfo')}', all_varchar=true) where date between '{first}0101' and '{last}1231' and gametype = 'regular'""").fetchall():
        if h is not None and a is not None and h != a:
            x = held.get(game)
            out.append((_game(game, _day(f"{date[:4]}-{date[4:6]}-{date[6:]}"), date[:4], home, away, False, h - a), h + a, x if x and x["pa"] else None))
    return out


def _tennis(tour):
    """The games played in a match of up to three sets. Nobody is at home. Rounds are put a day apart."""
    names = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "bpSaved", "bpFaced")
    day, early, out = {"R128": 0, "R64": 1, "R32": 2, "RR": 2, "R16": 3, "QF": 4, "SF": 5, "BR": 6, "F": 6}, "earlytennis" + "-women" * (tour == "wta"), {}
    for path in sorted(p for f in (early, "older", "tennis") for p in (ROOT / f).glob(f"{tour}_matches_[12]*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                sets = re.findall(r"(\d+)-(\d+)", r["score"])
                if r["round"] not in day or r["best_of"] != "3" or len(sets) not in (2, 3) or re.search(r"[A-Za-z\[]", r["score"]):
                    continue  # Given up, not begun, or ended by one long tie-break.
                d, sign = r["tourney_date"], 1 if r["winner_id"] < r["loser_id"] else -1
                key = f"{r['tourney_id']} {r['match_num']}"
                numbers = {c: _num(r["w_" + c]) + _num(r["l_" + c]) for c in names} if r["w_svpt"] and r["l_svpt"] else None
                out[key] = (_game(key, _day(f"{d[:4]}-{d[4:6]}-{d[6:]}") + 86400 * day[r["round"]], d[:4], *sorted((r["winner_id"], r["loser_id"])), True,
                                  sign * max(1, sum(int(a) - int(b) for a, b in sets))), sum(int(a) + int(b) for a, b in sets), numbers)
    return list(out.values())


def _rugby():
    out = {}
    for path in sorted((ROOT / "rugby").glob("*.json")):
        first = path.stem.rsplit("-", 2)[1]
        body = json.loads(path.read_text())
        for m in body if isinstance(body, list) else body.values():
            h, a = m.get("home") or {}, m.get("away") or {}
            if not h.get("team") or not a.get("team") or not m.get("date") or None in (h.get("score"), a.get("score")) or h["score"] == a["score"]:
                continue
            kinds = Counter((s.get("type") or "").lower() for x in (h, a) for s in x.get("scores") or ())
            worth = sum(s.get("value") or 0 for x in (h, a) for s in x.get("scores") or ())
            cards = sum(len(p.get(c) or ()) for x in (h, a) for p in (x.get("lineup") or {}).values() for c in ("reds", "yellows"))
            key = f"{m['date'][:10]} {h['team']} {a['team']}"
            out[key] = (_game(key, _day(m["date"][:10]), first, h["team"], a["team"], False, int(h["score"]) - int(a["score"])), h["score"] + a["score"],
                        {"tries": kinds["try"] + kinds["penalty try"], "penalties": kinds["penalty"], "conversions": kinds["conversion"], "cards": cards} if worth == h["score"] + a["score"] else None)
    return list(out.values())


CLUBS = ("cricket/ipl_male", "cricket/bbl_male", "cricket/ntb_male", "othercricket/bpl_male", "othercricket/cpl_male", "othercricket/psl_male", "morecricket/sma_male",
         "newercricket/ilt_male", "newercricket/lpl_male", "newercricket/mlc_male", "newercricket/msl_male", "newercricket/sat_male", "newercricket/npl_male",
         "domesticcricket/ssm_male", "domesticcricket/ctc_male")
GROUPS = {
    "NBA, 2025 and 2026": lambda: enough._basketball("nba", 2025, 2026),
    "college basketball, men, 2026": lambda: enough._basketball("mbb", 2026, 2026),
    "college basketball, women, 2026": lambda: enough._basketball("wbb", 2026, 2026),
    "MLB, 1925 to 1960": lambda: _bat(1925, 1960), "MLB, 2010 to 2015": lambda: _bat(2010, 2015),
    "college volleyball, women, first level, 2025": lambda: enough._volleyball("mensvolleyball/women/*.csv"),
    "T20 cricket, clubs, men": lambda: enough._cricket(*CLUBS), "T20 cricket between nations, women": lambda: enough._cricket("cricket/t20s_female"),
    "tennis, men, three sets": lambda: _tennis("atp"), "tennis, women": lambda: _tennis("wta"), "rugby union, leagues and cups": _rugby,
}
NAMES = tuple(GROUPS)


@lru_cache(4)
def games(name):
    rows = GROUPS[name]()
    held = {g.contest.event: rest for g, *rest in rows}
    return [Scored(g, float(held[g.contest.event][0]), None, held[g.contest.event][1]) for g in _tidy([g for g, *_ in rows])]


def jobs():
    out, rng = [], np.random.default_rng(663)
    for name in NAMES:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 300:
                room = n - size - after
                many = min(WINDOWS, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted(games(name)[at:at + size + after], key=lambda g: (g.game.contest.at, g.game.contest.event))
    past, rest = [g for g in some[:size] if g.game.ready <= some[size].game.contest.at], some[size:]
    if len(past) < size / 2:
        return None
    ways = {"none": _ahead([g._replace(counted=None) for g in some], size)[0]}
    scores.STEADY = None
    ways["before"], was = _ahead(some, size)
    scores.STEADY = STEADY
    ways["steady"], used = _ahead(some, size)
    totals = np.array([g.total for g in past])
    bars = [np.floor(np.quantile(totals, q)) + 0.5 for q in (0.3, 0.5, 0.7)]

    def lost(t, came):
        chance = np.clip([t.above(b) for b in bars], 1e-6, 1 - 1e-6)
        return -np.mean([np.log(p if came > b else 1 - p) for p, b in zip(chance, bars, strict=True)]), (came - t.mean) ** 2 / totals.var()

    out = {k: np.array([lost(t, g.total) for t, g in zip(v, rest, strict=True)]) for k, v in ways.items()}
    count, total = len(past) + np.arange(len(rest)), totals.sum() + np.concatenate([[0], np.cumsum([g.total for g in rest])[:-1]])
    out["average"] = np.column_stack([np.full(len(rest), np.nan), (np.array([g.total for g in rest]) - total / count) ** 2 / totals.var()])
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, out, week, (was, used)


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = sorted((r for r in ran.map(one, sorted(jobs(), key=lambda j: -j[1])) if r), key=lambda r: (NAMES.index(r[0][0]), r[0][1:]))
    body = {}
    for title, new, old in (("steady parts left out", "steady", "before"), ("with that, beside no numbers", "steady", "none"), ("as it was, beside no numbers", "before", "none")):
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in NAMES:
                if rows := [(job, [out[old][:, 0], out[new][:, 0]], week) for job, out, week, _ in got if job[0] == k and job[1] in sizes]:
                    by[k] = resampled(rows, 1, 0, sizes, seed=663)
            body[f"{title}, {sized}"] = {k: told(*v) for k, v in by.items()} | {
                "mean": told(np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["share of squared error taken off the average"] = share = {}
    for k in NAMES:
        for s in SIZES:
            if some := [r[1] for r in got if r[0][:2] == (k, s)]:
                flat = np.concatenate([o["average"][:, 1] for o in some]).mean()
                share.setdefault(k, {})[str(s)] = {w: float(1 - np.concatenate([o[w][:, 1] for o in some]).mean() / flat) for w in ("none", "before", "steady")}
    body["used"] = {k: {str(s): f"{sum(r[3][0] for r in some)}, then {sum(r[3][1] for r in some)} of {len(some)}"
                        for s in SIZES if (some := [r for r in got if r[0][:2] == (k, s)])} for k in NAMES}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NAMES}
    return body


def settings():
    return dict(steady=list(STEADY), many=scores.MANY, quiet=list(scores.QUIET), hold=adapt.HOLD, clear=adapt.CLEAR, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            print(f"{k:50}{len(some):6}  {some[0].game.contest.season} to {some[-1].game.contest.season}  usual {np.mean([g.total for g in some]):6.1f}",
                  f"counted {sum(bool(g.counted) for g in some):6}", dict(Counter(j[1] for j in jobs() if j[0] == k)))
            print("     ", {n: round(float(np.mean([g.counted[n] for g in some if g.counted])), 1) for n in next(g.counted for g in some if g.counted)})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W663")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        if kept.pop("used") != now.pop("used"):
            raise SystemExit("the numbers were not used in the same windows")
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W663 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W663 count is not reproduced")
