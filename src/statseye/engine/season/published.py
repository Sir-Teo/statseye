"""The predictions a watch published, opened exactly as they were, and the same made again apart.

    from statseye.engine.season.application import Application
    from statseye.engine.season.published import again, published

    app = Application(places, watch="work/current")    # the folder of a watch, only read
    published(app, app.select())                       # what stands now
    published(app, app.select(), at="2026-12-19T23:00:00Z")   # what stood then
    again(app, app.select(), "tonight")                # the same input, calculated again now

``published`` gives the prediction there by a time: the editions of tonight and
tomorrow as they were kept, the season, and the players' word by day, each
with when it was made, from what, and whether it still stood then, or why
not. Nothing in it is calculated. Where an answer was unavailable it says
why, and gives the last one that was not beside it, marked as that. It also
compares the prediction with the one there a number of days before, and
lists the results read in between.

``again`` makes one day's edition again from the same saved input: the same
records, read as of the same cutoff, with the same draws and seed. It is
marked as made now. It says whether it is the edition published, whole; or the
same in all it says, read from a later copy of the records, which an edition
notes of itself; and where it is neither, which parts differ and whether the
program has changed since.

The two are never mixed: what was published is only read, and what is made
again is never kept and never shown as published.
"""

import shutil
import tempfile
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core import canonical, instant, stamp
from ..future import Unsupported
from .current import Watched, _why
from .edition import changes, edition

DAYS = ("tonight", "tomorrow")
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
    last = app.watch._last()
    if last is None:
        return None, "the watch has predicted nothing yet"
    if (last["sport"], last["competition"]) != (s.sport, s.competition):
        return None, (f"the watch is of {last['sport']}, {last['competition']}, and not of "
                      f"{s.competition}")  # fmt: skip
    return app.watch, None


def _by(watch: Watched, at: datetime | str | None) -> datetime:
    """The time what was published is read as of. None is read as of a time to come."""
    by = watch._at(at)
    if at is not None and by > instant(watch.clock()):
        raise ValueError(f"{stamp(by)} has not come yet")
    return by


def published(app, s, at: str | None = None, back: int = 1) -> dict:
    """What a watch had published by a time, now where none is given, and what moved since the
    prediction there ``back`` days before; see the module."""
    none = {"selection": s.id, "as_of": None, "prediction": None, "answers": None, "tonight": None,
            "tomorrow": None, "season": None, "since": None, "times": []}  # fmt: skip
    if back < 1:
        raise ValueError("a prediction is compared with one a whole number of days before, from 1")
    watch, why = _watch(app, s)
    if watch is None:
        return none | {"why": why}
    by = _by(watch, at)
    made, now = watch.made(by), watch.status(by)
    none["as_of"] = stamp(by)
    if not made:
        return none | {"why": f"nothing had been predicted by {stamp(by)}",
                       "times": _times(watch.made())}  # fmt: skip
    r, kept = made[-1], watch._kept()
    held = {name: None if watch.served(r, name) else _edition(watch, r, name) for name in DAYS}
    good = r if not _why(r, "season") and held["tonight"] else next(
        (x for x in reversed(made) if not _why(x, "season") and not watch.served(x, "season")),
        None)  # fmt: skip
    return none | {
        "prediction": {
            "name": r["name"], "made": r["at"], "cutoff": r["inputs"]["cutoff"],
            "available": r["available"], "because": r["because"], "replay": r["replay"],
            "watermarks": r["inputs"]["watermarks"], "newest": r["inputs"]["newest"],
            "draws": kept["draws"], "seed": kept["seed"], "code": r["code"]},
        "answers": now["answers"], **held,
        "season": None if good is None else _season(watch, good, good is r),
        "since": _since(watch, made, r, back), "times": _times(watch.made()), "why": None,
    }  # fmt: skip


def _edition(watch: Watched, r: Mapping, name: str) -> dict:
    return watch.store.read(r["sport"], r["competition"], r["answers"][name]["edition"])


def _times(made: list[dict]) -> list[dict]:
    """When each prediction was there, for one to be opened: every one there is by now, the
    earliest first."""
    return [{"available": r["available"], "written": r["written"], "because": r["because"],
             "season": r["answers"]["season"]["why"] is None} for r in made]  # fmt: skip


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
    by = _by(watch, at)
    made = watch.made(by)
    if not made:
        return none | {"why": f"nothing had been predicted by {stamp(by)}"}
    r, kept = made[-1], watch._kept()
    a = r["answers"][which]
    none["published"] = {"edition": a["edition"], "available": r["available"], "day": a["day"],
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
    from .application import Application

    key = (r["sport"], r["competition"])
    pin = watch.folder / "pins" / r["inputs"]["pin"]
    if app.opener is not None and (pin / "pinned.json").exists():
        with tempfile.TemporaryDirectory() as folder:
            try:
                own = app.opener(_taken(pin, Path(folder) / "pin"))
            except (OSError, Unsupported):
                own = None  # Taken away as it was copied.
            if own is not None:
                one = Application([own], patience=None, frozen={
                    k: v for k, v in app.frozen.items() if k == key})  # fmt: skip
                return "the watch's own copy", edition(one, one.select(asked), day=day)
    chosen = app.select(asked)
    return "this application's records", edition(app, chosen, day=day)


def _taken(pin: Path, into: Path) -> Path:
    """A pin copied into a folder of its own, as the watch takes its pins away as it goes on."""
    shutil.copytree(pin, into)
    if not (into / "pinned.json").exists():
        raise Unsupported(f"{pin} was taken away while it was copied")
    return into


def latest(folder: str | Path, into: Path) -> Path:
    """The latest pin a watch keeps, copied into a folder of its own."""
    watch = Watched(folder)
    watch._kept()  # Refused where it is no watch's.
    for r in reversed(watch.made()):
        pin = watch.folder / "pins" / r["inputs"]["pin"]
        if not (pin / "pinned.json").exists():
            continue
        try:
            return _taken(pin, into)
        except (OSError, Unsupported, shutil.Error):
            shutil.rmtree(into, ignore_errors=True)
    raise Unsupported(f"{folder} keeps no pin to read the season from")


__all__ = ["DAYS", "again", "latest", "published"]
