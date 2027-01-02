"""Every forecast of every league, for the first page of the site.

:func:`board` reads it off the work that the program in the browser is given too, and that
:mod:`tools.track` locks. So the page, the program and the record say the same. It holds all games to come,
however far ahead, and the season or the cup as it stands.
"""

import json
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


def board(leagues: Path) -> list[dict]:
    """All of it, in the order of the leagues."""
    leagues, out = Path(leagues), []
    games = _games(leagues)
    for league in json.loads((leagues / "leagues.json").read_text("utf-8")):
        name = league["id"]
        who = _kept(leagues / f"{name}-who.bin")
        starts = {(g["date"], g["home"], g["away"]): g["start"] for g in games[name].values()}
        through = {g["n"]: g["through_home"] for g in who.coming()["games"]} if league.get("once") else {}
        some = []
        for n, (c, f) in enumerate(who.ahead):
            f = f.winner if who.both else f
            key = _day(c.at), *any_sport.names(c)
            row = [starts.get(key) or key[0], *key[1:], *(round(x, 4) for x in (f.home, f.draw, f.away))]
            some.append(row + ([round(through[n], 4)] if through.get(n) is not None else []))
        held = {k: league[k] for k in ("id", "title", "sport", "through")} | {"games": sorted(some, key=lambda g: g[:2])}
        if "rest" in league["learned"]:
            held["season"] = _season(_kept(leagues / f"{name}-rest.bin").end(league["points"]))
        elif league.get("once") or league.get("phase"):
            cup = _kept(leagues / f"{name}-cup.bin").played("", real=True, extra=league["sport"] == "Soccer")
            if cup["real"]:
                held["cup"] = sorted(([s, round(p[-1], 4)] for s, p in cup["chances"].items()), key=lambda x: -x[1])
        if some or "season" in held or "cup" in held:
            out.append(held)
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


__all__ = ["board", "played"]
