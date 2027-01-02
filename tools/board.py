"""Every forecast of every league, for the first page of the site.

:func:`board` reads it off the work that the program in the browser is given too, and that
:mod:`tools.track` locks. So the page, the program and the record say the same. It holds all games to come,
however far ahead, and the season or the cup as it stands.
"""

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from statseye import any_sport
from statseye.gui.answer import _day

from .track import _games, _kept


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
        if some or "season" in held or "cup" in held:
            out.append(held)
    with ProcessPoolExecutor(4) as pool:
        for (held, *_), told in zip(work, pool.map(stakes, *zip(*(w[1:] for w in work), strict=True)) if work else (), strict=True):
            held["stakes"] = told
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


__all__ = ["board", "played", "stakes"]
