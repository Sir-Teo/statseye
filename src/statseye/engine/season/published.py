"""The predictions a watch published, opened exactly as they were, and the same made again apart.

    from statseye.engine.season.application import Application
    from statseye.engine.season.published import again, published

    app = Application(places, watch="work/current")    # the folder of a watch, only read
    published(app, app.select())                       # what stands now
    published(app, app.select(), at="2026-12-19T23:00:00Z")   # what stood then
    published(app, app.select(), at="20261219T225103114201Z")  # one prediction, by its name
    timeline(app, app.select())                        # every prediction there is by now
    again(app, app.select(), "tonight")                # the same input, calculated again now
    seasons(app, app.select(), at=None).future         # its own simulated seasons, to ask anything

``published`` gives the prediction there by a time: the editions of tonight and
tomorrow as they were kept, the season, and the players' word by day, each
with when it was made, from what, and whether it still stood then, or why
not. Nothing in it is calculated. Where an answer was unavailable it says
why, and gives the last one that was not beside it, marked as that. It also
compares the prediction with the one there a number of days before, and
lists the results read in between.

As of a time, ``published`` holds nothing that came later, not even that
there was anything: read again after the next prediction it is the same, word
for word. Now moves on as the watch publishes, and a time can have more than one
prediction that came to it together. A name is one prediction for good: what
is asked of it is asked of that one, or, where it is gone, of none, with why.
``timeline`` is the list of every prediction there is to open. It
is of now, and says so. It also names each prediction that no longer reads
back as it was published, which is not shown, and each that no receipt says
was published.

``again`` makes one day's edition again from the same saved input: the same
records, read as of the same cutoff, with the same draws and seed. It is
marked as made now. It says whether it is the edition published, whole; or the
same in all it says, read from a later copy of the records, which an edition
notes of itself; and where it is neither, which parts differ and whether the
program has changed since.

The two are never mixed: what was published is only read, and what is made
again is never kept and never shown as published.

``seasons`` gives the simulated seasons of one prediction, for questions that
were not asked when it was made. They are played again from its own saved
input, and are given only where they are the very seasons it was published
with, by the name every answer of it gives. Where the records or the program
have changed since, so that they would be others, it says so and gives none:
an answer from other seasons would not be that prediction's.
"""

import os
import shutil
import tempfile
import threading
import weakref
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core import canonical, instant, stamp
from ..future import Unsupported
from .current import LOST, NAME, Stand, Watched, _why
from .edition import changes, edition

DAYS = ("tonight", "tomorrow")
OPEN = 3
"""Predictions kept open to be asked of, each with its own copy of its saved input."""
APART = ("id", "changes")
"""What of an edition says nothing of the prediction: its name, which is the digest of the rest,
and what it was compared with."""


def _said(e: Mapping) -> dict:
    """What an edition says, part by part, but for where the copy of the records it was read from
    stood: the same records are read from a later copy too."""
    said = {k: v for k, v in e.items() if k not in APART}
    trust = said["confidence"]
    fresh = {k: v for k, v in trust["fresh"].items() if k != "watermarks"}
    return {k: canonical(v) for k, v in (said | {"confidence": {**trust, "fresh": fresh}}).items()}


def _watch(app, s) -> tuple[Watched | None, str | None]:
    """The watch whose folder the application reads, where it watches this competition."""
    if app.watch is None:
        return None, "no watch's folder was given"
    last, lost = app.watch._latest()
    if last is None:
        return None, f"{LOST}: {lost}" if lost else "the watch has predicted nothing yet"
    if (last["sport"], last["competition"]) != (s.sport, s.competition):
        return None, (f"the watch is of {last['sport']}, {last['competition']}, and not of "
                      f"{s.competition}")  # fmt: skip
    return app.watch, None


def _by(watch: Watched, at: datetime | str | None) -> tuple[Stand | None, str | None]:
    """What was published as of a time, now, or one prediction by its name; or why that one
    cannot be opened. None is read as of a time to come."""
    if isinstance(at, str) and NAME.fullmatch(at):
        try:
            return watch.stand(at), None
        except ValueError as why:
            return None, str(why)
    held = watch.stand(at)
    if at is not None and held.at > instant(watch.clock()):
        raise ValueError(f"{stamp(held.at)} has not come yet")
    return held, None


def published(app, s, at: str | None = None, back: int = 1) -> dict:
    """What a watch had published by a time, now where none is given, or one prediction by its
    name, and what moved since the prediction there ``back`` days before; see the module."""
    none = {"selection": s.id, "as_of": None, "prediction": None, "answers": None, "tonight": None,
            "tomorrow": None, "season": None, "since": None, "times": []}  # fmt: skip
    if back < 1:
        raise ValueError("a prediction is compared with one a whole number of days before, from 1")
    watch, why = _watch(app, s)
    if watch is None:
        return none | {"why": why}
    stood, why = _by(watch, at)
    if stood is None:
        return none | {"why": why}
    none["as_of"] = stamp(stood.at)
    made, why = _by_then(stood)
    if why is not None:
        return none | {"times": _times(made), "why": why}
    r, kept, now = made[-1], watch._kept(), watch.status(stood)
    held = {name: None if watch.served(r, name) else _edition(watch, r, name) for name in DAYS}
    good = r if not _why(r, "season") and held["tonight"] else next(
        (x for x in reversed(made) if not _why(x, "season") and not watch.served(x, "season")),
        None)  # fmt: skip
    return none | {
        "prediction": {
            "name": r["name"], "made": r["at"], "cutoff": r["inputs"]["cutoff"],
            "ready": r["ready"], "available": r["available"], "earliest": r["earliest"],
            "proof": r["proof"], "uncertain": r["uncertain"],
            "proved": r["proved"], "because": r["because"], "replay": r["replay"],
            "watermarks": r["inputs"]["watermarks"], "newest": r["inputs"]["newest"],
            "draws": kept["draws"], "seed": kept["seed"], "code": r["code"]},
        "answers": now["answers"], **held,
        "season": None if good is None else _season(watch, good, good is r),
        "since": _since(watch, made, r, back), "times": _times(made), "why": None,
    }  # fmt: skip


def _by_then(stood: Stand) -> tuple[list[dict], str | None]:
    """Every prediction published by a time, or why the last of them cannot be opened."""
    made, lost = stood.made, stood.lost
    if lost and (not made or lost[-1]["name"] > made[-1]["name"]):
        return made, f"{LOST}: {lost[-1]['why']}"
    return made, None if made else f"nothing had been predicted by {stamp(stood.at)}"


def timeline(app, s) -> dict:
    """Every prediction there is to open, the earliest first, as things are now and not as of any
    earlier time."""
    none = {"selection": s.id, "read": None, "times": [], "lost": [], "unconfirmed": []}
    watch, why = _watch(app, s)
    if watch is None:
        return none | {"why": why}
    stood = watch.stand()
    return none | {
        "read": stamp(stood.at),
        "times": _times(stood.made), "lost": stood.lost, "unconfirmed": [
            {"name": r["name"], "since": r["written"]} for r in watch.unconfirmed()],
        "why": None}  # fmt: skip


def _times(made: list[dict]) -> list[dict]:
    """Each of some predictions by its name, when it was there, and why it was made."""
    return [{"name": r["name"], "available": r["available"], "because": r["because"],
             "season": r["answers"]["season"]["why"] is None} for r in made]  # fmt: skip


def _edition(watch: Watched, r: Mapping, name: str) -> dict:
    return watch.store.read(r["sport"], r["competition"], r["answers"][name]["edition"])


def _season(watch: Watched, r: Mapping, latest: bool) -> dict:
    """Every team's chances in the last season simulated, from its own prediction."""
    e = _edition(watch, r, "tonight")
    return {"latest": latest, "available": r["available"], "cutoff": r["inputs"]["cutoff"],
            "edition": e["id"], "simulation": e["simulation"], "chances": e["season"]}  # fmt: skip


def _since(watch: Watched, made: list[dict], r: Mapping, back: int) -> dict:
    """What moved between a prediction and the last there ``back`` days before it; or, where the
    watch is younger than that, the first. Each of its two days is compared with the same day
    then, where that was one of the two, and the season with the season then."""
    want = instant(r["available"]) - timedelta(days=back)
    held = [x for x in made if x is not r and not _why(x, "season")]
    empty = {"wanted": stamp(want), "available": None, "cutoff": None, "seconds": None,
             "games": [], "teams": [], "results": [], "why": None}  # fmt: skip
    if why := _why(r, "season") or watch.served(r, "season") or watch.served(r, "tomorrow"):
        return empty | {"why": why}
    early = [x for x in held if instant(x["available"]) <= want]
    # The latest there by then, or else the first there since, that still reads back whole.
    was = next((x for x in (*reversed(early), *held[len(early):])
                if not watch.served(x, "season") and not watch.served(x, "tomorrow")), None)  # fmt: skip
    if was is None:
        return empty | {"why": "no earlier prediction simulated the season"}
    then = {was["answers"][name]["day"]: _edition(watch, was, name) for name in DAYS}
    games, teams = [], []
    for name in DAYS:
        e = _edition(watch, r, name)
        same = then.get(e["for"])
        if same is not None:
            # A game known then by its schedule's name may be known by its listing's since.
            known = {n: id for id, g in r["answers"][name]["games"].items() for n in g["names"]}
            same = same | {"games": [g | {"id": known.get(g["id"], g["id"])}
                                     for g in same["games"]]}  # fmt: skip
            games += [{"day": e["for"], **g} for g in changes(e, same)["games"]
                      if g["was"] != g["now"] or g["home"]["change"]]  # fmt: skip
        if name == "tonight":
            teams = changes(e, same or next(iter(then.values())))["teams"]
    return empty | {
        "available": was["available"], "cutoff": was["inputs"]["cutoff"],
        "seconds": (instant(r["available"]) - instant(was["available"])).total_seconds(),
        "games": games, "teams": teams, "results": _results(watch, made, was, r),
    }  # fmt: skip


def _results(watch: Watched, made: list[dict], was: Mapping, r: Mapping) -> list[dict]:
    """Each game whose result was read after one prediction and by another, with its result where
    an edition kept since gives it."""
    new = set(r["settled"]) - set(was["settled"])
    found: dict[str, dict] = {}
    for x in reversed(made[made.index(was):made.index(r) + 1]):  # fmt: skip
        if len(found) == len(new):
            break
        for name in DAYS:
            here = {key: id for id, g in x["answers"][name]["games"].items()
                    for key in {id, *g["names"]} & new if key not in found}  # fmt: skip
            if not here or watch.served(x, name):
                continue
            rows = {g["id"]: g for g in _edition(watch, x, name)["games"]}
            for key, id in here.items():
                found[key] = {"game": key, **{
                    k: rows[id][k] for k in ("home", "away", "starts", "result")}}  # fmt: skip
    rest = {"home": None, "away": None, "starts": None, "result": None}
    rows = [found.get(i) or {"game": i, **rest} for i in new]
    return sorted(rows, key=lambda g: (g["starts"] or "", g["game"]))


# The same made again.


def again(app, s, which: str = "tonight", at: str | None = None) -> dict:
    """One day of the prediction there by a time, made again now from the same saved input: the
    watch's own pin where it is kept, or the application's records where they reach that far.
    Says whether it is the edition published, and if not, which parts differ."""
    from ..version import running

    if which not in DAYS:
        raise KeyError(f"there is no day called {which!r}. These are: {', '.join(DAYS)}")
    none = {"selection": s.id, "which": which, "published": None, "calculated": None,
            "whole": None, "same": None, "differs": [], "from": None, "code": None, "edition": None}  # fmt: skip
    watch, why = _watch(app, s)
    if watch is None:
        return none | {"why": why}
    stood, why = _by(watch, at)
    made, why = _by_then(stood) if stood is not None else ([], why)
    if why is not None:
        return none | {"why": why}
    r, kept = made[-1], watch._kept()
    a = r["answers"][which]
    none["published"] = {"name": r["name"], "edition": a["edition"], "available": r["available"], "day": a["day"],
                         "cutoff": r["inputs"]["cutoff"], "code": r["code"]}  # fmt: skip
    asked = {"sport": s.sport, "competition": s.competition, "cutoff": r["inputs"]["cutoff"],
             "draws": kept["draws"], "seed": kept["seed"]}  # fmt: skip
    try:
        source, e, when = app._job(
            ("again", r["name"], which),
            lambda tell: (*_made(app, watch, r, asked, a["day"]), datetime.now(UTC)))  # fmt: skip
    except (Unsupported, ValueError) as why:
        return none | {"why": f"it cannot be made again: {why}"}
    lost = watch.served(r, which)
    was = None if lost else _edition(watch, r, which)
    differs = []
    if was is not None:
        now, then = _said(e), _said(was)
        differs = sorted(k for k in {*now, *then} if now.get(k) != then.get(k))
    return none | {
        "calculated": stamp(when), "whole": e["id"] == a["edition"],
        "same": e["id"] == a["edition"] if was is None else not differs,
        "differs": differs, "from": source, "edition": e,
        "code": {"published": r["code"], "now": running(), "same": r["code"] == running()},
        "why": lost,
    }  # fmt: skip


def _made(app, watch: Watched, r: Mapping, asked: Mapping, day: str) -> tuple[str, dict]:
    """An edition from the records a prediction was made from, and which they were."""
    with tempfile.TemporaryDirectory() as folder:
        source, own = _records(app, watch, r, Path(folder))
        return source, edition(own, own.select(asked), day=day)


def _records(app, watch: Watched, r: Mapping, folder: Path) -> tuple[str, object]:
    """An application on the records a prediction was made from, and which they were: the watch's
    own pin, copied into a folder, where it is kept; or the application's own."""
    from .application import Application

    key = (r["sport"], r["competition"])
    pin = watch.folder / "pins" / r["inputs"]["pin"]
    if app.opener is not None and (pin / "pinned.json").exists():
        try:
            own = app.opener(_taken(pin, folder / "pin"))
        except (OSError, Unsupported):
            own = None  # Taken away as it was copied.
        if own is not None:
            return "the watch's own copy", Application([own], patience=None, frozen={
                k: v for k, v in app.frozen.items() if k == key})  # fmt: skip
    return "this application's records", app


# Asked of its own seasons.


@dataclass(frozen=True)
class Seasons:
    """One published prediction opened to be asked: its record, and an application on its own
    saved input whose simulated seasons are the ones it was published with."""

    record: Mapping
    latest: bool
    """Whether it is the last there was by then. An earlier one is opened where that has none."""
    source: str
    app: object
    selection: object
    folder: object
    """The copy of its saved input, which goes when this does."""

    @property
    def future(self):
        return self.app.world(self.selection).before

    def to_dict(self) -> dict:
        r = self.record
        return {"name": r["name"], "available": r["available"], "latest": self.latest,
                "cutoff": r["inputs"]["cutoff"], "simulation": self.future.id,
                "code": r["code"], "from": self.source}  # fmt: skip


class _Folder:
    """A folder of this program's own, gone once nothing has it any more."""

    def __init__(self):
        self.path = Path(tempfile.mkdtemp(prefix="statseye-prediction-"))
        weakref.finalize(self, shutil.rmtree, self.path, ignore_errors=True)


_opening = threading.Lock()


def seasons(app, s, at: str | None = None) -> Seasons:
    """The prediction there by a time, now where none is given, opened to be asked; see the
    module. Of those there by then it is the last that simulated the season. One given by its
    name is that one, and no other stands in for it. Refused where it cannot be read, or its
    seasons would not be the ones published."""
    watch, why = _watch(app, s)
    if watch is None:
        raise Unsupported(f"no prediction can be asked: {why}")
    if s.scenario or s.turned:
        raise Unsupported("a published prediction is asked as it was published, with nothing put "
                          "in: take the scenario out of the selection")  # fmt: skip
    stood, why = _by(watch, at)
    made, why = _by_then(stood) if stood is not None else ([], why)
    if why is not None:
        raise Unsupported(f"no prediction can be asked: {why}")
    r = next((x for x in reversed(made)
              if not _why(x, "season") and not watch.served(x, "season")), None)  # fmt: skip
    if isinstance(at, str) and NAME.fullmatch(at) and r is not made[-1]:
        why = _why(made[-1], "season") or watch.served(made[-1], "season")
        raise Unsupported(f"the prediction {at} has no season to ask: {why}" + (
            f". The last before it that has one is {r['name']}" if r else ""))  # fmt: skip
    if r is None:
        raise Unsupported("no prediction by then simulated the season: "
                          f"{_why(made[-1], 'season') or watch.served(made[-1], 'season')}")  # fmt: skip
    with _opening:
        held = vars(app).setdefault("_asked_of", OrderedDict())
        found = held.get(r["name"])
        if found is not None:
            held.move_to_end(r["name"])
    if found is None:
        found = app._job(("seasons", r["name"]), lambda tell: _seasons(app, watch, r, s, tell))
        with _opening:
            held[r["name"]] = found
            while len(held) > OPEN:
                held.popitem(last=False)
        with app._lock:
            app._jobs.pop(("seasons", r["name"]), None)
    record, source, own, selection, folder = found
    return Seasons(record, r is made[-1], source, own, selection, folder)


def before(app, s, want: datetime, than: str) -> str | None:
    """Of the predictions before one, given by its name, the last with a season that was there by
    a time, by its name; where the watch is younger than that, the first with one. None where
    there is none."""
    watch, why = _watch(app, s)
    if watch is None:
        raise Unsupported(f"no prediction can be asked: {why}")
    made = [x for x in watch.stand(than).made[:-1]
            if not _why(x, "season") and not watch.served(x, "season")]  # fmt: skip
    early = [x for x in made if instant(x["available"]) <= want]
    found = early[-1] if early else made[0] if made else None
    return found and found["name"]


def _seasons(app, watch: Watched, r: Mapping, s, tell: Callable[[str], None]) -> tuple:
    kept, folder = watch._kept(), _Folder()
    tell("playing the prediction's own seasons again")
    source, own = _records(app, watch, r, folder.path)
    selection = own.select({"sport": s.sport, "competition": s.competition,
                            "cutoff": r["inputs"]["cutoff"], "draws": kept["draws"],
                            "seed": kept["seed"]})  # fmt: skip
    world, wanted = own.world(selection), r["answers"]["season"]["simulation"]
    if world.before is None or world.before.id != wanted:
        came = world.refused or f"they come out as {world.before.id[:12]}"
        raise Unsupported(f"the seasons of the prediction there at {r['available']} cannot be "
                          f"made again as they were published, as {wanted[:12]}, from {source}: "
                          f"{came}. An answer from others would not be that prediction's")  # fmt: skip
    return r, source, own, selection, folder


def _taken(pin: Path, into: Path) -> Path:
    """A pin copied into a folder of its own, as the watch takes its pins away as it goes on."""
    shutil.copytree(pin, into)
    if not (into / "pinned.json").exists():
        raise Unsupported(f"{pin} was taken away while it was copied")
    return into


def latest(folder: str | Path, into: str | Path) -> Path:
    """The latest pin a watch keeps, copied to a new folder. One that is there already is refused
    and left as it is: the copy is made beside it, in a folder of this call's own, which is the
    only one ever taken away."""
    watch, into = Watched(folder), Path(into)
    watch._kept()  # Refused where it is no watch's.
    if into.resolve().is_relative_to(watch.folder.resolve()):
        raise ValueError(f"{into} is in the watch's folder, which is only read")
    if os.path.lexists(into):
        raise ValueError(f"{into} is there already: the copy is made in a new folder")
    into.parent.mkdir(parents=True, exist_ok=True)
    for r in reversed(watch.made()):
        pin = watch.folder / "pins" / r["inputs"]["pin"]
        if not (pin / "pinned.json").exists():
            continue
        with tempfile.TemporaryDirectory(dir=into.parent, prefix=f".{into.name}.") as own:
            try:
                taken = _taken(pin, Path(own) / "pin")
            except (OSError, Unsupported):
                continue  # Taken away as it was copied: the one before it, then.
            try:
                into.mkdir()  # Claimed, or somebody else's since.
            except FileExistsError:
                raise ValueError(f"{into} is there already: the copy is made in a new "
                                 "folder") from None  # fmt: skip
            try:
                taken.rename(into)  # Over the empty folder just made, and no other.
            except OSError:
                into.rmdir()
                raise
            return into
    raise Unsupported(f"{folder} keeps no pin to read the season from")


__all__ = ["DAYS", "Seasons", "again", "latest", "published", "seasons", "timeline"]
