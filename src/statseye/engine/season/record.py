"""How somebody has done over every round they played: how often they were right, and where not.

    app.answer("record", selection)

One answer shows nothing. Somebody who says 70% is to be wrong three times in
ten. So what is looked at is many answers together, and only against the
person's own words: had each thing come about with the very chance they gave
it, how many would have? ``likely`` gives the numbers that chance alone leaves
open, worked out exactly. What came about in the end is inside it or it is not.

What counts is the first answer to each thing, given while it was open and with
neither the forecast nor anything later known. And it counts once all that it is about is over,
whichever way it went. A defeat can settle something weeks before a victory
would, so to count each as soon as it is settled would count the defeats first.

Some habits are looked at one by one: whether somebody expects too much of the
team they follow, of the better one, of the side at home, or of themselves when
they are sure or go by a feeling. The more one looks at the more looks odd, so
each has to stand out by more, the more there are. With fewer than ``FEW``
answers nothing is said of one at all.

Nothing of a forecast is in here, nor any comparison with one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from math import fsum, sqrt

from ...core import instant, stamp
from . import challenge
from .settle import NO, OPEN, YES, came_about, listed

FEW = 10
"""Answers a habit needs before anything is said of it."""
ENOUGH = 30
"""Answers all of it needs before anything is said of how good somebody's chances are."""
DOUBT = 0.05
"""How often something is to be called odd that chance alone has made, over all that is looked at."""
SURE = 0.9
CLEAR = 3.0
"""Standard errors that moving too far has to be out by before it is said."""
STEPS = (0.2, 0.4, 0.6, 0.8)
WORST = 5


def ways(chances: Iterable[float]) -> list[float]:
    """The chance that each number of some things comes about, each by a chance of its own."""
    held = [1.0]
    for p in chances:
        held = [a * (1 - p) + b * p for a, b in zip([*held, 0.0], [0.0, *held], strict=True)]
    return held


def likely(chances: Iterable[float], doubt: float = DOUBT) -> tuple[int, int]:
    """The fewest and the most that chance alone leaves open, with no more than half of the doubt
    below and half above."""
    held = ways(chances)
    low = next(k for k in range(len(held)) if fsum(held[: k + 1]) > doubt / 2)
    high = next(k for k in range(len(held) - 1, -1, -1) if fsum(held[k:]) > doubt / 2)
    return low, high


def odd(chances: Iterable[float], came: int) -> float:
    """How often chance alone would make something at least that far out, on either side."""
    held = ways(chances)
    return min(1.0, 2 * min(fsum(held[: came + 1]), fsum(held[came:])))


HABITS = {
    "all": ("right", "All of them"),
    "sure": ("right", f"When you were at least {SURE:.0%} sure"),
    "own": ("came", "The team you follow has the week you were asked about"),
    "better": ("came", "The better team wins, where the two are far apart"),
    "home": ("came", "The side at home wins"),
    **{f"by {k}": ("right", f"Going by {words}") for k, words in challenge.BASES.items()},
}
"""What is looked at, whether it is of being right or of the thing coming about, and in words."""


def counted(app, who: str | None = None, practice: bool = False) -> tuple[list[dict], dict]:
    """Every answer of somebody that counts, and how many are left out for each reason.

    A round of a case, whose day and question somebody picked for how they came out, is no
    measure of whoever plays it: half of the cases are misses of the forecast, where of all
    forecasts few are. Its answers are left out here and counted by themselves, with
    ``practice``. Each row says where its round came from, and None where nothing tells.
    """
    from .travel import answered, first

    left = dict.fromkeys(("aided", "ahead", "open", "again", "elsewhere", "passed", "void", "late",
                          "sealed", "practice"), 0)  # fmt: skip
    found, games, on = [], set(), app.round
    for r in _of(app.rounds, who):
        if app.here(r) is None:
            left["elsewhere"] += 1
            continue
        origin = app.origin(r)
        if (origin == "case") != practice:
            if not practice:
                left["practice"] += sum(first(said) is not None for _, said in answered(
                    r, _until(r, on), who, app.late(r)) if not _ahead(r, on))  # fmt: skip
            continue
        if _ahead(r, on):
            left["ahead"] += 1  # It would tell what the clock here has not come to.
            continue
        until = _until(r, on)
        left["sealed"] += _sealed(r, until, who)
        for ask, said in answered(r, until, who, app.late(r)):
            given = first(said)
            if given is None:
                left["late" if any(s["late"] for s in said) else "passed"] += bool(said)
                continue
            if not (given["before_forecast"] and given["before_results"]):
                left["aided"] += 1
                continue
            came = app.stood(r.place, ask, until)
            stands = came["stands"]
            if stands == challenge.VOID:
                left["void"] += 1
                continue
            if not came["over"]:
                left["open"] += 1
                continue
            own = {(*r.season, id) for id in ask["games"]}
            if games & own:
                left["again"] += 1  # One game is one trial, however often it was asked about.
                continue
            games |= own
            found.append({
                "round": r.id, "sport": r.place[0], "competition": r.place[1],
                "season": r.place[2], "mode": r.place[3], "at": given["at"],
                "wall": given.get("wall"),
                "ask": {k: ask[k] for k in ("rule", "kind", "team", "what", "games", "least")
                        if k in ask},
                "chance": given["chance"], "low": given["low"], "high": given["high"],
                "basis": given["basis"] or [], "why": given["why"], "came": stands == YES,
                "home": came["home"], "words": came["words"],
                "score": challenge.score(given, stands == YES),
                "mark": r.marked(ask["id"], who, until), "until": stamp(until),
                "origin": origin,
            })  # fmt: skip
    return found, left


def _ahead(r, on) -> bool:
    """Whether a round of the season that is on went past the day the clock stands at. However its
    records came: what it tells is the same."""
    return on is not None and r.id != on.id and r.season == on.season and max(r.stops) > on.now


def _until(r, on):
    """Up to when a round is looked at: where its clock stands if it is on, or as far as it went."""
    return r.now if on is not None and r.id == on.id else max(r.stops)


def _sealed(r, until, who: str | None) -> int:
    """How many of somebody's answers stay closed, since somebody else gave none of that day."""
    said = [a | {"ask": "main", "passed": a["skipped"]} for a in r.answers] + r.said
    return sum(s["player"] == who and r.sealed(s) and not s["passed"] and instant(s["at"]) <= until
               for s in said)  # fmt: skip


def _of(made, who: str | None) -> list:
    """The rounds somebody played, by name with others, or without a name alone."""
    return [r for r in made if (who in r.players if who is not None else not r.players)]


def stood(ask: Mapping, season) -> dict:
    """How something stands, whether all that it is about is over, what it was in words, and for
    one game whether it is asked of the side at home."""
    from .travel import question

    rules, stands = season.competition, challenge.stands(ask, season)
    name = lambda t: rules.team(t).name or t  # noqa: E731
    f = listed(season, ask["games"][0]) if len(ask["games"]) == 1 else None
    if ask["kind"] == "season":
        words = question(rules, ask["what"])["words"]
    elif f is not None:
        words = f"beats {name(f.away if f.home == ask['team'] else f.home)}"
    else:
        words = f"wins at least {ask['least']} of {len(ask['games'])} games"
    return {"stands": stands, "words": f"{name(ask['team'])} {words}",
            "over": stands not in (OPEN, challenge.VOID) and _over(ask, season),
            "home": None if f is None else f.home == ask["team"]}  # fmt: skip


def _over(ask: Mapping, season) -> bool:
    """Whether all that something is about is over, for whoever it might have been."""
    if ask["kind"] == "games":
        held = [listed(season, id) for id in ask["games"]]
        return all(f is not None and not f.remaining for f in held)
    return all(came_about(season, t, ask["what"]) != OPEN for t in season.competition.ids)


def habits(rows: Iterable[Mapping]) -> list[dict]:
    """What somebody is asked to be held to, by group: what their chances come to, and what came."""
    held: dict[str, list[tuple[float, bool]]] = {k: [] for k in HABITS}
    for x in rows:
        p, came = x["chance"], x["came"]
        if p is None or x["ask"]["kind"] != "games":
            continue
        if x["ask"]["rule"] == "own":
            held["own"].append((p, came))
        if x["ask"]["rule"] == "apart":
            held["better"].append((p, came))
        if x["home"] is not None:
            held["home"].append((p, came) if x["home"] else (1 - p, not came))
        if p != 0.5:  # Somebody at 50% is neither right nor wrong.
            mine = max(p, 1 - p), came == (p > 0.5)
            held["all"].append(mine)
            if mine[0] >= SURE:
                held["sure"].append(mine)
            for k in x["basis"]:
                held[f"by {k}"].append(mine)
    looked = [k for k, v in held.items() if len(v) >= (ENOUGH if k == "all" else FEW)]
    found = []
    for key, pairs in held.items():
        of, words = HABITS[key]
        need = ENOUGH if key == "all" else FEW
        row = {"key": key, "of": of, "words": words, "answers": len(pairs), "needs": need}
        if key in looked:
            chances, came = [p for p, _ in pairs], sum(c for _, c in pairs)
            doubt = DOUBT / len(looked)
            low, high = likely(chances, doubt)
            row |= {"expected": fsum(chances), "came": came, "low": low, "high": high,
                    "odd": odd(chances, came),
                    "off": "fewer" if came < low else "more" if came > high else None}  # fmt: skip
        found.append(row)
    return found


def steps(rows: Iterable[Mapping]) -> list[dict]:
    """The answers by the chance that was given, and how many of each came about."""
    edges, found = (0.0, *STEPS, 1.0), []
    given = [(x["chance"], x["came"]) for x in rows
             if x["chance"] is not None and x["ask"]["kind"] == "games"]  # fmt: skip
    for k, (low, high) in enumerate(zip(edges, edges[1:], strict=False)):
        last = k == len(STEPS)
        held = [(p, c) for p, c in given if low <= p and (p < high or last)]
        row = {"from": low, "to": high, "answers": len(held)}
        if held:
            chances = [p for p, _ in held]
            least, most = likely(chances)
            row |= {"said": fsum(chances) / len(held), "expected": fsum(chances),
                    "came": sum(c for _, c in held), "low": least, "high": most}  # fmt: skip
        found.append(row)
    return found


def moves(made, places, who: str | None = None, app=None) -> dict:
    """How far somebody's chances of one thing moved from one day to the next, and how much doubt
    that took away.

    Somebody who weighs each piece of news for what it is worth moves, on
    average and in squares, by exactly as much as the doubt goes down. That
    holds whatever they believe. Moving further is making too much of the news,
    and less is making too little of it. It says nothing of who was right.

    Nobody gives a chance of what is settled. So where something was, the last
    step is the one to what came, as it is for everybody: to leave it out would
    leave out the news that settles things, which is not like the rest.
    """
    from .travel import answered

    on = None if app is None else app.round
    moved, gone = [], []
    for r in made:
        if r.place not in places:
            continue
        until = _until(r, on)
        for ask, said in answered(r, until, who, *([] if app is None else [app.late(r)])):
            by = {s["at"]: s["chance"] for s in said
                  if not s["passed"] and not s["late"] and s["chance"] is not None}  # fmt: skip
            line = [by[k] for k in sorted(by, key=instant)]
            if len(line) < 2:
                continue
            if app is not None:
                stands = app.stood(r.place, ask, until)["stands"]
                line += [float(stands == YES)] if stands in (YES, NO) else []
            moved.append(fsum((b - a) ** 2 for a, b in zip(line, line[1:], strict=False)))
            gone.append(line[0] * (1 - line[0]) - line[-1] * (1 - line[-1]))
    n = len(moved)
    told = {"things": n, "needs": FEW}
    if n < FEW:
        return told
    apart = [a - b for a, b in zip(moved, gone, strict=True)]
    mean = fsum(apart) / n
    error = sqrt(fsum((x - mean) ** 2 for x in apart) / (n - 1) / n)
    off = None if abs(mean) <= CLEAR * error else "more" if mean > 0 else "fewer"
    return told | {"moved": fsum(moved) / n, "doubt": fsum(gone) / n, "error": error, "off": off}


def record(app, s=None, player: str | None = None) -> dict:
    """Everything there is to say of somebody's answers so far, and what is left out of it.

    Without a name it is of the rounds that were played alone.
    """
    from .travel import Traveller, returns

    if not isinstance(app, Traveller):
        from ..future import Unsupported

        raise Unsupported("no season is being travelled here, so there are no answers")
    if player is not None and player not in app.people:
        raise KeyError(f"nobody called {player} has played here")
    rows, left = counted(app, player)
    points = [x for x in rows if x["chance"] is not None]
    spans = [x for x in rows if x["chance"] is None]
    marks = {k: {m: sum(x["mark"] == m and _right(x) is right for x in points)
                 for m in challenge.HELD} for k, right in (("right", True), ("wrong", False))}  # fmt: skip
    tried = [x for x in counted(app, player, practice=True)[0] if x["chance"] is not None]
    body = {
        "answers": len(rows), "points": len(points), "left": left, "enough": ENOUGH,
        # Cases that were picked for how they came out, by themselves and never with the rest.
        "practice": {"answers": len(tried), "came": sum(x["came"] for x in tried),
                     "score": fsum(x["score"]["low"] for x in tried) / len(tried) if tried else None,
                     "rows": [{k: x[k] for k in ("round", "at", "words", "chance", "came")}
                              | {"score": x["score"]["low"]} for x in tried]},
        # Answers of rounds that were kept before a round said where its question came from.
        "unsourced": sum(x["origin"] is None for x in rows),
        "games": len({id for x in rows for id in x["ask"]["games"]}),
        "season": sum(x["ask"]["kind"] == "season" for x in rows),
        "score": None, "steps": steps(rows), "habits": habits(rows), "marks": marks,
        "moves": moves(_of(_tellable(app), player), app.whole, player, app), "ranges": None, "played": returns(_of(app.rounds, player)), "player": player,
        "worst": [x for x in sorted(points, key=lambda x: (-x["score"]["low"], x["round"], x["at"]))
                  if x["score"]["low"] > 0.25][:WORST],
    }  # fmt: skip
    if points:
        # What chances like these score on average if each of them is right.
        body["score"] = {"mean": fsum(x["score"]["low"] for x in points) / len(points),
                         "due": fsum(x["chance"] * (1 - x["chance"]) for x in points) / len(points)}  # fmt: skip
    if spans:
        body["ranges"] = {
            "answers": len(spans), "came": sum(x["came"] for x in spans),
            "low": fsum(x["low"] for x in spans), "high": fsum(x["high"] for x in spans),
            "wide": fsum(x["high"] - x["low"] for x in spans) / len(spans),
        }  # fmt: skip
    return body


def _right(x: Mapping) -> bool | None:
    return None if x["chance"] == 0.5 else x["came"] == (x["chance"] > 0.5)


def _tellable(app) -> list:
    """The rounds that are here and tell nothing the clock here has not come to."""
    on = app.round
    return [r for r in app.rounds if app.here(r) is not None and not _ahead(r, on)
            and app.origin(r) != "case"]  # fmt: skip


__all__ = ["ENOUGH", "FEW", "HABITS", "counted", "habits", "likely", "moves", "odd", "record",
           "steps", "stood", "ways"]  # fmt: skip
