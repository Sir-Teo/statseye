"""Every forecast of every league, for the first page of the site.

:func:`board` reads it off the work that the program in the browser is given too, and that
:mod:`tools.track` locks. So the page, the program and the record say the same. It holds all games to come,
however far ahead, and the season or the cup as it stands.
"""

import csv
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from statseye import any_sport
from statseye.gui import answer
from statseye.gui.answer import _day

from . import playoffs
from .leagues import LEAGUES
from .track import _games, _kept, _regular


def _season(end: dict) -> list[list]:
    """Of each side its points now and at the end, and its chance of the first place, the first four and the last three."""
    n = len(end["teams"])
    return [[t["name"], t["now"], round(t["mean"], 1), round(t["places"][0], 4),
             *([round(sum(t["places"][:4]), 4), round(sum(t["places"][-3:]), 4)] if n >= 10 else [])]
            for t in end["teams"]]  # fmt: skip


SOON, CLOSE, MOVES = 8, 0.01, 0.03
"""Days of games that are looked at for what hangs on them, from the next one on. The chance of the first place from which a side
counts, and by how much it has to lie apart after a win and after a defeat. Less is not told from the luck of 10,000 seasons."""


def stakes(path: Path, points: str, chances: dict[tuple, tuple]) -> list[list]:
    """The coming games on which the first place hangs most: the start, the two sides, the one of them it means most to,
    and its chance to end first after a win, a draw and a defeat. The one that moves the chances most is first.

    ``chances`` has of each game, by its day and sides, when it starts and its chances. A draw that hardly ever comes is None."""
    rest = _kept(path)
    plain = rest.end(points)
    first = {t["name"]: t["places"][0] for t in plain["teams"]}
    until, out = (date.fromisoformat(plain["games"][0]["date"]) + timedelta(days=SOON)).isoformat(), []
    for n, g in enumerate(plain["games"]):
        two, key = (g["home"], g["away"]), (g["date"], g["home"], g["away"])
        if g["date"] >= until or key not in chances or max(first[s] for s in two) < CLOSE or min(first[s] for s in two) > 1 - CLOSE:
            continue
        ends, comes = [], dict(zip((1, 0, -1), chances[key][1], strict=True))
        for came in (1, 0, -1):
            told = None if comes[came] < 0.02 else {t["name"]: t["places"][0] for t in rest.end(points, f"{n}:{came}")["teams"]}
            ends.append(told)
        if ends[0] is None or ends[2] is None:
            continue
        moved = sum(comes[c] * abs(e[s] - first[s]) for c, e in zip((1, 0, -1), ends, strict=True) if e for s in first)
        side = max(two, key=lambda s: abs(ends[0][s] - ends[2][s]))
        its = [e and round(e[side], 3) for e in (ends if side == two[0] else ends[::-1])]
        if its[0] - its[2] >= MOVES:
            out.append((moved, [chances[key][0], *two, side, *its]))
    return [x for _, x in sorted(out, key=lambda x: -x[0])[:3]]


EVERY, LEAST = 14, 30
"""Days from one point of a title race to the next, and the scored games without which nothing is told of a day."""


NFL = {"race": "Wins the Super Bowl", "stake": "to make the play-offs", "went": "win the Super Bowl"}
GOALS = {"nfl": NFL, "del": {"race": "First after the main round"}}
"""What the first place is called where it is not the title. The page has words of its own for the rest."""


def post_season(path: Path, chances: dict[tuple, tuple]) -> tuple[list[list], list[list]]:
    """Of each side of the NFL its conference, its record and its chances of :func:`tools.playoffs.play_offs`, the likeliest to win
    it all first. And the coming games on which most hangs for who makes the play-offs, as :func:`stakes` tells them."""
    rest = _kept(path)
    (end, came), won = playoffs.played_out(rest), playoffs.records(rest)
    made, out = came[:, :, 0], []
    rows = [[t, playoffs.DIVISION[t][:3], won[t], *came[:, i].mean(0).round(4).tolist()] for i, t in enumerate(end.teams)]
    games = rest.fixtures()
    until = (date.fromisoformat(_day(games[0].at)) + timedelta(days=SOON)).isoformat()
    for n, c in enumerate(games):
        two = any_sport.names(c)
        if (key := (_day(c.at), *two)) not in chances or key[0] >= until:
            continue
        ends = [made[end.ends[:, n] == x].mean(0) if (end.ends[:, n] == x).mean() >= 0.02 else None for x in (1, 0, -1)]
        if ends[0] is None or ends[2] is None:
            continue
        moved = sum((end.ends[:, n] == x).mean() * abs(e - made.mean(0)).sum() for x, e in zip((1, 0, -1), ends, strict=True) if e is not None)
        side = max(two, key=lambda s: abs(ends[0][end.teams.index(s)] - ends[2][end.teams.index(s)]))
        its = [None if e is None else round(float(e[end.teams.index(side)]), 3) for e in (ends if side == two[0] else ends[::-1])]
        if its[0] - its[2] >= MOVES:
            out.append((moved, [chances[key][0], *two, side, *its]))
    return sorted(rows, key=lambda r: (-r[6], -r[3], r[0])), [x for _, x in sorted(out, key=lambda x: -x[0])[:3]]


def knock_out(leagues: Path) -> list[list] | None:
    """Of each side in the play-offs of the NFL its conference, its seed and its chances of :func:`tools.playoffs.bracket`, the likeliest to win
    it all first. None while the regular season goes on, or where the games do not fit the seeds."""
    with (leagues / "nfl.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    now = max(r["season"] for r in rows)
    own = [r for r in rows if r["season"] == now]
    regular = _regular(own, GAMES)
    had = Counter(s for r in regular if r["home_score"] != "" for s in (r["home"], r["away"]))
    if set(had) != set(playoffs.DIVISION) or set(had.values()) != {GAMES}:
        return None
    try:
        told = playoffs.bracket(_kept(leagues / "nfl-cup.bin"), regular, [r for r in own if r not in regular])
    except ValueError as exc:
        print(f"nfl: {exc}", file=sys.stderr)
        return None
    return sorted(([s, *x[:2], *(round(p, 4) for p in x[2:])] for s, x in told.items()), key=lambda r: (*(-p for p in r[:2:-1]), r[2]))


GAMES = LEAGUES["nfl"]["regular"]


def way(path: Path, points: str, sides: list[str], ends: list[float]) -> dict | None:
    """How likely each of ``sides`` was to end first through the season: as it is told today, from the results to each day alone.

    The first day is the one before the season. ``ends`` are the chances of today, for the last day. None where there are
    fewer than three days to tell of."""
    rows = list(csv.DictReader(path.read_text("utf-8").splitlines()))
    year = max(rows, key=lambda r: r["date"])["season"]
    own, scored = [r["date"] for r in rows if r["season"] == year], [r["date"] for r in rows if r["home_score"] != ""]
    day, last, out = date.fromisoformat(min(own)) - timedelta(days=1), date.fromisoformat(max(scored)), []
    until = last - timedelta(days=EVERY // 2)
    if path.stem == "nfl":  # Who would be in the play-offs was not known before, so they are left out.
        regular = _regular([r for r in rows if r["season"] == year], GAMES)
        rows = [r for r in rows if r["season"] != year] + regular
        until = min(until, date.fromisoformat(max(r["date"] for r in regular)) - timedelta(days=1))
    while day <= until:
        upto = day.isoformat()
        if sum(d <= upto for d in scored) >= LEAST:
            known = [r if r["date"] <= upto else r | dict(home_score="", away_score="") for r in rows]
            rest = answer.rest(known)
            first = ({s: x[3] for s, x in playoffs.play_offs(rest).items()} if path.stem == "nfl" and len(rest.groups[0]) == 32 else
                     {t["name"]: t["places"][0] for t in rest.end(points)["teams"]})  # fmt: skip
            out.append((upto, [round(first[s], 3) for s in sides]))
        day += timedelta(days=EVERY)
    out.append((last.isoformat(), [round(x, 3) for x in ends]))
    return None if len(out) < 3 else {"days": [d for d, _ in out], "sides": [[s, *x] for s, *x in zip(sides, *(x for _, x in out), strict=True)]}


def board(leagues: Path) -> list[dict]:
    """All of it, in the order of the leagues."""
    leagues, out, work = Path(leagues), [], []
    games = _games(leagues)
    for league in json.loads((leagues / "leagues.json").read_text("utf-8")):
        name = league["id"]
        who = _kept(leagues / f"{name}-who.bin")
        starts = {(g["date"], g["home"], g["away"]): g["start"] for g in games[name].values()}
        through = {g["n"]: g["through_home"] for g in who.coming()["games"]} if league.get("once") else {}
        some, known = [], {}
        for n, (c, f) in enumerate(who.ahead):
            f = f.winner if who.both else f
            key = _day(c.at), *any_sport.names(c)
            row = [starts.get(key) or key[0], *key[1:], *(round(x, 4) for x in (f.home, f.draw, f.away))]
            known[key] = row[0], row[3:6]
            some.append(row + ([round(through[n], 4)] if through.get(n) is not None else []))
        held = {k: league[k] for k in ("id", "title", "sport", "through")} | {"games": sorted(some, key=lambda g: g[:2])}
        if "rest" in league["learned"]:
            held["season"] = _season(_kept(leagues / f"{name}-rest.bin").end(league["points"]))
            work.append((held, leagues / f"{name}-rest.bin", league["points"], known))
        elif league.get("once") or league.get("phase"):
            cup = _kept(leagues / f"{name}-cup.bin").played("", real=True, extra=league["sport"] == "Soccer")
            if cup["real"]:
                held["cup"] = sorted(([s, round(p[-1], 4)] for s, p in cup["chances"].items()), key=lambda x: -x[1])
        if name == "nfl" and "rest" not in league["learned"] and (told := knock_out(leagues)):
            held["bracket"], held["goal"] = told, NFL
            held["way"] = way(leagues / "nfl.csv", league["points"], [t[0] for t in told[:3]], [t[6] for t in told[:3]])
        if some or {"season", "cup", "bracket"} & held.keys():
            out.append(held)
    with ProcessPoolExecutor(4) as pool:
        for (held, *_), told in zip(work, pool.map(stakes, *zip(*(w[1:] for w in work), strict=True)) if work else (), strict=True):
            held["stakes"] = told
            if held["id"] in GOALS:
                held["goal"] = GOALS[held["id"]]
        for held, path, _, known in work:
            if held["id"] == "nfl" and {t[0] for t in held["season"]} == set(playoffs.DIVISION):
                held["playoffs"], held["stakes"] = pool.submit(post_season, path, known).result()
        tops = [[(t[0], t[6]) for t in held["playoffs"][:3]] if "playoffs" in held else
                sorted(((t[0], t[3]) for t in held["season"]), key=lambda t: -t[1])[:3] for held, *_ in work]  # fmt: skip
        ways = [pool.submit(way, leagues / f"{w[0]['id']}.csv", w[2], *map(list, zip(*top, strict=True))) for w, top in zip(work, tops, strict=True)]
        for (held, *_), told in zip(work, ways, strict=True):
            held["way"] = told.result()
    return out


LATEST = 12


def played(record: dict) -> dict | None:
    """The last games that were scored, the newest first, out of what :func:`tools.track.told` tells. None where there is none."""
    rows, of = record["scored"], record["all"]
    if not rows:
        return None
    return {k: of[k] for k in ("games", "right", "expected")} | {
        "latest": [[g["league"], g["start"] or g["date"], g["home"], g["away"], *(round(x, 4) for x in g["chances"]), *g["score"]]
                   for g in rows[: -LATEST - 1 : -1]]}  # fmt: skip


__all__ = ["board", "played", "stakes", "way"]
