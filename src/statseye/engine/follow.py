"""Follow a live source: poll it, keep each response, and take it with the time it arrived.

The offline intake reconciles snapshots that someone else recorded.
This is the live step in front of it. One poll asks the source for an
event's whole play list, reads the clock when the last byte has
arrived, keeps the bytes, and hands the translated snapshot to an
``Intake`` with that time as its receipt time.

    with Ledger("follow-nba.sqlite") as db:                 # a ledger only this writes
        follower = Follower(Intake(db, scope, "espn"), translate, keep="follow-nba")
        follower.follow(key, espn_summary(espn_id), rules=BASKETBALL_RULES)

A receipt time is only ever read from the clock at the moment a
response arrives. A poll that fails has no receipt and writes nothing
to the ledger. A response that cannot be read is kept on disk and not
taken. Every poll, whatever came of it, leaves a line in a poll log
beside the kept responses.

A play list that comes back empty or cut short would withdraw every
play it lacks. Such an answer is kept and doubted, not taken, until
every play it lacks has been missing from several answers running. The kept
answers and the poll log are enough to take a game again into another
ledger with the times each answer arrived: ``retake``.

It is a writer of its own. It opens no collector's files, imports no
collector, and takes only into a ledger that holds nothing but
intakes' batches, which ``Intake`` checks.
"""

import argparse
import gzip
import hashlib
import json
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from ..core import Scope, instant, stamp
from ..ledger import Ledger
from .future import EventKey
from .grammar import Action, SportRules, current, reduce
from .intake import Intake, Shrunk, Taken
from .rules import BASKETBALL_RULES
from .translate import espn_basketball, espn_board
from .version import running

ESPN_NBA = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
LIMIT = 8 * 1024 * 1024
"""The most bytes one response may have."""
STATUSES = ("taken", "repeat", "stale", "doubted", "unreadable", "failed")
DAYS = "days.jsonl"
STARTS = "starts.jsonl"
"""A line for each time the follower began: when, which code, and with what settings."""
"""Beside the poll log: each time a day's list of games was asked for."""
OFF = frozenset({"STATUS_POSTPONED", "STATUS_CANCELED"})
"""The source's words for a game that will not be played when it was listed."""


def espn_summary(event_id: str, *, base: str = ESPN_NBA) -> str:
    """The address of one game's summary, by the source's own event ID."""
    if not str(event_id).isdigit():
        raise ValueError("the source's event ID is a number")
    return f"{base}summary?event={event_id}"


def espn_scoreboard(day: str | None = None, *, base: str = ESPN_NBA) -> str:
    """The address of a day's games, ``day`` as YYYYMMDD. The source's current day if None."""
    if day is None:
        return f"{base}scoreboard"
    if len(day) != 8 or not day.isdigit():
        raise ValueError("a day is written YYYYMMDD")
    return f"{base}scoreboard?dates={day}"


def espn_games(scoreboard: Mapping) -> list[dict]:
    """The games a scoreboard response lists: the source's ID, the start, and where each stands.

    ``state`` is the source's own word: ``pre``, ``in`` or ``post``.
    ``status`` is its name for where a game stands, such as
    ``STATUS_FINAL`` or ``STATUS_POSTPONED``.
    """
    games = []
    for event in scoreboard.get("events", ()):
        sides = {
            team["homeAway"]: team["team"]["abbreviation"]
            for team in event["competitions"][0]["competitors"]
        }
        games.append(
            {
                "id": str(event["id"]),
                # The source writes a start as 2026-12-16T00:30Z, to the minute.
                "starts": instant(datetime.fromisoformat(event["date"])),
                "state": event["status"]["type"]["state"],
                "status": event["status"]["type"].get("name"),
                "home": sides.get("home"),
                "away": sides.get("away"),
            }
        )
    return sorted(games, key=lambda g: (g["starts"], g["id"]))


@dataclass(frozen=True, slots=True)
class Response:
    """One answer from a source, with the time its last byte arrived."""

    body: bytes
    received: datetime
    """Read from the clock on arrival. Never taken from the source."""
    url: str
    served: datetime | None = None
    """The source's own time for its answer, where it gives one. Kept, and never used
    as the receipt time."""


def get(
    url: str,
    *,
    timeout: float = 8.0,
    limit: int = LIMIT,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Response:
    """Ask a source once. The receipt time is the clock's when the whole answer has arrived."""
    if not url.startswith("https://"):
        raise ValueError("a source is asked over https")
    with urlopen(url, timeout=timeout) as answer:  # noqa: S310
        body = answer.read(limit + 1)
        received = clock()
        served = answer.headers.get("Date")
    if len(body) > limit:
        raise ValueError(f"the answer is larger than {limit} bytes")
    try:
        served = instant(parsedate_to_datetime(served)) if served else None
    except (TypeError, ValueError):
        served = None
    return Response(body, instant(received), url, served)


@dataclass(frozen=True, slots=True)
class Polled:
    """What came of one poll.

    ``status`` is the intake's ``taken``, ``repeat`` or ``stale``, or
    ``doubted`` for a play list kept and held back because it lacks too
    much of what is held, or ``unreadable`` for an answer that was kept
    and could not be read as a play list, or ``failed`` when no answer
    arrived. Only the first three have a receipt time that reached the
    ledger.
    """

    event: str
    asked: datetime
    """When the poll began, by the same clock."""
    status: str
    received: datetime | None = None
    sha256: str | None = None
    size: int = 0
    taken: Taken | None = None
    error: str | None = None
    final: bool | None = None
    """Whether the rules say the event has ended, when rules were given."""
    served: datetime | None = None
    """The source's own time for its answer. Never the receipt time."""
    completed: datetime | None = None
    """When a poll that got no answer was given up. An answer's is ``received``."""

    @property
    def changed(self) -> int:
        return self.taken.changed if self.taken is not None else 0

    def to_dict(self) -> dict:
        told = {"event": self.event, "asked": stamp(self.asked), "status": self.status}
        if self.received is not None:
            told["received"] = stamp(self.received)
        if self.served is not None:
            told["served"] = stamp(self.served)
        if self.completed is not None:
            told["completed"] = stamp(self.completed)
        if self.sha256 is not None:
            told.update(sha256=self.sha256, bytes=self.size)
        if self.taken is not None:
            took = self.taken
            told.update(
                inserted=took.inserted,
                corrected=took.corrected,
                moved=took.moved,
                withdrawn=took.withdrawn,
                unchanged=took.unchanged,
                watermark=took.watermark,
            )
        if self.error is not None:
            told["error"] = self.error
        if self.final is not None:
            told["final"] = self.final
        return told


class _Doubts:
    """How many doubted answers running have lacked each of an event's actions."""

    def __init__(self):
        self.clear()

    def clear(self) -> None:
        self.counts: dict[str, int] = {}
        self.last: datetime | None = None

    def _next(self, missing: Iterable[str], received: datetime) -> dict[str, int]:
        if self.last is not None and received <= self.last:
            # The same answer again, or an older one: it says nothing new.
            return self.counts
        return {name: self.counts.get(name, 0) + 1 for name in missing}

    def after(self, missing: frozenset[str], received: datetime, confirm: int) -> bool:
        """Whether this answer would confirm every action it lacks."""
        counts = self._next(missing, received)
        return all(counts.get(name, 0) >= confirm for name in missing)

    def note(self, missing: Iterable[str], received: datetime) -> None:
        self.counts = self._next(missing, received)
        self.last = received if self.last is None else max(self.last, received)

    def explain(self, confirm: int) -> str:
        sure = sum(n >= confirm for n in self.counts.values())
        if not sure:
            return ""
        return (
            f". {sure} have been missing from {confirm} answers running and "
            f"{len(self.counts) - sure} have not, so none is withdrawn yet"
        )


class Follower:
    """Polls one source and takes what it shows into an intake's ledger.

    ``translate`` turns a decoded answer and an event key into keyed
    actions, such as ``espn_basketball`` with ``keys=True``. ``keep``
    is a directory for the answers themselves, each stored once under
    its SHA-256, and for the poll log. Without it nothing but the
    ledger is written, and an answer that could not be read is lost.

    ``board`` reads the source's own scoreboard from a decoded answer,
    such as ``espn_board``. It is stored beside the actions as a second
    observation with the same receipt time, and never corrects them.

    An answer whose play list lacks every held action, or more than
    both ``few`` of them and a ``share`` of them, is doubted: kept, and
    not taken. Sources do return a list empty or cut short for a
    moment, and taking one would withdraw the game. Each missing action
    is counted by its own ID over the doubted answers, each received
    after the one before, and one that shows up again starts over. Once
    every action an answer lacks has been missing from ``confirm`` of
    them running, that answer is taken as it stands, so a source that
    really has dropped its plays is believed, dated at the answer that
    confirmed it. Until then nothing of it is taken: some withdrawn and
    some kept would be a list the source never showed, in an order it
    never gave.

    A follower that starts on a ledger and a ``keep`` that an earlier one
    left counts again what that one had doubted since its last taken
    answer, so a restart decides as if there had been none.
    """

    def __init__(
        self,
        intake: Intake,
        translate: Callable[[Mapping, EventKey], list[Action]],
        *,
        fetch: Callable[[str], Response] | None = None,
        keep: str | Path | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        board: Callable[[Mapping], Mapping | None] | None = None,
        few: int = 5,
        share: float = 0.1,
        confirm: int = 3,
    ):
        if few < 0 or not 0 <= share <= 1 or confirm < 1:
            raise ValueError("few is a count, share a fraction and confirm at least one answer")
        self.intake = intake
        self.translate = translate
        self.board = board
        self.few, self.share, self.confirm = few, share, confirm
        self._doubts: dict[str, _Doubts] = {}
        self.clock = clock
        self.fetch = fetch if fetch is not None else (lambda url: get(url, clock=clock))
        self.keep = None if keep is None else Path(keep)
        if self.keep is not None:
            (self.keep / "raw").mkdir(parents=True, exist_ok=True)

    def _store(self, body: bytes, digest: str) -> None:
        _store(self.keep, body, digest)

    def kept(self, digest: str) -> bytes:
        """An answer kept earlier, checked against the SHA-256 it is stored under."""
        if self.keep is None:
            raise ValueError("this follower keeps no answers")
        return kept(self.keep, digest)

    def _plausible(self, missing: int, held: int) -> bool:
        """Whether a play list that lacks this many of the held actions is taken at once."""
        return missing < held and missing <= max(self.few, held * self.share)

    def _doubted(self, event: EventKey, before: datetime) -> "_Doubts":
        """What has been doubted for an event since its last taken answer.

        Counted again from the poll log and the kept answers the first
        time an event is seen, as far as an earlier follower left them.
        """
        found = self._doubts.get(event.event_id)
        if found is not None:
            return found
        found = self._doubts[event.event_id] = _Doubts()
        if self.keep is None or not (self.keep / "polls.jsonl").exists():
            return found
        live, last = self.intake.held(event.event_id)
        for line in polls(self.keep, event.event_id):
            if line["status"] != "doubted":
                continue
            received = _time(line["received"])
            if received >= before or (last is not None and received <= last):
                continue
            try:
                answer = json.loads(self.kept(line["sha256"]))
                shown = {action.key for action in self.translate(answer, event)}
            except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
                # It cannot be read back, so it is no evidence for dropping anything.
                found.clear()
                continue
            found.note(live - shown, received)
        return found

    def _log(self, polled: Polled, url: str) -> Polled:
        if self.keep is not None:
            _append(self.keep / "polls.jsonl", {**polled.to_dict(), "url": url})
        return polled

    def poll(self, event: EventKey, url: str, *, rules: SportRules | None = None) -> Polled:
        """Ask once and take what arrives. Never raises for what the source did."""
        asked = instant(self.clock())
        try:
            response = self.fetch(url)
        except (OSError, HTTPException, ValueError) as error:
            # No whole answer arrived, so there is no receipt and nothing for the ledger.
            # A connection that drops part-way through the body is one of these.
            completed = instant(self.clock())
            failed = Polled(
                event.event_id, asked, "failed", error=_said(error), completed=completed
            )
            return self._log(failed, url)
        digest = hashlib.sha256(response.body).hexdigest()
        if self.keep is not None:
            # Before anything is taken: no fact is ever without the bytes it came from.
            self._store(response.body, digest)
        return self._log(self.take(event, response, asked=asked, rules=rules), url)

    def take(
        self,
        event: EventKey,
        response: Response,
        *,
        asked: datetime | None = None,
        rules: SportRules | None = None,
    ) -> Polled:
        """Take an answer that has arrived, with the receipt time it carries.

        ``poll`` does this with each answer. Nothing is kept or logged
        here. Never raises for what the answer holds.
        """
        asked = response.received if asked is None else asked
        digest = hashlib.sha256(response.body).hexdigest()
        seen = dict(
            received=response.received,
            sha256=digest,
            size=len(response.body),
            served=response.served,
        )
        try:
            answer = json.loads(response.body)
            actions = self.translate(answer, event)
            board = None if self.board is None else self.board(answer)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
            return Polled(event.event_id, asked, "unreadable", error=_said(error), **seen)
        provenance = {"sha256": digest, "bytes": len(response.body), "url": response.url}
        if response.served is not None:
            provenance["served_at"] = stamp(response.served)
        doubts = self._doubted(event, response.received)

        def allow(missing: frozenset[str], held: int) -> bool:
            # Asked only of an answer later than the last taken, inside the ledger's write.
            if self._plausible(len(missing), held):
                return True
            return doubts.after(missing, response.received, self.confirm)

        try:
            taken = self.intake.take(
                event.event_id,
                actions,
                received=response.received,
                provenance=provenance,
                allow=allow,
                board=board,
            )
        except Shrunk as error:
            # A list that lost this much at once may only be cut short: kept, and not taken.
            doubts.note(error.names, response.received)
            said = _said(error) + doubts.explain(self.confirm)
            return Polled(event.event_id, asked, "doubted", error=said, **seen)
        except ValueError as error:
            # Read as a play list, and not one the intake can place: kept, and not taken.
            return Polled(event.event_id, asked, "unreadable", error=_said(error), **seen)
        if taken.status == "taken":
            doubts.clear()
        final = None
        if rules is not None:
            final = rules.terminal(reduce(rules, current(actions), strict=False))
        return Polled(event.event_id, asked, taken.status, taken=taken, final=final, **seen)

    def follow(
        self,
        event: EventKey,
        url: str,
        *,
        rules: SportRules,
        interval: float = 10.0,
        settle: int = 3,
        patience: float = 300.0,
        limit: int | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> list[Polled]:
        """Poll one event until it has ended and its play list has stopped changing.

        ``watch`` for a single event. ``limit`` is then the most polls.
        """
        watched = self.watch(
            {event: url},
            rules=rules,
            interval=interval,
            settle=settle,
            patience=patience,
            limit=limit,
            sleep=sleep,
        )
        return watched[event]

    def watch(
        self,
        events: Mapping[EventKey, str],
        *,
        rules: SportRules,
        interval: float = 10.0,
        settle: int = 3,
        patience: float = 300.0,
        limit: int | None = None,
        after: Mapping[EventKey, float] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        most: float | None = None,
    ) -> dict[EventKey, list[Polled]]:
        """Poll several events, each at its address, until each has ended and gone quiet.

        Sources go on correcting plays after the end. So an event is
        left when ``settle`` polls in a row found it ended and changed
        nothing. A poll that failed, or whose answer was doubted or
        could not be read, is not one of them and the count starts
        again. After a poll that failed, that event's wait doubles
        each time up to ``patience`` seconds, and returns to
        ``interval`` at its next answer, while the others keep their
        own pace. ``limit`` stops after that many rounds whatever was
        found, and ``most`` once that many seconds have been waited
        between them, so that a game that never ends does not keep it
        running. ``after`` gives the seconds to wait before an event is
        first asked, for one that has not started. One writer takes
        them all, in turn.
        """
        if interval <= 0 or settle < 1 or patience < interval:
            raise ValueError("wait a positive time, settle at least once, and be that patient")
        if most is not None and not most > 0:
            raise ValueError("stop after a positive time, or never")
        polls: dict[EventKey, list[Polled]] = {event: [] for event in events}
        quiet = dict.fromkeys(events, 0)
        wait = dict.fromkeys(events, float(interval))
        due = {event: max(float((after or {}).get(event, 0.0)), 0.0) for event in events}
        open_, waited, rounds = list(events), 0.0, 0
        going = lambda: limit is None or rounds < limit  # noqa: E731
        while open_ and going():
            for event in [e for e in open_ if due[e] <= waited]:
                polled = self.poll(event, events[event], rules=rules)
                polls[event].append(polled)
                if polled.status == "failed":
                    wait[event] = min(wait[event] * 2, float(patience))
                    # Nothing was seen, so the run of unchanged answers is broken.
                    quiet[event] = 0
                else:
                    wait[event] = float(interval)
                    still = polled.final and not polled.changed and polled.taken is not None
                    quiet[event] = quiet[event] + 1 if still else 0
                    if quiet[event] >= settle:
                        open_.remove(event)
                due[event] = waited + wait[event]
            rounds += 1
            if open_ and going():
                step = min(due[event] for event in open_) - waited
                if most is not None and waited + step > most:
                    break
                sleep(step)
                waited += step
        return polls


def _store(keep: Path, body: bytes, digest: str) -> None:
    """Keep an answer's bytes under its own SHA-256, once."""
    path = keep / "raw" / f"{digest}.gz"
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(gzip.compress(body, mtime=0))
    partial.replace(path)


def _append(path: Path, body: Mapping) -> None:
    """Add a line to a log. One a stopped process left unfinished stays on a line of its own."""
    line = json.dumps(body, sort_keys=True) + "\n"
    with path.open("a+b") as log:
        if log.tell():
            log.seek(-1, 2)
            if log.read(1) != b"\n":
                line = "\n" + line
        log.write(line.encode())


def _lines(path: Path) -> list[dict]:
    """A log's whole lines. One still being written, or left unfinished, is passed over."""
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    lines = []
    for line in text[: text.rfind("\n") + 1].splitlines():
        try:
            lines.append(json.loads(line))
        except ValueError:
            continue
    return lines


def ask_day(
    keep: str | Path,
    day: str | None = None,
    *,
    fetch: Callable[[str], Response] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Response | None:
    """Ask for a day's list of games, and keep the answer as the follower keeps its own.

    The bytes go under their SHA-256 beside the follower's answers, and
    a line in ``days.jsonl`` says which day was asked for, when, and when
    the answer had all arrived. A request that fails leaves a line too,
    and gives None. ``day`` is YYYYMMDD, or None for the source's own.
    """
    keep, url = Path(keep), espn_scoreboard(day)
    ask = fetch if fetch is not None else (lambda address: get(address, clock=clock))
    asked = instant(clock())
    line = {"day": day, "url": url, "asked": stamp(asked)}
    try:
        response = ask(url)
    except (OSError, HTTPException, ValueError) as error:
        failed = {"status": "failed", "error": _said(error), "completed": stamp(instant(clock()))}
        keep.mkdir(parents=True, exist_ok=True)
        _append(keep / DAYS, {**line, **failed})
        return None
    digest = hashlib.sha256(response.body).hexdigest()
    _store(keep, response.body, digest)
    line.update(status="kept", received=stamp(response.received), sha256=digest)
    line["bytes"] = len(response.body)
    if response.served is not None:
        line["served"] = stamp(response.served)
    _append(keep / DAYS, line)
    return response


def days(keep: str | Path) -> list[dict]:
    """Each time a day's list was asked for, in the order they were written."""
    return _lines(Path(keep) / DAYS)


def polls(keep: str | Path, event_id: str | None = None) -> list[dict]:
    """The lines of a follower's poll log, in the order they were written.

    Each is one poll: when it was asked, what arrived and when, and
    what was done with it. Name an event to read only its polls. A
    last line still being written is left out, and so is one that a
    stopped process left unfinished: its answer is kept, and nothing
    says what became of it.
    """
    path = Path(keep) / "polls.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"{keep} has no poll log")
    lines = _lines(path)
    return [line for line in lines if event_id is None or line["event"] == event_id]


def kept(keep: str | Path, digest: str) -> bytes:
    """An answer a follower kept, checked against the SHA-256 it is stored under."""
    if len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
        raise ValueError("an answer is named by its SHA-256")
    body = gzip.decompress((Path(keep) / "raw" / f"{digest}.gz").read_bytes())
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError(f"the kept answer {digest} is not the bytes it is named for")
    return body


def retake(
    keep: str | Path,
    follower: Follower,
    *,
    events: Iterable[str] | None = None,
    rules: SportRules | None = None,
) -> list[Polled]:
    """Take a follower's kept answers again, each with the time it arrived.

    Reads the poll log in ``keep`` in order and gives ``follower`` every
    answer it names, with the receipt time the log recorded for it.
    The follower's ledger is then what following would have written,
    by the rules this code has now: build one over a new ledger to
    rebuild a night, or to read it with a translator or a scoreboard
    reader the night did not have. A poll that got no answer has
    nothing to take. Every answer is checked against its SHA-256, and
    nothing is asked of the source. ``events`` limits it to those IDs.
    """
    wanted = None if events is None else set(events)
    taken = []
    for line in polls(keep):
        if "sha256" not in line or (wanted is not None and line["event"] not in wanted):
            continue
        served = line.get("served")
        response = Response(
            kept(keep, line["sha256"]),
            _time(line["received"]),
            line["url"],
            None if served is None else _time(served),
        )
        event = EventKey.of(follower.intake.scope, line["event"])
        taken.append(follower.take(event, response, asked=_time(line["asked"]), rules=rules))
    return taken


def _time(text: str) -> datetime:
    return instant(datetime.fromisoformat(text.replace("Z", "+00:00")))


def nba_season(day: str) -> str:
    """The season a day belongs to, named for the year it ends in: 20261215 is in 2027."""
    if len(day) != 8 or not day.isdigit():
        raise ValueError("a day is written YYYYMMDD")
    return str(int(day[:4]) + (int(day[4:6]) >= 8))


def main(
    argv=None,
    *,
    fetch: Callable[[str], Response] | None = None,
    sleep=time.sleep,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> int:
    """Follow a day's NBA games that have started, into a ledger and a folder of their own."""
    parser = argparse.ArgumentParser(
        prog="python -m statseye.engine.follow", description=main.__doc__
    )
    parser.add_argument("--ledger", required=True, help="a ledger only this writes")
    parser.add_argument("--keep", required=True, help="a folder for the answers and the poll log")
    parser.add_argument("--day", help="YYYYMMDD. The source's current day if left out")
    parser.add_argument("--interval", type=float, default=10.0)
    parser.add_argument(
        "--settle",
        type=int,
        default=3,
        help="leave a game after this many answers in a row found it over and unchanged",
    )
    parser.add_argument("--rounds", type=int, help="stop after this many rounds")
    parser.add_argument(
        "--wait",
        action="store_true",
        help="also follow games that have not started, each first asked at its listed start",
    )
    parser.add_argument(
        "--hours", type=float, help="stop after about this many hours, whatever is still open"
    )
    parser.add_argument(
        "ids", nargs="*", help="the source's event IDs. All that have started if none"
    )
    args = parser.parse_args(argv)
    ask = fetch if fetch is not None else get
    if args.hours is not None and not args.hours > 0:
        parser.error("--hours is a positive number")
    # The day's list is kept beside the answers, so that what it said can be read again.
    if args.keep:
        Path(args.keep).mkdir(parents=True, exist_ok=True)
        _append(Path(args.keep) / STARTS,
                {"at": stamp(instant(clock())), **running(), "settings": vars(args)})  # fmt: skip
        answer = ask_day(args.keep, args.day, fetch=ask, clock=clock)
        if answer is None:
            print(f"the day's list could not be had: see {Path(args.keep) / DAYS}")
            return 1
    else:
        answer = ask(espn_scoreboard(args.day))
    board = json.loads(answer.body)
    listed = {game["id"]: game for game in espn_games(board)}
    chosen = args.ids or [id for id, game in listed.items() if args.wait or game["state"] != "pre"]
    unknown = [id for id in chosen if id not in listed]
    if unknown:
        parser.error(f"not among that day's games: {', '.join(unknown)}")
    # A game put off or called off never ends, so it is not followed.
    for id in [id for id in chosen if listed[id]["status"] in OFF]:
        game = listed[id]
        print(f"{game['away']} at {game['home']} ({id}): left, the source has it {game['status']}")
        chosen.remove(id)
    if not chosen:
        print("no game of that day has started")
        return 0
    day = args.day or min(listed[id]["starts"] for id in chosen).strftime("%Y%m%d")
    season = nba_season(day)
    events = {EventKey("basketball", "nba", season, id): espn_summary(id) for id in chosen}
    now = instant(clock())
    # A game not yet started is first asked at its listed start, and one named is asked now.
    after = {
        event: (listed[event.event_id]["starts"] - now).total_seconds()
        for event in events
        if args.wait and listed[event.event_id]["state"] == "pre"
    }
    with Ledger(args.ledger) as db:
        follower = Follower(
            Intake(db, Scope("basketball", "nba", season), "espn"),
            lambda body, event: espn_basketball(body, event, keys=True),
            fetch=fetch,
            keep=args.keep,
            clock=clock,
            board=espn_board,
        )
        watched = follower.watch(
            events,
            rules=BASKETBALL_RULES,
            interval=args.interval,
            settle=args.settle,
            limit=args.rounds,
            after=after,
            sleep=sleep,
            most=None if args.hours is None else args.hours * 3600,
        )
    if args.keep:
        # Asked again at the end, for how the day's games ended and any put off since.
        told = (board.get("day") or {}).get("date", "").replace("-", "")
        again = args.day or (told if len(told) == 8 and told.isdigit() else None)
        ask_day(args.keep, again, fetch=ask, clock=clock)
    for event, polls in watched.items():
        game = listed[event.event_id]
        counts = {status: sum(p.status == status for p in polls) for status in STATUSES}
        shown = ", ".join(f"{n} {status}" for status, n in counts.items() if n)
        ended = "ended" if polls and polls[-1].final else "not ended"
        print(f"{game['away']} at {game['home']} ({event.event_id}): {shown}, {ended}")
    return 0


def _said(error: Exception) -> str:
    return f"{type(error).__name__}: {error}"[:300]


__all__ = [
    "STARTS",
    "DAYS",
    "ESPN_NBA",
    "OFF",
    "Follower",
    "Polled",
    "Response",
    "espn_games",
    "espn_scoreboard",
    "espn_summary",
    "ask_day",
    "days",
    "get",
    "kept",
    "main",
    "nba_season",
    "polls",
    "retake",
]


if __name__ == "__main__":
    raise SystemExit(main())
