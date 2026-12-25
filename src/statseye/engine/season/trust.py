"""Which questions the forecast has answered reliably, how far ahead, and which were never looked at.

    python -m statseye.engine.season trust                       # what was found, as a page
    python -m statseye.engine.season trust --nba 2023 2024 2025 2026 --from FOLDER --into FILE

    board(app, app.select())                                     # the same for a competition here
    of(app, app.select(), asked)                                 # of one question, as ``ask`` read it

``replays`` keeps what was said at every moment of seasons gone by. This puts each
kind of question on a line of its own, by how far ahead it was (``QUESTIONS``), and
counts two things in each season apart. Was the forecast nearer to what came than
every plain answer that knows nothing of who is good? And was it as sure as it
should have been? One rule gives each line a word (``WORDS``):

| | |
|---|---|
| ``reliable`` | nearer than anything plain in every season, and about as sure as it should have been |
| ``sure`` | nearer in every season, and too sure of itself |
| ``plain`` | not nearer than something plain in half of the seasons or more |
| ``untold`` | too little to go by, or some seasons say one thing and some another, or nothing plain stood beside it |
| ``never`` | nothing of it was ever held to what came, or nothing can be |

A word is of the one forecast that was counted. It is given to a competition here
only if that has the same forecast, and to nothing invented.

The rule was written down after the NBA's four seasons had been counted once
(``reach``). They are over, so this is development evidence. It says where the
forecast did well so far. It does not show that it will. Nothing is fitted, chosen
or changed by it.
"""

from __future__ import annotations

import json
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import cache
from math import fsum, inf
from pathlib import Path

from ...core import instant
from . import others, replays, yardstick
from .ask import read as question
from .competition import REGULAR
from .reach import DAYS, LEFT, called, kept, right
from .settle import LINE, YES, listed
from .yardstick import FORECAST

FORMAT = 1
MEASURED = Path(__file__).with_name("trust.json")
"""What was counted, as it comes with the package. No team is named in it."""
LEAST = 3
"""Seasons before anything is said of a question at all."""
ROWS = 30
"""Answers before anything is said of them."""
ONCE = 10
"""Seasons before anything is said of what happens once in a season, as the title is won once."""
SLACK = 0.05
"""How much less a range may hold than the chances in it, and by which part chances may be further
off than they would be if each were right, before that is called too sure."""
BINS = 10

WORDS = {
    "reliable": "Reliable so far",
    "sure": "Useful, but too sure",
    "plain": "No better than a plain guess",
    "untold": "Cannot be told yet",
    "never": "Never measured",
}


@dataclass(frozen=True, slots=True)
class Question:
    """One kind of question."""

    asks: str
    kinds: tuple[str, ...]
    """What ``replays`` calls it."""
    by: str | None = None
    """What says how far ahead it is: ``days`` to a game, or ``games`` that the team has left."""
    sorts: bool = False
    """Whether its kinds have other questions in them too. ``sort`` tells which is which."""
    once: bool = False
    """Whether it happens once in a season, whoever it is asked of."""


QUESTIONS = {
    "winner": Question("who wins a game", ("game", "later"), "days"),
    "margin": Question("by how much the home side wins a game", ("margin",)),
    "total": Question("how much both sides score in a game", ("total",)),
    "play": Question("who wins a game that is on, after each quarter of it", ("play",)),
    "next": Question("what the side with the ball does next in a game that is on", ("next",)),
    "half": Question("whether a team wins more than half of its games of the next week", ("week",)),
    "sweep": Question("whether a team wins all of its games of the next week", ("sweep",)),
    "soon": Question("how many of its games of the next week a team wins", ("wins",)),
    "wins": Question("how many games a team has won at the end of the season", ("record",), "games"),
    "place": Question("in which place a team ends the season", ("place",), "games"),
    "named": Question("whether a team ends in one of the places that have a name", ("season",),
                      "games", True),
    "playoffs": Question("whether a team gets into the knockout rounds", ("round",), "games", True),
    "rounds": Question("whether a team gets to a later round", ("round",), "games", True),
    "title": Question("whether a team wins the title", ("season", "round"), "games", True,
                      once=True),
    "meets": Question("who meets whom in a round", ("meets",)),
    "both": Question("whether a team wins its next game and its season ends as asked", ("both",),
                     "games"),
    "given": Question("how a team's season ends, told how its next game went", ("given",), "games"),
    "put": Question("how a team's season ends, with results put in that then came about", ("put",),
                    "games"),
}  # fmt: skip
"""Every kind of question that is held to what came. What stands beside each is in
``replays.KINDS``."""

NEVER = {
    "result": ("a result put in that did not come about",
               "nothing says what would have come of it"),
    "people": ("a player put out, or back in",
               "nobody is moved in and out of seasons gone by, so nothing here can be held to it"),
    "schedule": ("a game moved or called off, or a team withdrawn",
                 "nothing says what would have come of it"),
    "turned": ("a possession that went another way", "nothing says what would have come of it"),
    "stakes": ("which results matter most, and what would take a chance somewhere",
               "only one of the ways came about, so what another would have done is not known"),
    "player": ("how a player does", replays.ELSEWHERE["player"]),
    "stage": ("a game of the postseason, how many are played in a round, or how many are won",
              "the files have such a game only once it has begun"),
    "table": ("points, draws or a margin over the season, or a count by some day",
              "what was counted is how many games a team has won at the end"),
    "joined": ("other things together, or given other things",
               "what was counted is one thing beside the next game"),
}  # fmt: skip
"""What the engine answers and nothing is known of, each with the reason."""


def sort(rules, what: str) -> str:
    """Which question it is that asks ``what`` of a team, as ``settle`` has it: ``champion``,
    ``reaches final``, the name of some of the places, or one with a number in it."""
    if found := LINE.fullmatch(what):
        return "wins" if found[1] == "wins" else "place"
    if what == "champion":
        return "title"
    if what.startswith("reaches "):
        return "playoffs" if rules.bracket and what[8:] == rules.bracket.field else "rounds"
    return "named"


# Which forecast it is of.

BY = {"unsure": "with the doubt about each team", "learned": "with each team's strength taken as "
      "known"}  # fmt: skip
"""How the forecasts of one competition that was counted more than once are told apart."""


def forecast(place) -> dict | None:
    """What names the forecast of a competition: how its chances are made and the numbers in it.
    None where it has none."""
    from . import places

    made = place.provider
    if made is None:
        return None
    name = getattr(made, "__qualname__", type(made).__qualname__)
    told = {"made": name}
    if made in (places.learned, places.unsure):
        told |= {"scale": places.SCALE, "home": places.HOME}
    elif made is places.counted:
        told |= {"away": places.AWAY, "edge": places.EDGE, "games": places.GAMES}
    return told


# Counting.


def rows(
    records: Sequence[Mapping], place, end: tuple, over: Mapping | None = None
) -> Iterator[dict]:
    """Every answer that came to something, under its question, with how far ahead it was."""
    from .travel import Clock, clocked

    rules = place.records.competition
    over = over if over is not None else _over(records, end)
    stood: dict[str, tuple] = {}

    def at_(at: str):
        if at not in stood:
            season = clocked(place, Clock(instant(at), rules.zone)).read(instant(at)).season
            stood[at] = season, Counter(t for f in season.remaining for t in f.sides)
        return stood[at]

    for key, q in QUESTIONS.items():
        for kind in q.kinds:
            for at, row, chances, way in over[kind][0]:
                if q.sorts and sort(rules, row["ask"]["what"]) != key:
                    continue
                season, games = at_(at)
                far = None
                if q.by == "days":
                    _, days = _winner(listed(season, row["game"]), season)
                    far = None if days is None else span(days, "days")
                elif q.by == "games" and rules.ranking is not None:
                    far = span(games[_team(row)], "games")
                yield {"question": key, "kind": kind, "group": far, "season": rules.season,
                       "at": at, "team": _team(row), "game": row.get("game"),
                       **_scored(kind, chances, way)}  # fmt: skip


def _over(records: Sequence[Mapping], end: tuple) -> dict[str, tuple]:
    """Every kind of answer that is settled, with how many are not. What hangs on the end of a
    season is left out until that is there."""
    found = {}
    for kind in {k for q in QUESTIONS.values() for k in q.kinds}:
        mine, left = replays.over(kind, records, end)
        early = replays.KINDS[kind].once and kind != "later" and left[replays.OPEN]
        found[kind] = ([] if early else mine), left | {"early": len(mine) if early else 0}
    return found


def _lacks(records: Sequence[Mapping], over: Mapping, there: Iterable[str]) -> dict[str, str]:
    """Why nothing was counted of a question, for each that nothing was counted of."""
    kinds = {k: dict.fromkeys(("scored", "early", replays.OPEN), 0) for k in replays.KINDS}
    kinds |= {k: left | {"scored": len(mine)} for k, (mine, left) in over.items()}
    why, found = replays.rest(records, kinds), {}
    for key, q in QUESTIONS.items():
        if key not in there:
            told = [why.get(k) or why.get(replays.KINDS[k].horizon) for k in q.kinds
                    if not kinds[k]["scored"]]  # fmt: skip
            found[key] = next(filter(None, told), "nothing of it was left open to ask")
    return found


def _team(row: Mapping) -> str | None:
    return row.get("team") or (row.get("ask") or {}).get("team")


def span(far: float, by: str) -> tuple:
    """Which of the groups a distance is in."""
    if by == "days":
        return next(g for g in DAYS if far <= g[1])
    return next(g for g in LEFT if g[0] <= far <= g[1])


def _scored(kind: str, chances: Mapping, way) -> dict:
    """How far every answer was from what came, and how sure the forecast was beside what it
    should have been."""
    measure, said = replays.measure(kind), chances[FORECAST]
    told = {"score": measure(said, way),
            "beside": {n: measure(chances[n], way) for n in replays.KINDS[kind].beside}}  # fmt: skip
    if replays.KINDS[kind].counts:
        low, high, mass = map(float, replays.between(said))
        return told | {"mass": mass, "held": low <= way <= high, "below": way < low,
                       "above": way > high, "width": high - low}  # fmt: skip
    if kind == "meets":
        return told | {"right": fsum(p * (1 - p) for p in said.values()) / 2 / len(way)}
    first = YES if YES in said else "home" if "home" in said else None
    return told | {"right": right(said),
                   "pair": None if first is None else (said[first], way == first)}  # fmt: skip


def cell(held: Sequence[Mapping]) -> dict:
    """What some answers to one question come to."""
    n, mean = len(held), lambda what: fsum(map(what, held)) / len(held)
    beside: dict[str, list] = {}
    for r in held:
        for name, x in r["beside"].items():
            beside.setdefault(name, []).append(x)
    told = {
        "answers": n, "moments": len({(r["season"], r["at"]) for r in held}),
        "teams": len({r["team"] for r in held} - {None}) or None,
        "games": len({(r["season"], r["game"]) for r in held if r["game"]}) or None,
        "score": mean(lambda r: r["score"]),
        # Where not every answer has it, as with two kinds under one question, it is left out.
        "beside": {k: fsum(x) / n for k, x in sorted(beside.items()) if len(x) == n},
    }  # fmt: skip
    if "mass" in held[0]:
        return told | {"said": mean(lambda r: r["mass"]), "held": sum(r["held"] for r in held),
                       "below": sum(r["below"] for r in held),
                       "above": sum(r["above"] for r in held),
                       "width": mean(lambda r: r["width"])}  # fmt: skip
    return told | {"right": mean(lambda r: r["right"])}


def bins(held: Iterable[Mapping]) -> list[dict]:
    """Chances of the same size together: what they were on average, and how often it came."""
    found: dict[int, list] = {}
    for r in held:
        if r.get("pair"):
            p, came = r["pair"]
            found.setdefault(min(int(p * BINS + 1e-9), BINS - 1), []).append((p, came))
    return [{"from": k / BINS, "to": (k + 1) / BINS, "answers": len(x),
             "said": fsum(p for p, _ in x) / len(x), "came": sum(c for _, c in x)}
            for k, x in sorted(found.items())]  # fmt: skip


def lines(held: Sequence[Mapping]) -> list[dict]:
    """Each question by how far ahead it was: what all seasons come to, and each of them apart."""
    by: dict[tuple, list] = {}
    for r in held:
        by.setdefault((r["question"], r["group"]), []).append(r)
    found = []
    for key, q in QUESTIONS.items():
        order = {"days": DAYS, "games": LEFT}.get(q.by, ())
        for g in (*order, None):
            if mine := by.get((key, g)):
                seasons = sorted({r["season"] for r in mine})
                found.append({
                    "question": key, "group": g and [g[0], None if g[1] == inf else g[1]],
                    **cell(mine), "bins": bins(mine),
                    "seasons": {s: cell([r for r in mine if r["season"] == s]) for s in seasons},
                })  # fmt: skip
    return found


def _season(job: tuple) -> dict:
    """What was kept of one season, as a process of its own can work it out."""
    recipe, folder, draws, seed, code = job
    with tempfile.TemporaryDirectory() as own:
        place = yardstick.opened(recipe, Path(own))
        rules, files = place.records.competition, replays.inputs(recipe)
        where = kept(folder, f"{place.sport}-{place.competition}-{rules.season}-"
                     f"{files[:12]}", draws=draws, seed=seed, code=code)  # fmt: skip
        records = replays.taken(place, where, files, draws=draws, seed=seed)
        end = replays.end_of(place)
        over, first = _over(records, end), min(r["issued"]["at"] for r in records)
        issued = next(r["issued"] for r in records if r["issued"]["at"] == first)
        found = list(rows(records, place, end, over))
        return {
            "sport": place.sport, "competition": place.competition,
            "forecast": forecast(replays.as_kept(place, records)),
            "whole": rules.games, "code": sorted({r["code"] for r in records}),
            "lacks": _lacks(records, over, {r["question"] for r in found}), "rows": found,
            "season": {"season": rules.season, "title": place.title, "moments": len(records),
                       "inputs": files, "first": {"at": first, "simulation": issued["simulations"][FORECAST]}},
        }  # fmt: skip


def count(
    recipes: Iterable[Sequence], folder: str | Path | Sequence, *, draws: int = 4_000,
    seed: int = 42, code: str | Sequence[str] | None = None, workers: int = 1, tell: Callable[[str], None] = lambda text: None,
) -> dict:  # fmt: skip
    """What every answer that ``replays`` kept of some seasons comes to, each competition apart.

    A season that is not kept whole, once and by one version of the code is refused (see
    ``replays.taken``). Seasons that were replayed at different times are found in several folders,
    by several codes. ``workers`` seasons are counted at once, and what comes of it is the same.
    """
    folder = [str(p) for p in ([folder] if isinstance(folder, str | Path) else folder)]
    jobs = [(tuple(r), folder, draws, seed, code) for r in recipes]
    if workers > 1 and len(jobs) > 1:
        with ProcessPoolExecutor(min(workers, len(jobs))) as pool:
            seasons = list(pool.map(_season, jobs))
    else:
        seasons = list(map(_season, jobs))
    held: dict[tuple, dict] = {}
    for x in seasons:
        one = held.setdefault((x["sport"], x["competition"]), {
            **{k: x[k] for k in ("sport", "competition", "forecast", "whole")},
            "seasons": [], "lacks": {}, "rows": []})  # fmt: skip
        title = x["season"]["title"]
        if one["forecast"] != x["forecast"]:
            raise ValueError(f"{title} has another forecast than the seasons before it")
        if x["season"]["season"] in [s["season"] for s in one["seasons"]]:
            raise ValueError(f"{title} was given twice")
        one["seasons"].append(x["season"])
        one["lacks"] = x["lacks"] | one["lacks"]
        one["rows"] += x["rows"]
        tell(f"{title}: {len(x['rows']):,} answers at {x['season']['moments']} moments")
    for one in held.values():
        there = {r["question"] for r in one["rows"]}
        one["lacks"] = {k: one["lacks"][k] for k in QUESTIONS if k not in there}
    return {
        "format": FORMAT, "code": sorted({c for x in seasons for c in x["code"]}),
        "draws": draws, "seed": seed,
        "competitions": [{k: v for k, v in x.items() if k != "rows"} | {"lines": lines(x["rows"])}
                         for x in held.values()],
    }  # fmt: skip


def write(path: str | Path, body: Mapping) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    # Each line of it on a line of its own.
    text = json.dumps(_short(body)).replace('{"question": ', '\n{"question": ')
    part.write_text(text + "\n", encoding="utf-8")
    part.replace(path)


def _short(x):
    """Numbers to six figures, which is more than any of them is good for."""
    if isinstance(x, float):
        return float(f"{x:.6g}")
    if isinstance(x, Mapping):
        return {k: _short(v) for k, v in x.items()}
    return [_short(v) for v in x] if isinstance(x, (list, tuple)) else x


def read(path: str | Path = MEASURED) -> dict:
    """What was counted, from a file."""
    body = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(body, dict) or body.get("format") != FORMAT:
        raise ValueError(f"{path} is no count of this kind, or one of another version")
    return body


@cache
def _own() -> dict:
    return read()


# One word for each line.


def nearer(x: Mapping) -> bool:
    """Whether the forecast was nearer to what came than everything that stands beside it."""
    return all(x["score"] < plain for plain in x["beside"].values())


def too_sure(x: Mapping) -> bool:
    """Whether it was surer than it should have been: its ranges held clearly less than they were
    said to, or its chances were clearly further off than they would be if each were right."""
    if "said" in x:
        return x["held"] / x["answers"] < x["said"] - SLACK
    return x["score"] > x["right"] * (1 + SLACK)


def verdict(line: Mapping) -> tuple[str, str]:
    """The word for a line, and why it has it. This is the whole of the rule."""
    seasons, once = line["seasons"], QUESTIONS[line["question"]].once
    n, near = len(seasons), sum(map(nearer, seasons.values()))
    if set(line["beside"]) <= {"before"}:
        # What stands beside it is its own answer, so that it is nearer makes it no good one.
        return "untold", (f"It was never set beside a plain guess. Taking in what was given brought "
                          f"it nearer to what came in {near} of {_seasons(n)}.")  # fmt: skip
    if once and n < ONCE:
        return "untold", (f"It happens once a season, and only {_seasons(n)} "
                          f"{'was' if n == 1 else 'were'} counted. {_near(near, n)}")  # fmt: skip
    if n < LEAST:
        return "untold", (f"Only {_seasons(n)} {'was' if n == 1 else 'were'} counted. "
                          f"{_near(near, n)}")  # fmt: skip
    if line["answers"] < ROWS:
        return "untold", f"There are {line['answers']} answers of it, which is too few."
    if 2 * near <= n:
        return "plain", _near(near, n)
    if near < n:
        return "untold", f"{_near(near, n)} So the seasons do not agree."
    if too_sure(line):
        return "sure", f"{_near(near, n)} {_sure(line)}"
    return "reliable", f"{_near(near, n)} {_sure(line)}"


def _seasons(n: int) -> str:
    """So many seasons, in words."""
    return "one season" if n == 1 else f"{n} seasons"


def _near(near: int, n: int) -> str:
    if n == 1:
        return f"It was {'nearer' if near else 'no nearer'} than a plain guess in it."
    if near in (0, n):
        return f"It was {'nearer' if near else 'no nearer'} than a plain guess in {'all' if near else 'any'} of {n} seasons."  # fmt: skip
    return f"It was nearer than a plain guess in {near} of {n} seasons."


def _sure(x: Mapping) -> str:
    """How sure it was beside what it should have been, in words."""
    over = too_sure(x)
    if "said" in x:
        return (f"Its ranges were said to hold {x['said']:.0%} and held "
                f"{x['held'] / x['answers']:.0%}"
                + (", so they are too narrow." if over else "."))  # fmt: skip
    ratio = x["score"] / x["right"] - 1 if x["right"] else 0.0
    if over:
        return (f"Its chances were {ratio:.0%} further off than they would be if each were right, "
                "so they were too sure.")  # fmt: skip
    return "Its chances were about as far off as they would be if each were right."


def told(line: Mapping, whole: int | None = None) -> dict:
    """A line as it is shown: the word, why, how far ahead, and what it rests on."""
    word, why = verdict(line)
    q, g = QUESTIONS[line["question"]], line["group"]
    g = g and (g[0], inf if g[1] is None else g[1])
    far = None
    if g is not None:
        far = called(g, whole)
        if q.by == "games":
            far = "once the table is over" if g[1] == 0 else f"{far} games left"
    elif q.by == "days":
        far = "in the postseason"
    best = min(line["beside"], key=line["beside"].get) if line["beside"] else None
    return {
        **{k: v for k, v in line.items() if k != "seasons"}, "word": word, "says": WORDS[word],
        "why": why, "far": far, "nearest": best, "seasons": len(line["seasons"]),
        "nearer": sum(map(nearer, line["seasons"].values())),
    }  # fmt: skip


# Of a competition that is here.


def measured(app) -> dict:
    """What was counted, as the application was given it, or as it comes with the package."""
    return getattr(app, "measured", None) or _own()


def counted(app, place) -> tuple[dict | None, str | None]:
    """What was counted of the very forecast a competition here has. Or why nothing was."""
    if place.invented:
        return None, "this competition is made up, so nothing ever came of it"
    if place.provider is None:
        return None, "nothing is forecast of this competition"
    held = [c for c in measured(app)["competitions"]
            if (c["sport"], c["competition"]) == place.key]  # fmt: skip
    if not held:
        return None, "no season of this competition was ever counted"
    own = forecast(place)
    mine = next((c for c in held if c["forecast"] == own), None)
    if mine is None:
        return None, "the forecast here is another than the one that was counted"
    return mine, None


def board(app, s=None) -> dict:
    """Every question of every competition that was counted, with its word and what it rests on,
    and what was never counted. ``here`` is which of them is that of the selection."""
    body, here, why, mine = measured(app), None, None, None
    place = None if s is None else app.places.get((s.sport, s.competition))
    if place is not None:
        mine, why = counted(app, place)
        here = mine and [mine["sport"], mine["competition"]]
    found = []
    for c in body["competitions"]:
        every = [told(x, c["whole"]) for x in c["lines"]]
        found.append({
            "sport": c["sport"], "competition": c["competition"], "here": c is mine,
            "by": BY.get(c["forecast"]["made"]),
            "title": [x["title"] for x in c["seasons"]], "seasons": len(c["seasons"]),
            "moments": sum(x["moments"] for x in c["seasons"]), "lines": every,
            "words": dict(Counter(x["word"] for x in every)),
            "lacks": [{"question": k, "why": w} for k, w in c["lacks"].items()],
        })  # fmt: skip
    return {
        "here": here, "why": why, "competitions": found, "words": WORDS,
        "questions": {k: {"asks": q.asks, "by": q.by}
                      for k, q in QUESTIONS.items()},
        "never": [{"asks": a, "why": w} for a, w in NEVER.values()],
        "beside": dict(replays.BESIDE),
        "rule": {"seasons": LEAST, "answers": ROWS, "once": ONCE, "slack": SLACK},
        "made": {"code": [c[:12] for c in body["code"]], "draws": body["draws"],
                 "seed": body["seed"]},
        # Of a file of somebody's own: how the same way did on other leagues.
        **({"others": others.told()} if place is not None and not place.hours else {}),
    }  # fmt: skip


# Of one question.


def look(app, place, key: str, far: float | None = None) -> dict:
    """The word for a question of a competition here that is so far ahead: ``far`` is the days to a
    game, or the games that the team has left."""
    if key in NEVER:
        return _never(*NEVER[key])
    q = QUESTIONS[key]
    head = {"question": key, "asks": q.asks}
    mine, why = counted(app, place)
    if mine is None:
        return _never(q.asks, why) | head
    g = None if far is None else span(far, q.by)
    g = g and [g[0], None if g[1] == inf else g[1]]
    line = next((x for x in mine["lines"] if x["question"] == key and x["group"] == g), None)
    if key in mine["lacks"]:
        return _never(q.asks, mine["lacks"][key]) | head
    if line is None:
        return _never(q.asks, "no such question so far ahead was among those counted") | head
    return {k: v for k, v in told(line, mine["whole"]).items()
            if k in ("word", "says", "why", "far", "answers", "seasons")} | head  # fmt: skip


def _never(asks: str, why: str) -> dict:
    return {"word": "never", "says": WORDS["never"], "why": f"{why[0].upper()}{why[1:]}.",
            "asks": asks, "far": None, "answers": 0, "seasons": 0}  # fmt: skip


WEAKEST = ("never", "plain", "untold", "sure", "reliable")
"""The words from the one that says least. Where a question has parts, it is told by each of them,
and no better than the one that says least."""


def of(app, place, asked: Mapping | str, season, s=None) -> dict | None:
    """How far an answer can be relied on, by the question as ``ask`` read it. ``season`` is the
    one it was asked of, and ``s`` the selection where something was put in to make it.

    A question with parts that were never counted together is given each of its
    parts, and no word for the whole but that of the one that says least. None for a
    question of games that were played, which no forecast answers.
    """
    if isinstance(asked, str):
        asked = question(asked).to_dict()
    if asked["ask"].startswith("past"):
        return None
    return together(look(app, place, key, far) for key, far in _reads(asked, season, put_in(s)))


def put_in(s) -> list[str]:
    """Which of the things that are never measured a selection has in it."""
    if s is None:
        return []
    x = s.scenario
    found = {"result": x.force, "people": x.out, "schedule": x.move or x.cancel or x.withdrawn,
             "turned": s.turned}  # fmt: skip
    return [k for k, v in found.items() if v]


def together(looks: Iterable[Mapping]) -> dict:
    """Some questions at once: each of them, and the word of the one that says least."""
    found = list({(x["asks"], x["far"], x["word"], x["why"]): x for x in looks}.values())
    least = min(found, key=lambda x: WEAKEST.index(x["word"]))
    return dict(least) | {"parts": found if len(found) > 1 else []}


def told_of(app, place, season, what: str, team: str) -> dict:
    """The same of what a round asks: ``what`` of a team. See ``sort``."""
    key = sort(season.competition, what)
    return together([look(app, place, key, left(season, {team}))])


def of_game(app, place, season, id: str) -> dict:
    """The same of who wins one game that is to come."""
    return together([look(app, place, *_winner(listed(season, id), season))])


def window(app, place, season, over: str, fixtures: Iterable = (), s=None) -> list[dict]:
    """The same of everything that is predicted of a stretch to come. See ``predictions``."""
    rules, most, put = season.competition, left(season), [(k, None) for k in put_in(s)]
    if over == "season":
        bracket = rules.bracket is not None
        asks = [*([("wins", most)] if rules.ranking is not None else []),
                *([("named", most)] if set(rules.places) - {"champion"} else []),
                *([("playoffs", most), ("rounds", most)] if bracket else []), ("title", most)]  # fmt: skip
        return _unlike(look(app, place, k, far) for k, far in (*asks, *put))
    asks = sorted({_winner(f, season) for f in fixtures}, key=lambda x: x[1] or 0)
    if over == "playoffs":
        asks = [("stage", None), ("rounds", most), ("title", most), ("meets", None)]
    elif over == "table":
        asks.append(("wins", most))
    elif over not in ("today", "tomorrow"):
        asks.append(("soon" if over in ("3 days", "week") else "table", None))
    return _unlike(look(app, place, k, far) for k, far in (*asks, ("stakes", None), *put))


def _unlike(looks: Iterable[Mapping]) -> list[dict]:
    """Each of some once."""
    return list({(x["asks"], x["far"], x["word"]): x for x in looks}.values())


def _reads(asked: Mapping, season, put: Iterable[str] = ()) -> list[tuple[str, float | None]]:
    """Which questions something that was asked comes to, each with how far ahead it is. ``put`` is
    what was put in before it was asked."""
    if asked["ask"] == "rate":
        return [("player", None)]
    if asked["ask"] in ("stakes", "path"):
        return [("stakes", None)]
    of, given, changes = asked["of"], asked.get("given"), asked.get("if", ())
    each = bool(asked.get("each"))
    found = _event(of, season, each)
    put = [*put, *(k for c in changes for k in _CHANGED.get(c.get("call"), ("result",)))]
    if put:
        # A result is the one thing put in that can come about afterwards. Whether it does is not
        # known yet, so both are said.
        if set(put) == {"result"}:
            found.insert(0, ("put", _left(of, season, each)))
        found += [(k, None) for k in put]
    if given is not None:
        nexts = _next(given, season)
        alone = len(found) == 1 and found[0][0] in ("title", "playoffs", "rounds", "named")
        if nexts and alone and _teams(of) == {nexts}:
            return [("given", _left(of, season, each))]
        found += [*_event(given, season, False), ("joined", None)]
    return found


_CHANGED = {"out": ("people",), "move": ("schedule",), "cancel": ("schedule",),
            "withdraw": ("schedule",), "scenario": ("result", "people", "schedule")}  # fmt: skip
"""What each thing put in is. One that is kept by a name can have any of them in it."""


def _event(x: Mapping, season, each: bool) -> list[tuple[str, float | None]]:
    """What one part of a question comes to."""
    rules = season.competition
    if "not" in x:
        return _event(x["not"], season, each)
    if "between" in x:
        return _event(x["between"], season, each)
    if "number" in x or "name" in x:
        return []
    if "op" in x:
        sides = x["left"], x["right"]
        found = [y for side in sides for y in _event(side, season, each)]
        if x["op"] not in ("and", "or"):  # A comparison, or a sum.
            return found if len(found) < 2 else [*found, ("joined", None)]
        if x["op"] == "and" and len(found) == 2:
            for one, other in (sides, sides[::-1]):
                team = _next(one, season)
                rest = _event(other, season, each)
                if team and _teams(other) == {team} and len(rest) == 1 and rest[0][0] in (
                        "title", "playoffs", "rounds", "named"):  # fmt: skip
                    return [("both", _left(other, season, each))]
        return [*found, ("joined", None)]
    how, args = x["call"], x["of"]
    far = _left(x, season, each)
    if how == "count":
        return [*(y for a in args for y in _event(a, season, each)), ("joined", None)]
    if how in ("beats", "loses"):
        return [_winner(_game(x, season), season)]
    if how in ("wins", "losses"):
        if how == "losses" and rules.draws:
            return [("table", None)]
        if len(args) == 1 or args[1].get("name") == "left":
            return [("wins", far)]
        n = args[1]["of"][0]["number"] if args[1].get("call") == "next" else None
        held = _games(args[0], season)
        soon = n and len(held) >= n and (held[int(n) - 1].starts - season.cutoff).days < 7
        return [("soon", None)] if soon else [("table", None)]
    if how in ("points", "draws", "margin"):
        return [("table", None)]
    if how in ("games", "games_won"):
        return [("stage", None)]
    if how == "meets":
        return [("meets", None)]
    if how in ("seed", "first", "direct"):
        return [("place", far)]
    if how == "champion":
        return [("title", far)]
    if how == "playoffs":
        return [("playoffs", far)]
    if how == "reaches":
        field = rules.bracket and rules.bracket.field
        return [("playoffs" if args[1].get("name") == field else "rounds", far)]
    if how == "finishes":
        return [("title" if args[1].get("name") == "champion" else "named", far)]
    return [("player", None)]


def _teams(x: Mapping) -> set[str]:
    """Every team a part of a question is of."""
    if "call" in x and x["call"] != "count":
        return {a["name"] for a in x["of"][:1] if "name" in a}
    inside = [x[k] for k in ("not", "left", "right", "between", "given") if isinstance(x.get(k), Mapping)]  # fmt: skip
    return set().union(*map(_teams, [*inside, *x.get("of", ())])) if "name" not in x else set()


def _id(name: str, season) -> str | None:
    rules = season.competition
    if name in rules.ids:
        return name
    return next((t.id for t in rules.teams if t.name == name), None)


def _games(team: Mapping, season) -> list:
    """The games a team has left, in order."""
    id = _id(team.get("name", ""), season)
    return sorted((f for f in season.remaining if id in f.sides and f.starts),
                  key=lambda f: (f.starts, f.id))  # fmt: skip


def left(season, teams: Iterable[str] = ()) -> int | None:
    """The games of the table left for some teams, or for all: the most that any of them has. None
    where games are not what says how far ahead something is."""
    rules = season.competition
    if rules.ranking is None:
        return None
    held = Counter(t for f in season.remaining if f.stage == REGULAR for t in f.sides)
    return max(held[t] for t in (set(teams) or rules.ids))


def _left(x: Mapping, season, each: bool) -> int | None:
    return left(season, () if each else {_id(t, season) for t in _teams(x)} - {None})


def _winner(f, season) -> tuple[str, float | None]:
    """The question who wins a game, with the days to it. One of a postseason is another, and so is
    one that is on."""
    if f is None or f.stage != REGULAR and season.competition.ranking is not None:
        return "stage", None
    if f.starts is None:
        return "winner", 0.0
    days = (f.starts - season.cutoff).total_seconds() / 86_400
    return ("winner", days) if days > 0 else ("play", None)


def _game(x: Mapping, season, among: Sequence | None = None):
    """The game that ``beats`` or ``loses`` is about: one by its name, the next, or the next
    against a team, on a day where one is said. None where no such game is listed. It is looked for
    among what is left of the table, or ``among`` some others, in their order."""
    team, what = x["of"][0], x["of"][1] if len(x["of"]) > 1 else {"name": "next"}
    held, name = _games(team, season) if among is None else among, what.get("name", "")
    if name == "next":
        return next(iter(held), None)
    if (other := _id(name, season)) is not None:
        day = x["of"][2].get("name") if len(x["of"]) > 2 else None
        return next((f for f in held if other in f.sides
                     and day in (None, season.day(f).isoformat())), None)  # fmt: skip
    return listed(season, name)


def _next(x: Mapping, season) -> str | None:
    """The team whose next game an event is about, if that is all it is."""
    if x.get("call") not in ("beats", "loses"):
        return None
    f, held = _game(x, season), _games(x["of"][0], season)
    return x["of"][0].get("name") if f is not None and held and f.id == held[0].id else None


# To read.


def words(body: Mapping) -> str:
    """What was counted, as a page."""
    out = ["# Which questions it has answered reliably", "",
           f"{body['draws']:,} seasons drawn at each moment, seed {body['seed']}. The forecasts are "
           f"of code {', '.join(f'`{c[:12]}`' for c in body['code'])}."]  # fmt: skip
    for c in body["competitions"]:
        out += ["", f"## {c['sport'].capitalize()}, {c['competition']}: "
                f"{_seasons(len(c['seasons']))}" + (f", {by}" if (by := BY.get(c["forecast"]["made"])) else ""), "",
                "| | How far ahead | | Answers | Why |", "|---|---|---|---|---|"]  # fmt: skip
        was = None
        for x in c["lines"]:
            t, q = told(x, c["whole"]), QUESTIONS[x["question"]]
            name = "" if x["question"] == was else f"{q.asks[0].upper()}{q.asks[1:]}"
            out.append(f"| {name} | {t['far'] or ''} | **{t['says']}** | {t['answers']:,} | "
                       f"{t['why']} |")  # fmt: skip
            was = x["question"]
        if c["lacks"]:
            out += ["", "Nothing was counted of these:", ""]
            out += [f"- {QUESTIONS[k].asks[0].upper()}{QUESTIONS[k].asks[1:]}: {w}." for k, w in
                    c["lacks"].items()]  # fmt: skip
    out += ["", "## Never measured", ""]
    out += [f"- {a[0].upper()}{a[1:]}: {w}." for a, w in NEVER.values()]
    return "\n".join(out)


__all__ = ["MEASURED", "NEVER", "QUESTIONS", "WORDS", "board", "cell", "count", "counted",
           "forecast", "lines", "look", "measured", "nearer", "of", "read", "rows", "told",
           "too_sure", "verdict", "words", "write"]  # fmt: skip
