"""Who and what the records are about, as it was known at any time.

A source has its own name for a player, a team, a competition or a game.
This module keeps those names as they came. Separately it keeps the
judgments that two names, or a name and an entity, are one thing, each
with its evidence and a confidence.

A registry is a set of statements, each with the time it was received.
None replaces another. A reading is worked out from the statements
received by its cutoff alone: for each thing said, the one received
last. So the order statements were stored in changes nothing, a
statement stored late with an early receipt time never hides what was
received after it, and a judgment made tomorrow leaves a reading at
yesterday's cutoff as it was.

Everything is stored as facts in a ledger, under a scope of its own. Use
a ledger that holds nothing else.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import cached_property
from numbers import Real

from ..core import Fact, Scope, canonical, digest, identifier, instant, stamp
from ..ledger import Ledger, Receipt
from .analytics import History, Summary
from .future import EventKey

KINDS = ("participant", "competition", "event")
SIDES = ("home", "away")
WRITER = "statseye-identity-v1"
OWN = "identity"
"""The source of the registry's own judgments, as against what a provider said."""
RECORD = "identity.record"
ENTITY = "identity.entity"
SAME = "identity.same"
MEMBERSHIP = "identity.membership"
APPEARANCE = "identity.appearance"
FOREVER = datetime(9999, 12, 31, tzinfo=UTC)
LONGEST = 64
"""The most characters an entity's ID may have."""


@dataclass(frozen=True, slots=True, order=True)
class Ref:
    """A source's own name for something: the source, the kind of thing and its ID there."""

    source: str
    kind: str
    id: str

    def __post_init__(self):
        identifier(self.source)
        if self.kind not in KINDS:
            raise ValueError(f"a source names a {', a '.join(KINDS[:-1])} or an {KINDS[-1]}")
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("a source's ID is a string that is not empty")

    @property
    def key(self) -> str:
        """The name it is stored under. It tells a reference from an entity's ID."""
        return "ref-" + digest(canonical([self.source, self.kind, self.id]))[:40]

    @classmethod
    def event(cls, source: str, key: EventKey) -> Ref:
        """A source's game, by the key the engine reads it under."""
        return cls(source, "event", canonical(list(EventKey(*key))))

    def __str__(self):
        return f"{self.source} {self.kind} {self.id}"


@dataclass(frozen=True, slots=True)
class Entity:
    """One participant, competition or event, whatever any source calls it."""

    id: str
    kind: str
    form: str | None
    """What sort of participant or competition: a person, a team, a league, a tournament."""
    label: str | None
    attributes: Mapping


@dataclass(frozen=True, slots=True)
class Name:
    """What a source called something, and since when the registry had been told."""

    text: str
    ref: Ref
    since: datetime


@dataclass(frozen=True, slots=True)
class Membership:
    """A participant belonging to a team between two times, as some source said."""

    participant: str
    team: str
    start: datetime
    end: datetime | None
    role: str | None
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Appearance:
    """A participant taking part in an event."""

    event: str
    participant: str
    side: str | None
    team: str | None
    role: str | None
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Step:
    """One version of a judgment about two things: when it was received and what it said."""

    at: datetime
    first: Ref | str
    second: Ref | str
    same: bool
    """True that they are one thing. False takes an earlier judgment back."""
    confidence: float
    method: str
    by: str
    evidence: Mapping


@dataclass(frozen=True, slots=True)
class Disagreement:
    """Games that stand for one event and give it different final scores."""

    event: str
    finals: Mapping[Ref, tuple[int, int]]
    """Each game's final score. One listed the other way round is turned to the first's sides."""
    facing: Mapping[Ref, str]
    """How each game lists its sides against the first: ``same``, ``reversed`` or ``unknown``.

    Where it is unknown the scores are compared as a pair in either order."""


@dataclass(frozen=True, slots=True)
class Record:
    """One participant's results over a set of games, as a side of them."""

    participant: str
    games: int
    won: int
    drew: int
    lost: int
    no_result: int
    """Games that ended early with no winner."""
    scored: int
    conceded: int
    """Points in the games that ran their course."""

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}


def _pointer(thing) -> list:
    """How a statement refers to something: a source's name or an entity."""
    if isinstance(thing, Ref):
        return ["ref", thing.source, thing.kind, thing.id]
    return ["entity", identifier(thing)]


def _thing(pointer):
    return Ref(*pointer[1:]) if pointer[0] == "ref" else pointer[1]


def _key(thing) -> str:
    return thing.key if isinstance(thing, Ref) else identifier(thing)


def _moment(value) -> str | None:
    return None if value is None else stamp(value)


def _link(statements) -> float | None:
    """The confidence two things are joined with, from every judgment about the two.

    They are joined by the judgments that they are the same received
    after the last one taken back, at the highest confidence among
    those. Taken back at the very time one is made, they are not joined.
    """
    cut = max((at for at, value in statements if not value["same"]), default=None)
    held = [v["confidence"] for at, v in statements if v["same"] and (cut is None or at > cut)]
    return max(held, default=None)


def _facing(first: Mapping, other: Mapping) -> str:
    """How one listing of an event's sides stands to another."""
    turn = dict(zip(SIDES, SIDES[::-1], strict=True))
    same = any(other.get(s) is not None and other.get(s) == first.get(s) for s in SIDES)
    turned = any(other.get(s) is not None and other.get(s) == first.get(turn[s]) for s in SIDES)
    return "same" if same and not turned else "reversed" if turned and not same else "unknown"


class Writing:
    """One set of statements with one receipt time, stored together or not at all.

    Each is kept beside every earlier one. Stating again, with the same
    receipt time, exactly what is held adds nothing.
    """

    def __init__(self, identity: Identity, received, by: str, whole: bool):
        self._identity = identity
        self.received = instant(received)
        self.by = identifier(by)
        self._view = identity.ledger.view(identity.scope)
        self._facts: list[Fact] = []
        self._kinds: dict[str, str | None] = {}
        self._pairs: dict[tuple[str, str], list] | None = None
        self._links: dict[str, set[str]] = {}
        self.receipt: Receipt | None = None
        self._whole = whole
        if whole:
            # Many statements: read which entities there are once, not once for each.
            for fact in self._view.at(FOREVER, kind=ENTITY):
                self._kinds[fact.event_id] = fact.data["kind"]

    def __enter__(self) -> Writing:
        return self

    def __exit__(self, kind, error, trace):
        if kind is None:
            self.commit()

    def _put(self, about: str, source: str, kind: str, slot: str, value: dict) -> dict:
        """One statement. ``slot`` names what it speaks of, among statements of its kind."""
        body = {"slot": slot, **value}
        subject = f"{slot}@{stamp(self.received)}#{digest(canonical(body))[:12]}"
        self._facts.append(
            Fact(
                scope=self._identity.scope,
                event_id=about,
                source=source,
                kind=kind,
                subject=subject,
                revision=0,
                value=body,
                received_at=self.received,
            )
        )
        return body

    def commit(self) -> Receipt | None:
        """Store what was stated. None when nothing was new."""
        facts, self._facts = self._facts, []
        if facts:
            note = {"writer": WRITER, "by": self.by}
            receipt = self._identity.ledger.append(facts, provenance=note)
            self.receipt = receipt if receipt.inserted else None
        return self.receipt

    # What a source says.

    def record(self, ref: Ref, *, name: str | None = None, **attributes) -> Ref:
        """What a source calls something. A later statement with another name is a rename."""
        value = {"ref": [ref.source, ref.kind, ref.id], "name": name, "attributes": attributes}
        self._put(ref.key, ref.source, RECORD, "_", value)
        return ref

    def _membership(self, participant, team, start, end, role, source, gone):
        begin = instant(start)
        value = {
            "participant": _pointer(participant),
            "team": _pointer(team),
            "start": stamp(begin),
            "end": _moment(end),
            "role": role,
            "gone": gone,
        }
        slot = f"{_key(team)}|{stamp(begin)}"
        self._put(_key(participant), identifier(source), MEMBERSHIP, slot, value)

    def member(
        self,
        participant,
        team,
        *,
        start,
        end=None,
        role: str | None = None,
        source: str = OWN,
    ) -> None:
        """A participant belongs to a team from ``start`` until ``end``, or with no end yet.

        State it again with the same start to give it an end or to correct
        it. Either may be a source's name or an entity: who they are is
        worked out when the registry is read, so a later judgment applies
        to memberships stated before it.
        """
        if end is not None and instant(end) <= instant(start):
            raise ValueError("a membership ends after it starts")
        self._membership(participant, team, start, end, role, source, False)

    def never_member(self, participant, team, *, start, source: str = OWN) -> None:
        """Take back a membership stated by mistake."""
        self._membership(participant, team, start, None, None, source, True)

    def appear(
        self,
        event,
        participant,
        *,
        side: str | None = None,
        team=None,
        role: str | None = None,
        source: str = OWN,
    ) -> None:
        """A participant takes part in an event.

        With ``side`` it is that side of the event, in place of whoever
        this source listed there before. Without, it is someone who took
        part, such as a player, with the team they appeared for.
        """
        if side not in (None, *SIDES):
            raise ValueError("a side is home or away")
        if side is not None and team is not None:
            raise ValueError("a side of an event appears for no team but itself")
        value = {
            "event": _pointer(event),
            "participant": _pointer(participant),
            "side": side,
            "team": None if team is None else _pointer(team),
            "role": role,
            "gone": False,
        }
        slot = f"side:{side}" if side else f"as:{_key(participant)}"
        self._put(_key(event), identifier(source), APPEARANCE, slot, value)

    def never_appeared(self, event, participant, *, source: str = OWN) -> None:
        """Take back an appearance stated by mistake. A side is replaced by stating it again."""
        value = {"event": _pointer(event), "participant": _pointer(participant), "gone": True}
        value |= {"side": None, "team": None, "role": None}
        self._put(_key(event), identifier(source), APPEARANCE, f"as:{_key(participant)}", value)

    def schedule(
        self,
        source: str,
        key: EventKey,
        *,
        home: str,
        away: str,
        starts=None,
        competition: str | None = None,
    ) -> Ref:
        """A source's game and its two sides, in the source's own identifiers.

        Stated again with another side, the new one takes the old one's place.
        """
        key = EventKey(*key)
        event = self.record(
            Ref.event(source, key),
            sport=key.sport,
            competition=key.competition,
            season=key.season,
            starts=_moment(starts),
        )
        if competition is not None:
            self.record(Ref(source, "competition", competition))
        for side, who in zip(SIDES, (home, away), strict=True):
            self.appear(event, Ref(source, "participant", who), side=side, source=source)
        return event

    # What the registry judges.

    def _kind(self, thing) -> str:
        if isinstance(thing, Ref):
            return thing.kind
        id = identifier(thing)
        if id not in self._kinds and not self._whole:
            facts = self._view.snapshot(id, FOREVER).facts
            kinds = {fact.data["kind"] for fact in facts if fact.kind == ENTITY}
            self._kinds[id] = next(iter(kinds), None)
        if self._kinds.get(id) is None:
            raise ValueError(f"no entity {thing}")
        return self._kinds[id]

    def entity(
        self,
        kind: str,
        id: str | None = None,
        *,
        of: Ref | None = None,
        form: str | None = None,
        label: str | None = None,
        **attributes,
    ) -> str:
        """One participant, competition or event. Returns its ID.

        Give an ID, or ``of`` for one made from a source's name, which is
        the same on every run. Stated again, the later description stands.
        """
        if kind not in KINDS:
            raise ValueError(f"an entity is a {', a '.join(KINDS[:-1])} or an {KINDS[-1]}")
        if id is None:
            if of is None or of.kind != kind:
                raise ValueError("give an ID, or a source's name of the same kind to make one from")
            id = f"{kind}-{of.key[4:20]}"
        if identifier(id).startswith("ref-") or len(id) > LONGEST:
            raise ValueError(f"an entity's ID does not start with ref- and has at most {LONGEST}")
        try:
            held = self._kind(id)
        except ValueError:
            held = kind
        if held != kind:
            raise ValueError(f"{id} is a {held}, not a {kind}")
        value = {"kind": kind, "form": form, "label": label, "attributes": attributes}
        self._put(id, OWN, ENTITY, "_", value)
        self._kinds[id] = kind
        return id

    def _judged(self, evidence, confidence, method) -> dict:
        if not isinstance(evidence, Mapping) or not evidence:
            raise ValueError("a judgment needs its evidence, as a mapping that is not empty")
        if isinstance(confidence, bool) or not isinstance(confidence, Real):
            raise ValueError("confidence is a number above 0 and at most 1")
        if not 0 < confidence <= 1:
            raise ValueError("confidence is a number above 0 and at most 1")
        return {
            "evidence": dict(evidence),
            "confidence": float(confidence),
            "method": identifier(method),
            "by": self.by,
        }

    def _held(self) -> dict[tuple[str, str], list]:
        """Every judgment held, by the two things it is about, with what each is joined to."""
        if self._pairs is None:
            self._pairs = {}
            for fact in self._view.at(FOREVER, kind=SAME):
                value = fact.data
                pair = (fact.event_id, value["slot"])
                self._pairs.setdefault(pair, []).append((fact.available_at, value))
            for fact in self._facts:
                if fact.kind == SAME:
                    value = fact.data
                    pair = (fact.event_id, value["slot"])
                    self._pairs.setdefault(pair, []).append((fact.available_at, value))
            for pair in self._pairs:
                self._relink(pair)
        return self._pairs

    def _relink(self, pair):
        first, second = pair
        if _link(self._pairs[pair]) is None:
            self._links.get(first, set()).discard(second)
            self._links.get(second, set()).discard(first)
        else:
            self._links.setdefault(first, set()).add(second)
            self._links.setdefault(second, set()).add(first)

    def _pair(self, first, second):
        if self._kind(first) != self._kind(second):
            raise ValueError(f"a {self._kind(first)} and a {self._kind(second)} are not one thing")
        ends = sorted((first, second), key=_key)
        if _key(ends[0]) == _key(ends[1]):
            raise ValueError("a judgment is about two things")
        return ends

    def _judge(self, first, second, same: bool, judged: dict):
        value = {"first": _pointer(first), "second": _pointer(second), "same": same, **judged}
        pair = (_key(first), _key(second))
        body = self._put(pair[0], OWN, SAME, pair[1], value)
        if self._pairs is not None:
            self._pairs.setdefault(pair, []).append((self.received, body))
            self._relink(pair)

    def same(self, first, second, *, evidence: Mapping, confidence=1.0, method="manual") -> None:
        """Two things are one. Each is a source's name or an entity, both of one kind.

        A source's name and an entity: the name stands for it. Two
        entities: they were one all along. Two names: they are one thing,
        whatever it is. Neither is rewritten, and a reading from before
        this was received still sees two. Stated again with less
        confidence, the higher one stands. Use ``apart`` to take it back.
        """
        first, second = self._pair(first, second)
        self._judge(first, second, True, self._judged(evidence, confidence, method))

    def apart(self, first, second, *, evidence: Mapping, method="manual") -> None:
        """Take back every judgment so far that two things are one, keeping the reason.

        Only judgments about these two are taken back. If others still
        join them through a third, they stay joined. A judgment that they
        are the same received after this one joins them again.
        """
        first, second = self._pair(first, second)
        if (_key(first), _key(second)) not in self._held():
            raise ValueError(f"nothing says {first} and {second} are the same")
        self._judge(first, second, False, self._judged(evidence, 1.0, method))

    def unite(
        self,
        refs: Iterable[Ref],
        *,
        evidence: Mapping,
        confidence=1.0,
        method="manual",
        form: str | None = None,
        label: str | None = None,
    ) -> str:
        """These names from sources are one thing.

        Each is judged the same as the first in order. If nothing they
        are joined to has an entity yet, one is made for them. Returns an
        entity they are joined to, at whatever confidence.
        """
        refs = sorted(set(refs))
        if not refs or len({ref.kind for ref in refs}) != 1:
            raise ValueError("unite names of one kind, at least one")
        self._held()
        for ref in refs[1:]:
            self.same(refs[0], ref, evidence=evidence, confidence=confidence, method=method)
        reached, queue = {r.key for r in refs}, [r.key for r in refs]
        while queue:
            for other in self._links.get(queue.pop(), ()):
                if other not in reached:
                    reached.add(other)
                    queue.append(other)
        known = sorted(key for key in reached if not key.startswith("ref-"))
        if known:
            return known[0]
        made = self.entity(refs[0].kind, of=refs[0], form=form, label=label)
        self.same(refs[0], made, evidence=evidence, confidence=confidence, method=method)
        return made


class Identity:
    """A registry of participants, competitions and events across sources, kept in a ledger."""

    def __init__(self, ledger: Ledger, name: str = "registry"):
        self.ledger = ledger
        self.scope = Scope("identity", identifier(name), "v1")

    def write(self, *, received, by: str, whole: bool = False) -> Writing:
        """Open a set of statements. Use it as a context manager, or call ``commit``.

        ``received`` is when they were received, from the record of it.
        It is never made up: a reading at an earlier cutoff will not see
        them. ``by`` names who or what is making them. Pass ``whole`` when
        there are many, to read the registry once.
        """
        return Writing(self, received, by, whole)

    def at(self, cutoff, *, confidence: float = 1.0, watermark: int | None = None) -> Reading:
        """The registry as it was known at a cutoff.

        Only statements received by the cutoff count, and only judgments
        at or above ``confidence``. Pin ``watermark`` to read a ledger as
        it stood after an earlier batch, whatever was stored since.
        """
        if isinstance(confidence, bool) or not isinstance(confidence, Real):
            raise ValueError("confidence is a number above 0 and at most 1")
        if not 0 < confidence <= 1:
            raise ValueError("confidence is a number above 0 and at most 1")
        pin = self.ledger.watermark if watermark is None else watermark
        return Reading(self, instant(cutoff), float(confidence), pin)


class Reading:
    """What was known at one cutoff. It does not change, whatever is stored later."""

    def __init__(self, identity: Identity, cutoff: datetime, confidence: float, watermark: int):
        self.cutoff, self.confidence, self.watermark = cutoff, confidence, watermark
        self.scope = identity.scope
        view = identity.ledger.view(identity.scope, watermark=watermark)
        self._records: dict[str, list[tuple[datetime, str, dict]]] = {}
        self._pairs: dict[tuple[str, str], list[tuple[datetime, dict]]] = {}
        self._refs: dict[str, Ref] = {}
        self._up: dict[str, str] = {}
        self._held: dict[str, list[Ref]] | None = None
        self._casts: dict[str, dict[tuple, list]] | None = None
        latest: dict[tuple, tuple[tuple, dict]] = {}
        seen = hashlib.sha256()
        for fact in view.at(cutoff):
            value = fact.data
            # The statement received last stands. At one time, the one whose text sorts last.
            order = (fact.available_at, fact.subject)
            seen.update(canonical([fact.event_id, fact.source, fact.kind, fact.subject]).encode())
            if fact.kind == RECORD:
                self._records.setdefault(fact.event_id, []).append((*order, value))
                self._refs[fact.event_id] = Ref(*value["ref"])
            elif fact.kind == SAME:
                pair = (fact.event_id, value["slot"])
                self._pairs.setdefault(pair, []).append((fact.available_at, value))
                self._note(value, ("first", "second"))
            elif fact.kind in (ENTITY, MEMBERSHIP, APPEARANCE):
                said = (fact.kind, fact.event_id, fact.source, value["slot"])
                if said not in latest or order > latest[said][0]:
                    latest[said] = (order, value)
                self._note(value, ("participant", "team", "event"))
        self._content = seen.hexdigest()
        self._entities: dict[str, Entity] = {}
        self._memberships: list[tuple[str, dict]] = []
        self._appearances: list[tuple[str, dict]] = []
        self._listed: dict[tuple[str, str], dict[str, list]] = {}
        for (kind, about, source, _), (_, value) in sorted(latest.items()):
            if kind == ENTITY:
                self._entities[about] = Entity(
                    about, value["kind"], value["form"], value["label"], value["attributes"]
                )
            elif not value["gone"]:
                (self._memberships if kind == MEMBERSHIP else self._appearances).append(
                    (source, value)
                )
                if kind == APPEARANCE and value["side"]:
                    self._listed.setdefault((about, source), {})[value["side"]] = value[
                        "participant"
                    ]
        for records in self._records.values():
            records.sort(key=lambda record: record[:2])
        for pair, statements in sorted(self._pairs.items()):
            held = _link(statements)
            if held is not None and held >= confidence:
                first, second = self._top(pair[0]), self._top(pair[1])
                if first != second:
                    # An entity names what it is joined to, the first in order of ID. Then a name.
                    low, high = sorted((first, second), key=lambda k: (k.startswith("ref-"), k))
                    self._up[high] = low

    def _note(self, value, names):
        for name in names:
            pointer = value.get(name)
            if pointer is not None and pointer[0] == "ref":
                ref = Ref(*pointer[1:])
                self._refs[ref.key] = ref

    def _top(self, key: str) -> str:
        path = []
        while key in self._up:
            path.append(key)
            key = self._up[key]
        for passed in path:
            self._up[passed] = key
        return key

    @property
    def id(self) -> str:
        """Names what this reading knew: every statement it counted, and its bar.

        Two readings with the same ID say the same things. A cutoff or a
        batch between which nothing was received or stored does not
        change it. A statement stored late that this reading counts does.
        """
        return digest(canonical([self.scope.competition, self.confidence, self._content]))[:12]

    def __repr__(self):
        return f"Reading({self.scope.competition} at {stamp(self.cutoff)}, {self.id})"

    # Who is who.

    def identity(self, thing) -> str:
        """One name for whatever a source's name or an entity's ID stands for.

        Everything joined by judgments received by the cutoff, at or
        above this reading's confidence, is one thing. It goes by the ID
        of its entity, the first in order where it has several. With no
        entity it goes by the stored key of one of its names: a name
        judged the same as nothing stands for itself.
        """
        return self._top(_key(thing))

    def entity(self, thing) -> Entity | None:
        """The entity something stands for, or None where none is known."""
        return self._entities.get(self.identity(thing))

    def same(self, first, second) -> bool:
        """Whether two names or entities were known to be one thing."""
        return self.identity(first) == self.identity(second)

    def _all(self) -> dict[str, list[Ref]]:
        if self._held is None:
            self._held = {}
            for ref in sorted(self._refs.values()):
                self._held.setdefault(self.identity(ref), []).append(ref)
        return self._held

    def refs(self, thing) -> tuple[Ref, ...]:
        """Every source's name known to stand for the same thing."""
        return tuple(self._all().get(self.identity(thing), ()))

    def things(self, kind: str) -> dict[str, tuple[Ref, ...]]:
        """Each distinct thing of one kind that any source names, with the names it goes by."""
        found = {k: tuple(v) for k, v in self._all().items() if v[0].kind == kind}
        for id, entity in self._entities.items():
            if entity.kind == kind and self.identity(id) == id:
                found.setdefault(id, ())
        return dict(sorted(found.items()))

    def unresolved(self, kind: str) -> tuple[Ref, ...]:
        """Names of one kind that stand for no entity."""
        return tuple(
            r for r in sorted(self._refs.values()) if r.kind == kind and not self.entity(r)
        )

    def _named(self, ref: Ref) -> list[Name]:
        """Each name a source has given something, from when it was first received."""
        found: list[Name] = []
        last = None
        for at, _, value in self._records.get(ref.key, ()):
            if value["name"] is not None and value["name"] != last:
                found.append(Name(value["name"], ref, at))
            last = value["name"]
        return found

    def attributes(self, ref: Ref) -> dict:
        """What a source's latest record of something says beyond its name."""
        held = self._records.get(ref.key)
        return dict(held[-1][2]["attributes"]) if held else {}

    def names(self, thing) -> tuple[Name, ...]:
        """What each source calls it now, by source."""
        found = []
        for ref in self.refs(thing):
            held = self._records.get(ref.key)
            if held and held[-1][2]["name"] is not None:
                found.append(self._named(ref)[-1])
        return tuple(found)

    def name(self, thing, source: str | None = None) -> str | None:
        """Its name: the entity's own label, or what one source calls it."""
        entity = self.entity(thing)
        if source is None and entity is not None and entity.label is not None:
            return entity.label
        named = [n for n in self.names(thing) if source is None or n.ref.source == source]
        return named[0].text if named else None

    def known_as(self, thing) -> tuple[Name, ...]:
        """Every name any of its sources has given it, in the order they were received."""
        found = [name for ref in self.refs(thing) for name in self._named(ref)]
        return tuple(sorted(found, key=lambda n: (n.since, n.ref, n.text)))

    def explain(self, thing) -> tuple[Step, ...]:
        """Every judgment about what something is read as, in the order received.

        Judgments about any of the names and entities it is one with,
        whether or not their confidence met this reading's bar, and those
        since taken back.
        """
        whole = self.identity(thing)
        found = []
        for (first, second), statements in self._pairs.items():
            if self._top(first) == whole or self._top(second) == whole:
                for at, value in statements:
                    found.append(
                        Step(
                            at,
                            _thing(value["first"]),
                            _thing(value["second"]),
                            value["same"],
                            value["confidence"],
                            value["method"],
                            value["by"],
                            value["evidence"],
                        )
                    )
        return tuple(sorted(found, key=lambda s: (s.at, str(s.first), str(s.second), s.same)))

    def lineage(self, competition) -> tuple[str, ...]:
        """A competition and what it is part of, innermost first: a draw, its tournament, a tour."""
        found = [self.identity(competition)]
        while True:
            entity = self._entities.get(found[-1])
            parent = None if entity is None else entity.attributes.get("parent")
            if parent is None or self.identity(parent) in found:
                return tuple(found)
            found.append(self.identity(parent))

    # Who belongs where and who took part.

    def memberships(self, participant=None, *, team=None) -> tuple[Membership, ...]:
        """Memberships of one participant, of one team, or all of them."""
        who = None if participant is None else self.identity(participant)
        where = None if team is None else self.identity(team)
        found: dict[tuple, list[str]] = {}
        for source, value in self._memberships:
            member = self.identity(_thing(value["participant"]))
            of = self.identity(_thing(value["team"]))
            if who in (None, member) and where in (None, of):
                end = None if value["end"] is None else instant(value["end"])
                key = (member, of, instant(value["start"]), end, value["role"])
                found.setdefault(key, []).append(source)
        rows = [Membership(*key, tuple(sorted(set(s)))) for key, s in found.items()]
        return tuple(sorted(rows, key=lambda m: (m.start, m.participant, m.team, str(m.end))))

    def teams(self, participant, on) -> tuple[Membership, ...]:
        """The teams a participant belonged to at a time, as known at this reading's cutoff."""
        when = instant(on)
        held = self.memberships(participant)
        return tuple(m for m in held if m.start <= when and (m.end is None or when < m.end))

    def roster(self, team, on) -> tuple[Membership, ...]:
        """Who belonged to a team at a time, as known at this reading's cutoff."""
        when = instant(on)
        held = self.memberships(team=team)
        return tuple(m for m in held if m.start <= when and (m.end is None or when < m.end))

    def _cast(self) -> dict[str, dict[tuple, list]]:
        if self._casts is not None:
            return self._casts
        found: dict[str, dict[tuple, list]] = {}
        self._casts = found
        for source, value in self._appearances:
            event = self.identity(_thing(value["event"]))
            team = None if value["team"] is None else self.identity(_thing(value["team"]))
            who = self.identity(_thing(value["participant"]))
            key = (who, value["side"], team, value["role"])
            found.setdefault(event, {}).setdefault(key, []).append(source)
        return found

    def cast(self, event) -> tuple[Appearance, ...]:
        """Who took part in an event, each side as the sources list it."""
        id = self.identity(event)
        held = self._cast().get(id, {})
        rows = [Appearance(id, *key, tuple(sorted(set(s)))) for key, s in held.items()]
        return tuple(sorted(rows, key=lambda a: (a.participant, str(a.side), str(a.role))))

    def appearances(self, participant) -> tuple[Appearance, ...]:
        """The events a participant took part in, each event once whatever sources say so."""
        who = self.identity(participant)
        rows = [
            Appearance(event, *key, tuple(sorted(set(sources))))
            for event, held in self._cast().items()
            for key, sources in held.items()
            if key[0] == who
        ]
        return tuple(sorted(rows, key=lambda a: (a.event, str(a.side), str(a.role))))

    def sides(self, ref: Ref) -> dict[str, str]:
        """The sides of a source's game as that source's own record lists them."""
        listed = self._listed.get((ref.key, ref.source), {})
        return {side: self.identity(_thing(who)) for side, who in sorted(listed.items())}

    # One history from several sources.

    def merged(self, histories: Mapping[str, History]) -> Merged:
        """Several sources' histories as one, with each event once.

        ``histories`` maps a source to the history read from it, in order
        of preference: where games stand for one event, the first of them
        stands for it. Which games are one event is what this reading
        knows and no more. Two not known to be the same are counted as
        two.
        """
        if not histories:
            raise ValueError("merge at least one history")
        sports = {h.sport.key for h in histories.values()}
        if len(sports) != 1 or any(h.filters for h in histories.values()):
            raise ValueError("merge whole histories of one sport, then choose games with where")
        chosen: dict[str, tuple[str, Summary]] = {}
        seen: dict[str, list[tuple[Ref, Summary]]] = {}
        pending: dict[str, EventKey] = {}
        for source, history in histories.items():
            for game in history.games:
                ref = Ref.event(source, game.event)
                event = self.identity(ref)
                chosen.setdefault(event, (source, game))
                seen.setdefault(event, []).append((ref, game))
            for key in history.unfinished:
                pending.setdefault(self.identity(Ref.event(source, key)), key)
        games = sorted((game for _, game in chosen.values()), key=lambda g: g.event)
        events = {game.event: event for event, (_, game) in chosen.items()}
        if len(events) != len(chosen):
            raise ValueError("two sources use one key for different events")
        unfinished = sorted(key for event, key in pending.items() if event not in chosen)
        bounds = [h.until for h in histories.values()]
        origin = tuple(o for h in histories.values() for o in h.origin)
        told = {
            "identity": self.id,
            "registry": self.scope.competition,
            "confidence": self.confidence,
            "cutoff": stamp(self.cutoff),
            "sources": list(histories),
        }
        history = History(
            sport=next(iter(histories.values())).sport,
            until=None if None in bounds else max(bounds),
            games=tuple(games),
            unfinished=tuple(unfinished),
            origin=(*origin, told),
        )
        shared, facing, differ = {}, {}, []
        for event, held in seen.items():
            if len(held) < 2:
                continue
            shared[event] = tuple(ref for ref, _ in held)
            first, base = held[0][0], self.sides(held[0][0])
            ways = {
                ref: "same" if ref == first else _facing(base, self.sides(ref)) for ref, _ in held
            }
            finals = {r: g.final[::-1] if ways[r] == "reversed" else g.final for r, g in held}
            facing[event] = ways
            # With the sides not known to match, a score can only be compared in either order.
            if any(
                sorted(finals[r]) != sorted(finals[first])
                if ways[r] == "unknown"
                else finals[r] != finals[first]
                for r in finals
            ):
                differ.append(Disagreement(event, finals, ways))
        sources = {game.event: source for source, game in chosen.values()}
        return Merged(self, history, events, sources, shared, facing, tuple(differ))


@dataclass(frozen=True)
class Merged:
    """One history from several sources, and how the sources' games stood to each other."""

    reading: Reading
    history: History
    """Each event once. A game keeps the key of the source that stands for it."""
    events: Mapping[EventKey, str]
    """The event each game is, as ``Reading.identity`` names it."""
    sources: Mapping[EventKey, str]
    """The source each game was read from."""
    shared: Mapping[str, tuple[Ref, ...]]
    """Events more than one game stood for, with those games. The first stands for the event."""
    facing: Mapping[str, Mapping[Ref, str]]
    """For each shared event, how each game lists its sides against the first:
    ``same``, ``reversed``, or ``unknown`` where the sources' records do not say."""
    disagreements: tuple[Disagreement, ...]

    def _key(self, game: Summary | EventKey) -> EventKey:
        key = game.event if isinstance(game, Summary) else EventKey(*game)
        if key not in self.events:
            raise ValueError(f"{tuple(key)} is not one of this merged history's games")
        return key

    @cached_property
    def _places(self) -> dict[EventKey, tuple[dict[str, str], dict[str, str | None]]]:
        """For each game, its sides as listed and the side of everyone who took part."""
        found = {}
        for key, event in self.events.items():
            listed = self.reading.sides(Ref.event(self.sources[key], key))
            cast: dict[str, set] = {}
            for appearance in self.reading.cast(event):
                teams = cast.setdefault(appearance.participant, set())
                if appearance.team:
                    teams.add(appearance.team)
            placed = {}
            for who, teams in cast.items():
                # A side itself, or a player by the team they appeared for.
                mine = [side for side, held in listed.items() if held == who] or [
                    side for side, held in listed.items() if held in teams
                ]
                placed[who] = mine[0] if len(mine) == 1 else None
            found[key] = (listed, placed)
        return found

    def sides(self, game: Summary | EventKey) -> dict[str, str]:
        """Who was home and who away, as the game's own source listed them."""
        return dict(self._places[self._key(game)][0])

    def starts(self, game: Summary | EventKey) -> datetime | None:
        """When a game was to start, as its own source's record says. None when it does not."""
        key = self._key(game)
        told = self.reading.attributes(Ref.event(self.sources[key], key)).get("starts")
        return None if told is None else instant(told)

    def took_part(self, participant, game: Summary | EventKey) -> bool:
        """Whether a participant took part in a game: as a side of it, or by appearing in it."""
        return self.reading.identity(participant) in self._places[self._key(game)][1]

    def side(self, participant, game: Summary | EventKey) -> str | None:
        """The side a participant had in a game: ``home`` or ``away`` as the game lists them.

        A side itself, or a player by the team they appeared for. None
        where they took no part, and where the sides or their team are
        not on record.
        """
        return self._places[self._key(game)][1].get(self.reading.identity(participant))

    def participants(self) -> tuple[str, ...]:
        """Everyone listed as a side of one of the games, in order."""
        return tuple(
            sorted({who for listed, _ in self._places.values() for who in listed.values()})
        )

    def records(self) -> tuple[Record, ...]:
        """Each listed side's record over the games: results and points, best first.

        A game counts for the two participants its source lists as its
        sides. One that ended early with a winner counts as a result
        and adds no points, and one with no winner counts under
        ``no_result``. The order is wins less losses, then points for
        less points against, then the participant's name. That is one
        plain order, and not any competition's own rule for standings.
        """
        from .past import _result

        held: dict[str, list[int]] = {}
        for game in self.history.games:
            listed = self._places[game.event][0]
            result = _result(game)
            for side, who in listed.items():
                way = 1 if side == "home" else -1
                row = held.setdefault(who, [0, 0, 0, 0, 0, 0, 0])
                row[0] += 1
                if result is None:
                    row[4] += 1
                else:
                    row[2 - result * way] += 1
                if game.whole:
                    row[5] += game.final[way < 0]
                    row[6] += game.final[way > 0]
        rows = [Record(who, *row) for who, row in held.items()]
        return tuple(
            sorted(rows, key=lambda r: (r.lost - r.won, r.conceded - r.scored, r.participant))
        )

    def of(self, participant):
        """The games as one participant saw them: their results, scores and leads.

        Returns a ``Perspective``. Its fields turn each game to face the
        participant, whichever side they had.
        """
        from .relative import Perspective

        return Perspective(self, participant)

    def involves(self, participant, *, side: str | None = None):
        """A field that says whether a participant took part in a game: yes, no or unknown.

        A team on either side, or anyone who appeared. With ``side``,
        whether it was home or away as the game lists its sides: a side
        itself, or a player by the team they appeared for. Unknown, and
        so left out and counted, where the sides or the team are not on
        record. Use it in ``where`` and ``group_by``. Its name carries
        the reading it was made from: to ask a stored question again,
        pass the field made from an equal reading to ``Query.of``.
        """
        from .past import field

        if side not in (None, *SIDES):
            raise ValueError("a side is home or away")
        who = self.reading.identity(participant)

        def took_part(game: Summary):
            if side is None or not self.took_part(who, game):
                return self.took_part(who, game)
            had = self.side(who, game)
            return None if had is None else had == side

        named = f"involving {who}" + (f" {side}" if side else "")
        return field(f"{named} (identity {self.reading.id})", took_part, "flag")

    def involving(self, participant, *, side: str | None = None) -> History:
        """The games a participant took part in, as a history to describe or choose from."""
        return self.history.where(self.involves(participant, side=side))

    def team(self, participant, game: Summary | EventKey) -> tuple[str, ...]:
        """The teams a player appeared for in a game."""
        key = self._key(game)
        who = self.reading.identity(participant)
        cast = self.reading.cast(self.events[key])
        return tuple(sorted({a.team for a in cast if a.participant == who and a.team}))


__all__ = [
    "KINDS",
    "OWN",
    "Appearance",
    "Disagreement",
    "Entity",
    "Identity",
    "Membership",
    "Merged",
    "Name",
    "Reading",
    "Record",
    "Ref",
    "Step",
    "Writing",
]
