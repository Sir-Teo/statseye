"""The NBA season kept up to date on live nights, from what the follower brought in.

The follower (``statseye.engine.follow``) asks the source for each game's
plays and keeps them in a ledger of its own, and keeps the day's list of
games when it begins and when it is done. ``Followed`` asks nobody. It
reads those day lists, brings each game's listing and result into the
service's own ledger dated when the list arrived, and puts on record
which of the source's games is which of the archive's. The plays are
read where the follower put them.

    python -m statseye.engine.follow --ledger F/follow.sqlite --keep F/kept --wait --interval 30
    python -m statseye.engine.season live run S --follower F
    python -m statseye.engine.season live report S --follower F

The archive gives the season as it stood when its files were made, and
the source's lists what has happened since. Where both speak of one game
the source is preferred, since it is the later word.
"""

import json
import statistics
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from ...core import Fact, Scope, canonical, instant, stamp
from ...ledger import Ledger
from .. import follow
from ..future import EventKey, Unsupported
from ..identity import Identity, Ref
from ..rules import BASKETBALL_RULES
from .snapshot import Season
from .timeline import Projector, Records, Source

SOURCE, ARCHIVE = "espn", "archive"
WRITER = "statseye live"
NEAR = timedelta(hours=12)
"""How far a listed start may be from the archive's for the two to be one game."""
RELEASE = timedelta(hours=12)
"""After a game began, when the archive takes its result to have been known."""
_EVER = datetime.max.replace(tzinfo=UTC)
_DONE = timedelta(hours=6)
"""A night's games end before this hour of the next morning."""


@dataclass(frozen=True, slots=True)
class Listed:
    """One game of a day's list, as the source showed it."""

    id: str
    starts: datetime | None
    names: tuple[str | None, str | None]
    """The source's own names for the sides, home first."""
    status: str
    """``scheduled``, ``started``, ``final``, ``postponed`` or ``cancelled``."""
    score: tuple[int, int] | None
    """Home first, where the source has it over."""
    neutral: bool = False

    def schedule(self) -> dict:
        value = {"participants": list(self.names), "status": self.status, "neutral": self.neutral}
        if self.starts is not None:
            value["starts_at"] = stamp(self.starts)
        return value

    def result(self) -> dict | None:
        if self.score is None:
            return None
        return {"score": dict(zip(self.names, self.score, strict=True))}


def listed(body: Mapping) -> list[Listed]:
    """The games a day's list holds, in order of start.

    A game the source has over is final only with both scores. Put off
    or called off, it says so. One that has begun or stopped part-way is
    started, and its plays say where it stands.
    """
    games = []
    for event in body.get("events", ()):
        told = event["status"]["type"]
        competition = event["competitions"][0]
        sides = {side["homeAway"]: side for side in competition["competitors"]}
        names = tuple((sides.get(x) or {}).get("team", {}).get("abbreviation") for x in SIDES)
        score = None
        if told.get("name") == "STATUS_POSTPONED":
            status = "postponed"
        elif told.get("name") == "STATUS_CANCELED":
            status = "cancelled"
        elif told.get("state") == "pre":
            status = "scheduled"
        elif told.get("state") == "post" and told.get("completed"):
            score = tuple(_points((sides.get(x) or {}).get("score")) for x in SIDES)
            status, score = ("final", score) if None not in score else ("started", None)
        else:
            status = "started"
        starts = instant(datetime.fromisoformat(event["date"])) if event.get("date") else None
        games.append(
            Listed(
                str(event["id"]), starts, names, status, score,
                bool(competition.get("neutralSite", False)),
            )
        )  # fmt: skip
    return sorted(games, key=lambda g: (g.starts or _EVER, g.id))


SIDES = ("home", "away")


def _points(value) -> int | None:
    try:
        points = int(str(value))
    except (TypeError, ValueError):
        return None
    return points if points >= 0 and str(points) == str(value).strip() else None


@dataclass(frozen=True, slots=True)
class Unjoined:
    """A game of the source's that is none of the archive's, and why. It is left out."""

    id: str
    day: str | None
    names: tuple[str | None, str | None]
    starts: datetime | None
    why: str

    def to_dict(self) -> dict:
        return {
            "id": self.id, "day": self.day, "names": list(self.names),
            "starts": None if self.starts is None else stamp(self.starts), "why": self.why,
        }  # fmt: skip


class Followed:
    """The day lists the follower kept, brought into a service's own ledger. It asks nobody.

    Each list is brought in at the time it arrived and no sooner, so a
    service run over a recorded night sees what it would have seen. A
    list brings a game's listing, and its result where the source has it
    over. A new revision is written only where what it says has changed,
    so bringing a list in again, after a restart, writes nothing.

    A game of the source's is the archive's game between the same two
    teams, home and away, whose start is within twelve hours of the one
    listed, when there is exactly one such game that no other of the
    source's games already is. The judgment is put in the registry with
    its evidence. A game that is none of the archive's, or that names a
    team nobody knows, is left out and kept in ``unjoined``, since
    adding it would add a game to every team's season.
    """

    name, asks = "the follower's day lists", False

    def __init__(
        self, keep, ledger: Ledger, identity: Identity, archive: Season, scope: Scope,
        *, team: Callable[[str], str | None], stage: Callable,
    ):  # fmt: skip
        self.keep, self.ledger, self.identity = Path(keep), ledger, identity
        self.scope, self.team, self._stage = scope, team, stage
        self.fixtures = [f for f in archive.fixtures if f.starts is not None]
        self.unjoined: dict[str, Unjoined] = {}
        self._held: dict[tuple[str, str], tuple[int, str]] = {}
        for fact in ledger.view(scope).changes(_EVER):
            if fact.source == SOURCE:
                self._held[fact.event_id, fact.kind] = (fact.revision, _said(fact))
        self.joined: dict[str, str] = {}
        """Each of the source's games by the archive's game it is."""
        self._names: set[str] = set()
        reading = identity.at(_EVER)
        for refs in reading.things("event").values():
            ours = [r for r in refs if r.source == SOURCE]
            theirs = [r for r in refs if r.source == ARCHIVE]
            if len(ours) == 1 and len(theirs) == 1:
                self.joined[_event(ours[0])] = _event(theirs[0])
        for refs in reading.things("participant").values():
            self._names |= {r.id for r in refs if r.source == SOURCE}
        self._taken = set(self.joined.values())
        self._seen: set[tuple[str, str]] = set()

    def stage(self, id: str, value) -> tuple[str, bool]:
        """A game's stage and whether it counts, as the archive's game it is has them."""
        if id not in self.joined:
            raise ValueError(f"{SOURCE} {id} is none of the archive's games")
        return self._stage(self.joined[id], value)

    def poll(self, now: datetime) -> int:
        """Bring in each list that had arrived by now and was not brought before."""
        now, brought = instant(now), 0
        lines = [x for x in follow.days(self.keep) if x.get("status") == "kept"]
        for line in sorted(lines, key=lambda x: (x["received"], x["sha256"])):
            received = instant(datetime.fromisoformat(line["received"].replace("Z", "+00:00")))
            if received > now:
                break
            if (line["sha256"], line["received"]) in self._seen:
                continue
            body = json.loads(follow.kept(self.keep, line["sha256"]))
            brought += self._bring(listed(body), received, line)
            self._seen.add((line["sha256"], line["received"]))
        return brought

    def _bring(self, games: list[Listed], received: datetime, line: Mapping) -> int:
        evidence = {"list": line["sha256"], "day": line.get("day")}
        facts, joins = [], []
        for game in games:
            if game.id not in self.joined:
                found = self._join(game, line.get("day"))
                if found is None:
                    continue
                joins.append((game, found))
                self.joined[game.id] = found
                self._taken.add(found)
            for kind, value in (("schedule", game.schedule()), ("result", game.result())):
                if value is None:
                    continue
                revision, said = self._held.get((game.id, kind), (0, None))
                if said == canonical(value):
                    continue
                facts.append(
                    Fact(scope=self.scope, event_id=game.id, source=SOURCE, kind=kind,
                         revision=revision + 1, basis="recorded", received_at=received,
                         value=value)
                )  # fmt: skip
                self._held[game.id, kind] = (revision + 1, canonical(value))
        if joins:
            with self.identity.write(received=received, by=WRITER) as w:
                for game, found in joins:
                    for name in game.names:
                        if name not in self._names:
                            w.same(Ref(SOURCE, "participant", name), self.team(name),
                                   evidence={**evidence, "alias": name})  # fmt: skip
                            self._names.add(name)
                    sides = [self.team(n) for n in game.names]
                    w.same(
                        _ref(self.scope, SOURCE, game.id),
                        _ref(self.scope, ARCHIVE, found),
                        evidence={**evidence, "sides": sides, "starts": stamp(game.starts)},
                        method="the same sides within twelve hours",
                    )
        if facts:
            self.ledger.append(facts, provenance={"writer": WRITER, **evidence})
        return len(facts) + len(joins)

    def _join(self, game: Listed, day: str | None) -> str | None:
        sides = tuple(None if n is None else self.team(n) for n in game.names)
        why = ""
        if None in sides:
            why = f"it names {', '.join(str(n) for n in game.names)}, and not two known teams"
        elif game.starts is None:
            why = "it has no start"
        else:
            near = [
                f.id for f in self.fixtures
                if f.sides == sides and abs(f.starts - game.starts) <= NEAR
                and f.id not in self._taken
            ]  # fmt: skip
            if len(near) == 1:
                self.unjoined.pop(game.id, None)
                return near[0]
            why = (
                "two of the archive's games could be it"
                if near
                else "the archive has no game of these sides, home and away, within twelve hours"
            )
        self.unjoined[game.id] = Unjoined(game.id, day, game.names, game.starts, why)
        return None


def _said(fact: Fact) -> str | None:
    return None if fact.withdrawn else canonical(fact.data)


def _ref(scope: Scope, source: str, id: str) -> Ref:
    return Ref.event(source, EventKey(scope.sport, scope.competition, scope.season, id))


def _event(ref: Ref) -> str:
    return json.loads(ref.id)[-1]


# The service's folder.


@dataclass
class Night:
    """A service's folder made ready: its ledgers, the supply and what makes its projector."""

    folder: Path
    season: Ledger
    names: Ledger
    plays: Ledger
    supply: Followed
    records: Records
    provider: object

    def projector(self, store, *, draws: int, seed: int) -> Projector:
        return Projector(self.records, self.provider, store=store, draws=draws, seed=seed)

    def close(self) -> None:
        for ledger in (self.season, self.names, self.plays):
            ledger.close()


def prepare(folder, follower, *, data, year: int | None = None, provider=None) -> Night:
    """A folder made ready to keep the NBA season of the local archive up to date.

    ``follower`` is the follower's folder, with ``follow.sqlite`` and
    ``kept``. ``year`` is the season by the year it ends in, this one
    if None.
    """
    from . import nba, places
    from .night import _team

    if year is None:
        year = int(follow.nba_season(datetime.now(UTC).strftime("%Y%m%d")))
    return make(
        folder, follower, nba.archive(data, year), team=_team,
        stage=lambda id, value: nba.stage(id), provider=provider or places.learned,
    )  # fmt: skip


def make(folder, follower, archive: Season, *, team, stage, provider) -> Night:
    """The service's own ledger and registry, with the archive's season written in once.

    The follower's ledger is read and never written. ``team`` turns the
    source's name for a side into the archive's team, and ``stage`` reads
    an archive game's stage and whether it counts. The archive is pinned
    by what it held: one that has changed since the folder was made is
    refused, since the season would then rest on two archives.
    """
    folder, follower = Path(folder), Path(follower)
    plays = follower / "follow.sqlite"
    if not plays.is_file():
        raise Unsupported(f"{follower} has no follow.sqlite yet. Start the follower first")
    c = archive.competition
    scope = Scope(c.sport, c.key, c.season)
    pin = {"season": archive.id, "cutoff": stamp(archive.cutoff), "scope": scope.key,
           "registry": c.key}  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    pinned = folder / "archive.json"
    if pinned.is_file() and json.loads(pinned.read_text()) != pin:
        raise Unsupported(
            f"the archive is not the one {folder} was made from. Make another folder for it"
        )
    season, names = Ledger(folder / "season.sqlite"), Ledger(folder / "identity.sqlite")
    identity = Identity(names, c.key)
    if season.watermark == 0:
        _archived(season, identity, archive, scope)
    if not pinned.is_file():
        pinned.write_text(json.dumps(pin, indent=1) + "\n")
    supply = Followed(follower / "kept", season, identity, archive, scope, team=team, stage=stage)
    followed = Ledger(plays)
    sources = [
        Source(season, scope, SOURCE, stage=supply.stage, rules=BASKETBALL_RULES, plays=followed),
        Source(season, scope, ARCHIVE, stage=stage, mode="historical"),
    ]
    records = Records(c, sources, identity=identity)
    return Night(folder, season, names, followed, supply, records, provider)


MOST = 64 * 2**20
"""The most bytes of simulated seasons a live service keeps. Older ones can be made again."""


def service(
    night: Night, *, draws: int = 4_000, seed: int = 42, gap: float = 30.0, most: int = MOST,
    **more,
):  # fmt: skip
    """A service in the folder's ``service`` folder, projecting as the night goes on.

    It asks nobody, so it needs no permit: the follower asks, and a
    person starts it. ``gap`` is the least time between projections.
    A night makes hundreds of projections, so only ``most`` bytes of
    their simulated seasons are kept.
    """
    from .service import Pace, Service

    pace = more.pop("pace", None) or Pace(gap=gap)
    return Service(
        night.folder / "service",
        lambda store: night.projector(store, draws=draws, seed=seed),
        supply=night.supply,
        pace=pace,
        most=most,
        **more,
    )


def text(found: Mapping) -> str:
    """A report as lines to read."""
    lines = []
    for n in found["nights"]:
        games, lists, run = n["games"], n["lists"], n["service"]
        polls = Counter()
        for g in games.values():
            polls.update(g["statuses"])
        ended = sum(g["ended"] for g in games.values())
        lines.append(f"{n['night']}: {len(games)} games followed, {ended} to their end")
        if polls:
            shown = ", ".join(f"{k} {v}" for k, v in sorted(polls.items()))
            fixed = sum(g["corrected"] for g in games.values())
            late = sum(g["corrected after the end"] for g in games.values())
            lines.append(f"  polls: {shown}. Plays corrected: {fixed}, {late} after the end")
        lines.append(f"  day lists: {lists['kept']} kept, {lists['failed']} failed")
        for id, status in lists["put off"].items():
            lines.append(f"  {id} is {status}")
        for id, x in lists["none of the archive's"].items():
            lines.append(f"  {id} ({' at '.join(reversed([str(y) for y in x['names']]))}) "
                         "is none of the archive's games, and was left out")  # fmt: skip
        if run["projections"]:
            took, waited = run["took"] or {}, run["news waited"] or {}
            lines.append(
                f"  projections: {run['projections']}, {run['refused']} refused. Took "
                f"{took.get('median')} s at the median, {took.get('most')} s at most"
            )
            if waited:
                lines.append(
                    f"  news waited {waited['median']} s at the median, {waited['p95']} s at the "
                    f"95th percentile, {waited['most']} s at most; "
                    f"{run['news waited beyond the bound']} beyond the bound"
                )
            if run["flags"]:
                lines.append("  flags: " + ", ".join(f"{k} {v}" for k, v in run["flags"].items()))
            for why, count in run["refusals"].items():
                lines.append(f"  refused {count} times: {why}")
            together = run["games left the live list together"]
            if together:
                shown = ", ".join(f"{k} at once {v} times" for k, v in together.items())
                lines.append(f"  games leaving the live list: {shown}")
        for x in run["incidents"]:
            lines.append(f"  {x['at']}  {x['kind']}  {x['about']}  {x['why']}".rstrip())
    return "\n".join(lines)


def _archived(ledger: Ledger, identity: Identity, archive: Season, scope: Scope) -> None:
    """The archive's fixtures and results, each when the archive takes it to have been known.

    The schedule is taken to be known a day before its first game, and a
    result once the archive's season had it: by its cutoff, or twelve
    hours after the game began where that is sooner.
    """
    said = dict(scope=scope, source=ARCHIVE, basis="estimated", revision=1)
    starts = [f.starts for f in archive.fixtures if f.starts is not None]
    known = min([archive.cutoff, *starts]) - timedelta(days=1)
    facts = []
    for f in archive.fixtures:
        value = {"participants": list(f.sides), "status": "scheduled", "neutral": f.neutral}
        if f.starts is not None:
            value["starts_at"] = stamp(f.starts)
        facts.append(Fact(event_id=f.id, kind="schedule", ready_at=known, value=value, **said))
        if f.result is not None and f.result.home is not None:
            facts.append(
                Fact(event_id=f.id, kind="result", ready_at=min(f.starts + RELEASE, archive.cutoff),
                     value={"score": {f.home: f.result.home, f.away: f.result.away}}, **said)
            )  # fmt: skip
    ledger.append(facts, provenance={"writer": WRITER, "archive": archive.id})
    with identity.write(received=known, by=WRITER) as w:
        for team in archive.competition.ids:
            w.entity("participant", team, form="team")
            w.same(Ref(ARCHIVE, "participant", team), team, evidence={"archive": archive.id})


# What a night came to.


def night_of(at: datetime, zone) -> date:
    """The night a time belongs to: its own day, or the day before until six in the morning."""
    return (instant(at).astimezone(zone) - _DONE).date()


def report(folder, follower) -> dict:
    """What each night came to: how the games were followed and how the service kept up.

    It describes the service and the follower. It grades no projection
    against how the games ended.
    """
    from .night import ZONE
    from .service import incidents, measures
    from .timeline import Store

    folder, kept = Path(folder), Path(follower) / "kept"
    service = folder / "service"
    nights: dict[date, dict] = {}

    def at(n: date) -> dict:
        return nights.setdefault(n, {"games": {}, "lists": [], "measures": [], "incidents": [],
                                     "projections": []})  # fmt: skip

    for line in follow.polls(kept) if (kept / "polls.jsonl").is_file() else ():
        at(night_of(_time(line["asked"]), ZONE))["games"].setdefault(line["event"], []).append(line)
    for line in follow.days(kept):
        at(night_of(_time(line["asked"]), ZONE))["lists"].append(line)
    for line in measures(service):
        at(night_of(_time(line["at"]), ZONE))["measures"].append(line)
    if (service / "incidents.jsonl").is_file():
        for line in incidents(service):
            at(night_of(_time(line["at"]), ZONE))["incidents"].append(line)
    if (service / "projections" / "about.json").is_file():
        for line in Store(service / "projections", reads=True).lines():
            at(night_of(_time(line["record"]["at"]), ZONE))["projections"].append(line["record"])
    unjoined = _unjoined(folder, kept)
    return {
        "folder": str(folder),
        "nights": [_night(n, held, unjoined, kept) for n, held in sorted(nights.items())],
    }


def _unjoined(folder: Path, kept: Path) -> dict[str, dict]:
    """The source's games that are none of the archive's, as the registry has it now."""
    if not (folder / "identity.sqlite").is_file() or not (folder / "archive.json").is_file():
        return {}
    with Ledger(folder / "identity.sqlite") as names:
        registry = json.loads((folder / "archive.json").read_text())["registry"]
        reading = Identity(names, registry).at(_EVER)
        joined = {
            _event(r) for refs in reading.things("event").values() if len(refs) > 1
            for r in refs if r.source == SOURCE
        }  # fmt: skip
    found = {}
    for line in follow.days(kept):
        if line.get("status") != "kept":
            continue
        for game in listed(json.loads(follow.kept(kept, line["sha256"]))):
            if game.id not in joined:
                found[game.id] = {
                    "day": line.get("day"),
                    "names": list(game.names),
                    "starts": None if game.starts is None else stamp(game.starts),
                }
    return found


def _night(n: date, held: dict, unjoined: dict, kept: Path) -> dict:
    games = {id: _game(lines) for id, lines in sorted(held["games"].items())}
    lists = held["lists"]
    shown: dict[str, Listed] = {}
    for line in lists:
        if line.get("status") == "kept":
            for game in listed(json.loads(follow.kept(kept, line["sha256"]))):
                shown[game.id] = game
    put_off = sorted(id for id, g in shown.items() if g.status in ("postponed", "cancelled"))
    return {
        "night": n.isoformat(),
        "games": games,
        "lists": {
            "kept": sum(x.get("status") == "kept" for x in lists),
            "failed": sum(x.get("status") == "failed" for x in lists),
            "put off": {id: shown[id].status for id in put_off},
            "none of the archive's": {id: x for id, x in unjoined.items() if id in shown},
        },
        "service": _service(held["measures"], held["incidents"], held["projections"]),
    }


def _game(lines: list[dict]) -> dict:
    statuses = Counter(x["status"] for x in lines)
    answered = [x for x in lines if "received" in x]
    gaps = [
        (_time(b["received"]) - _time(a["received"])).total_seconds()
        for a, b in zip(answered, answered[1:], strict=False)
    ]
    slow = [(_time(x["received"]) - _time(x["asked"])).total_seconds() for x in answered]
    ended = next((i for i, x in enumerate(lines) if x.get("final")), None)
    after = lines[ended + 1 :] if ended is not None else []
    return {
        "polls": len(lines),
        "statuses": dict(sorted(statuses.items())),
        "first": lines[0]["asked"],
        "last": lines[-1]["asked"],
        "inserted": sum(x.get("inserted", 0) for x in lines),
        "corrected": sum(x.get("corrected", 0) for x in lines),
        "moved": sum(x.get("moved", 0) for x in lines),
        "withdrawn": sum(x.get("withdrawn", 0) for x in lines),
        "corrected after the end": sum(x.get("corrected", 0) for x in after),
        "ended": ended is not None,
        "longest between answers": max(gaps, default=None),
        "slowest answer": max(slow, default=None),
    }


def _service(lines: list[dict], said: list[dict], records: list[dict]) -> dict:
    took = [x["took"] for x in lines]
    waits = [w for x in lines for w, n in x.get("waits", ()) for _ in range(n)]
    late = sum(
        n for x in lines if not x.get("hindered") for w, n in x.get("waits", ()) if w > x["bound"]
    )
    flags = Counter(kind for r in records for kind, *_ in r.get("flags", ()))
    refusals = Counter((r["refused"] or "")[:80] for r in records if r.get("refused"))
    ended, together = [], Counter()
    for before, after in zip(records, records[1:], strict=False):
        gone = sorted(set(before.get("live", {})) - set(after.get("live", {})))
        if gone:
            ended.append(len(gone))
            together[len(gone)] += 1
    return {
        "projections": len(records),
        "measured": len(lines),
        "refused": sum(bool(r.get("refused")) for r in records),
        "took": _spread(took),
        "news waited": _spread(waits),
        "news waited beyond the bound": late,
        "corrections": sum(x.get("corrections", 0) for x in lines),
        "memory": max((x["memory"] for x in lines if x.get("memory") is not None), default=None),
        "flags": dict(sorted(flags.items())),
        "refusals": dict(refusals.most_common()),
        "games left the live list together": dict(sorted(together.items())),
        "incidents": [{k: x[k] for k in ("at", "kind", "about", "why")} for x in said],
    }


def _spread(values: list[float]) -> dict | None:
    if not values:
        return None
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "median": round(statistics.median(ordered), 3),
        "p95": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], 3),
        "most": round(ordered[-1], 3),
    }


def _time(text: str) -> datetime:
    return instant(datetime.fromisoformat(text.replace("Z", "+00:00")))
