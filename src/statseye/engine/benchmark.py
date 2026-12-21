"""How forecasts of every level would be graded, and proof that the grading can fail.

    python -m statseye.engine.benchmark                  # corrupt invented forecasts, and count
    python -m statseye.engine.benchmark --protocols      # what would be asked of real ones

Forecasts from a single action to a whole tournament are put in one
form, a ``Case``, so one ``audit`` reads them all. It asks six things:
is there enough there to judge by, do the chances come true as often as
they say, is each result the right event's, was everything known when it
is said to have been, do things that hang together hang together, and
are the stated errors honest. What could not be judged has not passed,
and ``verdict`` says which of the two it was.

``PROTOCOLS`` say what each level's forecasts would be held to. They are
designs. No real outcome is read here, and no model is graded or
compared. Doing so takes a published plan and a decision of its own, and
for the NBA's 2026-27 season also the E1 review. See
research/decisions.md.

What runs is on invented worlds whose true chances are known. Sound
forecasts must pass. Then each is corrupted on purpose, one ``Fault`` at
a time, and the check meant for that fault must be the one that objects.
``UNSEEN`` has the faults no check of this kind can find.
"""

import argparse
import json
from collections.abc import Callable, Iterable
from copy import copy
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from math import erf, fsum, isfinite, sqrt
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ..core import canonical, digest
from .future import EventKey
from .rules import BASKETBALL_RULES
from .season import Matrix, Strengths, synthetic
from .trajectory import Attack, Possessions, play

LIMIT = 4.0
"""How many standard errors off is too many. One fair check in 16,000 is so far off by luck."""
LEAST = 30
"""How many independent observations, or sampled chances, a check needs to say anything."""
KINDS = ("evidence", "probabilities", "identities", "timestamps", "dependencies", "uncertainty")


# What would be asked of real forecasts.


@dataclass(frozen=True, slots=True)
class Protocol:
    """How one level's forecasts would be graded, fixed before any outcome is looked at."""

    level: str
    forecast: str
    issued: str
    """When it must have been made, and from what."""
    outcome: str
    scores: tuple[str, ...]
    against: str
    """What it is set beside on the same events."""
    apart: str
    """What counts as one independent observation. Errors and intervals are over these."""
    left_out: str
    not_shown: str
    """What a good score here would not show."""

    @property
    def id(self) -> str:
        return digest(canonical(asdict(self)))


ALWAYS = (
    "Publish the plan, the endpoints, how many are tested, the timing and this code before any "
    "outcome is retrieved, and put the published commit in each result.",
    "Grade the forecast as it was recorded then. One made or repaired later is development.",
    "Count every event that was due a forecast. Say how many had none, and why.",
    "Compare two forecasts on the same events only, by the difference within each cluster.",
    "Set how many clusters are enough from the smallest difference worth acting on, beforehand.",
    "Run the audit first. A finding of it stops the grading until it is explained.",
)
"""What holds at every level."""

PROTOCOLS = {
    p.level: p
    for p in (
        Protocol(
            "action", "the chance of each kind of next action, by side",
            "after the action before it was received, from actions received by then",
            "the next action as it stood when the game was final",
            ("log loss", "Brier score over the kinds"),
            "how often each kind follows in the seasons before, by side with the ball",
            "a game", "actions the source later withdrew, and any first shown with the next one",
            "that a game played out of such actions ends as real ones do",
        ),
        Protocol(
            "possession", "the chance of each number of points from a possession",
            "when the possession before it ended, from actions received by then",
            "points by units of the final actions", ("ranked probability score", "log loss"),
            "each side's own rate so far, drawn toward the league's",
            "a game", "possessions the units could not settle, counted and reported",
            "anything of a possession's length, which needs its own question",
        ),
        Protocol(
            "period", "the distribution of the margin of a period still to come",
            "at the end of the period before, or before the game for the first",
            "period scores that agree between the actions and the box score",
            ("ranked probability score", "Brier score of leading at its end"),
            "the same periods of past games with as large a pregame favourite",
            "a game", "periods whose two sources of the score differ",
            "how periods of one game go together, which is asked by leading early and winning",
        ),
        Protocol(
            "game", "the chance of each result, and the distribution of the margin",
            "at fixed leads before the start and fixed moments of play that were seen in time",
            "the official result, with its corrections",
            ("log loss", "Brier score", "ranked probability score of the margin"),
            "the recorded market price at the same moment, and the rating baseline",
            "a week of one competition", "games moved, abandoned or begun before the forecast",
            "that a price could have been traded at, or a return",
        ),
        Protocol(
            "season", "the distribution of each team's wins and place",
            "on dates fixed beforehand, from a season frozen then",
            "the final table by the competition's own rules",
            ("ranked probability score of wins", "Brier score of qualifying"),
            "the same simulation with every team alike, and the rating baseline",
            "a season of one competition, since all its teams share their games",
            "dates on which any fixture could not be resolved",
            "much, for years: a league gives one observation a season",
        ),
        Protocol(
            "tournament", "the chance of each side reaching each round and winning",
            "when the bracket is known, and again before each round",
            "who reached each round", ("Brier score over the sides", "log loss of the winner"),
            "the better seed, and the recorded market price where one was kept",
            "a tournament", "ties settled off the field",
            "that the chance of any one champion was right",
        ),
        Protocol(
            "scenario", "a chance given that some result comes about",
            "before that result, with the condition written down",
            "the same question, asked only of events where the condition came about",
            ("Brier score", "log loss"), "the chance without the condition",
            "the larger event the condition belongs to",
            "conditions that did not come about, which have no outcome and are counted only",
            "the effect of making something happen. Records show what followed a result and not "
            "what would have followed had it been put there",
        ),
        Protocol(
            "transfer", "any of the above, in a competition or sport not used to make the rule",
            "after the rule, its settings and the list of new competitions are fixed",
            "as at the level asked about", ("the same scores, and their spread over competitions",),
            "the same rule made on the new competition alone, and its plain rates",
            "a competition, never a game of it",
            "competitions looked at in any way while the rule was made",
            "that it holds in the next competition, when only a few were tried",
        ),
    )
}  # fmt: skip
LEVELS = tuple(PROTOCOLS)


# Forecasts of every level in one form.


class Row(NamedTuple):
    """A chance that was given, what it rested on and what came of it."""

    question: str
    unit: str
    """The event asked about."""
    whole: str
    """The game, season or competition it is part of, by its own name."""
    cluster: str
    """What it was counted under as one independent observation."""
    sides: tuple[str, ...]
    chance: float
    happened: bool | None
    """None where it has no outcome, as of a condition that did not come about."""
    used: datetime
    """When the last thing it rests on was received."""
    issued: datetime
    begins: datetime
    """When what it asks about begins to be settled."""
    known: datetime
    """When the outcome was received."""
    result_of: str
    """The event the outcome belongs to, and its sides, as the outcome's own record has them."""
    result_sides: tuple[str, ...]
    group: str | None = None
    """Chances of one group, each times its ``weight``, add up to ``total``."""
    weight: float = 1.0
    total: float = 1.0
    both: tuple[float, float] | None = None
    """Where it is the chance of two things together, the chance of each."""
    void: str = ""
    """Why there is no outcome and never will be. One missing for no stated reason is a fault."""


class Span(NamedTuple):
    """An interval that was given for a number, how often it should hold it, and the number."""

    unit: str
    cluster: str
    low: float
    high: float
    share: float
    value: float


class Sampled(NamedTuple):
    """A chance found by drawing, its stated error, and the chance worked out in full."""

    said: float
    error: float
    exact: float


@dataclass(frozen=True)
class Case:
    """Everything said of one level, to be audited together."""

    level: str
    rows: tuple[Row, ...]
    spans: tuple[Span, ...]
    sampled: tuple[Sampled, ...]


# The audit.


class Finding(NamedTuple):
    """One thing wrong with a case."""

    kind: str
    check: str
    why: str


THIN = "enough"
"""The check that says some other could not be made."""


def verdict(findings: Iterable[Finding]) -> str:
    """``failed``, ``insufficient`` where nothing is wrong and not all could be judged, or
    ``passed``."""
    checks = {f.check for f in findings}
    return "failed" if checks - {THIN} else "insufficient" if checks else "passed"


def _evidence(case: Case):
    missing = [r for r in case.rows if r.happened is None and not r.void]
    if missing:
        yield (
            "outcomes",
            f"{len(missing)} of {len(case.rows)} forecasts have no outcome and no reason why, "
            f"such as {missing[0].unit}",
        )
    bad = [r for r in case.rows if r.void and r.happened is not None]
    if bad:
        yield "outcomes", f"{len(bad)} have an outcome and a reason for none, as {bad[0].unit}"
    graded = [r for r in case.rows if r.happened is not None]
    for what, held in (
        ("chances", {r.cluster for r in graded if r.both is None}),
        ("chances of two things", {r.cluster for r in graded if r.both is not None}),
        ("intervals", {s.cluster for s in case.spans}),
        ("sampled chances", range(len(case.sampled))),
    ):
        if len(held) < LEAST:
            yield THIN, f"{what} were not judged: {len(held)} apart, and it takes {LEAST}"


def _errors(sums: np.ndarray, least: float = 0.0) -> float:
    """How many standard errors a total is from nothing, given each cluster's part of it.

    Chances that add up to 1 miss their outcomes by nothing in all. What
    rounding leaves of that is no evidence. ``least`` is a variance the
    total has at the least: where something rare never came about, its
    clusters hardly differ and would make any gap look certain.
    """
    spread = sqrt(max(float((sums**2).sum()), least))
    return float(sums.sum()) / spread if spread > 1e-9 * len(sums) else 0.0


def judged(rows: np.ndarray, *, bins: int = 5, floor: bool = False) -> tuple[float, list[dict]]:
    """How far outcomes fall from their chances, in standard errors that count whole clusters.

    ``rows`` has a cluster, a chance and an outcome on each line. The
    worst is taken over the clusters as a whole and over bins of the
    chance, each with the spread its own clusters show. With ``floor``
    that is never less than the chances themselves say.
    """
    table, worst = [], 0.0
    cuts = [(k / bins, (k + 1) / bins + (k == bins - 1) * 1e-4) for k in range(bins)]
    for low, high in [(0.0, 1.0001), *cuts]:
        here = rows[(rows[:, 1] >= low) & (rows[:, 1] < high)]
        if len(here) < LEAST:
            continue
        gap = here[:, 2] - here[:, 1]
        _, which = np.unique(here[:, 0], return_inverse=True)
        sums = np.bincount(which, gap)
        least = float((here[:, 1] * (1 - here[:, 1])).sum()) if floor else 0.0
        off = _errors(sums, least)
        table.append({"low": low, "high": min(high, 1.0), "n": len(here),
                      "chance": float(here[:, 1].mean()), "happened": float(here[:, 2].mean()),
                      "errors": off})  # fmt: skip
        if (low, high) != (0.0, 1.0001):
            worst = max(worst, abs(off))
    return worst, table


def _probabilities(case: Case):
    rows = [r for r in case.rows if r.both is None]
    bad = [r.chance for r in case.rows if not 0 <= r.chance <= 1]
    bad += [p for r in case.rows if r.both is not None for p in r.both if not 0 <= p <= 1]
    if bad:
        yield "range", f"{len(bad)} chances are not from 0 to 1, such as {bad[0]:g}"
    sums: dict[str, list[Row]] = {}
    for r in rows:
        if r.group is not None:
            sums.setdefault(r.group, []).append(r)
    off = [g for g, held in sums.items()
           if not abs(fsum(r.weight * r.chance for r in held) - held[0].total) <= 1e-6]  # fmt: skip
    if off:
        yield "sums", f"{len(off)} of {len(sums)} groups do not add up, such as {off[0]}"
    worst = _judge(rows)
    if worst > LIMIT:
        yield "calibration", f"chances and outcomes are {worst:.1f} standard errors apart"


def _judge(rows: Iterable[Row]) -> float:
    """The worst of three looks: each bin, all of them together, and whether high chances fall
    short of what is said, or go past it, more than low ones do."""
    held = [r for r in rows if r.happened is not None]
    names = {c: n for n, c in enumerate(dict.fromkeys(r.cluster for r in held))}
    told = np.array([(names[r.cluster], r.chance, r.happened) for r in held], float)
    worst, table = judged(told.reshape(-1, 3), floor=True)
    if not table:
        return worst
    p = told[:, 1]
    tilt = p - p.mean()
    leans = tilt * (told[:, 2] - p)
    sums = np.bincount(told[:, 0].astype(int), leans)
    return max(
        worst, abs(table[0]["errors"]), abs(_errors(sums, float((tilt**2 * p * (1 - p)).sum())))
    )


def _identities(case: Case):
    wrong = [r for r in case.rows if r.happened is not None and r.result_of != r.unit]
    if wrong:
        yield "names", f"{len(wrong)} outcomes are of another event, such as {wrong[0].unit}"
    turned = [r for r in case.rows if r.result_sides != r.sides]
    if turned:
        yield "sides", f"{len(turned)} outcomes have other sides, such as {turned[0].unit}"
    # One event cannot be there twice, under its own name or another.
    seen, again = set(), []
    for r in case.rows:
        key = r.question, r.sides, r.begins
        if key in seen:
            again.append(r.unit)
        seen.add(key)
    if again:
        yield "repeats", f"{len(again)} forecasts are there twice, such as {again[0]}"


def _timestamps(case: Case):
    for name, first, then in (
        ("inputs", "used", "issued"), ("issue", "issued", "begins"), ("results", "begins", "known"),
    ):  # fmt: skip
        late = [r for r in case.rows if getattr(r, first) > getattr(r, then)]
        if late:
            yield name, f"{len(late)} have {first} after {then}, such as {late[0].unit}"


def _bound(rows: list[Row]) -> float:
    """Whether pairs come about together more or less often than said, in standard errors.

    Each pair counts by how far its chance would move if the two were a
    little more alike, which is where leaving that out shows best.
    """
    held = [r for r in rows if r.happened is not None and 0 < r.chance < 1]
    if len(held) < LEAST:
        return 0.0
    c = np.array([r.chance for r in held])
    p, q = np.array([r.both for r in held]).T
    by = np.sqrt(p * (1 - p) * q * (1 - q)) / (c * (1 - c))
    gap = np.array([r.happened for r in held]) - c
    _, which = np.unique([r.cluster for r in held], return_inverse=True)
    return abs(_errors(np.bincount(which, by * gap), float((by**2 * c * (1 - c)).sum())))


def _dependencies(case: Case):
    rows = [r for r in case.rows if r.both is not None]
    out = [r for r in rows
           if not max(0.0, sum(r.both) - 1) - 1e-9 <= r.chance <= min(r.both) + 1e-9]  # fmt: skip
    if out:
        yield "bounds", f"{len(out)} chances of two things cannot go with those of each"
    worst = max(_judge(rows), _bound(rows))
    if worst > LIMIT:
        yield "together", f"two things come about together {worst:.1f} standard errors off"
    held: dict[str, set] = {}
    for r in case.rows:
        held.setdefault(r.whole, set()).add(r.cluster)
    split = [w for w, names in held.items() if len(names) > 1]
    if split:
        yield "clusters", f"{len(split)} events are counted as several, such as {split[0]}"


def _uncertainty(case: Case):
    bad = [
        s for s in case.spans
        if not (isfinite(s.low) and isfinite(s.high) and isfinite(s.value) and s.low <= s.high
                and 0 < s.share <= 1 + 1e-9)
    ]  # fmt: skip
    if bad:
        yield "intervals", f"{len(bad)} intervals cannot be ones, such as that of {bad[0].unit}"
    sums: dict[str, float] = {}
    for s in case.spans:
        sums[s.cluster] = sums.get(s.cluster, 0.0) + (s.low <= s.value <= s.high) - s.share
    off = np.array(list(sums.values()))
    if len(off) >= LEAST and abs(far := _errors(off)) > LIMIT:
        held = np.mean([s.low <= s.value <= s.high for s in case.spans])
        said = np.mean([s.share for s in case.spans])
        yield "coverage", f"intervals hold {held:.2f} for {said:.2f}, {abs(far):.1f} errors off"
    # A chance found by drawing has an error unless every draw came out one way.
    bad = [
        s for s in case.sampled
        if not (0 <= s.said <= 1 and 0 <= s.exact <= 1 and 0 <= s.error <= 1)
        or (s.error == 0 and 0 < s.said < 1)
    ]  # fmt: skip
    if bad:
        yield "errors", f"{len(bad)} sampled chances have no error they could, as {tuple(bad[0])}"
        return
    # Taken together: the error of one small chance, itself drawn, may be far from what it was.
    miss = np.array([(s.said - s.exact) ** 2 for s in case.sampled])
    said = np.array([s.error**2 for s in case.sampled])
    if len(said) < LEAST:
        return
    if not said.sum():
        if miss.sum():
            yield "sampling", "sampled chances miss, and state no error at all"
        return
    square, many = miss.sum() / said.sum(), said.sum() ** 2 / (said**2).sum()
    if abs(square - 1) > LIMIT * sqrt(2 / many):
        yield (
            "sampling",
            f"sampled chances miss by {sqrt(square):.2f} times the error they state",
        )


CHECKS: dict[str, Callable] = {
    "evidence": _evidence,
    "probabilities": _probabilities,
    "identities": _identities,
    "timestamps": _timestamps,
    "dependencies": _dependencies,
    "uncertainty": _uncertainty,
}


def audit(case: Case) -> list[Finding]:
    """Everything wrong with a case that its own records can show, and what could not be judged.

    Nothing is given only for a sound case with enough in it to say so.
    """
    return [Finding(kind, *told) for kind, look in CHECKS.items() for told in look(case)]


# Invented worlds, forecast by the truth.

START = datetime(2030, 1, 1, tzinfo=UTC)


def _normal(x) -> np.ndarray:
    return 0.5 * (1 + np.vectorize(erf)(np.asarray(x, float) / sqrt(2)))


def _row(
    question, n: int, part, sides, chance, happened, *, at: float, lasts: float, **more
) -> Row:
    """A row of the nth game, season or competition, with times a source would give."""
    whole = more.pop("whole", f"w{n}")
    begins = START + timedelta(days=n, seconds=at)
    return Row(
        question, f"{whole}/{part}", whole, whole, tuple(sides), float(chance),
        None if happened is None else bool(happened), begins - timedelta(seconds=3),
        begins - timedelta(seconds=1), begins, begins + timedelta(seconds=lasts),
        f"{whole}/{part}", tuple(sides), **more,
    )  # fmt: skip


def _middle(values, chances, share: float = 0.8) -> tuple[float, float, float]:
    """The middle of a distribution, and exactly how much of it that holds."""
    values, total = np.asarray(values, float), np.cumsum(chances)
    tail = (1 - share) / 2
    i, j = (min(int(np.searchsorted(total, q)), len(values) - 1) for q in (tail, 1 - tail))
    return values[i], values[j], float(total[j] - (total[i - 1] if i else 0.0))


def _drawn(rng, chances, draws: int = 400, n: int = 120) -> tuple[Sampled, ...]:
    """Chances found by drawing, for a level whose own are exact."""
    found = []
    for p in rng.choice([p for p in chances if 0.05 < p < 0.95], n):
        said = rng.binomial(draws, p) / draws
        found.append(Sampled(said, sqrt(max(said * (1 - said), 1e-9) / (draws - 1)), float(p)))
    return tuple(found)


def _games(rng, games: int, pairs: int = 12, times=None):
    """Invented games of basketball between sides that differ, played out action by action."""

    def side():
        two, three, lost, again = rng.uniform((0.2, 0.05, 0.08, 0.1), (0.5, 0.2, 0.2, 0.4))
        return Attack(two, three, lost, again)

    policies = [Possessions(side(), side(), times=times) for _ in range(pairs)]
    for n in range(games):
        policy = policies[n % pairs]
        event = EventKey("basketball", "invented", "2030", f"w{n}")
        yield n, policy, play(BASKETBALL_RULES, policy, event, seed=int(rng.integers(2**31)))


SIDES = ("home", "away")
EVEN = {t: 1 / 16 for t in range(7, 23)}
"""Seconds a try takes, spread out enough that an interval for them can be too wide."""


def _action(rng) -> Case:
    rows, spans, held = [], [], []
    for n, policy, told in _games(rng, 150, times=EVEN):
        sides, state, last = (f"h{n}", f"a{n}"), told.begun, None
        for k, (action, label) in enumerate(zip(told.simulated, told.labels, strict=True)):
            before, gone = state, last
            state, last = BASKETBALL_RULES.apply(state, action), action
            kinds: dict[str, float] = {}
            for c in policy.choices(before, gone):
                kinds[c.label] = kinds.get(c.label, 0.0) + c.chance
            # Some tries at scoring of each game, and not the jump balls and rebounds between.
            if k % 12 or len(kinds) < 4:
                continue
            side = before.possession
            ask = partial(_row, n=n, part=f"after {k}", sides=sides, at=60.0 * k, lasts=20.0)
            rows += [
                ask(kind.replace(side, "it"), chance=p, happened=kind == label, group=f"w{n} {k}")
                for kind, p in kinds.items()
            ]
            two, three = kinds[f"{side} two"], kinds[f"{side} three"]
            rows.append(ask("it scores and it is a three", chance=three,
                            happened=label == f"{side} three", both=(two + three, three)))  # fmt: skip
            held.append(two)
            # How long it takes, where the period leaves time for every try.
            if before.clock > max(policy.times):
                low, high, share = _middle(list(policy.times), list(policy.times.values()), 0.5)
                spans.append(
                    Span(f"w{n}/{k}", f"w{n}", low, high, share, before.clock - action.clock)
                )
    return Case("action", tuple(rows), tuple(spans), _drawn(rng, held))


def _scores(attack: Attack, times, clock: float, held: dict) -> dict[int, float]:
    """The chance of each number of points from a possession with so much of the period left."""
    if clock not in held:
        found = {0: 0.0, 2: 0.0, 3: 0.0}
        for t, often in times.items():
            if t >= clock:
                found[0] += often
                continue
            found[2] += often * attack.two
            found[3] += often * attack.three
            found[0] += often * (attack.lost + attack.missed * (1 - attack.again))
            for points, p in _scores(attack, times, clock - t, held).items():
                found[points] += often * attack.missed * attack.again * p
        held[clock] = found
    return held[clock]


def _possession(rng) -> Case:
    rows, spans, chances, laws = [], [], [], {}
    for n, policy, told in _games(rng, 150):
        sides, state, number, begun = (f"h{n}", f"a{n}"), told.begun, 0, None
        for k, action in enumerate(told.simulated):
            state = BASKETBALL_RULES.apply(state, action)
            over = action.kind in ("score", "turnover", "period_end")
            if begun and (over or (action.kind == "play" and action.side != begun[0])):
                _, law, at = begun
                points, begun = action.points if action.kind == "score" else 0, None
                if number % 6 == 0:
                    ask = partial(_row, n=n, part=f"possession {number}", sides=sides, at=at,
                                  lasts=30.0)  # fmt: skip
                    rows += [
                        ask(f"it is worth {worth}", chance=p, happened=points == worth,
                            group=f"w{n} {number}")
                        for worth, p in law.items()
                    ]  # fmt: skip
                    some = law[2] + law[3]
                    rows.append(ask("it scores and it is a three", chance=law[3],
                                    happened=points == 3, both=(some, law[3])))  # fmt: skip
                    chances.append(some)
                    low, high, share = _middle(list(law), list(law.values()), 0.5)
                    spans.append(Span(f"w{n}/{number}", f"w{n}", low, high, share, points))
            side = state.possession
            if (
                begun is None and state.phase == "live" and side is not None
                and action.kind in ("score", "turnover", "play")
            ):  # fmt: skip
                attack, number = policy.attacks[side], number + 1
                law = _scores(attack, policy.times, state.clock, laws.setdefault(attack, {}))
                begun = side, law, 60.0 * k
    return Case("possession", tuple(rows), tuple(spans), _drawn(rng, chances))


def _period(rng) -> Case:
    rows, spans, chances, held = [], [], [], {}
    start = BASKETBALL_RULES.initial()
    for n, policy, told in _games(rng, 1_000):
        if policy not in held:
            # Each change in the lead over a period, and how often a lead after one wins.
            change = policy._lead(BASKETBALL_RULES.length(1), (0.5, 0.5))
            margin = np.arange(len(change)) - len(change) // 2
            ahead = [(m, p) for m, p in zip(margin.tolist(), change, strict=True) if p > 1e-9]
            wins = {
                m: policy.law(
                    replace(start, phase="break", period=1, home=max(m, 0), away=max(-m, 0))
                ).wins()
                for m, _ in ahead
            }  # fmt: skip
            early = fsum(p for m, p in ahead if m > 0)
            late = fsum(p for m, p in ahead if m < 0)
            home = fsum(p * wins[m] for m, p in ahead if m > 0)
            away = fsum(p * (1 - wins[m]) for m, p in ahead if m < 0)
            held[policy] = margin, change, early, late, (home, away), policy.law().wins()
        margin, change, early, late, both, win = held[policy]
        state, level, leads = told.begun, 0, []
        for action in told.simulated:
            state = BASKETBALL_RULES.apply(state, action)
            if action.kind == "period_end" and len(leads) < 4:
                leads.append(state.lead - level)
                level = state.lead
        sides = f"h{n}", f"a{n}"
        low, high, share = _middle(margin, change)
        for number, lead in enumerate(leads, 1):
            when = dict(at=1800.0 * number, lasts=1700.0, group=f"w{n} {number}")
            for q, p, came in (("home leads", early, lead > 0), ("away leads", late, lead < 0),
                               ("it is level", 1 - early - late, lead == 0)):  # fmt: skip
                rows.append(_row(f"{q} over it", n, f"period {number}", sides, p, came, **when))
            spans.append(Span(f"w{n}/{number}", f"w{n}", low, high, share, lead))
        for side, way, joint, lead, won in zip(
            SIDES, (1, -1), both, (early, late), (win, 1 - win), strict=True
        ):
            rows.append(_row(f"{side} leads after one and wins", n, "period 1", sides, joint,
                             way * leads[0] > 0 and told.winner == way, at=1800.0, lasts=9000.0,
                             both=(lead, won)))  # fmt: skip
        chances.append(early)
    return Case("period", tuple(rows), tuple(spans), _drawn(rng, chances))


def _worlds(rng, worlds: int, draws: int = 600):
    """Invented seasons whose strengths are half known, each with one way it went."""
    season = synthetic.four()
    ids = season.competition.ids
    for n in range(worlds):
        rating = {t: float(v) for t, v in zip(ids, rng.normal(0, 10, len(ids)), strict=True)}
        given = Strengths(rating, home=2.5, sd=12, error=dict.fromkeys(ids, 10.0), note="invented")
        one, two = (int(v) for v in rng.integers(2**31, size=2))
        said = _Seasons(season.simulate(draws, seed=one, provider=given))
        went = _Seasons(season.simulate(40, seed=two, provider=given), only=1)
        yield n, season, said, went


class _Seasons:
    """Simulated seasons whose ties leave nothing open, so every question is asked of the same.

    The engine leaves a season out of the chances it cannot answer and
    keeps it in the others, so its chances may miss their sum by a tie.
    """

    def __init__(self, future, only: int | None = None):
        teams = [future.team(t) for t in future.competition.ids]
        needs = [(t.champion.needs, t.wins.needs, t.seed.needs, t.reaches("final").needs)
                 for t in teams]  # fmt: skip
        self.future, self.columns = future, future.columns
        open_ = future._unknown(frozenset().union(*(n for held in needs for n in held)))
        self.rows = np.flatnonzero(~open_)[:only]
        self.team, self.wins_fixture = future.team, future.wins_fixture

    def given(self, event) -> "_Seasons":
        held = copy(self)
        held.rows = self.rows[event.holds(self.columns)[self.rows]]
        return held

    def probability(self, event) -> float:
        return float(event.holds(self.columns)[self.rows].mean())

    def middle(self, quantity, share: float = 0.8):
        values, count = np.unique(quantity.values(self.columns)[self.rows], return_counts=True)
        return _middle(values, count / count.sum(), share)

    def value(self, quantity) -> float:
        """What it was, of the one season that took place."""
        return float(quantity.values(self.columns)[self.rows[0]])

    def holds(self, event) -> bool:
        return bool(event.holds(self.columns)[self.rows[0]])


def _sampled(rng, ask, runs: int = 120, draws: int = 400) -> tuple[Sampled, ...]:
    """The engine's own sampled chances and errors, against the season worked out in full."""
    season, ids = synthetic.four(), synthetic.four().competition.ids
    given = Matrix({(a, b): 0.35 + 0.1 * i for i, a in enumerate(ids) for b in ids if a != b})
    exact = season.simulate(exact=True, provider=given)
    truth = {t: ask(exact, t) for t in ids}
    found = []
    for seed in rng.integers(2**31, size=runs):
        drawn = season.simulate(draws, seed=int(seed), provider=given)
        t = ids[len(found) % len(ids)]
        told = ask(drawn, t)
        found.append(Sampled(told.probability, told.standard_error, truth[t].probability))
    return tuple(found)


def _game(rng) -> Case:
    rows, spans = [], []
    for n, season, future, came in _worlds(rng, 1_000):
        for k, f in enumerate(season.remaining):
            when = dict(at=86400.0 * k / 20, lasts=3600.0)
            for side in f.sides:
                won = future.wins_fixture(f.id, side)
                rows.append(_row(f"{SIDES[f.sides.index(side)]} wins", n, f.id, f.sides,
                                 future.probability(won), came.holds(won), group=f"w{n} {f.id}",
                                 **when))  # fmt: skip
        # Two games of one team, whose strength is half known, go together.
        for t in season.competition.ids:
            one, two = [f for f in season.remaining if t in f.sides][:2]
            first, then = future.wins_fixture(one.id, t), future.wins_fixture(two.id, t)
            p, q, r = (future.probability(e) for e in (first, then, first & then))
            rows.append(_row("it wins both", n, f"{one.id} {two.id}", (t, "both"), r,
                             came.holds(first & then), at=0.0, lasts=90000.0, both=(p, q)))  # fmt: skip
    for n, policy, told in _games(rng, 400):
        law = policy.law()
        spans.append(Span(f"g{n}", f"g{n}", *_middle(law.margin, law.chance), told.state.lead))
    first = synthetic.four().remaining
    game = lambda future, t: future.estimate(  # noqa: E731
        future.wins_fixture(next(f for f in first if t in f.sides).id, t)
    )
    return Case("game", tuple(rows), tuple(spans), _sampled(rng, game))


def _season(rng) -> Case:
    rows, spans = [], []
    for n, season, future, came in _worlds(rng, 500):
        for t in season.competition.ids:
            team, part = future.team(t), dict(at=0.0, lasts=86400.0)
            first, title, many = team.seed == 1, team.champion, team.wins >= 4
            rows.append(_row("it finishes first", n, t, (t,), future.probability(first),
                             came.holds(first), group=f"w{n}", **part))  # fmt: skip
            rows.append(_row("it wins four or more", n, t, (t,), future.probability(many),
                             came.holds(many), **part))  # fmt: skip
            p, q, r = (future.probability(e) for e in (many, title, many & title))
            rows.append(_row("it wins four and the title", n, t, (t,), r, came.holds(many & title),
                             both=(p, q), **part))  # fmt: skip
            spans.append(Span(f"w{n}/{t}", f"w{n}", *future.middle(team.wins),
                              came.value(team.wins)))  # fmt: skip
    wins = lambda future, t: future.estimate(future.team(t).wins >= 4)  # noqa: E731
    return Case("season", tuple(rows), tuple(spans), _sampled(rng, wins))


def _tournament(rng) -> Case:
    rows, spans = [], []
    for n, season, future, came in _worlds(rng, 1_000):
        ids, part = season.competition.ids, dict(at=0.0, lasts=86400.0)
        for t in ids:
            for what, event, total in (
                ("it is champion", future.team(t).champion, 1.0),
                ("it reaches the final", future.team(t).reaches("final"), 2.0),
            ):
                rows.append(_row(what, n, t, (t,), future.probability(event), came.holds(event),
                                 group=f"w{n} {what}", total=total, **part))  # fmt: skip
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                one, two = future.team(a).reaches("final"), future.team(b).reaches("final")
                p, q, r = (future.probability(e) for e in (one, two, one & two))
                rows.append(_row("they meet in the final", n, f"{a} {b}", (a, b), r,
                                 came.holds(one & two), both=(p, q), **part))  # fmt: skip
        seeds = [
            sum(future.probability(future.team(t).champion & (future.team(t).seed == k)) for t in ids)
            for k in range(1, 5)
        ]  # fmt: skip
        (winner,) = [t for t in ids if came.holds(future.team(t).champion)]
        spans.append(Span(f"w{n}", f"w{n}", *_middle([1, 2, 3, 4], seeds, 0.5),
                          came.value(future.team(winner).seed)))  # fmt: skip
    title = lambda future, t: future.estimate(future.team(t).champion)  # noqa: E731
    return Case("tournament", tuple(rows), tuple(spans), _sampled(rng, title))


def _scenario(rng) -> Case:
    rows, spans = [], []
    for n, season, future, came in _worlds(rng, 1_000, draws=800):
        game = season.remaining[0]
        home, away = game.sides
        for side in game.sides:
            given = future.wins_fixture(game.id, side)
            if not future.probability(given):
                continue
            then, happened = future.given(given), came.holds(given)
            for t in game.sides:
                title = future.team(t).champion
                rows.append(_row(f"it is champion if {SIDES[side == away]} wins", n, t, (t,),
                                 then.probability(title), came.holds(title) if happened else None,
                                 at=0.0, lasts=86400.0, group=f"w{n} {t}",
                                 void="" if happened else "the condition did not come about",
                                 weight=future.probability(given),
                                 total=future.probability(title)))  # fmt: skip
                if happened:
                    final = future.team(t).reaches("final")
                    p, q, r = (then.probability(e) for e in (final, title, final & title))
                    rows.append(_row("it reaches the final and wins it, given that", n, t, (t,),
                                     r, came.holds(final & title), at=0.0, lasts=86400.0,
                                     both=(p, q)))  # fmt: skip
                    wins = future.team(t).wins
                    spans.append(Span(f"w{n}/{t}", f"w{n}", *then.middle(wins), came.value(wins)))
    first = synthetic.four().remaining[0]
    ask = lambda future, t: (  # noqa: E731
        (then := future.given(future.wins_fixture(first.id, first.home))).estimate(
            then.team(t).champion
        )
    )
    return Case("scenario", tuple(rows), tuple(spans), _sampled(rng, ask))


def _transfer(rng) -> Case:
    """Games of competitions never seen, each with a home side's edge of its own.

    What is known beforehand is how such edges vary, and each side's
    strength. A forecast for a new competition has to carry that doubt.
    """
    edge, spread, sd, games = 2.5, 8.0, 12.0, 20
    nodes, weights = np.polynomial.hermite_e.hermegauss(60)
    weights = weights / weights.sum()
    rows, spans, held = [], [], []
    for n in range(1_600):
        apart, own = rng.normal(0, 8, games), rng.normal(edge, spread)
        won = rng.random(games) < _normal((apart + own) / sd)
        by = _normal((apart[:, None] + edge + spread * nodes) / sd)
        chance = by @ weights
        for k in range(games):
            sides, when = (f"h{n}.{k}", f"a{n}.{k}"), dict(at=3600.0 * k, lasts=7200.0)
            for side, p, came in (("home", chance[k], won[k]), ("away", 1 - chance[k], not won[k])):
                rows.append(_row(f"{side} wins", n, k, sides, p, came, group=f"w{n} {k}", **when))
            if k % 2:
                rows.append(_row("both home sides win", n, f"{k - 1} {k}", (f"{n}.{k}", "pair"),
                                 (by[k - 1] * by[k]) @ weights, won[k - 1] and won[k],
                                 at=3600.0 * k, lasts=7200.0,
                                 both=(float(chance[k - 1]), float(chance[k]))))  # fmt: skip
        # How many home sides win, over what the edge may be.
        edges = rng.normal(edge, spread, 400)
        counts = (rng.random((400, games)) < _normal((apart + edges[:, None]) / sd)).sum(axis=1)
        often = np.bincount(counts, minlength=games + 1) / 400
        spans.append(Span(f"w{n}", f"w{n}", *_middle(np.arange(games + 1), often), int(won.sum())))
        held.append(float(chance[0]))
    return Case("transfer", tuple(rows), tuple(spans), _drawn(rng, held))


WORLDS: dict[str, Callable] = {
    "action": _action,
    "possession": _possession,
    "period": _period,
    "game": _game,
    "season": _season,
    "tournament": _tournament,
    "scenario": _scenario,
    "transfer": _transfer,
}


def case(level: str, seed: int = 0) -> Case:
    """Sound forecasts of one level's invented worlds, with what came of each."""
    if level not in WORLDS:
        raise ValueError(f"the levels are {LEVELS}")
    return WORLDS[level](np.random.default_rng([seed, LEVELS.index(level)]))


# Faults.


@dataclass(frozen=True)
class Fault:
    """One way to spoil a case, and the check that has to notice."""

    kind: str
    name: str
    check: str
    do: Callable
    """Takes a case, random numbers and a size, and gives the case spoiled."""
    size: float
    """How far it goes: a share of the records, or of the whole distance."""

    def put(self, held: Case, seed: int = 0, size: float | None = None) -> Case:
        return self.do(held, np.random.default_rng(seed), self.size if size is None else size)


def _some(change, *, where=lambda r: True):
    """A fault that does the same to a share of the rows, at least one."""

    def do(held: Case, rng, size) -> Case:
        open_ = [i for i, r in enumerate(held.rows) if where(r)]
        picked = rng.choice(open_, max(1, round(size * len(open_))), replace=False)
        rows = list(held.rows)
        for i in picked:
            rows[i] = change(rows[i])
        return replace(held, rows=tuple(rows))

    return do


def _every(change):
    """A fault that does something to every chance of one thing, and keeps the groups' sums."""

    def do(held: Case, rng, size) -> Case:
        rows = [r if r.both is not None else r._replace(chance=change(r, size)) for r in held.rows]
        sums: dict[str, float] = {}
        for r in rows:
            if r.group is not None:
                sums[r.group] = sums.get(r.group, 0.0) + r.weight * r.chance

        def fitted(r: Row) -> Row:
            if r.group is None or not sums[r.group]:
                return r
            if r.weight != 1:
                # Branches add up to the chance without them, which is spoiled as they are.
                return r._replace(total=sums[r.group])
            return r._replace(chance=r.chance * r.total / sums[r.group])

        return replace(held, rows=tuple(map(fitted, rows)))

    return do


def _sharper(by: float):
    def change(r: Row, size):
        p = min(max(r.chance, 1e-6), 1 - 1e-6)
        return 1 / (1 + (p / (1 - p)) ** -(1 + by * size))

    return _every(change)


def _knows(r: Row, size) -> float:
    return r.chance if r.happened is None else (1 - size) * r.chance + size * r.happened


def _joint(to):
    def do(held: Case, rng, size) -> Case:
        return replace(held, rows=tuple(
            r if r.both is None
            else r._replace(chance=(1 - size) * r.chance + size * to(r.chance, *r.both))
            for r in held.rows
        ))  # fmt: skip

    return do


def _few(held: Case, n: int) -> Case:
    """A case with only its first events, and all that was said of them."""
    names = set(list(dict.fromkeys(r.cluster for r in held.rows))[:n])
    return replace(held, rows=tuple(r for r in held.rows if r.cluster in names),
                   spans=held.spans[:n], sampled=held.sampled[:n])  # fmt: skip


def _another_result(held: Case, rng, size) -> Case:
    """Outcomes handed round between events, each under the name of the one it was given to."""
    rows, by = list(held.rows), {}
    for i, r in enumerate(rows):
        if r.both is None and r.happened is not None:
            by.setdefault(r.question, []).append(i)
    for found in by.values():
        picked = rng.permutation(found)[: round(size * len(found))]
        for i, j in zip(picked, np.roll(picked, 1), strict=True):
            rows[i] = rows[i]._replace(happened=held.rows[j].happened)
    return replace(held, rows=tuple(rows))


def _twice(rename: bool):
    def do(held: Case, rng, size) -> Case:
        picked = rng.choice(len(held.rows), max(1, round(size * len(held.rows))), replace=False)
        more = [held.rows[i] for i in picked]
        if rename:
            more = [r._replace(unit=f"other {r.unit}", result_of=f"other {r.unit}") for r in more]
        return replace(held, rows=(*held.rows, *more))

    return do


def _wider(times: float):
    def do(held: Case, rng, size) -> Case:
        by = times**size
        spans = []
        for s in held.spans:
            middle, half = (s.low + s.high) / 2, (s.high - s.low) / 2
            spans.append(s._replace(low=middle - by * half, high=middle + by * half))
        return replace(held, spans=tuple(spans))

    return do


def _surer(times: float):
    def do(held: Case, rng, size) -> Case:
        return replace(held, sampled=tuple(
            s._replace(error=s.error * times**size) for s in held.sampled
        ))  # fmt: skip

    return do


HOUR = timedelta(hours=1)
FEW = 0.002
"""The share of records a fault of record keeping is put in. One is enough to be found."""
_graded = lambda r: r.happened is not None  # noqa: E731


def _states(error):
    """A fault in the error a share of the sampled chances states."""

    def do(held: Case, rng, size) -> Case:
        open_ = [i for i, s in enumerate(held.sampled) if 0 < s.said < 1]
        picked = set(rng.choice(open_, max(1, round(size * len(open_))), replace=False).tolist())
        return replace(held, sampled=tuple(
            s._replace(error=error(s.error)) if i in picked else s
            for i, s in enumerate(held.sampled)
        ))  # fmt: skip

    return do


_single = lambda r: r.both is None  # noqa: E731
_grouped = lambda r: r.both is None and r.group is not None  # noqa: E731

FAULTS = (
    Fault("evidence", "outcomes left out", "outcomes",
          _some(lambda r: r._replace(happened=None), where=_graded), FEW),
    Fault("evidence", "no outcome of anything, each with a reason", THIN,
          _some(lambda r: r._replace(happened=None, void=r.void or "it was not played")), 1.0),
    Fault("evidence", "only ten events to judge by", THIN,
          lambda held, rng, size: _few(held, 10), 1.0),
    Fault("probabilities", "too sure", "calibration", _sharper(1.0), 1.0),
    Fault("probabilities", "too unsure", "calibration", _sharper(-0.6), 1.0),
    Fault("probabilities", "knows the result", "calibration", _every(_knows), 0.4),
    Fault("probabilities", "do not add up", "sums",
          _some(lambda r: r._replace(chance=r.chance * 0.98), where=_grouped), FEW),
    Fault("probabilities", "over one", "range",
          _some(lambda r: r._replace(chance=1 + r.chance / 10)), FEW),
    Fault("identities", "another event's result", "names",
          _some(lambda r: r._replace(result_of=f"not {r.unit}"), where=_graded), FEW),
    Fault("identities", "another event's result under this one's name", "calibration",
          _another_result, 1.0),
    Fault("identities", "sides the other way round", "sides",
          _some(lambda r: r._replace(result_sides=(*r.sides[::-1], *("another",) * (len(r.sides) == 1)))),
          FEW),
    Fault("identities", "counted twice", "repeats", _twice(False), FEW),
    Fault("identities", "one event under two names", "repeats", _twice(True), FEW),
    Fault("timestamps", "rests on what came after it", "inputs",
          _some(lambda r: r._replace(used=r.issued + timedelta(seconds=1))), FEW),
    Fault("timestamps", "made after it began", "issue",
          _some(lambda r: r._replace(issued=r.begins + timedelta(seconds=1))), FEW),
    Fault("timestamps", "result known before it began", "results",
          _some(lambda r: r._replace(known=r.begins - timedelta(seconds=1))), FEW),
    Fault("timestamps", "one clock five hours ahead", "issue",
          _some(lambda r: r._replace(used=r.used + 5 * HOUR, issued=r.issued + 5 * HOUR)), 1.0),
    Fault("dependencies", "two things taken to be apart", "together",
          _joint(lambda r, p, q: p * q), 1.0),
    Fault("dependencies", "two things bound the wrong way", "together",
          _joint(lambda r, p, q: min(max(2 * p * q - r, 0, p + q - 1), p, q)), 1.0),
    Fault("dependencies", "both more likely than either", "bounds",
          _some(lambda r: r._replace(chance=min(r.both) + 0.01), where=lambda r: r.both), FEW),
    Fault("dependencies", "one event counted as many", "clusters",
          _some(lambda r: r._replace(cluster=r.unit + r.question), where=_single), FEW),
    Fault("uncertainty", "intervals too narrow", "coverage", _wider(0.5), 1.0),
    Fault("uncertainty", "intervals too wide", "coverage", _wider(3.0), 1.0),
    Fault("uncertainty", "sampling error too small", "sampling", _surer(1 / 3), 1.0),
    Fault("uncertainty", "sampling error too large", "sampling", _surer(3.0), 1.0),
    Fault("uncertainty", "sampling error left at nothing", "errors", _states(lambda e: 0.0), FEW),
    Fault("uncertainty", "sampling error below nothing", "errors", _states(lambda e: -e), FEW),
    Fault("uncertainty", "sampling error not a number", "errors",
          _states(lambda e: float("nan")), FEW),
    Fault("uncertainty", "an interval with its ends the wrong way round", "intervals",
          lambda held, rng, size: replace(held, spans=(
              held.spans[0]._replace(low=held.spans[0].high + 1), *held.spans[1:])), FEW),
)  # fmt: skip


def _shifted(held: Case, rng, size) -> Case:
    late = lambda r: r._replace(  # noqa: E731
        **{n: getattr(r, n) + size * HOUR for n in ("used", "issued", "begins", "known")}
    )
    return replace(held, rows=tuple(late(r) for r in held.rows))


def _plain(held: Case, rng, size) -> Case:
    """Every chance replaced by how often such a thing is expected at all."""
    by: dict[str, list[float]] = {}
    for r in held.rows:
        if r.both is None and r.happened is not None:
            by.setdefault(r.question, []).append(r.chance)
    mean = {q: fsum(p) / len(p) for q, p in by.items()}
    return _every(lambda r, size: mean[r.question])(held, rng, size)


UNSEEN = {
    "every clock wrong alike": (
        Fault("timestamps", "every clock wrong alike", "", _shifted, 5.0),
        "every time is still in order. Only a clock from outside shows it",
    ),
    "knows nothing but the averages": (
        Fault("probabilities", "knows nothing but the averages", "", _plain, 1.0),
        "such chances do come true as often as they say. Only a score against another forecast "
        "shows it",
    ),
}
"""Faults that leave every record consistent, and why no audit of the records can find them."""

SIZES = (0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0)
GRADED = tuple(
    f for f in FAULTS
    if f.check in ("calibration", "together", "coverage", "sampling")
)  # fmt: skip
"""The faults that can be put in by degrees, where a small one may go unseen."""


class Trial(NamedTuple):
    """What became of one fault at one level."""

    level: str
    kind: str
    fault: str
    check: str
    caught: bool
    """Whether the check meant for it objected."""
    smallest: float | None
    """The least of ``SIZES`` at which it did, for a fault that comes in degrees."""


@dataclass(frozen=True)
class Benchmark:
    """Every fault at every level, with what the audit says of the same cases left sound."""

    sound: dict[str, list[Finding]]
    trials: tuple[Trial, ...]
    records: dict[str, int]

    @property
    def ok(self) -> bool:
        return not any(self.sound.values()) and all(t.caught for t in self.trials)

    def missed(self) -> list[Trial]:
        return [t for t in self.trials if not t.caught]

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "sound": {level: [f._asdict() for f in held] for level, held in self.sound.items()},
            "records": self.records,
            "trials": [t._asdict() for t in self.trials],
            "unseen": {name: why for name, (_, why) in UNSEEN.items()},
        }

    def __str__(self):
        lines = ["forecasts left sound"]
        for level, held in self.sound.items():
            said = "; ".join(f"{f.check}: {f.why}" for f in held) or "nothing wrong"
            lines.append(f"  {level} ({self.records[level]:,} records): {said}")
        lines.append("faults put in on purpose, and the levels where the check for them objected")
        names = dict.fromkeys((t.kind, t.fault, t.check) for t in self.trials)
        for kind, fault, check in names:
            held = [t for t in self.trials if (t.kind, t.fault) == (kind, fault)]
            caught = sum(t.caught for t in held)
            least = [t.smallest for t in held if t.smallest is not None]
            line = f"  {kind}: {fault}, by {check}: {caught} of {len(held)}"
            if least:
                line += f". Seen from {min(least):g} to {max(least):g} of it, by level"
            lines.append(line)
            lines += [f"    missed at {t.level}" for t in held if not t.caught]
        lines.append("faults no audit of the records can find")
        lines += [f"  {name}: {why}" for name, (_, why) in UNSEEN.items()]
        lines.append(
            f"{sum(t.caught for t in self.trials)} of {len(self.trials)} caught, "
            f"{sum(map(len, self.sound.values()))} false alarms"
        )
        return "\n".join(lines)


def benchmark(levels: Iterable[str] = LEVELS, *, seed: int = 0, degrees: bool = True) -> Benchmark:
    """Audit sound forecasts of each level, then the same with each fault put in."""
    sound, trials, records = {}, [], {}
    for level in levels:
        held = case(level, seed)
        records[level] = len(held.rows) + len(held.spans) + len(held.sampled)
        sound[level] = audit(held)
        for fault in FAULTS:
            seen = lambda size, f=fault, c=held: any(  # noqa: E731
                x.check == f.check for x in audit(f.put(c, seed, size))
            )
            caught, least = seen(fault.size), None
            if degrees and caught and fault in GRADED:
                least = next((s for s in SIZES if s >= fault.size or seen(s)), None)
            trials.append(Trial(level, fault.kind, fault.name, fault.check, caught, least))
    return Benchmark(sound, tuple(trials), records)


def told() -> str:
    """The protocols in words."""
    lines = ["Designs for the review after E1. No real forecast is graded here.", ""]
    for p in PROTOCOLS.values():
        lines.append(f"{p.level} · {p.id[:12]}")
        for name, value in asdict(p).items():
            if name != "level":
                value = ", ".join(value) if isinstance(value, tuple) else value
                lines.append(f"  {name.replace('_', ' ')}: {value}")
        lines.append("")
    return "\n".join([*lines, "at every level", *(f"  {rule}" for rule in ALWAYS)])


def main(argv=None) -> int:
    root = argparse.ArgumentParser(
        prog="python -m statseye.engine.benchmark",
        description="Corrupt invented forecasts of every level and see that the audit objects.",
    )
    root.add_argument("--level", action="append", choices=LEVELS, help="only these")
    root.add_argument("--protocols", action="store_true", help="print the designs and stop")
    root.add_argument("--seed", type=int, default=0)
    root.add_argument("--out", type=Path, help="write it to this JSON file")
    args = root.parse_args(argv)
    if args.protocols:
        print(told())
        return 0
    found = benchmark(args.level or LEVELS, seed=args.seed)
    print(found)
    if args.out:
        args.out.write_text(json.dumps(found.to_dict(), indent=1) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    return 0 if found.ok else 1


__all__ = [
    "ALWAYS",
    "Benchmark",
    "Case",
    "FAULTS",
    "Fault",
    "Finding",
    "LEVELS",
    "PROTOCOLS",
    "Protocol",
    "Row",
    "Sampled",
    "Span",
    "Trial",
    "UNSEEN",
    "audit",
    "benchmark",
    "case",
    "judged",
    "verdict",
]

if __name__ == "__main__":
    raise SystemExit(main())
