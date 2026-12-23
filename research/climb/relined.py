"""W655: the same way as W654, on histories no study here had asked anything of lines, and the NHL put right.

    python -m research.climb.relined counts
    python -m research.climb.relined freeze
    python -m research.climb.relined score     # once
    python -m research.climb.relined verify

W654 missed by the NHL alone. Its archive of prices counts a shootout as won by one, and the results used here
as level, so every game that ended level had lost its price, and only the others were scored. Here they have it.
"""

import csv
import json
import sys
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from statseye import adapt
from statseye.adapt import Played
from statseye.skill import Contest

from . import closing, data, lines
from .books import chance
from .faceoff import TEAMS
from .newcomers import ROOT

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen53.json", HERE / "results59.json"
NAMES = ("NBA, 2011 to 2017", "NHL, 2016 to 2022, put right", "tennis, men, 2001 to 2024", "tennis, women, 2007 to 2024")
DAY = 86400


def _day(text):
    return datetime.strptime(text, "%Y%m%d").replace(tzinfo=UTC).timestamp()


def basketball():
    """The archive's own results and closing spreads, before the seasons used until now."""
    out = {}
    for r in json.loads((ROOT / "bookodds-nba/nba_archive_10Y.json").read_text()):
        if r["season"] > 2016 or not r["date"] or not str(r["home_final"]).isdigit() or not str(r["away_final"]).isdigit():
            continue
        at, home, away = _day(str(int(r["date"]))), r["home_team"], r["away_team"]
        spread, (p, _) = r["home_close_spread"], chance(r["home_close_ml"], r["away_close_ml"])
        margin = int(r["home_final"]) - int(r["away_final"])
        # Some spreads are totals, or the wrong way round. The money line tells.
        sound = isinstance(spread, int | float) and abs(spread) < 30 and p is not None and ((p - 0.5) * -spread > 0 or abs(p - 0.5) < 0.06)
        event = f"{int(at)}-{home}-{away}"
        if home and away and margin:
            out[event] = Played(Contest(event, at, str(r["season"]), {f"team:{home}": 1.0}, {f"team:{away}": 1.0}), margin, at + DAY / 2,
                                float(-spread) if sound else None)
    return list(out.values())


def hockey():
    some, real, price = closing.games("NHL")[0], {}, {}
    for g in some:
        sides = ("ARI" if t == "PHX" else t for t in (next(iter(side))[5:] for side in (g.contest.home, g.contest.away)))
        real[datetime.fromtimestamp(g.contest.at + DAY / 2 - 7 * 3600, UTC).strftime("%Y%m%d"), *sides] = g
    for r in json.loads((ROOT / "bookodds-nhl/nhl_archive_10Y.json").read_text()):
        day = int(r["date"] or 0)
        day += 10000 * (r["season"] == 2020 and day < 20200701)  # The first months of 2021 carry the year before.
        g = real.get((str(day), *(TEAMS.get(str(r[k]).replace(" ", "_")) for k in ("home_team", "away_team"))))
        if g is None or not str(r["home_final"]).isdigit() or not str(r["away_final"]).isdigit():
            continue
        gap = int(r["home_final"]) - int(r["away_final"])
        p, both = chance(r["home_close_ml"], r["away_close_ml"])
        if (gap == g.margin or g.margin == 0 and abs(gap) == 1) and both and 1.0 <= both <= 1.08:
            price[g.contest.event] = lines.SPREAD["NHL"] * data.norm.inv_cdf(p)
    return [g._replace(line=price.get(g.contest.event)) for g in some if "20162017" <= g.contest.season <= "20212022"]


def tennis(tour):
    """Tour matches by name, of which only the day is known. The first listed is not the winner more than the other."""
    out = {}
    with (ROOT / f"odds/{tour}.csv").open(encoding="utf8") as rows:
        for r in csv.DictReader(rows):
            if not ("2001" if tour == "atp" else "2007") <= r["Date"][:4] <= "2024" or r["Winner"] not in (r["Player_1"], r["Player_2"]):
                continue
            at, (a, b) = _day(r["Date"][:10].replace("-", "")), (r["Player_1"], r["Player_2"])
            line = None
            try:
                x, y = 1 / float(r["Odd_1"]), 1 / float(r["Odd_2"])
                if 0.98 <= x + y <= 1.15 and 0 < min(x, y):
                    line = data.norm.inv_cdf(x / (x + y))
            except (ValueError, ZeroDivisionError):
                pass
            event = f"{int(at)}-{a}-{b}"
            out[event] = Played(Contest(event, at, "0", {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, True), 1.0 if r["Winner"] == a else -1.0,
                                at + DAY / 2, line)
    return list(out.values())


@lru_cache(4)
def games(name):
    some = {"NBA": basketball, "NHL": hockey}[name[:3]]() if name[0] == "N" else tennis("wta" if "women" in name else "atp")
    return sorted(some, key=lambda g: (g.contest.at, g.contest.event))


def jobs():
    return lines.jobs(NAMES, games)


def one(job):
    return lines.one(job, games)


def measure():
    return lines.measure(NAMES, jobs, one, met=NAMES[1:2])


def settings():
    return dict(lined=adapt.LINED, windows=[list(j) for j in jobs()])


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in NAMES:
            some = games(k)
            print(f"{k:30}", len(some), "games, with a line", sum(g.line is not None for g in some), "level", sum(g.margin == 0 for g in some),
                  "of them with a line", sum(g.margin == 0 and g.line is not None for g in some), {s: sum(j[:2] == (k, s) for j in jobs()) for s in lines.SIZES})
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(settings()) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("already scored for W655")
        assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        lines.show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W655 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W655 count is not reproduced")
