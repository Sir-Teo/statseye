"""Every sport the engine plays, run through the service the same way, and how each held up.

    python -m statseye.engine.season reliability OUT
    python -m statseye.engine.season reliability OUT --live S --follower F

Each invented competition is brought in as it was recorded, each fact at
the time it arrived, by a service in recorded time. It is run twice:
once straight through, and once killed halfway, its sign of life lost,
and started again. The same is then asked of every sport:

| Check | What must hold |
|---|---|
| nothing lost | everything recorded by the end asked for is in the service's own ledger, and nothing else |
| made again | each projection sampled says the same when made again from what it rested on |
| as if nothing happened | the last projection of each run is the one made at its time from the record alone |
| recovered | after the kill the service said it ended without a word, and brought in what came after |
| on time | where nothing hindered it, no news waited longer than the bound |
| fresh | no stretch, to the end asked for, went longer without a projection than the pace allows |

The kill leaves nothing open: every ledger is closed and the run is
opened again from its files, as a new program would.

No connection is opened and nothing is written outside ``OUT``. With a
live service's folder, its nights are reported beside the sports. The
report grades no projection against how anything ended.
"""

import json
import statistics
from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from ...core import Scope, canonical, instant, stamp
from ...ledger import Ledger
from .service import Damaged, Pace, Replay, Service, Turned, _status, incidents, measures
from .timeline import Projector, Records, Store, _chances

SPORTS = ("basketball", "soccer", "tennis", "football")
PACE = Pace(turn=900.0, gap=1800.0, every=12 * 3600.0, wait=900.0, most=3600.0, silent=3600.0)
"""Recorded time goes by in quarter hours. A season is weeks long."""
_EVER = datetime.max.replace(tzinfo=UTC)


class Killed(BaseException):
    """What a program that is killed does not live to catch."""


class Run:
    """One sport's records brought into a service of its own, in recorded time."""

    def __init__(self, place, folder: Path, *, draws: int, seed: int, pace: Pace = PACE):
        self.place, self.folder, self.draws, self.seed, self.pace = place, folder, draws, seed, pace
        self.until: datetime | None = None
        """The end it was run to."""
        self.killed: datetime | None = None
        self.recorded = place.open()
        (source,) = self.recorded.sources
        if source.plays is not None:
            raise ValueError(f"{place.title} keeps its plays apart, which this does not bring in")
        rules = self.recorded.competition
        self.scope = Scope(rules.sport, rules.key, rules.season)
        folder.mkdir(parents=True, exist_ok=True)
        self.own = Ledger(folder / "heard.sqlite")
        self.records = Records(rules, [replace(source, ledger=self.own)])
        self.supply = Replay(source.ledger, self.own, self.scope)

    def service(self) -> Service:
        # Recorded time goes on from the last thing that was done in it.
        times = [self.place.start]
        try:
            before = _status(self.folder)
        except Damaged:
            before = None
        if before is not None:
            times.append(instant(before["beat"]))
        times += [instant(b["provenance"]["replay"]) for b in self.own.batches()]
        log = self.folder / "projections"
        if (log / "about.json").is_file():
            times += [instant(x["record"]["at"]) for x in Store(log, reads=True).lines()[-1:]]
        clock = Turned(max(times))
        return Service(
            self.folder,
            lambda store: Projector(self.records, self.place.provider, draws=self.draws,
                                    seed=self.seed, store=store),
            supply=self.supply, pace=self.pace, clock=clock, sleep=clock.sleep,
        )  # fmt: skip

    def close(self) -> None:
        self.own.close()
        for source in self.recorded.sources:
            source.ledger.close()


def rehearse(place, folder, *, until: datetime, kill: datetime | None = None, draws: int = 200,
             seed: int = 42, pace: Pace = PACE) -> Run:  # fmt: skip
    """One sport run to ``until``. With ``kill``, killed then, its sign of life lost, and started again.

    Started again, it is opened anew from its files, as a new program would be.
    """
    run = Run(place, Path(folder), draws=draws, seed=seed, pace=pace)
    if kill is not None:
        try:
            try:
                with run.service() as service:
                    service.run(kill)
                    raise Killed
            finally:
                run.close()
        except Killed:
            pass
        # The power went with it: the last sign of life was never written whole.
        (run.folder / "status.json").write_bytes(b"")
        run = Run(place, Path(folder), draws=draws, seed=seed, pace=pace)
    run.until, run.killed = until, kill
    with run.service() as service:
        service.run(until)
    return run


def first_news(place) -> datetime:
    """When the first thing is told after the competition opens. Before, it is only waited for."""
    records = place.open()
    try:
        (source,) = records.sources
        told = [f.received_at for f in source.ledger.view(source.scope).changes(_EVER)
                if f.received_at > place.start]  # fmt: skip
    finally:
        for source in records.sources:
            source.ledger.close()
    return min(told, default=place.start)


def checks(run: Run, *, killed: bool, again: int = 8) -> dict[str, str | None]:
    """What must hold of a run, each with what is wrong with it, or None."""
    store = Store(run.folder / "projections", reads=True)
    projector = Projector(run.records, run.place.provider, draws=run.draws, seed=run.seed,
                          store=store)  # fmt: skip
    made = projector.projections
    good = [p for p in made if not p.refused]
    # To the end it was run to, which may be well after the last projection.
    end = run.until or (made[-1].at if made else run.place.start)
    return {
        "nothing lost": _lost(run, end),
        "made again": _again(run, good, again),
        "as if nothing happened": _calm(run, good),
        "recovered": _recovered(run, killed, end),
        "on time": _on_time(run),
        "fresh": _fresh(run, made, end),
    }


def _lost(run: Run, end: datetime) -> str | None:
    told = [f for f in run.supply.facts if f.received_at <= end]
    held = list(run.own.view(run.scope).changes(_EVER))
    if held != told:
        missing = sum(f not in held for f in told)
        return (f"{missing} of {len(told)} facts told by {stamp(end)} are not there, "
                f"and {sum(f not in told for f in held)} are that were not told")  # fmt: skip
    return None


def _fresh(run: Run, made: list, end: datetime) -> str | None:
    """Whether a projection was made at least as often as the pace says, news or not."""
    if not made:
        return "no projection was made"
    most = run.pace.every + run.pace.turn
    times = [run.place.start, *(p.at for p in made), end]
    worst = max(pairwise(times), key=lambda x: x[1] - x[0])
    if (worst[1] - worst[0]).total_seconds() > most:
        hours = (worst[1] - worst[0]).total_seconds() / 3600
        return f"{hours:.1f} hours without a projection from {stamp(worst[0])}"
    return None


def _again(run: Run, good: list, count: int) -> str | None:
    fresh = Projector(run.records, run.place.provider, draws=run.draws, seed=run.seed)
    step = max(1, len(good) // max(count, 1))
    for p in good[::step]:
        try:
            future = fresh.future(p)
        except ValueError as why:
            return f"{p.record['at']}: {why}"
        if canonical(_chances(future)) != canonical(p.record["chances"]):
            return f"{p.record['at']}: made again, it says something else"
    return None


def _calm(run: Run, good: list) -> str | None:
    if not good:
        return "no projection was made"
    last = good[-1]
    calm = Projector(run.recorded, run.place.provider, draws=run.draws, seed=run.seed)
    right = calm.at(last.at)
    if right.refused:
        return f"made from the record alone it is refused: {right.refused}"
    if canonical(right.record["chances"]) != canonical(last.record["chances"]):
        return "its chances are others"
    return None


def _recovered(run: Run, killed: bool, end: datetime) -> str | None:
    kinds = [i["kind"] for i in incidents(run.folder) if i["about"] == "service"]
    if kinds != (["started", "recovered", "stopped"] if killed else ["started", "stopped"]):
        return f"the service said: {', '.join(kinds)}"
    if killed and run.killed is not None:
        after = [f for f in run.supply.facts if run.killed < f.received_at <= end]
        brought = [b for b in run.own.batches() if instant(b["provenance"]["replay"]) > run.killed]
        if after and not brought:
            return f"{len(after)} facts came after the kill, and none was brought in"
    return None


def _on_time(run: Run) -> str | None:
    late = [(m["at"], w - m["bound"]) for m in measures(run.folder) if not m["hindered"]
            for w, _ in m["waits"] if w > m["bound"] + 0.1]  # fmt: skip
    if late:
        at, by = max(late, key=lambda x: x[1])
        return f"{len(late)} times, at the worst by {by:.1f} seconds at {at}"
    return None


def figures(run: Run) -> dict:
    """How the run went: projections, refusals, flags, and how long each took."""
    lines = measures(run.folder)
    store = Store(run.folder / "projections", reads=True)
    records = [line["record"] for line in store.lines()]
    took = sorted(m["took"] for m in lines)
    flags: dict[str, int] = {}
    for r in records:
        for kind, *_ in r["flags"]:
            flags[kind] = flags.get(kind, 0) + 1
    return {
        "projections": len(records),
        "refused": sum(r["refused"] is not None for r in records),
        "took": None if not took else {
            "median": round(statistics.median(took), 3), "most": round(took[-1], 3)},
        "flags": dict(sorted(flags.items())),
        "brought in": len(list(run.own.view(run.scope).changes(_EVER))),
        "incidents": [f"{i['kind']} {i['about']}" for i in incidents(run.folder)],
    }  # fmt: skip


def report(folder, sports: Iterable[str] = SPORTS, *, days: float = 14.0, draws: int = 200,
           seed: int = 42, live: Path | None = None, follower: Path | None = None) -> dict:  # fmt: skip
    """Each sport run straight through and with a kill, the checks on both, and the live nights.

    ``days`` are counted from the first news after the competition opens.
    """
    from . import places

    folder = Path(folder)
    found: dict = {"made": stamp(datetime.now(UTC)), "days": days, "draws": draws, "sports": {}}
    for place in places.invented(folder / "records", sports):
        if place.open is None:
            found["sports"][place.sport] = {
                "unavailable": "its invented competition has no season in a ledger to run"}  # fmt: skip
            continue
        # The service begins when the competition opens, and the days are counted from the news.
        news = first_news(place)
        until = min(place.end, news + timedelta(days=days))
        kill = news + (until - news) / 2
        told = {}
        for name, killed in (("straight", None), ("killed", kill)):
            run = rehearse(place, folder / place.sport / name, until=until, kill=killed,
                           draws=draws, seed=seed)  # fmt: skip
            try:
                told[name] = {"checks": checks(run, killed=killed is not None),
                              "figures": figures(run)}  # fmt: skip
            finally:
                run.close()
        found["sports"][place.sport] = {
            "from": stamp(place.start),
            "news": stamp(news),
            "until": stamp(until),
            "killed at": stamp(kill),
            **told,
        }
    if live is not None:
        from .live import report as nights

        found["live"] = nights(live, follower)
    found["ran"] = [k for k, v in found["sports"].items() if "unavailable" not in v]
    # With no sport run, nothing was checked, and that is not everything holding.
    found["held"] = bool(found["ran"]) and all(
        x is None for sport in found["ran"] for name in ("straight", "killed")
        for x in found["sports"][sport][name]["checks"].values()
    )  # fmt: skip
    (folder / "reliability.json").write_text(json.dumps(found, indent=1) + "\n")
    return found


def text(found: Mapping) -> str:
    """A report as lines to read."""
    lines = [f"Every sport over {found['days']:g} days of recorded time, {found['draws']} draws"]
    for sport, told in found["sports"].items():
        if "unavailable" in told:
            lines.append(f"{sport}: unavailable, {told['unavailable']}")
            continue
        lines.append(f"{sport}: news from {told['news'][:16]} to {told['until'][:16]}, "
                     f"killed at {told['killed at'][:16]}")  # fmt: skip
        for name in ("straight", "killed"):
            run = told[name]
            took = run["figures"]["took"] or {}
            lines.append(f"  {name}: {run['figures']['brought in']} facts brought in, "
                         f"{run['figures']['projections']} projections, "
                         f"{run['figures']['refused']} refused, {took.get('median')} s at the median")  # fmt: skip
            for check, wrong in run["checks"].items():
                lines.append(
                    f"    {'no ' if wrong else 'yes'} {check}{': ' + wrong if wrong else ''}"
                )
    if "live" in found:
        from .live import text as nights

        lines += ["", "Live nights", nights(found["live"])]
    if not found["ran"]:
        lines.append("no sport was run, so nothing was checked")
    lines.append("everything held" if found["held"] else "something did not hold")
    return "\n".join(lines)


__all__ = ["PACE", "SPORTS", "Run", "checks", "figures", "first_news", "rehearse", "report", "text"]
