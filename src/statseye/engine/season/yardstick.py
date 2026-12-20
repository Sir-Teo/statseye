"""The same questions of every sport, asked at the same moments and scored alike.

    python -m statseye.engine.season yardstick --nba 2026 --soccer FOLDER --tennis FOLDER

    asked = issue(place, at, until)          # what is asked at a moment, and each chance given
    grade([asked, ...], place)               # what came of it

A league with playoffs, a league with draws and a knockout have little in
common. But each has games to come, weeks, and things that a team may do by the
end. So the same three kinds of question can be put to all of them (``KINDS``),
by rules that look at nothing later than the moment they are asked at.

An answer is scored by how far its chances were from what came, as in a round
somebody plays: the squared differences, halved. With two ways to go that is the
difference squared. 0 is best, and saying 50% of everything gets 0.25.

A score says little alone, since some questions are harder. So two others answer
the same questions (``BESIDE``). Both were fixed before any of this was set
beside a result. ``even`` knows only what is still open. ``alike`` plays the same
seasons out with every team as good as every other, so it knows the table, the
games left and the venue, and nothing of who is good. Neither is a model that
might replace the forecast. No two models are compared here and nothing is fitted.

What is found is of seasons long over, put together afterwards from files. It is
development evidence. It does not show how a forecast would do on games to come.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from math import comb, fsum, sqrt
from multiprocessing import get_context
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, digest, instant, stamp
from ..future import Unsupported
from . import challenge
from .bracket import Bye, Loser, Winner
from .competition import REGULAR
from .predictions import _Asker
from .settle import NO, OPEN, YES, came_about, listed
from .timeline import Projector

KINDS = {
    "game": "how each game before the next moment ends",
    "week": "whether a team wins more than half of its games before then, if it has several",
    "season": "whether a team does each of the things its competition asks about",
}
BESIDE = {
    "alike": "the same seasons, with every team taken to be as good as every other",
    "even": "every way that is still open as likely as every other",
}
"""What the forecast is set beside. ``KINDS``, these and the score were fixed beforehand."""
FORECAST = "forecast"
CLEAR = 3.0
"""Standard errors that two scores have to be apart by before one is called better."""
FEW = 8
"""Moments it takes before an error is given of how far two scores are apart."""
BINS = (0.2, 0.4, 0.6, 0.8)


# When, and what.


def moments(place) -> list[tuple[datetime, datetime]]:
    """Each moment something is asked at, and the one until which its games are asked about.

    They are the days a round can begin on (see ``travel``), and on from there as far apart
    until it is all over. So every game is asked about once.
    """
    from .travel import _noon, openings

    zone = ZoneInfo(place.records.competition.zone)
    days = [datetime.fromisoformat(d).date() for d in openings(place)]
    if not days:
        return []
    step = days[1] - days[0] if len(days) > 1 else timedelta(days=7)
    while _noon(days[-1] + step, zone) < place.end:
        days.append(days[-1] + step)
    return [(_noon(d, zone), _noon(d + step, zone)) for d in days]


def due(season, until: datetime) -> list[dict]:
    """Everything that is asked at a season's cutoff, by the rules of ``KINDS``.

    ``ways`` has how each can turn out. What is settled by then is not asked.
    """
    from .travel import questions

    rules, found = season.competition, []
    soon = sorted((f for f in season.fixtures if f.remaining and f.starts is not None
                   and season.cutoff < f.starts <= until), key=lambda f: (f.starts, f.id))  # fmt: skip
    for f in soon:
        level = rules.draws and f.stage == REGULAR
        found.append({"id": f"game {f.id}", "kind": "game", "game": f.id,
                      "ways": ["home", "draw", "away"] if level else ["home", "away"]})  # fmt: skip
    for team in rules.ids:
        own = [f.id for f in soon if team in f.sides]
        if len(own) > 1:
            ask = {"kind": "games", "team": team, "games": own, "least": len(own) // 2 + 1}
            found.append({"id": f"week {team}", "kind": "week", "ask": ask, "ways": [YES, NO]})
    for q in questions(rules):
        for team in rules.ids:
            if came_about(season, team, q["what"]) == OPEN:
                ask = {"kind": "season", "team": team, "what": q["what"], "games": []}
                found.append({"id": f"season {team} {q['what']}", "kind": "season", "ask": ask,
                              "ways": [YES, NO]})  # fmt: skip
    return found


# Chances.


def answers(future, asked: Iterable[Mapping]) -> dict[str, dict]:
    """The chance of each way of each question, by the seasons of one simulation."""
    from .travel import happens
    from .views import _odds

    made, season, found = _Asker(future), future.season, {}
    for q in asked:
        if q["kind"] == "game":
            odds = _odds(future.plan, listed(season, q["game"]))
            if odds is None:
                raise Unsupported(f"no chance is given for {q['game']}")
            if odds["draw"] and "draw" not in q["ways"]:
                raise Unsupported(f"{q['game']} is given a draw it cannot end in")
            found[q["id"]] = {w: odds[w] for w in q["ways"]}
            continue
        ask = q["ask"]
        words = (made.outcome(ask["team"], ask["what"]) if ask["kind"] == "season"
                 else happens(made, ask))  # fmt: skip
        p = made("chance", words)["value"]
        found[q["id"]] = {YES: p, NO: 1 - p}
    return found


def even(season, asked: Sequence[Mapping]) -> dict[str, dict]:
    """The chance of each way if all that is open were alike.

    A game ends each way as often as any other. Of what a team does by the
    end, the places that nobody has yet are shared by all who can still
    take one.
    """
    rules, found, left = season.competition, {}, {}
    for q in asked:
        if q["kind"] == "game":
            found[q["id"]] = dict.fromkeys(q["ways"], 1 / len(q["ways"]))
            continue
        ask = q["ask"]
        if q["kind"] == "week":
            n, won = len(ask["games"]), 1 / (3 if rules.draws else 2)
            p = fsum(comb(n, k) * won**k * (1 - won) ** (n - k) for k in range(ask["least"], n + 1))
        else:
            for group, members, spots in _spots(rules, ask["what"]):
                if ask["team"] in members and (group, ask["what"]) not in left:
                    stands = [came_about(season, t, ask["what"]) for t in members]
                    left[group, ask["what"]] = (spots - stands.count(YES)) / stands.count(OPEN)
                if ask["team"] in members:
                    p = left[group, ask["what"]]
        found[q["id"]] = {YES: p, NO: 1 - p}
    return found


def _spots(rules, what: str) -> list[tuple[str | None, tuple[str, ...], int]]:
    """Who a thing is open to, and how many of them will do it. In groups, where it goes by group."""
    if what in rules.places and not (what == "champion" and rules.bracket is not None):
        groups = rules.groups(rules.ranking.level).items()
        return [(g, tuple(m), len([p for p in rules.places[what] if p <= len(m)]))
                for g, m in groups]  # fmt: skip
    if what == "champion":
        return [(None, rules.ids, 1)]
    ties = [t for t in rules.bracket.ties if t.round == what.removeprefix("reaches ")]
    own = {t.key for t in ties}
    # Somebody who comes from another tie of the round is in it already.
    sides = [s for t in ties for s in (t.a, t.b) if not isinstance(s, Bye)
             and not (isinstance(s, (Winner, Loser)) and s.tie in own)]  # fmt: skip
    return [(None, rules.ids, len(sides))]


@dataclass(frozen=True)
class Played:
    """A season as it was known at a moment, played out with the forecast's chances and with every
    team alike."""

    at: datetime
    place: object
    """The place behind a clock that stands there, so reading anything later is refused."""
    season: object
    futures: Mapping[str, object]
    refused: Mapping[str, str]


def play(place, at: datetime, *, draws: int = 4_000, seed: int = 42, forecast=None) -> Played:
    """A moment's season, played out both ways. ``forecast`` is the application's own world of it,
    where that has been worked out already."""
    from .places import alike
    from .travel import Clock, clocked

    at = instant(at)
    held = clocked(place, Clock(at, place.records.competition.zone))
    futures, refused = {}, {}
    ways = {FORECAST: held.chances, "alike": lambda s: alike(s, held.chances(s))}
    if forecast is not None:
        ways.pop(FORECAST)
        if forecast.refused:
            refused[FORECAST] = forecast.refused
        else:
            futures[FORECAST] = forecast.before
    for name, provider in ways.items():
        projector = Projector(held.records, provider, draws=draws, seed=seed, partial=held.partial)
        projection = projector.at(at)
        if projection.refused:
            refused[name] = projection.refused
        else:
            futures[name] = projector.future(projection)
    return Played(at, held, held.read(at).season, futures, refused)


def issue(place, at: datetime, until: datetime, *, draws: int = 4_000, seed: int = 42,
          played: Played | None = None) -> dict:  # fmt: skip
    """What is asked at a moment, and what each of the three says to it.

    Where the forecast cannot be made it says why, and the questions are
    kept, since they were due. ``played`` is that moment's season where
    it has been played out already.
    """
    held = played or play(place, at, draws=draws, seed=seed)
    at, season, refused = held.at, held.season, dict(held.refused)
    asked, told = due(season, until), {}
    made = {name: future.id for name, future in held.futures.items()}
    for name, future in held.futures.items():
        try:
            told[name] = answers(future, asked)
        except Unsupported as why:
            refused[name] = str(why)
    told["even"] = even(season, asked)
    body = {
        "sport": place.sport, "competition": place.competition, "title": place.title,
        "at": stamp(at), "until": stamp(until), "season": season.id, "draws": draws, "seed": seed,
        "simulations": made, "asked": asked, "chances": told, "refused": refused,
    }  # fmt: skip
    return body | {"id": digest(canonical(body))}


# What came of it.


def came(q: Mapping, season) -> str:
    """The way something went, or ``void`` or ``open``, by the results alone.

    Some games count as open until all of them are over. Two wins of three
    can settle them early and a defeat may not, so to take each as soon as
    it is settled would take more of one than of the other.
    """
    if q["kind"] != "game":
        held = [listed(season, id) for id in q["ask"]["games"]]
        if any(f is None or f.remaining for f in held):
            return OPEN
        return challenge.stands(q["ask"], season)
    f = listed(season, q["game"])
    if f is None or f.remaining:
        return OPEN
    if f.result is None:
        return challenge.VOID
    return {1: "home", 0: "draw", -1: "away"}[f.result.winner]


def score(chances: Mapping[str, float], way: str) -> float:
    """How far some chances were from what came: the squared differences, halved."""
    if way not in chances:
        raise KeyError(f"{way!r} is no way this can go")
    return fsum((p - (w == way)) ** 2 for w, p in chances.items()) / 2


def checked(chances) -> dict[str, float]:
    """Somebody else's chances, refused where they are none or do not add up to 1."""
    if isinstance(chances, (int, float)):
        chances = {YES: chances, NO: 1 - chances}
    if not (isinstance(chances, Mapping) and chances) or not all(
        isinstance(p, (int, float)) and not isinstance(p, bool) and 0 <= p <= 1
        for p in chances.values()
    ):
        raise ValueError("an answer gives each way a chance from 0 to 1")
    if abs(fsum(chances.values()) - 1) > 1e-6:
        raise ValueError(f"the chances of an answer add up to {fsum(chances.values()):g}, not 1")
    return {k: float(p) for k, p in chances.items()}


def apart(rows: Iterable[tuple[str, float]]) -> dict:
    """How far two scores are apart on the same questions, moment by moment.

    ``rows`` has the moment and the difference of each question. Games of
    one week share what was known of the teams, so a week and not a game is
    one trial. With fewer than ``FEW`` there is no error to give.
    """
    by: dict[str, list[float]] = {}
    for at, gap in rows:
        by.setdefault(at, []).append(gap)
    n = sum(map(len, by.values()))
    mean = fsum(fsum(held) for held in by.values()) / n
    found = {"by": mean, "moments": len(by), "error": None, "clear": None,
             "better": sum(fsum(held) > 0 for held in by.values())}  # fmt: skip
    if len(by) >= FEW:
        off = fsum((fsum(held) - len(held) * mean) ** 2 for held in by.values())
        found["error"] = sqrt(off * len(by) / (len(by) - 1)) / n
        found["clear"] = abs(mean) > CLEAR * found["error"]
    return found


def grade(issued: Sequence[Mapping], place, more: Mapping[str, Mapping] | None = None) -> dict:
    """What came of everything that was asked of one competition, and how each did.

    ``more`` has the answers of others: for each name the chances of each
    question, by the moment and the question's ID. Only questions that
    everybody answered are scored, so all of them are scored on the same.
    What teams do by the end is scored when it is all over and not before:
    what is settled early is what was easy to say.
    """
    end = place.read(place.end).season
    names, kinds = [FORECAST, *BESIDE, *(more or {})], {}
    for kind in KINDS:
        rows, left, refused = [], {"open": 0, challenge.VOID: 0, "unanswered": 0}, 0
        for one in issued:
            for q in (q for q in one["asked"] if q["kind"] == kind):
                way = came(q, end)
                if way in (OPEN, challenge.VOID):
                    left[way] += 1
                    continue
                told = {n: one["chances"].get(n, {}).get(q["id"]) for n in (FORECAST, *BESIDE)}
                if any(v is None for v in told.values()):
                    refused += 1
                    continue
                for n, given in (more or {}).items():
                    told[n] = given.get((one["at"], q["id"]))
                if any(v is None for v in told.values()):
                    left["unanswered"] += 1
                    continue
                rows.append((one["at"], told, way))
        early = len(rows) if kind == "season" and left[OPEN] else 0
        kinds[kind] = compared([] if early else rows, names, once=kind == "season") | {
            "refused": refused, "early": early, **left}  # fmt: skip
    asked = {q["game"] for one in issued for q in one["asked"] if q["kind"] == "game"}
    first = min((instant(one["at"]) for one in issued), default=place.end)
    played = [f for f in end.fixtures if f.status == "settled" and f.starts and f.starts > first]
    return {
        "sport": place.sport, "competition": place.competition, "title": place.title,
        "moments": len(issued), "kinds": kinds, "names": names,
        "missed": sum(f.id not in asked for f in played), "played": len(played),
        "refused": {one["at"]: one["refused"] for one in issued if one["refused"]},
        "issued": digest(canonical([one["id"] for one in issued])),
    }  # fmt: skip


def compared(
    rows: Sequence[tuple[str, Mapping, object]], names: Sequence[str], *, base: str = "even",
    once: bool = False, measure: Callable = score,
) -> dict:  # fmt: skip
    """How each of some names did on the same questions.

    A row has the moment, what each said, and what came. The first of the
    names is the one the rest are set beside, and ``base`` the one that
    ``gain`` is told against. ``once`` is for what all hangs on one season,
    of which no error can be given.
    """
    if not rows:
        return {"scored": 0, "scores": {}, "gain": {}, "apart": {}, "bins": []}
    first = names[0]
    scores = {n: [measure(told[n], way) for _, told, way in rows] for n in names}
    mean = {n: fsum(held) / len(held) for n, held in scores.items()}
    gaps = {n: apart((at, other - own) for (at, *_), other, own in
                     zip(rows, scores[n], scores[first], strict=True))
            for n in names if n != first}  # fmt: skip
    if once:
        for held in gaps.values():  # All of it hangs on the one season there was.
            held |= {"error": None, "clear": None}
    return {
        "scored": len(rows), "scores": mean,
        "gain": {n: 1 - s / mean[base] if mean[base] else None for n, s in mean.items()},
        "apart": gaps,
        "bins": bins((told[first], way) for _, told, way in rows) if measure is score else [],
    }  # fmt: skip


def bins(rows: Iterable[tuple[Mapping[str, float], str]]) -> list[dict]:
    """How often things came about that were given chances of about the same size.

    Each way of each question counts, so the two ways of one always differ by as much. Nothing
    is said here of how much luck would leave open: the teams of one season share its games.
    """
    held: dict[int, list] = {}
    for told, way in rows:
        for w, p in told.items():
            held.setdefault(sum(p >= b for b in BINS), []).append((p, w == way))
    edges = (0.0, *BINS, 1.0)
    return [{"low": edges[k], "high": edges[k + 1], "n": len(x),
             "said": fsum(p for p, _ in x) / len(x), "came": sum(c for _, c in x) / len(x)}
            for k, x in sorted(held.items())]  # fmt: skip


# A whole season, in several processes.


def opened(recipe: Sequence, folder: Path):
    """A competition from a few words that another process can be given: what it is, and where."""
    from . import places

    what, *more = recipe
    path = Path(folder) / f"{digest(canonical(list(map(str, recipe))))[:12]}.sqlite"
    if what == "nba":
        year, data, plays = more
        return places.archived(path, year, data=data, plays=plays, who=False)
    if what == "soccer":
        return places.premier_league(path, *more)
    if what == "tennis":
        return places.slam(path, *more)
    if what == "invented":
        return places.league(path) if more == ["basketball"] else places.exhibit(path, *more)
    raise KeyError(f"nothing is known of {what!r}")


_OWN: dict = {}
"""What this process has open."""


def _begin(cache) -> None:
    from .places import keep

    keep(cache)
    _OWN["folder"] = tempfile.TemporaryDirectory()


def _own(recipe: Sequence):
    key = canonical(list(map(str, recipe)))
    if key not in _OWN:
        _OWN[key] = opened(recipe, Path(_OWN["folder"].name))
    return _OWN[key]


def _issue(recipe, at, until, how) -> dict:
    return issue(_own(recipe), at, until, **how)


def season(
    recipe: Sequence, folder: Path, *, draws: int = 4_000, seed: int = 42, workers: int = 4, cache=None,
    most: int | None = None, tell: Callable[[str], None] = lambda text: None,
) -> tuple[object, list[dict]]:  # fmt: skip
    """One competition from its first moment to its last. Each moment is worked out apart, in a
    process of its own, and what comes of them does not depend on how many of those there are.

    The records are put into ``folder``, which is to last as long as the
    competition is used. ``most`` takes so many moments, evenly spread, where not all are wanted.
    """
    place = opened(recipe, folder)
    when = moments(place)
    if most is not None and most < len(when):
        when = [when[k * len(when) // most] for k in range(most)]
    how, made = dict(draws=draws, seed=seed), []
    with ProcessPoolExecutor(
        max_workers=max(1, min(workers, len(when))), mp_context=get_context("spawn"),
        initializer=_begin, initargs=(cache,),
    ) as pool:  # fmt: skip
        for n, one in enumerate(pool.map(
            _issue, [recipe] * len(when), [a for a, _ in when], [b for _, b in when],
            [how] * len(when)), 1):  # fmt: skip
            made.append(one)
            tell(f"{place.title}: {n} of {len(when)} moments")
    return place, made


# Others, and the words of it.


def paper(place) -> dict:
    """The questions alone, for somebody else to answer: no chance is in it and no outcome.

    What is asked at a moment goes by what was known then, so it tells what
    came of the moments before. They are to be answered in order.
    """
    from .travel import Clock, clocked

    found = []
    for at, until in moments(place):
        season = clocked(place, Clock(at, place.records.competition.zone)).read(at).season
        rows = []
        for q in due(season, until):
            if q["kind"] == "game":
                f = listed(season, q["game"])
                q = q | {"home": f.home, "away": f.away, "starts": stamp(f.starts),
                         "neutral": f.neutral}  # fmt: skip
            rows.append(q)
        found.append({"at": stamp(at), "until": stamp(until), "asked": rows})
    return {
        "what": "Answer the moments in order, and each before looking at the next: what is asked "
                "later tells what came before. Give every question's ways a chance each. They add "
                'up to 1. An answer is {"sport", "competition", "at", "id", "chance"}',
        "sport": place.sport, "competition": place.competition, "title": place.title,
        "names": {t.id: t.name or t.id for t in place.records.competition.teams}, "kinds": KINDS, "moments": found,
    }  # fmt: skip


def read(told: Mapping, place) -> dict[tuple[str, str], dict]:
    """Somebody's answers to the questions of one competition, as ``grade`` takes them.

    Nothing here can tell when they were given, or what whoever gave them knew.
    """
    found = {}
    for row in told["answers"]:
        if (row["sport"], row["competition"]) != (place.sport, place.competition):
            continue
        key = row["at"], row["id"]
        if key in found:
            raise ValueError(f"{row['id']} of {row['at']} is answered twice")
        found[key] = checked(row["chance"])
    return found


def words(graded: Mapping) -> str:
    """What was found of one competition, to read."""
    lines = [graded["title"],
             f"  asked at {graded['moments']} moments. {graded['played'] - graded['missed']} of "
             f"{graded['played']} games played since the first were asked about"]  # fmt: skip
    for kind, k in graded["kinds"].items():
        left = [f"{k[w]} {t}" for w, t in (("refused", "refused by the forecast"),
                (challenge.VOID, "called off"), (OPEN, "still open"),
                ("early", "settled before the rest, which were the easy ones"),
                ("unanswered", "not answered by everybody")) if k[w]]  # fmt: skip
        lines.append(f"\n  {kind}: {KINDS[kind]}")
        lines.append(f"    {k['scored']} scored{''.join(', ' + x for x in left)}")
        for n, s in k["scores"].items():
            lines.append(f"    {n:<10} {s:.4f}   {_percent(k['gain'][n])} better than even"
                         if n != "even" else f"    {n:<10} {s:.4f}")  # fmt: skip
        for n, gap in k["apart"].items():
            about = ("one season, so no error can be given" if kind == "season" else
                     f"{gap['moments']} moments are too few for an error" if gap["error"] is None
                     else f"standard error {gap['error']:.4f}"
                     + ("" if gap["clear"] else ", which may be chance"))  # fmt: skip
            lines.append(f"    the forecast is {'nearer' if gap['by'] > 0 else 'further off'} than "
                         f"{n} by {abs(gap['by']):.4f} ({about})")  # fmt: skip
    for at, why in graded["refused"].items():
        lines += [f"\n  refused at {at}: {n}: {text}" for n, text in why.items()]
    return "\n".join(lines)


def _percent(x: float | None) -> str:
    return "–" if x is None else f"{x:.0%}"


def saved(folder: Path, issued: Sequence[Mapping], graded: Mapping) -> Path:
    """Both, in a file of their own for each competition and each thing that was issued."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{graded['sport']}-{graded['competition']}-{graded['issued'][:12]}.json"
    with suppress(FileExistsError), path.open("x", encoding="utf-8") as out:
        json.dump({"issued": list(issued), "graded": graded}, out)
    return path


__all__ = [
    "BESIDE", "CLEAR", "KINDS", "Played", "answers", "apart", "bins", "came", "checked",
    "compared", "due", "even", "grade", "issue", "moments", "opened", "paper", "play", "read",
    "saved", "score", "season", "words",
]  # fmt: skip
