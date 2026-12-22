"""W622: what college football said of opening lines, carried to the NFL with nothing tuned.

The opening lines are of unclear origin and for research only. Nothing fitted on them ships.
"""

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.adapt import fit, replay
from statseye.skill import Settings

from . import data
from .adapt import history
from .blend import interval
from .college import loss
from .market import fit as weigh

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen26.json", HERE / "results28.json"
FILE = data.ROOT / "extra/bookodds-nfl/nfl_archive_10Y.json"
FIRST, LAST = 2011, 2021
NAMES = dict(Cardinals="ARI", Falcons="ATL", Ravens="BAL", Bills="BUF", Panthers="CAR", Bears="CHI",
             Bengals="CIN", Browns="CLE", Cowboys="DAL", Broncos="DEN", Lions="DET", Packers="GB",
             Texans="HOU", Colts="IND", Jaguars="JAX", Chiefs="KC", Raiders="LV", Chargers="LAC",
             Rams="LA", Dolphins="MIA", Vikings="MIN", Patriots="NE", Saints="NO", Giants="NYG",
             Jets="NYJ", Eagles="PHI", Steelers="PIT", Seahawks="SEA", Buccaneers="TB", Titans="TEN",
             Commanders="WAS", Fortyniners="SF", Oakland="LV", SanDiego="LAC", Washingtom="WAS",
             BuffaloBills="BUF", KCChiefs="KC", LVRaiders="LV", Kansas="KC", Tampa="TB")
NAMES["St.Louis"] = "LA"
"""As the file spells them. LosAngeles and NewYork could be either of two, and are left out."""


def numeral(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def lines(rows):
    """Openings and closes of games found in both sources by day and sides, slips left out.

    A game stays if both spreads mirror each other, neither is past 25 points, the close is within
    three points of the other source's, and the line moved by 10 at most.
    """
    at = {(m.event[:4], m.home[0][0], m.away[0][0], int(m.tip // 604800)): m for m, *_ in rows}
    out, told = {}, Counter()
    for r in json.loads(FILE.read_text()):
        h, a = (NAMES.get(str(r[k])) for k in ("home_team", "away_team"))
        day = numeral(r["date"])
        told["rows"] += 1
        if not h or not a or not day:
            told["no name or day"] += 1
            continue
        t = datetime.strptime(str(int(day)), "%Y%m%d").replace(tzinfo=UTC).timestamp()
        m = next((at[k] for w in (0, 1) if (k := (str(int(r["season"])), h, a, int(t // 604800) + w)) in at
                  and abs(at[k].tip - t) < 2 * 86400), None)
        if m is None:
            told["not found"] += 1
            continue
        a, b, c, d = (numeral(r[k]) for k in ("home_open_spread", "away_open_spread",
                                               "home_close_spread", "away_close_spread"))
        if None in (a, b, c, d) or a != -b or c != -d:
            told["not a pair"] += 1
        elif max(abs(a), abs(c)) > 25:
            told["past 25"] += 1
        elif abs(-c - m.line) > 3:
            told["not the other source's close"] += 1
        elif abs(a - c) > 10:
            told["moved past 10"] += 1
        else:
            told["kept"] += 1
            out[m.event] = -a, -c
    return out, told


def rows():
    """Every regular season since 1999, the later ones first asked for apart as they always were."""
    found = {m.event: m for sealed in (False, True) for m in data.nfl(sealed, data.KEY)}
    return [(m,) for m in sorted(found.values(), key=lambda m: (m.tip, m.event)) if m.season <= LAST]


def measure():
    held, got = json.loads(FROZEN.read_text()), rows()
    known, _ = lines(got)
    told, _ = replay(history(got), Settings.from_dict(held["filter"]))
    t = np.array([(f.mean, *known[g.contest.event], g.margin, int(g.contest.season),
                   int((g.contest.at / 86400 + 3) // 7)) for g, f in told if g.contest.event in known]).T
    ours, first, close, margin, season, week = t
    gap, went, moved = ours - first, close - first, first + held["share"] * (ours - first)
    lost = {k: loss(held["weight"] * x / held["sd"], margin)
            for k, x in (("opening", first), ("moved", moved), ("closing", close), ("ours", ours))}

    def less(d, keep=None, level=1 - 0.05 / 3):
        keep = np.ones(len(d), bool) if keep is None else keep
        w = [(None, None, None, ("nfl", int(a), int(b))) for a, b in zip(season[keep], week[keep], strict=True)]
        return dict(delta=float(d[keep].mean()), interval=interval(w, d[keep], level=level),
                    seasons={str(int(y)): float(d[keep & (season == y)].mean()) for y in sorted(set(season[keep]))})

    apart = (np.abs(gap) >= 3) & (went != 0)
    return dict(games=len(margin), apart=int(apart.sum()), loss={k: float(x.mean()) for k, x in lost.items()},
                direction=less((went * gap > 0).astype(float), apart),
                nearer=less((close - moved) ** 2 - went**2),
                who_won=less(lost["moved"] - lost["opening"]),
                looked_at=dict(move_per_point=float(gap @ went / (gap @ gap)), squared_move=float((went**2).mean()),
                               opening_less_closing=less(lost["opening"] - lost["closing"], level=0.95)))


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Prices only: nothing here is told of who won.
        got = rows()
        known, told = lines(got)
        print(len(got), got[0][0].season, got[-1][0].season, dict(told))
        x = np.array(list(known.values()))
        print("seasons", dict(sorted(Counter(e[:4] for e in known).items())), "moves: sd",
              np.std(x[:, 1] - x[:, 0]).round(2), "none", (x[:, 1] == x[:, 0]).mean().round(3),
              "home favoured", (x[:, 1] > 0).mean().round(3))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        early = [r for r in rows() if r[0].season < FIRST]
        line, margin = (np.array([getattr(m, k) for m, in early]) for k in ("line", "margin"))
        sd = float(np.std(margin - line))
        body = dict(share=json.loads((HERE / "frozen25.json").read_text())["share"], sd=sd,
                    weight=float(weigh((line / sd)[:, None], (margin > 0).astype(float))[0][0]),
                    filter=fit(history(early)).settings.to_dict())
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(len(early), body)
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these openings were already scored for W622")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W622 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W622 count is not reproduced")
