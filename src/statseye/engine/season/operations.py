"""How well a service runs, worked out from what it wrote down of itself.

    told = operations("projections/nba")
    told.quantities["latency"]          # n, p50, p95, p99 and most, in seconds
    told.state                          # ok, degraded, failing, silent, stopped or none

Everything is read from the service's folder, by any program and at any
time, and nothing in it is changed. A percentile is the smallest value
that at least that share of all of them do not exceed, so it is always
one that was measured. With fewer than a hundred the 99th is the most
there was, and ``n`` says how many there were.
"""

from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from math import ceil
from pathlib import Path

from ...core import instant, stamp
from .service import incidents, look, measures

NAMES = {
    "latency": ("From news to a projection", "seconds from when a record was received to the end "
                "of the first projection that counts it"),
    "age": ("Age of the evidence", "seconds since anything was heard of a game under way, "
            "when a projection was made"),
    "took": ("Time a projection takes", "seconds"),
    "polled": ("Time a round of asking takes", "seconds"),
    "recovery": ("Recovery after a crash", "seconds from the program's start to the end of its "
                 "first projection"),
    "memory": ("Memory held", "megabytes, after a projection"),
    "open": ("Seasons with no answer", "the largest share of seasons that ties leave without one"),
    "unsettled": ("Contradictions not settled", "games whose accounts disagree, at a projection"),
    "corrections": ("Corrections taken in", "records told again, by projection"),
}  # fmt: skip
"""What is measured: what it is called, and what one value is."""


@dataclass(frozen=True, slots=True)
class Spread:
    """How some measured values are spread."""

    n: int
    p50: float
    p95: float
    p99: float
    most: float

    @classmethod
    def of(cls, values: Iterable[tuple[float, int]]) -> "Spread | None":
        """From values and how often each was measured. None for none."""
        held = sorted((v, k) for v, k in values if k > 0)
        n = sum(k for _, k in held)
        if not n:
            return None

        def at(share: int) -> float:
            rank, seen = ceil(share * n / 100), 0
            for value, count in held:
                seen += count
                if seen >= rank:
                    return value
            raise AssertionError("a rank is no more than how many there are")

        return cls(n, at(50), at(95), at(99), held[-1][0])


@dataclass(frozen=True)
class Operations:
    """A service's own figures over some time, and how it is now."""

    state: str
    why: tuple[str, ...]
    since: str | None
    until: str | None
    projections: int
    refused: int
    crashes: int
    late: int
    """Records that waited longer than was promised while nothing failed."""
    hindered: int
    """Records that came while something failed or the program was down. No time is promised."""
    quantities: Mapping[str, Spread | None] = field(default_factory=dict)
    series: tuple[Mapping, ...] = ()
    """Each projection's own figures, in order."""
    incidents: tuple[Mapping, ...] = ()
    now: Mapping | None = None
    """The figures of the last projection."""

    def to_dict(self) -> dict:
        body = {k: list(v) if isinstance(v, tuple) else v for k, v in vars(self).items()}
        body["quantities"] = {
            k: {"name": NAMES[k][0], "one": NAMES[k][1], **({} if v is None else asdict(v))}
            for k, v in self.quantities.items()
        }
        return body

    def __str__(self):
        lines = [f"{self.state}, {self.projections} projections, {self.crashes} crashes"]
        lines += [f"  {w}" for w in self.why]
        lines.append(f"  {'':28}{'n':>9}{'50th':>10}{'95th':>10}{'99th':>10}{'most':>10}")
        for k, v in self.quantities.items():
            cells = ["", "none", "", "", ""] if v is None else [
                f"{v.n:,}", *(f"{x:,.2f}" for x in (v.p50, v.p95, v.p99, v.most))]  # fmt: skip
            lines.append(
                f"  {NAMES[k][0]:28}{cells[0]:>9}" + "".join(f"{c:>10}" for c in cells[1:])
            )
        lines.append(f"  {self.late} records waited longer than was promised")
        return "\n".join(lines)


def operations(folder: str | Path, now: datetime | None = None, *, since=None) -> Operations:
    """The figures of the service in a folder, all of them or those ``since`` a time."""
    found, held, told = look(folder, now), measures(folder), incidents(folder)
    if since is not None:
        since = stamp(instant(since))
        held = tuple(m for m in held if m["at"] >= since)
        told = tuple(i for i in told if i["at"] >= since)
    series, waits, late, hindered = [], [], 0, 0
    for m in held:
        count = sum(k for _, k in m["waits"])
        if m["hindered"]:
            hindered += count
        else:
            waits += m["waits"]
            late += sum(k for s, k in m["waits"] if s > m["bound"] + 0.1)
        series.append(
            {
                "at": m["at"],
                "latency": max((s for s, _ in m["waits"]), default=None),
                "bound": m["bound"],
                "age": max(m["age"].values(), default=None),
                "took": m["took"],
                "memory": m["memory"],
                "open": m["open"],
                "unsettled": len(m["unsettled"]),
                "corrections": m["corrections"],
                "hindered": m["hindered"],
                "refused": m["refused"],
                "games": len(m["age"]),
                "recovery": m["waking"] if m.get("after") == "crash" else None,
            }
        )
    each = lambda name: [(m[name], 1) for m in held if m[name] is not None]  # noqa: E731
    quantities = {
        "latency": waits,
        "age": [(v, 1) for m in held for v in m["age"].values()],
        "took": each("took"),
        "polled": each("polled"),
        "recovery": [(s["recovery"], 1) for s in series if s["recovery"] is not None],
        "memory": each("memory"),
        "open": each("open"),
        "unsettled": [(len(m["unsettled"]), 1) for m in held],
        "corrections": [(m["corrections"], 1) for m in held],
    }
    return Operations(
        state=found.state,
        why=found.why,
        since=held[0]["at"] if held else None,
        until=held[-1]["at"] if held else None,
        projections=len(held),
        refused=sum(m["refused"] for m in held),
        crashes=sum(i["kind"] == "recovered" for i in told),
        late=late,
        hindered=hindered,
        quantities={k: Spread.of(v) for k, v in quantities.items()},
        series=tuple(series),
        incidents=told,
        now=series[-1] | {"unsettled": held[-1]["unsettled"], "free": held[-1]["free"]}
        if held else None,
    )  # fmt: skip


def page(told: Operations, title: str = "How the service runs") -> str:
    """The figures as one page that holds its own data and asks the network for nothing."""
    from .page import render

    body = {"title": title, "zone": "UTC", "games": {}, "order": list(NAMES), **told.to_dict()}
    return render(body, "operations.html")


__all__ = ["NAMES", "Operations", "Spread", "operations", "page"]
