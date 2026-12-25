"""Scenarios with names: kept, put together, set side by side, and made again from the record.

A ``Scenario`` says what is to be different about a season and nothing
else. It is data, so it can be written down, sent and compared, and the
same changes have the same ID whatever they are called or however they
were put together.

    work = Workspace.start("work", season, provider)
    work.save("ada wins", force={"game-13": "ada"})
    work.save("cy loses", force={"game-14": "dot"})
    work.combine("both", "ada wins", "cy loses")
    work.compare("ada wins", "both", draws=20_000)    # against the season as it is, and each other
    work.together("ada wins", "cy loses")             # what both do beyond the two one by one
    work.check()                                      # every run on record, made again

Two scenarios that say different things of one game or player are not
put together: every clash is named and nothing is chosen between them.

A scenario is an assumption. What follows from it is what the season's
provider makes of it, and says nothing of how likely the assumption is.
"""

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import combinations
from math import sqrt
from pathlib import Path

from ...core import canonical, digest, identifier, instant, parse_json, stamp
from ..future import Unsupported
from .change import SeasonComparison, replay
from .explore import _round, _targets
from .page import render
from .simulate import SAMPLER
from .snapshot import Fixture, Given, Result, Season

FORMAT = 1
CLOSE = 1e-9
"""How near two answers are to be called the same. A chance is a count over a count."""
MOST = 60
"""The most somebody can be said to be worth, in points or goals a game."""
CLEAR = 3.0
"""Standard errors a change must be from nothing to be called clear."""


class Clash(ValueError):
    """Scenarios that cannot both hold. ``reasons`` names everything they disagree on."""

    def __init__(self, reasons: Iterable[str]):
        self.reasons = tuple(reasons)
        super().__init__("; ".join(self.reasons))


@dataclass(frozen=True)
class Scenario:
    """What is different about a season, as data. Make one with ``Scenario.of``.

    ``force`` holds, for each game, its ``winner`` (None for a draw) or
    its ``home`` and ``away`` scores, and ``rewrite`` where a settled
    result is to be another. ``out`` holds each missing player's ``team``
    and for how many ``games``, None for all that is left, and where it is
    said what their team is ``worth`` less a game without them: more than
    nothing for somebody who is out, less for somebody who is back. The
    provider it is played with has to be told that: see ``chances``.
    """

    force: Mapping[str, Mapping] = field(default_factory=dict)
    out: Mapping[str, Mapping] = field(default_factory=dict)
    move: Mapping[str, str] = field(default_factory=dict)
    cancel: tuple[str, ...] = ()
    withdrawn: tuple[str, ...] = ()

    def __post_init__(self):
        put = lambda name, value: object.__setattr__(self, name, value)  # noqa: E731
        force = {}
        for id, told in sorted(self.force.items()):
            keys = set(told) - {"rewrite"}
            if keys == {"winner"}:
                if told["winner"] is not None:
                    identifier(told["winner"])
            elif keys == {"home", "away"}:
                Result.score(told["home"], told["away"])  # Refuses what is no score.
            else:
                raise ValueError(f"{id}: give a winner, or the home and the away score")
            if type(told.get("rewrite", False)) is not bool:
                raise ValueError(f"{id}: rewrite is true or false")
            kept = {k: told[k] for k in sorted(keys)}
            force[identifier(id)] = {**kept, "rewrite": True} if told.get("rewrite") else kept
        out = {}
        for player, told in sorted(self.out.items()):
            if set(told) - {"worth"} != {"team", "games"}:
                raise ValueError(f"{player}: give a team, and for how many games or None")
            worth = told.get("worth")
            if worth is not None and (
                isinstance(worth, bool)
                or not isinstance(worth, (int, float))
                or not 0 < abs(worth) <= MOST
            ):
                raise ValueError(f"{player}: what somebody is worth a game is a number, not "
                                 f"nothing, and no more than {MOST}")  # fmt: skip
            if told["games"] is not None and (type(told["games"]) is not int or told["games"] < 1):
                raise ValueError(f"{player}: games is a whole number above zero, or None")
            out[identifier(player)] = {
                "team": identifier(told["team"]), "games": told["games"],
                **({} if worth is None else {"worth": float(worth)}),
            }  # fmt: skip
        put("force", force)
        put("out", out)
        put("move", {identifier(k): stamp(v) for k, v in sorted(self.move.items())})
        put("cancel", tuple(sorted({identifier(x) for x in self.cancel})))
        put("withdrawn", tuple(sorted({identifier(x) for x in self.withdrawn})))
        for id in self.cancel:
            for held, what in ((self.force, "put in"), (self.move, "moved")):
                if id in held:
                    raise Clash([f"{id} is both {what} and called off"])

    @classmethod
    def of(
        cls,
        season: Season,
        *,
        force: Mapping | None = None,
        unavailable: Iterable[str] | Mapping[str, str] = (),
        duration_games: int | None = None,
        move: Mapping | None = None,
        cancel: Iterable[str] = (),
        withdrawn: Iterable[str] = (),
        counterfactual: bool = False,
        worth: Mapping[str, float] | None = None,
    ) -> "Scenario":
        """The scenario ``Season.scenario`` would make of the same words, with every name looked up.

        It is tried on the season, so what the season refuses is refused
        here. ``worth`` says what those who are out are worth a game.
        """
        season.scenario(
            force=force, unavailable=unavailable, duration_games=duration_games, move=move,
            cancel=cancel, withdrawn=withdrawn, counterfactual=counterfactual,
        )  # fmt: skip
        put = {}
        for id, way in (force or {}).items():
            if isinstance(way, Result):
                if way.how:
                    raise Unsupported(f"{id}: a game one side could not go on with is not kept")
                if way.home is None:
                    f = season.fixture(id)
                    told = {"winner": {1: f.home, -1: f.away, 0: None}[way.winner]}
                elif (way.home > way.away) - (way.home < way.away) != way.winner:
                    raise Unsupported(f"{id}: a level score with a winner is not kept")
                else:
                    told = {"home": way.home, "away": way.away}
            else:
                told = {"winner": None if way is None else season.competition.team(way).id}
            settled = season.fixture(id).status == "settled"
            put[id] = {**told, "rewrite": True} if settled else told
        if isinstance(unavailable, Mapping):
            who = {p: season.competition.team(t).id for p, t in unavailable.items()}
        else:
            who = {p: next(t for t, r in season.rosters.items() if p in r) for p in unavailable}
        worth = dict(worth or {})
        if extra := sorted(set(worth) - set(who)):
            raise ValueError(f"{', '.join(extra)} is worth something and not out")
        return cls(
            force=put,
            out={
                p: {
                    "team": t,
                    "games": duration_games,
                    **({"worth": worth[p]} if p in worth else {}),
                }
                for p, t in who.items()
            },
            move=dict(move or {}),
            cancel=tuple(cancel),
            withdrawn=tuple(season.competition.team(t).id for t in withdrawn),
        )

    @property
    def id(self) -> str:
        """Names what is changed. Not what it is called, and not the season it is put into."""
        return digest(canonical({"format": FORMAT, **self.to_dict()}))

    def __bool__(self) -> bool:
        return any((self.force, self.out, self.move, self.cancel, self.withdrawn))

    def clashes(self, other: "Scenario") -> tuple[str, ...]:
        """Everything the two disagree on, each in a sentence."""
        found = []
        for id in sorted(self.force.keys() & other.force.keys()):
            if self.force[id] != other.force[id]:
                found.append(f"{id} ends {_ends(self.force[id])} in one and "
                             f"{_ends(other.force[id])} in another")  # fmt: skip
        for player in sorted(self.out.keys() & other.out.keys()):
            if self.out[player] != other.out[player]:
                found.append(f"{player} is {_long(self.out[player])} in one and "
                             f"{_long(other.out[player])} in another")  # fmt: skip
        for id in sorted(self.move.keys() & other.move.keys()):
            if self.move[id] != other.move[id]:
                found.append(f"{id} is moved to two dates")
        for one, two in ((self, other), (other, self)):
            for id in one.cancel:
                if id in two.force:
                    found.append(f"{id} is called off in one and put in by another")
                if id in two.move:
                    found.append(f"{id} is called off in one and moved by another")
        return tuple(sorted(found))

    def combined(self, *others: "Scenario") -> "Scenario":
        """All of them at once, in no order. Refused with every clash where they disagree."""
        every = (self, *others)
        reasons = {r for one, two in combinations(every, 2) for r in one.clashes(two)}
        if reasons:
            raise Clash(sorted(reasons))
        merged = lambda name: {k: v for s in every for k, v in getattr(s, name).items()}  # noqa: E731
        return Scenario(
            force=merged("force"),
            out=merged("out"),
            move=merged("move"),
            cancel=tuple(x for s in every for x in s.cancel),
            withdrawn=tuple(x for s in every for x in s.withdrawn),
        )

    def apply(self, season: Season) -> Season:
        """The season with this put in. The same season and scenario give the same ID."""
        if not self:
            return season
        for id, told in self.force.items():
            # Said of a game to come. Once it is over, putting it in would rewrite history.
            if season.fixture(id).status == "settled" and not told.get("rewrite"):
                raise Unsupported(
                    f"{id} has been played since. The scenario was of a game still to come"
                )
        if self.force or self.move or self.cancel or self.withdrawn:
            season = season.scenario(
                force={id: _result(season.fixture(id), told) for id, told in self.force.items()},
                move=self.move,
                cancel=self.cancel,
                withdrawn=self.withdrawn,
                counterfactual=any(told.get("rewrite") for told in self.force.values()),
            )
        for player, told in self.out.items():
            season = season.scenario(
                unavailable={player: told["team"]}, duration_games=told["games"]
            )
        return season

    def chances(self, provider):
        """Who gives the chances of this: the same provider, told what those who are out are
        worth where that was said."""
        worth = {p: told["worth"] for p, told in self.out.items() if "worth" in told}
        return provider.without(worth) if worth else provider

    def alone(self) -> tuple[tuple[str, str, "Scenario"], ...]:
        """Each change as a scenario of its own, with its kind and what it is of, in the order
        ``says`` tells them in."""
        one = lambda **put: type(self)(**put)  # noqa: E731
        return (
            *(("force", id, one(force={id: told})) for id, told in self.force.items()),
            *(("move", id, one(move={id: at})) for id, at in self.move.items()),
            *(("cancel", id, one(cancel=(id,))) for id in self.cancel),
            *(("withdrawn", t, one(withdrawn=(t,))) for t in self.withdrawn),
            *(("out", p, one(out={p: told})) for p, told in self.out.items()),
        )

    def problems(self, season: Season) -> tuple[str, ...]:
        """Why this cannot be put into a season, such as a later one. Nothing if it can."""
        try:
            self.apply(season)
        except (Unsupported, ValueError, KeyError) as why:
            return (str(why.args[0] if isinstance(why, KeyError) else why),)
        return ()

    def says(self, season: Season, names: Mapping[str, str] | None = None) -> tuple[str, ...]:
        """Each change in a sentence, with the season's own names but where ``names`` has another,
        as it has for players."""
        names = names or {}
        name = lambda t: names.get(t) or season.competition.team(t).name or t  # noqa: E731

        def game(id):
            f = season.fixture(id)
            date = f" on {season.day(f)}" if f.starts else ""
            return f"{name(f.away)} at {name(f.home)}{date}"

        found = []
        for id, told in self.force.items():
            if "home" in told:
                how = f"ends {told['away']}–{told['home']}"
            else:
                how = "is drawn" if told["winner"] is None else f"goes to {name(told['winner'])}"
            again = ", against what happened" if told.get("rewrite") else ""
            found.append(f"{game(id)} {how}{again}")
        found += [f"{game(id)} is moved to {at[:10]}" for id, at in self.move.items()]
        found += [f"{game(id)} is called off" for id in self.cancel]
        found += [f"{name(t)} is withdrawn" for t in self.withdrawn]
        found += [f"{names.get(p, p)} of {name(t['team'])} is {_long(t)}"
                  for p, t in self.out.items()]  # fmt: skip
        return tuple(found)

    def to_dict(self) -> dict:
        body = {
            "force": {k: dict(v) for k, v in self.force.items()},
            "out": {k: dict(v) for k, v in self.out.items()},
            "move": dict(self.move),
            "cancel": list(self.cancel),
            "withdrawn": list(self.withdrawn),
        }
        return {k: v for k, v in body.items() if v}

    @classmethod
    def from_dict(cls, body: Mapping) -> "Scenario":
        extra = set(body) - {"force", "out", "move", "cancel", "withdrawn"}
        if extra:
            raise ValueError(f"a scenario has no {', '.join(sorted(extra))}")
        return cls(**{k: tuple(v) if isinstance(v, list) else v for k, v in body.items()})


def _ends(told: Mapping) -> str:
    if "home" in told:
        return f"{told['home']}–{told['away']} from the home side"
    return "level" if told["winner"] is None else f"with {told['winner']} winning"


def _long(told: Mapping) -> str:
    worth, n = told.get("worth"), told["games"]
    how = "back" if worth is not None and worth < 0 else "out"
    long = "for all that is left" if n is None else f"for {n} {'game' if n == 1 else 'games'}"
    return f"{how} {long}" + ("" if worth is None else f", taken to be worth {abs(worth):g} a game")


def _result(fixture: Fixture, told: Mapping) -> Result:
    if "home" in told:
        return Result.score(told["home"], told["away"])
    if told["winner"] is None:
        return Result(0)
    if told["winner"] not in fixture.sides:
        raise ValueError(f"{told['winner']} does not play in {fixture.id}")
    return Result(1 if told["winner"] == fixture.home else -1)


def restore(record: Mapping, competition) -> Season:
    """A season from ``Season.to_dict``, with its rules given. Refused unless it is that season.

    Rules are code and are not read from a file. What was saved names
    the rules it was read under, and others are refused.
    """
    said = record["competition"]
    if canonical(competition.to_dict()) != canonical(said):
        raise ValueError("these are not the rules the season was saved under")
    fixtures = []
    for f in record["fixtures"]:
        f = dict(f)
        result = f.pop("result")
        starts = f.pop("starts")
        fixtures.append(
            Fixture(
                **{**f, "sources": tuple(f["sources"]), "notes": tuple(f["notes"])},
                result=None if result is None else Result(**result),
                starts=None if starts is None else instant(starts),
            )
        )
    season = Season(
        competition, instant(record["cutoff"]), tuple(fixtures), origin=record["origin"],
        rosters=record["rosters"], changes=tuple(record["changes"]),
        given=tuple(Given(g["team"], g["points"], g["known_at"] and instant(g["known_at"]))
                    for g in record.get("given", ())),
    )  # fmt: skip
    if season.id != record["snapshot_id"]:
        raise ValueError("the season on record is not the one it was saved as")
    return season


@dataclass(frozen=True)
class Check:
    """One run made again. ``reasons`` says what came out differently, if anything did."""

    run: str
    names: tuple[str, ...]
    reasons: tuple[str, ...] = ()

    @property
    def same(self) -> bool:
        return not self.reasons


class Workspace:
    """A folder of scenarios of one season, and of what came of them.

    ``about.json`` holds the season itself and which provider it was
    played with. ``scenarios`` has one file for each name, and ``runs``
    one for each answer, named by what is in it.
    """

    def __init__(self, folder: str | Path, season: Season, provider, about: Mapping):
        self.folder, self.season, self.provider, self.about = Path(folder), season, provider, about
        self._made: dict = {}

    # Opening one.

    @classmethod
    def start(
        cls, folder: str | Path, season: Season, provider=None, *, recipe: Mapping | None = None
    ) -> "Workspace":
        """A new workspace in a folder that holds none. ``recipe`` is how to find its data again."""
        folder, provider = Path(folder), season.provider if provider is None else provider
        if provider is None:
            raise Unsupported("say where the chances of each game come from: pass a provider")
        if (folder / "about.json").exists():
            raise ValueError(f"{folder} already holds a workspace")
        about = {
            "format": FORMAT,
            "season": season.to_dict(),
            "provider": provider.to_dict(),
            "provider_id": provider.id,
            "recipe": dict(recipe or {}),
        }
        about = parse_json(canonical(about))
        for name in ("scenarios", "runs"):
            (folder / name).mkdir(parents=True, exist_ok=True)
        _write(folder / "about.json", about)
        return cls(folder, season, provider, about)

    @classmethod
    def open(cls, folder: str | Path, competition, provider) -> "Workspace":
        """One that is there, with its season as it was saved. The rules and provider must be its own."""
        about = cls.look(folder)
        if provider is None or provider.id != about["provider_id"]:
            raise ValueError("this is not the provider the workspace was started with")
        season = restore(about["season"], competition)
        return cls(folder, season, provider, about)

    @staticmethod
    def look(folder: str | Path) -> dict:
        """What a workspace says of itself, before it is opened."""
        path = Path(folder) / "about.json"
        if not path.is_file():
            raise FileNotFoundError(f"{folder} holds no workspace")
        about = parse_json(path.read_text(encoding="utf-8"))
        if about.get("format") != FORMAT:
            raise ValueError(f"{path} is of format {about.get('format')}, and this reads {FORMAT}")
        return about

    # Scenarios.

    def _at(self, name: str) -> Path:
        return self.folder / "scenarios" / f"{_slug(name)}.json"

    @property
    def names(self) -> tuple[str, ...]:
        """Every scenario kept, by name."""
        files = sorted((self.folder / "scenarios").glob("*.json"))
        return tuple(sorted(parse_json(f.read_text(encoding="utf-8"))["name"] for f in files))

    def save(
        self, name: str, scenario: Scenario | None = None, *, note: str = "",
        replaced: bool = False, **changes,
    ) -> Scenario:  # fmt: skip
        """Keep a scenario under a name. Saying the same again does nothing.

        A name that holds something else is not given to another unless
        ``replaced`` says so. Runs of the old one stay as they were.
        """
        if (scenario is None) == (not changes):
            raise ValueError("give a scenario, or say what to change")
        scenario = Scenario.of(self.season, **changes) if scenario is None else scenario
        if not scenario:
            raise ValueError("say what to change")
        scenario.apply(self.season)
        path = self._at(name)
        if path.exists():
            held = parse_json(path.read_text(encoding="utf-8"))
            if held["name"] != name:
                raise ValueError(f"{name!r} is kept as {path.name}, which {held['name']!r} has")
            if held["id"] == scenario.id and held["note"] == note:
                return scenario
            if held["id"] != scenario.id and not replaced:
                raise ValueError(f"{name!r} is something else already. replaced=True changes it")
        _write(path, {"format": FORMAT, "name": name, "note": note, "id": scenario.id,
                      "changes": scenario.to_dict()})  # fmt: skip
        return scenario

    def record(self, name: str) -> dict:
        path = self._at(name)
        if not path.is_file():
            kept = ", ".join(self.names) or "none yet"
            raise KeyError(f"no scenario {name!r} here. Kept: {kept}")
        held = parse_json(path.read_text(encoding="utf-8"))
        if Scenario.from_dict(held["changes"]).id != held["id"]:
            raise ValueError(f"{path} is not what was written")
        return held

    def scenario(self, name: str) -> Scenario:
        return Scenario.from_dict(self.record(name)["changes"])

    def drop(self, name: str) -> None:
        """Forget a name. What was run of it stays on record."""
        self.record(name)
        self._at(name).unlink()

    def combine(self, name: str, *names: str, note: str = "", replaced: bool = False) -> Scenario:
        """Several scenarios at once under a new name, or a ``Clash`` that names every quarrel."""
        if len(set(names)) < 2:
            raise ValueError("name two scenarios or more")
        first, *rest = (self.scenario(n) for n in names)
        note = note or "Together: " + ", ".join(names)
        return self.save(name, first.combined(*rest), note=note, replaced=replaced)

    # Playing them.

    def future(self, scenario: Scenario | None = None, *, draws: int = 20_000, seed: int = 42,
               live: Mapping | None = None, play: Iterable[str] = (), partial: bool = False):  # fmt: skip
        """The season played out with a scenario put in, or as it is. Made once and kept in memory."""
        how = _how(draws, seed, live, play, partial)
        return self._played(scenario or Scenario(), how)

    def _played(self, scenario: Scenario, how: Mapping):
        at = scenario.id, canonical(how)
        if at not in self._made:
            base = (Scenario().id, at[1])
            if base not in self._made:
                self._made[base] = self.season.simulate(
                    how["draws"], seed=how["seed"], provider=self.provider,
                    live=how["live"], play=how["play"], partial=how["partial"],
                )  # fmt: skip
            if scenario:
                before = self._made[base]
                self._made[at] = replay(before, scenario.apply(self.season),
                                        provider=scenario.chances(before.plan.provider))  # fmt: skip
        return self._made[at]

    def run(self, name: str, *, draws: int = 20_000, seed: int = 42, live: Mapping | None = None,
            play: Iterable[str] = (), partial: bool = False) -> dict:  # fmt: skip
        """Play a scenario beside the season as it is, and put what came of it on record."""
        scenario = self.scenario(name)
        body = self._answer(scenario, _how(draws, seed, live, play, partial))
        body = {**body, "run_id": digest(canonical(body))}
        path = self.folder / "runs" / f"{body['run_id'][:24]}.json"
        if not path.exists():
            _write(path, body)
        return body

    def _answer(self, scenario: Scenario, how: Mapping) -> dict:
        before, after = (self._played(s, how) for s in (Scenario(), scenario))
        body = {
            "format": FORMAT,
            "season": self.season.id,
            "provider_id": self.provider.id,
            "sampler": SAMPLER,
            "how": dict(how),
            "scenario": {"id": scenario.id, "changes": scenario.to_dict()},
            "before": before.id,
            "after": after.id,
            "assumptions": list(after.plan.assumptions),
            "teams": _changes(SeasonComparison(before, after)),
        }
        return parse_json(canonical(body))

    def runs(self) -> tuple[dict, ...]:
        """Every run on record. One that is not what was written is refused."""
        found = []
        for path in sorted((self.folder / "runs").glob("*.json")):
            body = parse_json(path.read_text(encoding="utf-8"))
            said = {k: v for k, v in body.items() if k != "run_id"}
            if digest(canonical(said)) != body.get("run_id"):
                raise ValueError(f"{path} is not what was written")
            found.append(body)
        return tuple(found)

    def check(self) -> tuple[Check, ...]:
        """Make every run on record again, from what the record says and nothing held in memory."""
        fresh = Workspace(self.folder, self.season, self.provider, self.about)
        called = {self.record(n)["id"]: n for n in self.names}
        found = []
        for body in self.runs():
            scenario, reasons = Scenario.from_dict(body["scenario"]["changes"]), []
            for key, now in (("season", self.season.id), ("provider_id", self.provider.id),
                             ("sampler", SAMPLER)):  # fmt: skip
                if body[key] != now:
                    reasons.append(f"its {key.removesuffix('_id')} is another")
            if not reasons:
                again = fresh._answer(scenario, body["how"])
                reasons = [f"its {k} has another ID" for k in ("before", "after")
                           if again[k] != body[k]]  # fmt: skip
                if not _same(again["teams"], body["teams"]):
                    reasons.append("its answers are others")
            name = called.get(scenario.id)
            found.append(Check(body["run_id"], (name,) if name else (), tuple(reasons)))
        return tuple(found)

    # Setting them side by side.

    def compare(self, *names: str, **how) -> dict:
        """Scenarios against the season as it is and against each other, all with the same luck.

        Every difference has an error of its own, from the two sides season
        by season. The more scenarios and teams are looked through, the
        likelier that one stands out by luck.
        """
        names = names or self.names
        if not names:
            raise ValueError("no scenario is kept here yet")
        if len(set(names)) != len(names):
            raise ValueError("name each scenario once")
        held = {name: self.scenario(name) for name in names}
        base = self.future(**how)
        futures = {name: self.future(s, **how) for name, s in held.items()}
        teams = {}
        for team in base.competition.ids:
            for what, ask in _asked(base, team).items():
                value = _value(base, ask)
                teams.setdefault(team, {})[what] = {
                    "now": value,
                    "then": {n: _set(SeasonComparison(base, f), ask) for n, f in futures.items()},
                    "between": [
                        {"first": a, "second": b,
                         **_set(SeasonComparison(futures[a], futures[b]), ask)}
                        for a, b in combinations(names, 2)
                    ],
                }  # fmt: skip
        first = next(iter(futures.values()))
        body = {
            "kind": "conditional on each scenario",
            "season": self.season.id,
            "provider_id": self.provider.id,
            "draws": first.draws,
            "seed": first.seed,
            "before": base.id,
            "scenarios": {
                n: {"id": s.id, "note": self.record(n)["note"], "after": futures[n].id,
                    "says": list(s.says(self.season)),
                    "assumptions": list(futures[n].plan.assumptions)}
                for n, s in held.items()
            },
            "teams": teams,
        }  # fmt: skip
        return {"id": digest(canonical(body)), **body}

    def together(self, *names: str, **how) -> dict:
        """What several scenarios do at once beyond the sum of what each does alone.

        Nothing left over means they add up. Something left over means one
        of them matters more, or less, because of the others.
        """
        if len(set(names)) != len(names) or len(names) < 2:
            raise ValueError("name two scenarios or more, each once")
        held = [self.scenario(n) for n in names]
        base = self.future(**how)
        alone = [self.future(s, **how) for s in held]
        both = self.future(held[0].combined(*held[1:]), **how)
        teams = {}
        for team in base.competition.ids:
            for what, ask in _asked(base, team).items():
                told = beyond(base, alone, both, ask)
                if told is not None:
                    told["alone"] = dict(zip(names, told["alone"], strict=True))
                    teams.setdefault(team, {})[what] = told
        return {"names": list(names), "after": both.id, "teams": teams}

    def carry(self, season: Season) -> dict[str, tuple[str, ...]]:
        """Which scenarios still make sense in another season, such as a later one, and why not."""
        return {name: self.scenario(name).problems(season) for name in self.names}

    # One document.

    def gather(self, *names: str, focus: str | None = None, title="Scenarios side by side", **how):
        """Everything the page shows, as plain data."""
        rules = self.season.competition
        body = self.compare(*names, **how)
        del body["id"]
        body |= {
            "format": FORMAT,
            "title": title,
            "note": self.about["recipe"].get("note", ""),
            "cutoff": stamp(self.season.cutoff),
            "zone": rules.zone,
            "names": {t.id: t.name or t.id for t in rules.teams},
            "focus": rules.team(focus).id if focus else rules.ids[0],
        }
        body = parse_json(json.dumps(_round(body)))
        return {"id": digest(canonical(body)), **body}


def save(body: Mapping, folder: str | Path) -> dict[str, Path]:
    """The document and its page in a folder. Neither needs a network."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = {name: folder / name for name in ("scenarios.json", "scenarios.html")}
    text = json.dumps(body, separators=(",", ":"), sort_keys=True, allow_nan=False)
    made["scenarios.json"].write_text(text + "\n", encoding="utf-8")
    made["scenarios.html"].write_text(render(body, "workspace.html"), encoding="utf-8")
    return made


def _how(draws, seed, live, play, partial) -> dict:
    """How a season is played, as plain data that can be read back and played again."""
    laws = {}
    for id, value in sorted((live or {}).items()):
        if not isinstance(value, (int, float, list, tuple)):
            raise Unsupported(f"{id}: give the home side's chance, or a win, a draw and a loss")
        laws[id] = [float(v) for v in value] if isinstance(value, (list, tuple)) else float(value)
    if type(draws) is not int or type(seed) is not int or draws < 1:
        raise ValueError("draws and seed are whole numbers, and draws is above zero")
    return {"draws": draws, "seed": seed, "live": laws, "play": sorted(play), "partial": partial}


def _asked(future, team: str) -> dict:
    """What is asked of every team: where it may end up, and how many it wins."""
    held = future.team(team)
    asked = dict(_targets(future, held))
    if future.competition.ranking is not None:
        asked["wins"] = held.wins
    return asked


def _value(future, ask) -> float | None:
    from ..query import Event

    try:
        if isinstance(ask, Event):
            return future.estimate(ask).probability
        return future.mean(ask).value
    except Unsupported:
        return None  # A tie leaves it open in every season.


def _set(pair: SeasonComparison, ask) -> dict:
    from ..query import Event

    try:
        told = pair.probability(ask) if isinstance(ask, Event) else pair.mean(ask)
    except Unsupported as why:
        return {"value": None, "change": None, "error": None, "clear": False, "why": str(why)}
    _, after, delta, error, *_ = told
    return {"value": after, "change": delta, "error": error, "clear": _clear(delta, error)}


def beyond(base, alone: Iterable, both, ask) -> dict | None:
    """How far several changes move something, each alone and all at once, and what they do at once
    beyond the sum, with its own error. None where one of the seasons does not say."""
    alone = list(alone)
    now, sole, all_ = _value(base, ask), [_value(f, ask) for f in alone], _value(both, ask)
    if None in (now, all_, *sole):
        return None
    whole, parts = all_ - now, [v - now for v in sole]
    pulls = both._pulls(ask) - base._pulls(ask)
    for f in alone:
        pulls = pulls - (f._pulls(ask) - base._pulls(ask))
    error, left = sqrt(float((pulls**2).sum())), whole - sum(parts)
    return {"now": now, "together": whole, "alone": parts, "beyond": left, "error": error,
            "clear": _clear(left, error)}  # fmt: skip


def _clear(change: float, error: float) -> bool:
    return abs(change) > CLEAR * error + 1e-12


def _changes(pair: SeasonComparison) -> dict:
    found = {}
    for team in pair.before.competition.ids:
        for what, ask in _asked(pair.before, team).items():
            found.setdefault(team, {})[what] = {"now": _value(pair.before, ask), **_set(pair, ask)}
    return found


def _same(one, two) -> bool:
    """Whether two records agree, with numbers as near as rounding leaves them."""
    if isinstance(one, Mapping) and isinstance(two, Mapping):
        return one.keys() == two.keys() and all(_same(one[k], two[k]) for k in one)
    if type(one) in (int, float) and type(two) in (int, float):
        return abs(one - two) <= CLOSE
    return one == two


def _slug(name: str) -> str:
    """A file name for a scenario's name, the same on every system."""
    identifier(name)
    kept = "".join(c if c.isascii() and c.isalnum() else "-" for c in name.lower())
    slug = "-".join(x for x in kept.split("-") if x)[:60]
    if not slug:
        raise ValueError(f"{name!r} has no letter or figure in it")
    return slug


def _write(path: Path, body) -> None:
    temporary = path.with_suffix(".part")
    text = json.dumps(body, indent=1, sort_keys=True, allow_nan=False, ensure_ascii=False)
    temporary.write_text(text + "\n", encoding="utf-8")
    os.replace(temporary, path)


__all__ = ["Check", "Clash", "Scenario", "Workspace", "restore", "save"]
