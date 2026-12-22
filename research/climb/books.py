"""Old baseball prices, put right and matched to Retrosheet's games. For research only.

The archive (flancast90/sportsbookreview-scraper) lists two rows for each game, visitors first,
but pairs them one row late: a record holds the home side of one game and the visitors of the
next, under one date, which is that of the home side. Here they are paired again, and a price is kept only if Retrosheet has that game, with
the same day, sides and margin, and the two sides' prices fit each other.
"""

import json
from collections import defaultdict
from datetime import UTC, datetime

from .extra import ROOT

TEAMS = dict(zip(
    ("Angels Astros Athletics Blue_Jays Braves Brewers CUB Cardinals Cubs Diamondbacks Dodgers "
     "Indians KAN LOS Mariners Marlins Mets Nationals Orioles Phillies Pirates Rangers Red_Sox "
     "Reds Rockies SDG SFO TAM Tigers Twins White_Sox Yankees SFG BRS").split(),
    ("ANA HOU OAK TOR ATL MIL CHN SLN CHN ARI LAN CLE KCA LAN SEA MIA NYN WAS BAL PHI PIT TEX "
     "BOS CIN COL SDN SFN TBA DET MIN CHA NYA SFN BOS").split(), strict=True))


def raw():
    return json.loads((ROOT / "bookodds/mlb_archive_10Y.json").read_text())


def pairs(records, late=True):
    """Visitors and home side of each game, as rows of day, team, runs, open and close."""
    def row(x, side):
        return tuple(x.get(k) for k in ("date", f"{side}_team", f"{side}_final",
                                        f"{side}_open_ml", f"{side}_close_ml"))
    if not late:
        return [(row(x, "away"), row(x, "home")) for x in records]
    return [(row(a, "home"), row(b, "away")) for a, b in zip(records, records[1:], strict=False)
            if a["season"] == b["season"]]


def chance(home, away):
    """The home side's chance without the bookmaker's share, and what the two add up to."""
    if not all(isinstance(v, int | float) and abs(v) >= 100 for v in (home, away)):
        return None, None
    h, a = (100 / (v + 100) if v > 0 else -v / (100 - v) for v in (home, away))
    return h / (h + a), h + a


def day(g):
    return int(datetime.fromtimestamp(g["at"], UTC).strftime("%Y%m%d"))


def match(games, late=True, told=None):
    """The opening and closing home chance of each game that is surely the same one."""
    real, told = defaultdict(list), told if told is not None else {}
    for g in games:
        home, away = ("MIA" if t == "FLO" else t for t in (g["home"], g["away"]))
        real[day(g), home, away].append(g)
    out, clash = {}, set()
    for v, h in pairs(raw(), late):
        told["pairs"] = told.get("pairs", 0) + 1
        if not all(isinstance(x, int | float) for x in (h[0], h[2], v[2])) or not h[1] or not v[1]:
            continue
        there = real.get((int(h[0]), TEAMS.get(h[1].replace(" ", "_")),
                          TEAMS.get(v[1].replace(" ", "_"))), [])
        told["played"] = told.get("played", 0) + bool(there)
        same = [g for g in there if g["margin"] == h[2] - v[2]]
        told["margin"] = told.get("margin", 0) + bool(same)
        (first, a), (last, b) = chance(h[3], v[3]), chance(h[4], v[4])
        if len(same) != 1 or a is None or b is None:
            continue
        told.setdefault("sums", []).append((a, b))
        if 1.0 <= a <= 1.08 and 1.0 <= b <= 1.08:
            clash |= {same[0]["event"]} & out.keys()
            out[same[0]["event"]] = first, last
    return {k: v for k, v in out.items() if k not in clash}
