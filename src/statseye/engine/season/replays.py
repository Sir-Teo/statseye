"""Whole seasons gone by, replayed by the code as it is, with every kind of prediction held to what came.

    python -m statseye.engine.season replays --nba 2026 --soccer FOLDER --tennis FOLDER --into FOLDER

    run(recipes, folder)            # works out what is missing there, and says what was found

``yardstick`` asks the three kinds of question that every sport has. This goes
through everything the engine predicts (``horizons``): how a game ends and by how
much, what comes next in one that is on, a week, a table, a bracket, two things
together, and what follows from a result. Each is asked at the same moments of a
season, scored by a rule set down beforehand, and set beside something plain that
answers the same (``KINDS``). What is not scored is listed with the reason, so
nothing the engine offers is passed over in silence.

Each moment is worked out apart and kept in a file of its own, under the code and
the files it was made from. A run that was stopped goes on where it was. A run of
changed code says which chances are no longer the same, by kind, and what that
did to the scores.

At every moment three things are checked that hold whatever comes: a copy of the
records with everything later taken out gives the same simulation, the answers
hold together as one world (``together``), and a day's games have the chances
that were scored. ``benchmark.audit`` then looks over all of it.

As with ``yardstick`` this is of seasons long over, put together afterwards. It is
development evidence of one forecast. No model is fitted or chosen by it.
"""

from __future__ import annotations

import gzip
import json
import tempfile
import traceback
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from math import fsum
from multiprocessing import get_context
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from ...core import canonical, digest, instant, stamp
from ...ledger import Ledger
from .. import benchmark, version
from ..future import Unsupported
from ..grammar import SIDES, current
from . import yardstick
from .challenge import VOID
from .competition import REGULAR
from .dashboard import _wins
from .settle import NO, OPEN, YES, came_about, listed
from .timeline import Projector, Records, _plays
from .views import _odds
from .yardstick import FORECAST, score


@dataclass(frozen=True, slots=True)
class Kind:
    """One kind of prediction, and how it is scored."""

    horizon: str
    asks: str
    beside: tuple[str, ...]
    """What else answers the same. The gain is told against the last."""
    counts: str = ""
    """What the answer is an amount of, where it is one and not one of a few ways."""
    once: bool = False
    """Whether all of it hangs on how one season went, or the same thing is asked about at many
    moments, so that no error can be given."""


KINDS = {
    "game": Kind("game", "how a game ends", ("alike", "even")),
    "later": Kind("game", "how a game ends that is on the schedule for after the next moment",
                  ("alike", "even"), once=True),
    "margin": Kind("game", "by how much the home side wins it", ("alike",), "its scoring"),
    "total": Kind("game", "how much both sides score in it", ("alike",), "its scoring"),
    "play": Kind("action", "who wins a game that is on, after each quarter of it",
                 ("alike", "before", "even")),
    "next": Kind("action", "what the side with the ball does next there", ("alike", "even")),
    "week": Kind("week", "whether a team wins more than half of its games", ("alike", "even")),
    "sweep": Kind("week", "whether it wins all of them", ("alike", "even")),
    "wins": Kind("week", "how many of them it wins", ("alike",), "games"),
    "season": Kind("season", "whether a team ends in each of the table's places with a name",
                   ("alike", "even"), once=True),
    "record": Kind("season", "how many games it has won at the end", ("alike",), "games", True),
    "place": Kind("season", "in which place of its group it ends", ("alike",), "places", True),
    "both": Kind("season", "whether it wins its next game and does each of those things too",
                 ("alike", "apart"), once=True),
    "round": Kind("postseason", "whether a team gets to each round, and wins the title",
                  ("alike", "even"), once=True),
    "meets": Kind("postseason", "who meets whom in each round", ("alike",), once=True),
    "given": Kind("what if", "each of those things, told how its next game went", ("before",),
                  once=True),
    "put": Kind("what if", "each of those things, with the results until the next moment put in",
                ("before",), once=True),
}  # fmt: skip
"""Everything that is scored. The kinds, what stands beside them and the scores were fixed before
any of it was set beside a result."""
BESIDE = {
    **yardstick.BESIDE,
    "before": "the same forecast without what it was told: as it stood when the game began, or "
              "before the result",
    "apart": "the two chances multiplied, as if neither had to do with the other",
}  # fmt: skip
ELSEWHERE = {
    "day": "a day's games have the chances that were scored as `game`, which is checked at every "
           "moment",
    "player": "how players do is forecast by another model, frozen for a trial that is still on. "
              "It is looked at in that trial's review and not here",
}  # fmt: skip
"""Horizons that nothing is scored of here although they may be answered, and why."""
NEVER = (
    "Of what is put in, only results that came about are scored. Another result, a game moved or "
    "called off, a team withdrawn, a player out, a possession that went another way: none of it "
    "happened, so nothing says what would have come of it"
)
QUARTERS = 3
"""How often a game that is on is asked about: after each quarter of it but the last."""
OTHER = "something else"
"""What came next where the chances have no word for it, such as a free throw."""
SHARE = 0.8
"""How much of its chance an interval is to hold."""
TINY = 1e-9


# Scores.


def ranked(told: Iterable[Sequence[float]], came: float) -> float:
    """How far a spread of chances over amounts was from the one that came, in the amounts' own
    unit. For somebody who names one amount with certainty it is how far off that was."""
    held: dict[float, float] = {}
    for value, p in told:
        held[value] = held.get(value, 0.0) + p
    held.setdefault(came, 0.0)
    values, under, found = sorted(held), 0.0, []
    for here, then in zip(values, values[1:], strict=False):
        under += held[here]
        found.append((under - (here >= came)) ** 2 * (then - here))
    return fsum(found)


def pairs(told: Mapping[str, float], met: Sequence[str]) -> float:
    """How far the chances of who meets whom were from who did, for each tie of the round: the
    squared differences, halved, as with the ways of one thing."""
    if not met:
        raise ValueError("nobody met")
    every = {*told, *met}
    return fsum((told.get(x, 0.0) - (x in met)) ** 2 for x in every) / 2 / len(met)


def measure(kind: str) -> Callable:
    return ranked if KINDS[kind].counts else pairs if kind == "meets" else score


# What is asked, and the chances of it.


def _spread(values, chances) -> list[list[float]]:
    """Amounts and the chance of each, in order."""
    found, which = np.unique(np.asarray(values), return_inverse=True)
    share = np.bincount(which, np.asarray(chances, float))
    return [[float(v), float(p)] for v, p in zip(found, share, strict=True)]


def _amount(future, quantity) -> list[list[float]]:
    held = future.distribution(quantity)
    return _spread(held.values, held.probabilities)


def _yes(p: float) -> dict[str, float]:
    return {YES: float(p), NO: 1 - float(p)}


def split(asked: Iterable[Mapping], rules) -> dict[str, list[dict]]:
    """The questions every sport has, by the kinds of this: what is of the bracket goes apart."""
    found: dict[str, list[dict]] = {"game": [], "week": [], "season": [], "round": []}
    for q in asked:
        kind = q["kind"]
        if kind == "season" and q["ask"]["what"] not in rules.places:
            kind = "round"
        elif kind == "season" and q["ask"]["what"] == "champion" and rules.bracket is not None:
            kind = "round"
        found[kind].append(dict(q))
    return found


def ahead(futures: Mapping[str, object], season, asked: Sequence[Mapping]) -> dict[str, list]:
    """What else is asked at a moment, with what each of the simulations says to it.

    It is asked of the games and the teams that ``yardstick.due`` finds, so
    this looks at nothing later either. Nothing is asked that is settled.
    """
    from .horizons import Forecast
    from .insight import _asks

    rules, by = season.competition, split(asked, season.competition)
    found: dict[str, list] = {k: [] for k in ("later", "margin", "total", "sweep", "wins", "record",
                                              "place", "both", "meets", "given")}  # fmt: skip
    games = [q["game"] for q in by["game"]]
    for f in sorted(season.fixtures, key=lambda f: (f.starts is None, f.starts, f.id)):
        # As far ahead as the schedule goes by then, and with nobody put in who is not known yet.
        if not f.remaining or f.starts is None or f.starts <= season.cutoff or f.id in games:
            continue
        ways = ("home", "draw", "away") if rules.draws and f.stage == REGULAR else ("home", "away")
        told = {n: _odds(x.plan, f) for n, x in futures.items()}
        if None not in f.sides and all(told.values()):
            found["later"].append({"id": f"later {f.id}", "kind": "game", "game": f.id, "chances": {
                **{n: {w: odds[w] for w in ways} for n, odds in told.items()},
                "even": dict.fromkeys(ways, 1 / len(ways))}})  # fmt: skip
    for id in games:
        laws = {n: f.plan.ends(id) for n, f in futures.items()}
        if all(x.margin is not None for x in laws.values()):
            found["margin"].append({"id": f"margin {id}", "game": id, "chances": {
                n: _spread(x.margin, x.chance) for n, x in laws.items()}})  # fmt: skip
        if all(x.home is not None for x in laws.values()):
            found["total"].append({"id": f"total {id}", "game": id, "chances": {
                n: _spread(x.home + x.away, x.chance) for n, x in laws.items()}})  # fmt: skip
    own = {t: [id for id in games if t in listed(season, id).sides] for t in rules.ids}
    for team, ids in own.items():
        if len(ids) < 2:
            continue
        held = [listed(season, id) for id in ids]
        told = {n: _amount(f, Forecast._wins(team, held)) for n, f in futures.items()}
        found["wins"].append({"id": f"wins {team}", "team": team, "games": ids, "chances": told})
        k, ways = len(ids), 3 if rules.draws else 2
        found["sweep"].append({"id": f"sweep {team}", "team": team, "games": ids, "chances": {
            **{n: _yes(sum(p for v, p in x if v == k)) for n, x in told.items()},
            "even": _yes(ways**-k)}})  # fmt: skip
    if rules.ranking is not None:
        left = {t for f in season.fixtures if f.remaining and f.stage == REGULAR for t in f.sides}
        for team in rules.ids:
            if team in left:
                for kind, what in (("record", "wins"), ("place", "seed")):
                    found[kind].append({"id": f"{kind} {team}", "team": team, "chances": {
                        n: _amount(f, getattr(f.team(team), what)) for n, f in futures.items()}})  # fmt: skip
    if rules.bracket is not None:
        for round in dict.fromkeys(t.round for t in rules.bracket.ties):
            told = {n: _met(f, round) for n, f in futures.items()}
            if any(p < 1 - TINY for p in told["alike"].values()):
                found["meets"].append({"id": f"meets {round}", "round": round, "chances": told})
    events = {n: _asks(f) for n, f in futures.items()}
    for q in (*by["season"], *by["round"]):
        team, what = q["ask"]["team"], q["ask"]["what"]
        if not own[team]:
            continue
        game = own[team][0]
        ways = {n: _ways(f, game, team, events[n][team][what]) for n, f in futures.items()}
        if any(w is None for w in ways.values()):
            continue
        row = {"game": game, "team": team, "what": what}
        mine, whole, _, sure = ways[FORECAST]
        # All three are of the same seasons: those in which the thing is known. A table that
        # cannot be put in order leaves a season out of it, and a win counted of every season
        # beside a thing counted of fewer cannot be held to each other.
        won = {n: w[2] for n, w in ways.items()}
        found["both"].append({"id": f"both {team} {what}", **row, "parts": [sure, whole],
                              "chances": {**{n: _yes(p) for n, p in won.items()},
                                          "apart": _yes(mine["won"][0] * whole)}})  # fmt: skip
        found["given"].append({"id": f"given {team} {what}", **row, "ways": {
            way: None if p is None else {FORECAST: _yes(p), "before": _yes(whole)}
            for way, (_, p) in mine.items()}})  # fmt: skip
    return found


def _met(future, round: str) -> dict[str, float]:
    """The chance of each pair that may meet in a round."""
    held = future.matchup_matrix(round)
    return {" ".join((a, b)): float(p) for a, row in held.items() for b, p in row.items()
            if a < b and p > 0}  # fmt: skip


def _ways(future, game: str, team: str, event) -> tuple[dict, float, float, float] | None:
    """The chance that a game goes each way for a team, and of something given each: None where no
    season has it. Then the chance of it by itself, of it together with a win, and of a win in
    the seasons where it is known. None for a game that may not be played."""
    f = listed(future.season, game)
    plays = future.plays_fixture(game)
    if future.estimate(plays).probability < 1:
        return None
    won, lost = (future.wins_fixture(game, t) for t in (team, f.home if team == f.away else f.away))
    found = {}
    for way, happens in (("won", won), ("lost", lost), ("drawn", ~(won | lost))):
        p = future.estimate(happens).probability
        found[way] = p, (future.given(happens).estimate(event).probability if p else None)
    known = event | ~event
    return (found, future.estimate(event).probability, future.estimate(won & event).probability,
            future.estimate(won & known).probability)  # fmt: skip


# A game that is on.


def stops(rules, readings: Sequence) -> list[int]:
    """Where a game is asked about: the first time after each quarter of it that play is on and
    somebody is known to have the ball, and not just after a shot that missed: after the first of
    two free throws the same side has it and is not about to play. ``readings`` has each reading
    with the state then."""
    whole = fsum(rules.sport.periods)
    found = []
    for k in range(1, QUARTERS + 1):
        here = next((n for n, (r, s) in enumerate(readings)
                     if rules.elapsed(s) >= whole * k / (QUARTERS + 1) and s.phase == "live"
                     and s.possession in SIDES and r.action.kind != "attempt"), None)  # fmt: skip
        if here is not None and here not in found:
            found.append(here)
    return found


def follows(readings: Iterable) -> str:
    """What was done next with the ball, in the words the chances have for it."""
    for r, _ in readings:
        a = r.action
        if a.kind == "period_end":
            return "the period ends"
        if a.kind == "turnover":
            return f"{a.side} turnover"
        if a.kind in ("score", "attempt"):
            thrown = str(a.detail.get("type") or "").startswith("Free Throw")
            if thrown or a.detail.get("free_throw"):
                return OTHER
            made = {2: "two", 3: "three"}.get(a.points) if a.kind == "score" else "miss"
            return OTHER if made is None else f"{a.side} {made}"
    return OTHER


def inside(place, games: Iterable) -> tuple[dict[str, list], dict]:
    """Some games, asked about while they were on, and what was done next in each.

    Each is followed with the chances that were known when it began. What
    it is told of is the play up to there and nothing after. A play that was
    corrected later counts as it was corrected.
    """
    from .places import alike
    from .travel import Clock, clocked

    found: dict[str, list] = {"play": [], "next": []}
    came: dict[str, str] = {}
    if "actions" in place.lacks:
        return found, {"why": place.lacks["actions"]}
    zone, made = place.records.competition.zone, {}
    missing = 0
    for f in games:
        actions = _actions(place, f.id)
        if not actions:
            missing += 1
            continue
        if f.starts not in made:
            held = clocked(place, Clock(f.starts, zone))
            known = held.read(f.starts).season
            chances = held.chances(known)
            made[f.starts] = known, {FORECAST: chances, "alike": alike(known, chances)}
        known, providers = made[f.starts]
        rules = place.rules
        policies = {n: _plays(p, known, f) for n, p in providers.items()}
        mine = policies[FORECAST]
        readings = list(mine.along(rules, actions))
        opened = _wins(mine, rules.initial(), None)
        for k in stops(rules, readings):
            r, state = readings[k]
            row = {"game": f.id, "at": stamp(r.action.available_at), "stood": [
                state.period, state.clock, state.home, state.away, state.possession]}  # fmt: skip
            chance = {n: _wins(p, state, r.action) for n, p in policies.items()}
            chance |= {"before": opened, "even": 0.5}
            found["play"].append({"id": f"play {f.id} {r.action.sequence}", **row, "chances": {
                n: {"home": float(p), "away": 1 - float(p)} for n, p in chance.items()}})  # fmt: skip
            ways = {n: _labels(p, state, r.action) for n, p in policies.items()}
            labels = sorted({x for w in ways.values() for x in w})
            ways = {n: {x: w.get(x, 0.0) for x in labels} for n, w in ways.items()}
            ways["even"] = dict.fromkeys(labels, 1 / len(labels))
            name = f"next {f.id} {r.action.sequence}"
            found["next"].append({"id": name, **row, "chances": ways})
            then = follows(readings[k + 1 :])
            came[name] = then if then in labels else OTHER
    return found, {"next": came, "missing": missing}


def _actions(place, id: str) -> tuple:
    """What is on file of how a game went, in the records or beside them."""
    if place.actions is None:
        return tuple(current(place.versions(place.read(place.end), id)))
    told = place.actions(id)
    return () if told is None else tuple(current(told.actions))


def _labels(policy, state, last) -> dict[str, float]:
    """The chance of each thing that may come next, and none for what the chances do not have."""
    found = {OTHER: 0.0}
    for c in policy.choices(state, last):
        found[c.label] = found.get(c.label, 0.0) + float(c.chance)
    return found


# One moment.


def pared(place, at: datetime, path: Path):
    """The same competition from records that have nothing that came after a moment."""
    records = place.open()
    ledgers = []
    for n, source in enumerate(records.sources):
        copied = []
        for k, ledger in enumerate((source.ledger, source.plays)):
            if ledger is None:
                copied.append(None)
                continue
            name = path.with_name(f"{path.stem}-{n}-{k}.sqlite")
            with Ledger(name) as into:
                held = list(ledger.view(source.scope, mode=source.mode).changes(at))
                if held:
                    into.append(held, provenance={"writer": "statseye pared"})
            copied.append(name)
        ledgers.append(copied)
    if records.identity is not None:
        raise Unsupported("a copy is not made of records that join several sources by identity")

    def opens():
        mine = place.open()
        return Records(mine.competition, [
            replace(s, ledger=Ledger(a), plays=None if b is None else Ledger(b))
            for s, (a, b) in zip(mine.sources, ledgers, strict=True)], given=mine.given)  # fmt: skip

    return replace(place, open=opens)


def moment(place, at: datetime, until: datetime, *, draws: int, seed: int, folder: Path) -> dict:
    """One moment of a season: what was asked and said, and what was checked.

    ``issued`` was worked out behind a clock that stands there, or at the
    start of the game it is about. ``after`` was not: it has the results of
    the days that followed, for what is only asked once they are known.
    """
    from .application import Application
    from .horizons import Forecast
    from .travel import Clock, clocked

    at, zone = instant(at), place.records.competition.zone
    held = clocked(place, Clock(at, zone))
    app = Application([held])
    asked = {"cutoff": stamp(at), "draws": draws, "seed": seed}
    f = Forecast(app, app.select(asked))
    # The application's own simulation of the forecast, so that is what is scored.
    played = yardstick.play(place, at, draws=draws, seed=seed, forecast=f.world)
    first = yardstick.issue(place, at, until, draws=draws, seed=seed, played=played)
    season, told, why = played.season, split(first["asked"], played.season.competition), {}
    for kind, rows in told.items():
        told[kind] = [{**q, "chances": {n: c[q["id"]] for n, c in first["chances"].items()}}
                      for q in rows]  # fmt: skip
    if not first["refused"]:
        told |= ahead(played.futures, season, first["asked"])
    games = [listed(season, q["game"]) for q in told["game"]]
    during, after = inside(place, games)
    told |= during
    if said := after.pop("why", None):
        why["play"] = why["next"] = said
    body = {
        "sport": place.sport, "competition": place.competition, "title": place.title,
        "scoring_format": 1,
        "at": first["at"], "until": first["until"], "season": first["season"], "draws": draws,
        "seed": seed, "simulations": first["simulations"], "refused": first["refused"],
        "used": _last(held, at), "told": told, "why": why,
        "horizons": [h.to_dict() for h in f.horizons()],
        "sampled": [] if first["refused"] else _sampled(f, told["game"]),
    }  # fmt: skip
    after["put"], why_not = [], "the forecast was refused"
    if not first["refused"]:
        after["put"], why_not = _put(place, at, until, first, asked)
    record = {
        "issued": body, "id": digest(canonical(body)), "after": after | {"why": why_not},
        "checks": _checks(place, held, f, at, first, draws, seed, folder),
    }  # fmt: skip

    return record | {"scoring_id": _scoring_id(record)}


def _scoring_id(record: Mapping) -> str:
    """Bind later evidence to this issue without putting outcomes into the forecast identity."""
    return digest(canonical([record["id"], record["after"], record["checks"]]))


def _last(place, at: datetime) -> str | None:
    """When the last thing that was known came."""
    found = [x.available_at for s in place.records.sources
             for x in s.ledger.view(s.scope, mode=s.mode).changes(at)]  # fmt: skip
    return stamp(max(found)) if found else None


def _sampled(f, asked: Iterable[Mapping]) -> list[list[float]]:
    """For each game the share of seasons its home side wins, the error said of it, and the chance
    it was played by."""
    found = []
    for q in asked:
        fixture = listed(f.season, q["game"])
        held = f._seasons(fixture.id, fixture.home)
        if held is not None and held["plays"] == 1:
            found.append([held["home"], held["error"], q["chances"][FORECAST]["home"]])
    return found


def _put(place, at, until, first: Mapping, asked: Mapping) -> tuple[list[dict], str | None]:
    """What teams do by the end, with every result that was known at the next moment put in."""
    from .application import Application
    from .travel import Clock, clocked
    from .workspace import Scenario

    held = clocked(place, Clock(min(instant(until), place.end), place.records.competition.zone))
    then, force = held.read(held.end).season, {}
    for q in first["asked"]:
        if q["kind"] == "game":
            f = listed(then, q["game"])
            if f is not None and f.result is not None:
                force[q["game"]] = f.result
    wanted = [q for q in first["asked"] if q["kind"] == "season"]
    if not (force and wanted):
        return [], "nothing to put in, or nothing left to ask"
    app = Application([held])
    try:
        scenario = Scenario.of(held.read(at).season, force=force)
        told = yardstick.answers(app.world(app.select({**asked, "scenario": scenario})).future,
                                 wanted)  # fmt: skip
    except (Unsupported, ValueError, KeyError) as why:
        return [], str(why)
    before = first["chances"][FORECAST]
    return [{"id": f"put {q['id'].removeprefix('season ')}", "ask": q["ask"], "games": len(force),
             "chances": {FORECAST: told[q["id"]], "before": before[q["id"]]}}
            for q in wanted], None  # fmt: skip


def _checks(place, held, f, at, first, draws, seed, folder: Path) -> dict[str, str]:
    """What holds at every moment, whatever came: empty where it does, or what is wrong."""
    from .travel import clocked

    found = {"copy": "", "together": "", "day": ""}
    if first["refused"]:
        return found
    less = clocked(pared(place, at, folder / f"{digest(stamp(at))[:12]}.sqlite"),
                   held.records.clock)  # fmt: skip
    projector = Projector(less.records, less.chances, draws=draws, seed=seed, partial=less.partial)
    again = projector.at(at)
    made = None if again.refused else projector.future(again).id
    if made != first["simulations"][FORECAST]:
        found["copy"] = "without what came later the simulation is another: " + (
            again.refused or str(made)
        )
    told = f.together()
    found["together"] = "; ".join(f"{c['what']}: {c['looked']}" for c in told["checks"]
                                  if c["status"] == "does not hold")  # fmt: skip
    chances = {q["game"]: first["chances"][FORECAST][q["id"]] for q in first["asked"]
               if q["kind"] == "game"}  # fmt: skip
    zone = ZoneInfo(held.records.competition.zone)
    days = sorted({listed(f.season, id).starts.astimezone(zone).date() for id in chances})
    said = {g["id"]: g["chance"] for day in days for g in f.day(day)}
    off = [id for id, c in chances.items()
           if any(abs(said[id][w] - p) > TINY for w, p in c.items())]  # fmt: skip
    if off:
        found["day"] = f"{len(off)} games have another chance in their day's view: {off[0]}"
    return found


# What came of it.


def end_of(place):
    """The season when it was over, and who met whom in each round, where that is settled."""
    season, met = place.read(place.end).season, {}
    if season.competition.bracket is not None:
        projector = Projector(place.records, place.provider, draws=64, seed=1,
                              partial=place.partial)  # fmt: skip
        made = projector.at(place.end)
        if not made.refused:
            future = projector.future(made)
            for round in dict.fromkeys(t.round for t in season.competition.bracket.ties):
                told = _met(future, round)
                met[round] = sorted(told) if all(p > 1 - TINY for p in told.values()) else None
    return season, met


def came(kind: str, row: Mapping, end: tuple, after: Mapping):
    """What came of one thing that was asked, or ``void`` or ``open``."""
    season, met = end
    if kind in ("game", "later", "week", "season", "round", "put"):
        return yardstick.came({"kind": "season"} | dict(row), season)
    if kind == "meets":
        held = met.get(row["round"])
        return OPEN if not held else held
    if kind == "next":
        return after["next"][row["id"]]
    if kind in ("record", "place"):
        if any(f.remaining and f.stage == REGULAR for f in season.fixtures):
            return OPEN
        if kind == "record":
            return season.table()[row["team"]].won
        from .travel import table

        held = {x["team"]: x["place"] for x in table(season)}[row["team"]]
        return VOID if held is None else held
    games = [listed(season, id) for id in row.get("games", [row.get("game")])]
    if any(f is None or f.remaining for f in games):
        return OPEN
    if any(f.result is None for f in games):
        return VOID
    if kind in ("sweep", "wins"):
        won = sum(_for(f, row["team"]) == 1 for f in games)
        return won if kind == "wins" else YES if won == len(games) else NO
    (f,) = games
    if kind == "play":
        return "home" if f.result.winner == 1 else "away"
    if kind in ("margin", "total"):
        r = f.result
        return VOID if r.home is None else r.home - r.away if kind == "margin" else r.home + r.away
    happened = came_about(season, row["team"], row["what"])
    if happened == OPEN:
        return OPEN
    if kind == "both":
        return YES if happened == YES and _for(f, row["team"]) == 1 else NO
    return happened


def _for(f, team: str) -> int:
    """1 where a team won a game, -1 where it lost and 0 for a draw."""
    return f.result.winner if team == f.home else -f.result.winner


def asked(record: Mapping, kind: str) -> Sequence[Mapping]:
    """What was asked of a kind at one moment, with what was said to it."""
    return record["after"]["put"] if kind == "put" else record["issued"]["told"].get(kind, ())


def over(kind: str, records: Iterable[Mapping], end: tuple) -> tuple[list[tuple], dict[str, int]]:
    """Everything of a kind that is settled, as the moment, the row, the chances and what came. And
    how many are left out, by the reason."""
    rows, left = [], {OPEN: 0, VOID: 0, "refused": 0, "absent": 0}
    for r in records:
        for row in asked(r, kind):
            way = came(kind, row, end, r["after"])
            if way in (OPEN, VOID):
                left[way] += 1
                continue
            chances = row.get("chances")
            if kind == "given":
                went = _for(listed(end[0], row["game"]), row["team"])
                chances = row["ways"][{1: "won", 0: "drawn", -1: "lost"}[went]]
                if chances is None:  # No season of the simulation had it go that way.
                    left["absent"] += 1
                    continue
            if any(n not in chances for n in (FORECAST, *KINDS[kind].beside)):
                left["refused"] += 1
                continue
            rows.append((r["issued"]["at"], row, chances, way))
    return rows, left


def grade(records: Sequence[Mapping], place, end: tuple | None = None) -> dict:
    """How every kind of prediction did over the moments of one season."""
    end, kinds = end or end_of(place), {}
    records = sorted(records, key=lambda r: r["issued"]["at"])
    for kind, how in KINDS.items():
        rows, left = over(kind, records, end)
        rows = [(at, chances, way) for at, _, chances, way in rows]
        early = len(rows) if how.once and left[OPEN] else 0
        kinds[kind] = yardstick.compared(
            [] if early else rows, (FORECAST, *how.beside), base=how.beside[-1], once=how.once,
            measure=measure(kind),
        ) | {"early": early, **left}  # fmt: skip
        if how.counts:
            kinds[kind]["held"] = _held(rows, (FORECAST, *how.beside))
    findings = benchmark.audit(case(records, place, end))
    return {
        "sport": place.sport, "competition": place.competition,
        "season": place.records.competition.season, "title": place.title,
        "moments": len(records), "kinds": kinds, "rest": rest(records, kinds),
        "refused": {r["issued"]["at"]: r["issued"]["refused"] for r in records
                    if r["issued"]["refused"]},
        "checks": {k: {r["issued"]["at"]: r["checks"][k] for r in records if r["checks"][k]}
                   for k in ("copy", "together", "day")},
        "audit": {"verdict": benchmark.verdict(findings),
                  "findings": [x._asdict() for x in findings]},
        "plays": sum(r["after"].get("missing", 0) for r in records),
        "issued": digest(canonical([r["id"] for r in records])),
    }  # fmt: skip


def _held(rows: Sequence[tuple], names: Iterable[str]) -> dict[str, list[float]] | None:
    """How much of its chances the middle of each spread had, and how often it had what came."""
    if not rows:
        return None
    found = {}
    for n in names:
        middles = [(*between(chances[n]), way) for _, chances, way in rows]
        found[n] = [fsum(p for *_, p, _ in middles) / len(rows),
                    sum(bool(low <= way <= high) for low, high, _, way in middles) / len(rows)]  # fmt: skip
    return found


def rest(records: Sequence[Mapping], kinds: Mapping) -> dict[str, str]:
    """Why nothing is scored of each horizon or kind that nothing is. Empty where there is none.

    A horizon that the engine answers and that nothing here scores or
    names is a gap in this, so it is said as one.
    """
    found, told = {}, {h["key"]: h for r in records for h in r["issued"]["horizons"]}
    for key, h in told.items():
        mine = [k for k, how in KINDS.items() if how.horizon == key]
        if key in ELSEWHERE:
            found[key] = (
                ELSEWHERE[key] if h["status"] != "unavailable" or key == "day" else h["rests"]
            )
        elif h["status"] == "unavailable":
            found[key] = h["rests"]
        elif not mine:
            found[key] = GAP
        for k in mine:
            if not kinds[k]["scored"] and h["status"] != "unavailable":
                said = next((r["issued"]["why"][k] for r in records if k in r["issued"]["why"]), "")
                found[k] = said or ("it is not over" if kinds[k]["early"] or kinds[k][OPEN]
                                    else NOTHING.get(k, "nothing of it was left to ask"))  # fmt: skip
    return found


GAP = "the engine answers it and nothing here scores it"
NOTHING = {
    "margin": "the chances here are of who wins, and say nothing of by how much",
    "total": "the chances here say nothing of how much each side scores",
    **dict.fromkeys(
        ("week", "sweep", "wins"), "nobody has two games between one moment and the next"
    ),
    "season": "no places of a table have a name here",
    **dict.fromkeys(("record", "place"), "there is no table"),
}
"""Why a kind has nothing to ask about in some competitions."""


def case(records: Sequence[Mapping], place, end: tuple) -> benchmark.Case:
    """All of it as ``benchmark.audit`` takes it. The games of one week are one observation, and
    everything that hangs on how a season ended is one."""
    season, rows, spans, sampled = end[0], [], [], []
    known = {x.event_id: x.available_at for s in place.records.sources for x in
             s.ledger.view(s.scope, mode=s.mode).changes(place.end, kind="result")}  # fmt: skip
    whole = f"{season.competition.key} {season.competition.season}"
    for r in records:
        told, at = r["issued"]["told"], instant(r["issued"]["at"])
        used = instant(r["issued"]["used"] or r["issued"]["at"])
        for q in told["game"]:
            way = came("game", q, end, r["after"])
            if way == OPEN:
                continue
            f = listed(season, q["game"])
            for w, p in q["chances"].get(FORECAST, {}).items():
                rows.append(benchmark.Row(
                    f"ends {w}", f.id, f.id, stamp(at), f.sides, p,
                    None if way == VOID else way == w, used, at, f.starts,
                    known.get(f.id, place.end), f.id, f.sides, group=f.id,
                    void="called off" if way == VOID else ""))  # fmt: skip
        begins = min((listed(season, q["game"]).starts for q in told["game"]), default=at)
        for kind in ("season", "round", "both"):
            for q in told.get(kind, ()):
                way = came(kind, q, end, r["after"])
                ask = q.get("ask", q)
                p = q["chances"].get(FORECAST)
                if p is not None and way != OPEN:
                    rows.append(benchmark.Row(
                        f"{kind} {ask['what']}", f"{q['id']} {stamp(at)}", whole, whole,
                        (ask["team"],), p[YES], way == YES, used, at,
                        begins, place.end, f"{q['id']} {stamp(at)}", (ask["team"],),
                        both=tuple(q["parts"]) if kind == "both" else None))  # fmt: skip
        for kind in ("margin", "wins"):
            for q in told.get(kind, ()):
                way = came(kind, q, end, r["after"])
                if way not in (OPEN, VOID):
                    low, high, share = between(q["chances"][FORECAST])
                    spans.append(benchmark.Span(q["id"], stamp(at), low, high, share, way))
        sampled += [benchmark.Sampled(*x) for x in r["issued"]["sampled"]]
    return benchmark.Case("season", tuple(rows), tuple(spans), tuple(sampled))


def between(told: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    """The middle of a spread of chances, and how much of it that holds."""
    return benchmark._middle([v for v, _ in told], [p for _, p in told], SHARE)


# A run: every moment of some seasons, by one version of the code.


_OWN: dict = {}


def _begin(code: str) -> None:
    yardstick._begin(None)
    _OWN["code"] = code


def _moment(recipe, at, until, draws, seed) -> dict:
    """A moment, in a process of its own. What goes wrong is part of what is found.

    The chances of every pairing are worked out once for it and kept while it
    is made, since a copy and what is put in take the same.
    """
    from . import places

    folder = tempfile.TemporaryDirectory()
    places.keep(folder.name)
    try:
        made = moment(yardstick._own(recipe), at, until, draws=draws, seed=seed,
                      folder=Path(folder.name))  # fmt: skip
    except Exception:  # noqa: BLE001 - whatever it is, it is told and the rest goes on.
        return {"at": stamp(at), "failed": traceback.format_exc()}
    finally:
        places.keep(None)
        folder.cleanup()
    if version.code.__wrapped__() != _OWN["code"]:
        return {"at": stamp(at), "failed": CHANGED}
    return made


CHANGED = "the code was changed while this ran, so it is of no one version. Run it again"


def inputs(recipe: Sequence) -> str:
    """What a season is made from: the bytes of its files, or its name if it is made up."""
    from .cache import files

    what, *more = recipe
    if what == "invented":
        return digest(canonical(list(recipe)))
    if what != "nba":
        return digest(canonical([what, files([more[0]]), list(map(str, more[1:]))]))
    year, data, plays = more
    held = [
        p for y in (int(year) - 1, int(year)) for p in sorted(Path(data).glob(f"*-{y}.parquet"))
    ]
    first, last = f"{int(year) - 1}0701", f"{year}0701"
    held += [p for folder in plays for p in sorted(Path(folder).glob("*.gz"))
             if first <= p.name[:8] < last]  # fmt: skip
    return digest(canonical([what, int(year), files(held)]))


def run(
    recipes: Iterable[Sequence], folder: str | Path, *, draws: int = 4_000, seed: int = 42,
    workers: int = 4, most: int | None = None,
    tell: Callable[[str], None] = lambda text: None,
) -> dict:  # fmt: skip
    """Every moment of some seasons by the code as it is now, and what was found.

    What is in the folder already is not made again: it is found by the
    code, the draws, the seed and the files a season is made from. What was
    found before by other code is compared with, where there is any.
    """
    code = version.code.__wrapped__()
    root = Path(folder) / f"{code[:12]}-{draws}-{seed}"
    root.mkdir(parents=True, exist_ok=True)
    found, failed, made = [], [], 0
    with (
        tempfile.TemporaryDirectory() as own,
        ProcessPoolExecutor(max_workers=workers, mp_context=get_context("spawn"),
                            initializer=_begin, initargs=(code,)) as pool,
    ):  # fmt: skip
        for recipe in recipes:
            place = yardstick.opened(recipe, Path(own))
            made_of, edition = inputs(recipe), place.records.competition.season
            name = f"{place.sport}-{place.competition}-{edition}-{made_of[:12]}"
            (root / name).mkdir(exist_ok=True)
            when = yardstick.moments(place)
            if most is not None and most < len(when):
                when = [when[k * len(when) // most] for k in range(most)]
            paths = {stamp(at): root / name / f"{at:%Y-%m-%dT%H%M}.json.gz" for at, _ in when}
            left = [(at, to) for at, to in when if not paths[stamp(at)].exists()]
            if len(left) < len(when) or any((root / name).glob("*.json.gz")):
                # What is there is counted with the rest, so it has to be of this very run.
                taken(
                    place,
                    root / name,
                    made_of,
                    draws=draws,
                    seed=seed,
                    partly=True,
                    check_names=True,
                )
            tell(f"{place.title}: {len(when) - len(left)} of {len(when)} moments were there")
            jobs = pool.map(_moment, [recipe] * len(left), *zip(*left, strict=True),
                            [draws] * len(left), [seed] * len(left)) if left else ()  # fmt: skip
            for n, one in enumerate(jobs, 1):
                if "failed" in one:
                    failed.append({"title": place.title, **one})
                else:
                    write(paths[one["issued"]["at"]], one | {
                        "code": code, "inputs": made_of, "edition": edition})  # fmt: skip
                    made += 1
                tell(f"{place.title}: {n} of {len(left)} made")
            held, end = [read(p) for p in paths.values() if p.exists()], end_of(place)
            told = grade(held, place, end) | {"kept": name, "of": len(when), "asked": list(paths)}
            found.append(told | {"since": since(Path(folder), root, name, held, list(paths), end)})
            _save(root / name / SEASON, found[-1])
    ran = version.running() | {"code": code}
    body = {"code": code, "commit": ran["commit"], "changed": ran["changed"], "draws": draws,
            "seed": seed, "finished": stamp(datetime.now(UTC)), "seasons": found,
            "failed": failed, "made": made}  # fmt: skip
    body["sound"] = sound(body)
    # Seasons of the same code, draws and seed that another run made stay in the report.
    asked = {s["kept"] for s in found}
    others = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(root.glob(f"*/{SEASON}"))
              if p.parent.name not in asked]  # fmt: skip
    _save(root / "report.json", body | {"seasons": found + others})
    return body


SEASON = "season.json"
"""What was found of one season, in the folder with its moments."""


def _save(path: Path, body: Mapping) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    part.replace(path)


NEARNESS = {benchmark.THIN, "calibration", "coverage", "together"}
"""What the audit may find of a forecast that was far from what came, or asked too little. All else
that it finds is wrong whatever came, such as chances that do not add up."""


def sound(body: Mapping) -> bool:
    """Whether everything held that is to hold whatever came. How near a forecast was is not in
    it: a worse score is no fault, and a better one is no proof."""
    return not body["failed"] and all(
        not any(s["checks"].values())
        and GAP not in s["rest"].values()
        and all(x["check"] in NEARNESS for x in s["audit"]["findings"])
        for s in body["seasons"]
    )


def write(path: Path, body: Mapping) -> None:
    """Whole or not at all, so that a run that is stopped leaves nothing half made."""
    part = path.with_suffix(".part")
    text = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    part.write_bytes(gzip.compress(text, mtime=0))
    part.replace(path)


def read(path: Path) -> dict:
    return json.loads(gzip.decompress(path.read_bytes()))


def taken(place, where: str | Path, made_of: str, *, draws: int, seed: int,
          partly: bool = False, check_names: bool = False) -> list[dict]:  # fmt: skip
    """The moments that a run kept of one season, in order, once it is sure that they are that.

    What is due is said by the season itself and never by the files that are there: one file for
    each of its moments. Each has to be of the code its run is named after, of the very files the
    season is made from (``inputs``), of this season, draws and seed, and to hold what was issued,
    to the letter. All that is wrong is told at once, and nothing is left out in silence.
    ``partly`` lets moments be missing. Writers also check names before resuming by path.
    Older records lack a scoring digest. Still check row and label identities on those.
    """
    where, due = Path(where), {stamp(a): stamp(b) for a, b in yardstick.moments(place)}
    edition, own = place.records.competition.season, where.parent.name.split("-")[0]
    held, wrong, codes = {}, [], {}
    for path in sorted(where.glob("*.json.gz")):
        try:
            one = read(path)
            issued = one["issued"]
            at, told, code = issued["at"], issued["told"], str(one["code"])
            of = {"season": (one["edition"], edition), "files": (one["inputs"], made_of),
                  "sport": (issued["sport"], place.sport), "draws": (issued["draws"], draws),
                  "competition": (issued["competition"], place.competition),
                  "seed": (issued["seed"], seed)}  # fmt: skip
            whole = one["id"] == digest(canonical(issued))
            twice = [k for k, qs in told.items() if len({q["id"] for q in qs}) != len(qs)]
            after = one["after"]
            put = after["put"]
            if len({q["id"] for q in put}) != len(put):
                twice.append("put")
            labels = {q["id"] for q in told.get("next", ())}
            if set(after.get("next", {})) != labels:
                wrong.append(f"{path.name} has mismatched next-action labels")
            if "scoring_format" in issued or "scoring_id" in one:
                if issued.get("scoring_format") != 1 or one.get("scoring_id") != _scoring_id(one):
                    wrong.append(f"{path.name} has a changed or missing scoring record")
            if check_names and path.name != f"{instant(at):%Y-%m-%dT%H%M}.json.gz":
                wrong.append(f"{path.name} is the wrong filename for {at}")
        except (OSError, EOFError, ValueError, KeyError, TypeError, AttributeError) as why:
            wrong.append(f"{path.name} cannot be read as a moment ({type(why).__name__}: {why})")
            continue
        wrong += [f"{path.name} is of another {k}: {str(x)[:24]}, and not {str(y)[:24]}"
                  for k, (x, y) in of.items() if x != y]  # fmt: skip
        if not (own and code.startswith(own)):
            wrong.append(f"{path.name} is of the code {code[:12]}, in a run of the code {own}")
        if not whole:
            wrong.append(f"{path.name} does not hold what was issued: its name for it is another")
        if twice:
            wrong.append(f"{path.name} says something twice: {', '.join(twice)}")
        if at not in due:
            wrong.append(f"{path.name} is of {at}, when nothing is due")
        elif issued["until"] != due[at]:
            wrong.append(f"{path.name} is until {issued['until']}, and not {due[at]}")
        if at in held:
            wrong.append(f"{path.name} is of {at}, which is there already")
        held[at] = one
        codes.setdefault(code, path.name)
    if len(codes) > 1:
        wrong.append(f"they are of {len(codes)} versions of the code: "
                     + ", ".join(sorted(c[:12] for c in codes)))  # fmt: skip
    if wrong:
        more = f"; and {len(wrong) - 5} more" if len(wrong) > 5 else ""
        raise ValueError(f"{place.title}: what is kept in {where} is not one whole run. "
                         + "; ".join(wrong[:5]) + more)  # fmt: skip
    gone = sorted(due.keys() - held.keys())
    if not held or (gone and not partly):
        raise ValueError(f"{place.title}: {len(gone)} of {len(due)} moments are missing in "
                         f"{where}{f', the first {gone[0]}' if gone else ''}. Make them with "
                         "replays first")  # fmt: skip
    return [held[at] for at in sorted(held, key=instant)]


def as_kept(place, records: Iterable[Mapping]):
    """The place with the forecast that its kept moments were made with.

    The NBA was forecast with the doubt about each team left out until December 24, 2026, so what
    is kept of a season may be of another forecast than the one it has now. A moment names its own
    where it says what its answers rest on.
    """
    from .places import learned, unsure
    from .story import Doubted

    if place.provider not in (learned, unsure):
        return place
    doubted = any(f"the chances {Doubted.name} gives" in h["rests"]
                  for r in records for h in r["issued"].get("horizons", ()))  # fmt: skip
    return replace(place, provider=unsure if doubted else learned)


# Against what other code said.


def since(
    folder: Path, root: Path, name: str, held: Sequence[Mapping], when: Sequence[str], end: tuple
) -> dict | None:
    """What is no longer as the last run of other code had it, of the same season, draws and seed.

    None where there is no such run. A chance that moved is no fault by
    itself: it says what a change to the code did. Every moment that either
    of the two was asked of is looked at. One that only one of them has is
    told as new or gone, with all that was asked at it, and one that could not
    be made is told too. The scores are told of what both have, asked alike, so
    that they are over the same things.
    """
    runs = []
    for path in folder.glob("*/report.json"):
        body = json.loads(path.read_text(encoding="utf-8"))
        mine = next((s for s in body["seasons"] if _files(s["kept"]) == _files(name)), None)
        if (
            path.parent != root
            and mine
            and path.parent.name.split("-")[1:] == (root.name.split("-")[1:])
        ):
            runs.append((body["finished"], path.parent, body, mine))
    if not runs:
        return None
    _, where, body, mine = max(runs, key=lambda x: (x[0], x[1].name))
    were = {r["issued"]["at"]: r for p in sorted((where / mine["kept"]).glob("*.json.gz"))
            for r in [read(p)]}  # fmt: skip
    # A run says what it was asked of. One of an older version does not, so there it is what it has
    # and what it says had failed.
    failed = {x["at"] for x in body["failed"] if x["title"] == mine["title"]}
    then = mine.get("asked") or sorted({*were, *failed})
    were = {at: r for at, r in were.items() if at in set(then)}
    now = {r["issued"]["at"]: r for r in held}
    kinds, both = {}, {}
    for kind in KINDS:
        here = kinds[kind] = {"same": 0, "moved": 0, "most": 0.0, "new": 0, "gone": 0, "other": 0}
        both[kind] = set()
        for at in sorted({*were, *now}):
            (one, was), (two, is_) = (
                ({}, {}) if at not in x else (_told(x[at], kind), _of(x[at], kind))
                for x in (were, now))  # fmt: skip
            here["new"] += len(is_.keys() - was.keys())
            here["gone"] += len(was.keys() - is_.keys())
            for key in was.keys() & is_.keys():
                if was[key] != is_[key]:
                    here["other"] += 1
                    continue
                both[kind].add((at, key))
                mine_ = [k for k in {*one, *two} if k == key or k.startswith(f"{key} |")]
                by = max((_by(one.get(k, ()), two.get(k, ())) for k in mine_), default=0.0)
                here["moved" if by > 0 else "same"] += 1
                here["most"] = max(here["most"], by)
    return {
        "code": body["code"], "commit": body["commit"], "finished": body["finished"],
        "moments": {
            "both": len(were.keys() & now.keys()),
            "new": sorted(set(when) - set(then)), "gone": sorted(set(then) - set(when)),
            "failed": sorted(set(when) - now.keys()), "had_failed": sorted(set(then) - were.keys()),
        },
        "kinds": kinds, "scores": _scores(both, were, now, end),
    }  # fmt: skip


def _files(kept: str) -> str:
    """The part of the name a season is kept by that stands for the bytes it was made from."""
    return kept.rpartition("-")[2]


def _scores(both: Mapping[str, set], were: Mapping, now: Mapping, end: tuple) -> dict:
    """The forecast's score by two runs, over what both were asked and is settled. Of what hangs on
    the end of a season none is told before it is over."""
    found = {}
    for kind, keys in both.items():
        sides = []
        for records in (were, now):
            rows, left = over(kind, records.values(), end)
            if KINDS[kind].once and left[OPEN]:
                rows = []
            sides.append({(at, row["id"]): measure(kind)(chances[FORECAST], way)
                          for at, row, chances, way in rows if (at, row["id"]) in keys})  # fmt: skip
        if shared := sorted(sides[0].keys() & sides[1].keys()):
            found[kind] = {"rows": len(shared), **{
                w: fsum(x[k] for k in shared) / len(shared)
                for w, x in zip(("was", "is"), sides, strict=True)}}  # fmt: skip
    return found


def _of(record: Mapping, kind: str) -> dict[str, str]:
    """What exactly was asked of a kind at one moment, without anything that was said to it."""
    return {q["id"]: canonical({k: v for k, v in q.items() if k not in SAID})
            for q in asked(record, kind)}  # fmt: skip


SAID = ("chances", "ways", "parts")
"""What of a row is an answer. All else says what was asked."""


def _told(record: Mapping, kind: str) -> dict[str, object]:
    """What the forecast said to each thing of a kind at one moment, way by way where it was told
    of several."""
    rows = asked(record, kind)
    if kind == "given":
        return {f"{q['id']} |{w}": x[FORECAST] for q in rows for w, x in q["ways"].items() if x}
    return {q["id"]: q["chances"][FORECAST] for q in rows if FORECAST in q["chances"]}


def _by(one, two) -> float:
    """How far apart two answers to the same thing are, at the chance that moved furthest."""
    one, two = (dict(x) if isinstance(x, Mapping) else {v: p for v, p in x} for x in (one, two))
    return max((abs(one.get(k, 0.0) - two.get(k, 0.0)) for k in {*one, *two}), default=0.0)


# The words of it.


def words(body: Mapping) -> str:
    """What was found, to read."""
    commit = body["commit"] and body["commit"][:12]
    lines = [f"code {body['code'][:12]}" + (f", from commit {commit}" if commit else "")
             + (" with changes since" if body["changed"] else "")
             + f". {body['draws']:,} seasons at each moment, seed {body['seed']}"]  # fmt: skip
    for s in body["seasons"]:
        lines += ["", f"{s['title']}: {s['moments']} of {s['of']} moments"]
        for kind, k in s["kinds"].items():
            if not k["scored"]:
                continue
            how = KINDS[kind]
            lines.append(f"  {kind:<7} {k['scored']:>6}  {k['scores'][FORECAST]:.4f}  " + "  ".join(
                f"{n} {k['scores'][n]:.4f} ({_gap(k['apart'][n], how)})" for n in how.beside))  # fmt: skip
            if k.get("held"):
                lines.append(" " * 26 + "the middle of its chances: " + "  ".join(
                    f"{n} said {said:.1%}, held {held:.1%}"
                    for n, (said, held) in k["held"].items()))  # fmt: skip
        lines.append("  not scored:")
        lines += [f"    {k}: {why}" for k, why in s["rest"].items()]
        if absent := s["kinds"]["given"]["absent"]:
            lines.append(f"    given: {absent} of them went a way that no simulated season had")
        for at, why in s["refused"].items():
            lines += [f"  refused at {at}: {n}: {text}" for n, text in why.items()]
        for key, at in s["checks"].items():
            lines.append(f"  {CHECKED[key]}: " + (f"holds at all {s['moments']} moments" if not at
                         else f"DOES NOT HOLD at {len(at)}, such as {next(iter(at.items()))}"))  # fmt: skip
        lines.append(f"  the audit: {s['audit']['verdict']}")
        lines += [f"    {x['kind']}, {x['check']}: {x['why']}" for x in s["audit"]["findings"]]
        lines += _moved(s["since"])
    for one in body["failed"]:
        lines += ["", f"FAILED at {one['at']} of {one['title']}:", one["failed"].rstrip()]
    lines += ["", NEVER + ".", "", "Everything that is to hold whatever came did." if body["sound"]
              else "NOT SOUND: see above."]  # fmt: skip
    return "\n".join(lines)


CHECKED = {
    "copy": "a copy without what came later gives the same simulation",
    "together": "the answers hold together as one world",
    "day": "a day's games have the chances that were scored",
}


def _gap(gap: Mapping, how: Kind) -> str:
    by = f"{'nearer' if gap['by'] > 0 else 'further'} by {abs(gap['by']):.4f}"
    if how.once:
        return f"{by}, no error can be given"
    if gap["error"] is None:
        return f"{by}, too few moments for an error"
    return f"{by}, error {gap['error']:.4f}" + ("" if gap["clear"] else ", may be chance")


def _moved(told: Mapping | None) -> list[str]:
    if told is None:
        return ["  no run of other code over the same files to compare with"]
    name, when = (told["commit"] or told["code"])[:12], told["moments"]
    off = {k: x for k, x in told["kinds"].items() if any(x[w] for w in MOVED)}
    same = sum(x["same"] for x in told["kinds"].values())
    apart = {k: v for k, v in when.items() if k != "both" and v}
    lines = [f"  since {name}: {same:,} answers are the same"
             + ("" if off or apart else ", and that is all of them")]  # fmt: skip
    if apart:
        lines.append(f"    NOT THE SAME MOMENTS: {when['both']} are in both. " + ". ".join(
            f"{len(at)} {APART[k]}: {', '.join(x[:16] for x in at[:3])}"
            + (" and more" if len(at) > 3 else "") for k, at in apart.items()))  # fmt: skip
    for k, x in off.items():
        s = told["scores"].get(k)
        said = f". Over the {s['rows']} in both the score was {s['was']:.4f} and is {s['is']:.4f}" if s else ""  # fmt: skip
        lines.append(f"    {k}: {x['moved']} moved, by {x['most']:.4f} at most. {x['new']} are new, "
                     f"{x['gone']} gone and {x['other']} asked otherwise{said}")  # fmt: skip
    return lines


MOVED = ("moved", "new", "gone", "other")
APART = {"new": "new", "gone": "gone", "failed": "could not be made now",
         "had_failed": "could not be made then"}  # fmt: skip


__all__ = [
    "BESIDE", "ELSEWHERE", "KINDS", "Kind", "ahead", "case", "came", "end_of", "follows", "grade",
    "inputs", "inside", "measure", "moment", "pairs", "pared", "ranked", "rest", "run", "since",
    "sound", "split", "stops", "words",
]  # fmt: skip
