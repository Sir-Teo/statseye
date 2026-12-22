"""W645: how bold to be, learned as results come, in every sport.

    python -m research.climb.bolder counts
    python -m research.climb.bolder freeze
    python -m research.climb.bolder score     # once
    python -m research.climb.bolder verify

How far a gap in strength goes towards a chance is one number, and ``statseye.adapt.fit`` set it once,
where nothing ends level. W627 let it go on learning and could not tell the gain from luck. This is
the same, a little quicker to learn, on more histories.
"""

import csv
import json
import os
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np

from statseye import adapt
from statseye.adapt import fit, replay, surprise

from . import shown
from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen43.json", HERE / "results48.json"
SIZES, BOLD = (100, 200, 400, 1000, 2500), (0.2, 0.2, 0.004, 0.004)
NEW = {"small-college basketball, NAIA": ("naia",), "men's college basketball below the first level": ("men",),
       "women's college basketball below the first level": ("women",), "basketball, EuroLeague and EuroCup": ("euroleague", "eurocup"),
       "college football, 2021 to 2026": ("football",), "women's tennis, 1990 to 2006": ("wta-early",)}


def naia():
    out = {}
    for path in sorted((ROOT / "morebasketball/naia").glob("*.csv")):
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                score = re.fullmatch(r"\s*(\d+)\s*-\s*(\d+)\s*", r["score"] or "")
                if not score or score[1] == score[2] or not r["home_name"].strip() or not r["away_name"].strip():
                    continue
                d = datetime.strptime(r["game_date"].split(" ", 1)[1], "%B %d, %Y").strftime("%Y-%m-%d")
                key = d, *sorted((r["home_name"].strip(), r["away_name"].strip()))
                out[key] = _game(" ".join(key), _day(d), path.stem[-4:], r["home_name"].strip(), r["away_name"].strip(), False,
                                 int(score[1]) - int(score[2]))
    return [*out.values()]


def college(who):
    """Games in which neither side was of the first level that year, each told by both of them."""
    folder, first, out = ROOT / "morebasketball" / who, set(), {}
    with (folder / "ncaa_divisions.csv").open(encoding="utf8", errors="replace") as f:
        for r in csv.reader(f):
            if r[-1] == "I":
                first.add((r[2], r[5]))
    for path in sorted(folder.glob("ncaa_games_*.csv")):
        year = path.stem[-4:]
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.DictReader(f):
                a, b = r["team_id"], r["opponent_id"]
                if not (a and b and r["team_score"].isdigit() and r["opponent_score"].isdigit()) or r["team_score"] == r["opponent_score"]:
                    continue
                if (a, year) in first or (b, year) in first or r["location"] not in ("Home", "Away", "Neutral"):
                    continue
                when = re.match(r"(\d+)/(\d+)/(\d{4})", r["game_date"] or "")
                if not when:
                    continue
                m, d, y = when.groups()
                if int(y) + (int(m) > 7) != int(year):  # A date typed wrong.
                    continue
                margin, at = int(r["team_score"]) - int(r["opponent_score"]), f"{y}-{m}-{d}"
                h, w, margin = (b, a, -margin) if r["location"] == "Away" or r["location"] == "Neutral" and b < a else (a, b, margin)
                key = " ".join((at, *sorted((a, b)), str(abs(margin))))
                out.setdefault(key, _game(key, _day(at), year, h, w, r["location"] == "Neutral", margin))
    return [*out.values()]


def euro(cup):
    """No dates are given. The games of a side are numbered, and are put a week apart."""
    rows = defaultdict(dict)
    for path in sorted((ROOT / "morebasketball/euro").glob(f"{cup}_games_*.csv")):
        if path.stem.endswith("2002-2013") and cup == "euroleague":
            continue
        with path.open(encoding="utf8", errors="replace") as f:
            for r in csv.reader(f):
                if len(r) > 10 and r[9].isdigit() and r[10].isdigit() and r[4] in ("home", "away"):
                    rows[r[0], r[8]][r[4]] = r[1], int(r[2]), int(r[9]), int(r[10])
    out = []
    for (year, code), v in rows.items():
        if len(v) == 2:
            (h, i, x, y), (a, j, *_) = v["home"], v["away"]
            if x != y:  # The home side stands first in both files, as checked in ``counts``.
                out.append(_game(f"{cup} {year} {code}", _day(f"{year}-10-15") + 7 * 86400 * max(i, j), year, h, a, False, x - y))
    return out


def football():
    rows = {}
    for r in duckdb.sql(f"""select contest_id, team_id, opponent_id, opponent, date, season, team_score, opponent_score, team_name, result
                            from read_parquet('{ROOT}/collegefootball-all/*.parquet', union_by_name=true)
                            where contest_id is not null and season >= 2021 and team_score is not null""").fetchall():
        rows.setdefault(str(r[0]), []).append(r)
    # The numbers of the sides are new each year, and their names are not.
    names, out = {(r[5], str(r[1])): r[8] for v in rows.values() for r in v}, []
    for k, v in rows.items():
        r = v[0]
        if r[2] is None or r[6] == r[7]:
            continue
        m, d, y = re.match(r"(\d+)/(\d+)/(\d{4})", str(r[4])).groups()
        text = str(r[3]).strip()
        away, neutral = text.startswith("@"), " @" in text.lstrip("@ ")
        x, h, a = int(r[6]) - int(r[7]), r[8], names.get((r[5], str(r[2])), text.lstrip("@ ").split(" @")[0])
        if away and not neutral or neutral and a < h:
            h, a, x = a, h, -x
        out.append(_game(k, _day(f"{y}-{m}-{d}"), r[5], h, a, neutral, x))
    return out


OWN = {"naia": naia, "men": lambda: college("men"), "women": lambda: college("women"), "euroleague": lambda: euro("euroleague"),
       "eurocup": lambda: euro("eurocup"), "football": football, "wta-early": lambda: shown.tennis("wta", ("earlytennis-women",))}


@lru_cache(8)
def games(k):
    return _tidy([g._replace(measures=None) for g in OWN[k]()])


def jobs():
    out = []
    for name, some in NEW.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(1000, max(300, size))
                room = n - size - after
                if room >= 0:
                    many = min(8, 1 + room // after)
                    out += [(name, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    part, lost = games(k)[at:at + size + after], []
    for bold in ((), BOLD):
        adapt.BOLD = bold
        s = fit(part[:size]).settings
        lost.append(np.array([surprise(g, f) for g, f in replay(part, s)[0][size:]]))
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g in part[size:]]
    return job, lost, week, bool(s.band)


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (r[0][0], r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all sizes", SIZES), *((f"{s} games", (s,)) for s in SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=645) for k in NEW
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: [float(np.mean([r[1][w].mean() for r in got if r[0][0] == k])) for w in (0, 1)] for k in NEW}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in NEW}
    return body


def settings():
    return dict(bold=BOLD, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        rows = jobs()
        for name, some in NEW.items():
            for k in some:
                g, own = games(k), [j[1] for j in rows if j[4] == k]
                sides = {p for x in g for side in (x.contest.home, x.contest.away) for p in side}
                print(f"{name} | {k} {len(g)} games, {len(sides)} sides, {g[0].contest.season} to {g[-1].contest.season},",
                      f"home won {np.mean([x.margin > 0 for x in g if not x.contest.neutral] or [0]):.3f}, neutral {np.mean([x.contest.neutral for x in g]):.2f},",
                      f"level {np.mean([x.margin == 0 for x in g]):.4f}", {s: own.count(s) for s in SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W645")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        shown.show(body, {})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W645 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W645 count is not reproduced")
