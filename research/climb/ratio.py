"""W670: a margin as a share of what was scored, and how wide margins come, both found by past games. See plan67.md.

    python -m research.climb.ratio counts
    python -m research.climb.ratio freeze
    python -m research.climb.ratio score     # once
    python -m research.climb.ratio verify
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import cache, partial
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt, exact, scores
from statseye.scores import Scored

from .alone import _rugby, _soccer
from .echo import _college
from .enough import _cricket
from .newcomers import ROOT, _tidy
from .relations import resampled, told
from .shown import _day, _game

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen67.json", HERE / "results75.json"
SIZES, AFTER, WINDOWS, FAR = (100, 400, 1000, 2500), 600, 6, 1e-9
SHARES = (0.05, 0.1, 0.2, 0.3, 0.5, 0.7, 0.8, 0.9, 0.95)
WAYS = {"as before": (False, None), "width": (False, 0.07), "both": (True, 0.07)}
# Columns are four for each way: who wins, beating a margin, beating a total, the exact score.
WHAT = {"who wins, with the share": (8, 4), "beating a total, with the share": (10, 6), "beating a margin, with the width": (5, 1),
        "beating a margin, with the share beside it": (9, 5), "exact score, with the width": (7, 3), "exact score, with the share beside it": (11, 7)}


def _beach(circuit, gender):
    """Sets are the margin and the points of both sides what was scored. All matches of an event carry its first day, and are out a week later."""
    out = []
    with (ROOT / "beachvolleyball/vb_matches.csv").open(encoding="utf8", errors="replace") as f:
        for r in csv.DictReader(f):
            if (r["circuit"], r["gender"]) != (circuit, gender) or not re.fullmatch(r"\d+-\d+(, ?\d+-\d+){1,2}", r["score"].strip()):
                continue
            sets = [tuple(map(int, s.split("-"))) for s in r["score"].split(",")]
            won, lost = (" / ".join(sorted((r[f"{x}_player1"], r[f"{x}_player2"]))) for x in "wl")
            by = sum(1 if x > z else -1 for x, z in sets)
            if by < 1 or won == lost or min(max(s) for s in sets) < 11:  # Given up, or told the wrong way round.
                continue
            (h, a), way = sorted((won, lost)), 1 if won < lost else -1
            at = _day(r["date"])
            g = _game(f"{r['date']} {r['tournament']} {r['country']} {r['match_num']} {h} {a}", at, r["year"], h, a, True, way * by)
            out.append((g._replace(ready=at + 7 * 86400.0), sum(map(sum, sets))))
    return out


def _football():
    out = {}
    for k, d, s, h, a, x, z in duckdb.sql(f"""select contest_id, date, season, team_name, opponent, team_score, opponent_score
                            from read_parquet('{ROOT}/collegefootball-all/*.parquet', union_by_name=true)
                            where contest_id is not null and season >= 2025 and team_score is not null and opponent_score is not null
                            order by contest_id, team_id""").fetchall():
        text, day = str(a).strip(), re.match(r"(\d+)/(\d+)/(\d{4})", str(d))
        away, neutral = text.startswith("@"), " @" in text.lstrip("@ ")
        out.setdefault(str(k), {})[neutral or not away, h] = (day.groups(), str(s), neutral, int(x), int(z))
    done = []
    for k, v in out.items():
        if len(v) == 2:
            (home, (day, s, neutral, x, z)), (away, _) = sorted(v.items(), key=lambda i: (not i[0][0], i[0][1]))
            done.append((_game(k, _day(f"{day[2]}-{day[0]}-{day[1]}"), s, home[1], away[1], neutral, x - z), x + z))
    return done


def _cups(*names):
    return [(g, runs) for g, runs, _ in _cricket(*names)]


SPORTS = {
    "volleyball": {f"beach volleyball, {c}, {w}": partial(_beach, c, k) for c in ("FIVB", "AVP") for w, k in (("men", "M"), ("women", "W"))},
    "cricket": {"T20 cricket, clubs, women": lambda: _cups("othercricket/wbb_female", "domesticcricket/cec_female", "domesticcricket/ssm_female", "domesticcricket/wtb_female", "newercricket/wpl_female"),
                "one-day cricket, counties and lower nations, men": lambda: _cups("newercricket/odms_male"),
                "one-day cricket, clubs, men": lambda: _cups("domesticcricket/rlc_male", "domesticcricket/odc_male"),
                "one-day cricket, women": lambda: _cups("othercricket/odis_female", "domesticcricket/rhf_female", "domesticcricket/wod_female")},
    "football": {"football, England, 1888 to 1939": lambda: _soccer("engsoccerdata2/england.csv", 1888, 1939),
                 "football, colleges, men": lambda: _college("octonion/soccer-m", "ncaa_csv_ncaa_games_*.csv")},
    "rugby": {"rugby union between nations, women": lambda: _rugby("wru"), "rugby sevens between nations, women": lambda: _rugby("wrs")},
    "American football": {"college football, all levels, 2025 and 2026": _football},
}
NAMES = tuple(k for v in SPORTS.values() for k in v)


@cache
def games(name):
    held = {r[0].contest.event: r for r in next(v[name] for v in SPORTS.values() if name in v)()}
    return [Scored(g._replace(measures=None), float(held[g.contest.event][1])) for g in _tidy([g for g, *_ in held.values()])]


def jobs(names=NAMES, games=games, windows=WINDOWS):
    out, rng = [], np.random.default_rng(670)
    for name in names:
        n = len(games(name))
        for size in SIZES:
            after = min(AFTER, n - size)
            if after >= 250:
                room = n - size - after
                many = min(windows, 1 + room // after)
                out += [(name, size, int(room * (i + rng.random()) / many), after) for i in range(many)]
    return out


def one(job, games=games):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    name, size, at, after = job
    some = sorted((g._replace(line=None, counted=None) for g in games(name)[at:at + size + after]), key=lambda g: (g.game.contest.at, g.game.contest.event))
    asked = some[size].game.contest.at
    past, rest = [g for g in some[:size] if g.game.ready <= asked], some[size:]
    if len(past) < size / 2:
        return None
    inside = {g.game.contest.event for g in past}
    waiting = sorted((g for g in some if g.game.contest.event not in inside), key=lambda g: (g.game.ready, g.game.contest.event))
    sized = len({abs(g.game.margin) for g in past}) > 1  # Where only who won is told there is no margin to beat.
    margin_bars, total_bars = (np.floor(np.quantile(x, SHARES)) + 0.5 for x in ([g.game.margin for g in past], [g.total for g in past]))

    def bars(chances, value, at):
        p = np.clip(chances, 1e-6, 1 - 1e-6)
        return -np.log(np.where(value > at, p, 1 - p)).mean()

    out, used, was = [], {}, (scores.RATIO, scores.STRAYS)
    try:
        for way, (scores.RATIO, scores.STRAYS) in WAYS.items():
            found = scores.fit(past)
            box = found.winner.settings.box
            used[way] = float(np.log(found.sport.strays)), bool(box and adapt.SHARE in box.worth)
            try:
                lands = exact.learn(found)
            except ValueError:
                lands = None
            model, first, rows = found.model(), 0, []
            for g in rest:
                while first < len(waiting) and waiting[first].game.ready <= g.game.contest.at:
                    model.learn(waiting[first])
                    first += 1
                f, y = model.forecast(g.game.contest), g.game.margin
                rows.append((adapt.surprise(g.game, f.winner), bars([f.winner.above(b) for b in margin_bars], y, margin_bars) if sized else np.nan,
                             bars([f.total.above(b) for b in total_bars], g.total, total_bars),
                             -np.log(max(lands.of(f).of(int(g.total + y) // 2, int(g.total - y) // 2), FAR)) if lands else np.nan))
            out.append(np.array(rows))
    finally:
        scores.RATIO, scores.STRAYS = was
    week = [(int(g.game.contest.at / 86400 / 365.25), int((g.game.contest.at / 86400 + 3) // 7)) for g in rest]
    return job, np.hstack(out), week, used["both"]


def measure(sports=SPORTS, games=games, windows=WINDOWS):
    names = tuple(k for v in sports.values() for k in v)
    with ProcessPoolExecutor(14) as ran:
        got = sorted((r for r in ran.map(partial(one, games=games), sorted(jobs(names, games, windows), key=lambda j: -j[1])) if r), key=lambda r: (names.index(r[0][0]), r[0][1:]))
    body = {}
    for what, (new, old) in WHAT.items():
        for sized, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
            by = {}
            for k in names:
                if rows := [(job, [x[:, old], x[:, new]], week) for job, x, week, _ in got if job[0] == k and job[1] in sizes and not np.isnan(x[:, old]).any()]:
                    by[k] = resampled(rows, 1, 0, sizes, seed=670)

            def mean(some):
                return np.mean([v[0] for v in some]), np.mean([v[1] for v in some], axis=0)

            sport = {s: mean([by[k] for k in ks if k in by]) for s, ks in sports.items() if any(k in by for k in ks)}
            body[f"{what}, {sized}"] = {str(k): told(*v) for k, v in by.items()} | {"mean": told(*mean(by.values()))}
            body[f"{what} by sport, {sized}"] = {k: told(*v) for k, v in sport.items()} | {"mean": told(*mean(sport.values()))}
    body["mean loss of who wins: " + ", ".join(WAYS)] = {str(k): np.mean([x[:, ::4].mean(0) for j, x, *_ in got if j[0] == k], axis=0).tolist() for k in names}
    body["log of the width, and how often the share is used"] = {str(k): np.mean([r[3] for r in got if r[0][0] == k], axis=0).tolist() for k in names}
    body["counted"] = {str(k): sum(len(r[2]) for r in got if r[0][0] == k) for k in names}
    return body


def settings():
    return dict(strays=scores.STRAYS, ratio=scores.RATIO, easy=list(adapt.EASY), shares=list(scores.SHARES), windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of how any forecast did.
        for k in NAMES:
            some = games(k)
            sides = len({s for g in some for s in (*g.game.contest.home, *g.game.contest.away) if s.startswith("team:")})
            days = [datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=g.game.contest.at) for g in (some[0], some[-1])]
            print(f"{k:45}{len(some):7} sides {sides:5} total {np.mean([g.total for g in some]):6.1f} margin {np.mean([abs(g.game.margin) for g in some]):5.2f} level {np.mean([g.game.margin == 0 for g in some]):.2f}",
                  *(f"{d:%Y-%m-%d}" for d in days), dict(Counter(j[1] for j in jobs() if j[0] == k)))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W670")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "verify":
        from .score import _numbers

        worst = max(abs(a - b) for a, b in zip(_numbers(json.loads(json.dumps(measure()))), _numbers(json.loads(RESULT.read_text())), strict=True))
        print("largest difference from the W670 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W670 count is not reproduced")
