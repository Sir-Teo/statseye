"""One run that checks the season engine from end to end, on invented seasons and pinned answers.

    python -m statseye.engine.evaluate
    python -m statseye.engine.evaluate --quick --out evaluation.json

| Area | Question |
| --- | --- |
| identity | do the same inputs give the same seasons, however they are run, and the same as before |
| coherence | does every answer agree with every other |
| integrity | does every season hold what any must: legal, named, kept to its condition and record |
| accuracy | do sampled chances agree with chances worked out in full |
| calibration | of things given a chance of a third, did a third happen |
| coverage | do intervals hold what they should as often as they say |
| data | are the archives the bytes they were |
| timing, resources | how long it takes here and how much memory. Measured, never passed or failed |

Calibration and coverage are of invented seasons whose true chances are
known, so they test the machinery and say nothing of real ones: an engine
given wrong chances passes every check here but the pins. To show that the
checks can fail, calibration is also asked of chances made wrong on
purpose, which it must catch.

Nothing here reads a real outcome, fits a number or compares models.
"""

import argparse
import hashlib
import json
import platform
import resource
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from math import sqrt
from pathlib import Path

import numpy as np

from ..core import canonical, digest
from .manifest import load
from .season import Law, Matrix, Result, Strengths, refresh, synthetic
from .season.story import Attacks, tell
from .trajectory import Attack, Minutes, Points, Possessions, mix, play, prospects

AREAS = (
    "identity", "coherence", "integrity", "accuracy", "calibration", "coverage", "data", "timing", "resources",
)  # fmt: skip
SEASONS = {
    "four": synthetic.four,
    "league": synthetic.league,
    "draw": synthetic.draw,
    "nba": synthetic.nba_format,
}
FROZEN = Path(__file__).with_name("frozen.json")
LIMIT = 4.0
"""How many standard errors off is too many. One fair check in 16,000 is so far off by luck."""
PINNED = dict(draws=2_000, seed=42)


@dataclass(frozen=True, slots=True)
class Check:
    """One thing looked at."""

    area: str
    name: str
    ok: bool | None
    """None where it was only measured, or could not be looked at."""
    value: object
    expected: str
    note: str = ""

    def to_dict(self) -> dict:
        return {name: getattr(self, name) for name in self.__slots__}


@dataclass(frozen=True)
class Evaluation:
    """Every check of one run. ``id`` covers what was found and leaves out this machine."""

    checks: tuple[Check, ...]
    machine: Mapping

    @property
    def ok(self) -> bool:
        return all(c.ok is not False for c in self.checks)

    def area(self, name: str) -> tuple[Check, ...]:
        if name not in AREAS:
            raise ValueError(f"the areas are {AREAS}")
        return tuple(c for c in self.checks if c.area == name)

    @property
    def id(self) -> str:
        kept = [c.to_dict() for c in self.checks if c.area not in ("timing", "resources", "data")]
        return digest(canonical(kept))

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "id": self.id,
            "checks": [c.to_dict() for c in self.checks],
            "machine": dict(self.machine),
        }

    def __str__(self):
        lines = []
        for area in AREAS:
            held = self.area(area)
            if not held:
                continue
            lines.append(area)
            for c in held:
                mark = {True: "ok  ", False: "FAIL", None: "    "}[c.ok]
                value = f"{c.value:.4g}" if isinstance(c.value, float) else c.value
                lines.append(
                    f"  {mark} {c.name}: {value}"
                    + (f" ({c.expected})" if c.expected else "")
                    + (f". {c.note}" if c.note else "")
                )
        failed = [c for c in self.checks if c.ok is False]
        blank = sum(c.ok is None for c in self.checks)
        lines.append(
            f"{sum(c.ok is True for c in self.checks)} passed, {len(failed)} failed, "
            f"{blank} measured or not looked at · {self.id[:12]}"
        )
        return "\n".join(lines)


def contents(future) -> str:
    """A digest of every simulated season's numbers."""
    seen = hashlib.sha256()
    for name, value in sorted(future._held.items()):
        if not isinstance(value, np.ndarray) or name == "fine":
            # Which settled games were met, the weights where every draw has one, and where a
            # margin was asked about. None of them is an answer.
            continue
        seen.update(f"{name} {value.dtype.str} {value.shape}".encode())
        seen.update(np.ascontiguousarray(value).tobytes())
    return seen.hexdigest()


def _attacks(ids) -> Attacks:
    return Attacks(
        {t: Attack(0.38 - 0.01 * (i % 4), 0.12, 0.13) for i, t in enumerate(ids)},
        home=0.015,
        note="invented",
    )


def _policies() -> list[tuple]:
    from .future import EventKey
    from .rules import BASKETBALL_RULES, SOCCER_RULES, TENNIS_RULES
    from .season.tennis import Match

    key = lambda sport: EventKey(sport, "invented", "2027", "pinned")  # noqa: E731
    return [
        (key("basketball"), BASKETBALL_RULES,
         Possessions(Attack(0.38, 0.12, 0.13), Attack(0.36, 0.12, 0.14))),
        (key("soccer"), SOCCER_RULES, Minutes(1.6, 1.1)),
        (key("tennis"), TENNIS_RULES, Points(Match(0.66, 0.62))),
    ]  # fmt: skip


def pins() -> dict:
    """What the invented seasons and games come to now, to be set against ``frozen.json``."""
    found = {"draws": PINNED["draws"], "seed": PINNED["seed"], "seasons": {}, "games": {}}
    for name, make in SEASONS.items():
        season = make()
        future = season.simulate(**PINNED)
        found["seasons"][name] = {
            "snapshot": season.id,
            "simulation": future.id,
            "contents": contents(future),
        }
    for event, rules, policy in _policies():
        told = play(rules, policy, event, seed=PINNED["seed"])
        found["games"][event.sport] = {"policy": policy.id, "trajectory": told.id}
    return found


def identity(quick: bool) -> list[Check]:
    then, now, found = json.loads(FROZEN.read_text(encoding="utf-8")), pins(), []
    for kind in ("seasons", "games"):
        for name, held in now[kind].items():
            moved = [part for part, value in held.items() if then[kind][name][part] != value]
            found.append(Check(
                "identity", f"{name} is as it was frozen", not moved,
                "the same" if not moved else f"{', '.join(moved)} moved", "the same",
            ))  # fmt: skip
    season = synthetic.four()
    whole = season.simulate(3_000, seed=5)
    mark = contents(whole)
    ways = {
        "in small batches": season.simulate(3_000, seed=5, batch=257),
        "by three workers": season.simulate(3_000, seed=5, batch=500, workers=3),
        "extended from fewer": season.simulate(700, seed=5).extend(3_000),
    }
    for name, future in ways.items():
        found.append(Check("identity", f"a season drawn {name}", contents(future) == mark,
                           "the same" if contents(future) == mark else "another", "the same"))  # fmt: skip
    for name in ("four", "nba"):
        before, after, live = _news(SEASONS[name]())
        one, reuse = refresh(before.simulate(2_000, seed=5), after, live=live)
        two = after.simulate(2_000, seed=5, live=live)
        same = one.id == two.id and contents(one) == contents(two)
        found.append(Check("identity", f"{name} brought up to date as news comes", same,
                           "the same" if same else "another", "the same",
                           f"{reuse.seasons:,} of 2,000 seasons played again"))  # fmt: skip
    return found


def _news(season):
    """A season before and after one game ends and another comes under way."""
    over, begun = season.remaining[:2]
    told = {
        over.id: replace(over, status="settled", result=Result.score(104, 101)),
        begun.id: replace(begun, status="in_progress"),
    }
    after = replace(season, fixtures=tuple(told.get(f.id, f) for f in season.fixtures))
    return season, after, {begun.id: Law([-1, 1], [0.4, 0.6], margin=[-7, 4])}


def _near(value: float, target: float, slack: float = 1e-9) -> bool:
    return abs(value - target) <= slack


def coherence(quick: bool) -> list[Check]:
    found = []

    def told(name, value, target, slack=1e-9):
        found.append(Check("coherence", name, _near(value, target, slack), float(value),
                           f"{target:g}"))  # fmt: skip

    season = synthetic.nba_format()
    future = season.simulate(2_000, seed=3)
    odds = future.championship_odds()
    told("nba title chances add up", sum(c.probability for c in odds.values()), 1.0)
    for round, sides in (("conference_semifinals", 8), ("finals", 2)):
        if round in future.bracket.rounds:
            total = sum(future.probability(future.team(t).reaches(round))
                        for t in season.competition.ids)  # fmt: skip
            told(f"nba sides reaching {round}", total, float(sides))
    wins = sum(future.mean(future.team(t).wins).value for t in season.competition.ids)
    told("nba wins are one a game", wins, len(season.regular), 1e-6)
    team = max(odds, key=lambda t: odds[t].probability)
    title = future.team(team).champion
    levers = future.leverage(title, top=20)
    worst = max(abs(x.recovered - x.baseline) for x in levers)
    told("each game's branches give back the title chance", worst, 0.0)
    seeds = future.team(team).seed_distribution()
    told("a team's places add up", sum(seeds.values()), 1.0)

    league = synthetic.league().simulate(2_000, seed=3)
    down = sum(league.probability(league.team(t).finishes("relegated"))
               for t in league.competition.ids)  # fmt: skip
    # A tie across the line is left out of each team's chance, so this is three only without one.
    told("league places below the line", down, 3.0, 0.05)

    for event, rules, policy in _policies():
        game, worst = play(rules, policy, event, seed=3), 0.0
        state, last = game.begun, None
        for n, action in enumerate(game.simulated):
            if n % (40 if quick else 11) == 0:
                after = mix((p.chance, p.law) for p in prospects(rules, policy, state, last))
                worst = max(worst, abs(after.wins() - policy.law(state, last).wins()))
            state, last = rules.apply(state, action), action
        told(f"{event.sport} chances are the mean of what may come next", worst, 0.0)

    for name in ("four", "league", "draw"):
        season = SEASONS[name]()
        given = _attacks(season.competition.ids) if name == "four" else season.provider
        future = season.simulate(40, seed=3, provider=given)
        wrong = [w for d in range(1 if quick else 3) for w in tell(future.path(d)).check()]
        found.append(Check("coherence", f"{name} made again from its actions alone", not wrong,
                           len(wrong), "no differences", "; ".join(wrong[:3])))  # fmt: skip
    return found


def integrity(quick: bool) -> list[Check]:
    """What must hold of any season, of each sport and kind of provider. See ``season.integrity``."""
    from .season.integrity import problems

    found = []
    for name, make in SEASONS.items():
        season = make()
        wrong = problems(season, draws=200 if quick else 1_000)
        found.append(Check("integrity", name, not wrong, len(wrong), "no problems",
                           "; ".join(wrong[:3])))  # fmt: skip
    return found


def _known(doubt: float, seed: int):
    """An invented season whose games have chances drawn with the seed, and those chances."""
    season = synthetic.four()
    ids = season.competition.ids
    strength = dict(zip(ids, np.random.default_rng(seed).normal(0, 6, len(ids)), strict=True))
    rating = {t: float(v) for t, v in strength.items()}
    return season, lambda scale: Strengths(
        {t: scale * v for t, v in rating.items()}, home=2.5, sd=12,
        error=dict.fromkeys(ids, doubt) if doubt else None, note="invented",
    )  # fmt: skip


def accuracy(quick: bool) -> list[Check]:
    """Sampled chances against the same season worked out in every way it can go."""
    season, ids = synthetic.four(), synthetic.four().competition.ids
    chances = {(a, b): 0.35 + 0.1 * i for i, a in enumerate(ids) for b in ids if a != b}
    given = Matrix(chances, note="invented")
    exact = season.simulate(exact=True, provider=given)
    drawn = season.simulate(20_000 if quick else 100_000, seed=8, provider=given)
    worst, far = 0.0, 0
    for t in ids:
        for ask in (lambda x: x.champion, lambda x: x.wins >= 4, lambda x: x.seed == 1):
            one, two = exact.estimate(ask(exact.team(t))), drawn.estimate(ask(drawn.team(t)))
            error = sqrt(max(one.probability * (1 - one.probability), 1e-12) / drawn.draws)
            worst = max(worst, abs(one.probability - two.probability) / error)
            far += 1
    found = [Check("accuracy", f"{far} sampled chances against exact ones", worst < LIMIT, worst,
                   f"under {LIMIT:g} standard errors at the worst")]  # fmt: skip
    for event, rules, policy in _policies():
        n = 400 if quick else 2_000
        share = sum(play(rules, policy, event, seed=9, draw=d).winner > 0 for d in range(n)) / n
        p = policy.law().wins()
        off = abs(share - p) / sqrt(p * (1 - p) / n)
        found.append(Check("accuracy", f"{event.sport} played {n:,} times against its exact law",
                           off < LIMIT, off, f"under {LIMIT:g} standard errors"))  # fmt: skip
    return found


def _judged(rows: np.ndarray) -> tuple[float, list[dict]]:
    """How far outcomes fall from their chances, in standard errors that count whole seasons.

    ``rows`` has a season, a chance and an outcome on each line. The
    worst is taken over the seasons as a whole and over five bins of the
    chance, each with the spread its own seasons show.
    """
    table, worst = [], 0.0
    edges = [(0.0, 1.0001), *((k / 5, (k + 1) / 5 + (k == 4) * 1e-4) for k in range(5))]
    for low, high in edges:
        here = rows[(rows[:, 1] >= low) & (rows[:, 1] < high)]
        if len(here) < 30:
            continue
        gap = here[:, 2] - here[:, 1]
        _, which = np.unique(here[:, 0], return_inverse=True)
        sums = np.bincount(which, gap)
        spread = sqrt(float((sums**2).sum()))
        off = float(gap.sum()) / spread if spread else 0.0
        table.append({"low": low, "high": min(high, 1.0), "n": len(here),
                      "chance": float(here[:, 1].mean()), "happened": float(here[:, 2].mean()),
                      "errors": off})  # fmt: skip
        if (low, high) != edges[0]:
            worst = max(worst, abs(off))
    return worst, table


def _came(truth, event) -> bool:
    """Whether something came about in the first season whose ties leave it no doubt.

    A chance is of the seasons that answer the question, so what it is
    set against is one of those.
    """
    answers = ~truth._unknown(event.needs)
    return bool(event.holds(truth.columns)[int(answers.argmax())]) if answers.any() else False


def calibration(quick: bool) -> list[Check]:
    """Chances of the title and of five wins, in many invented seasons, against what came of each."""
    worlds, draws = (80, 500) if quick else (400, 2_000)
    held: dict[str, list] = {"true": [], "overstated": []}
    for world in range(worlds):
        season, provider = _known(3.0, world)
        # What happened is one draw of the truth from numbers the forecasts never see.
        truth = season.simulate(40, seed=1_000_000 + world, provider=provider(1.0))
        for name, scale in (("true", 1.0), ("overstated", 3.0)):
            future = season.simulate(draws, seed=world, provider=provider(scale))
            for t in season.competition.ids:
                for ask in (lambda x: x.champion, lambda x: x.wins >= 4):
                    p = future.probability(ask(future.team(t)))
                    happened = _came(truth, ask(truth.team(t)))
                    held[name].append((world, p, happened))
    rows = {name: np.array(r) for name, r in held.items()}
    score = {name: float(((r[:, 2] - r[:, 1]) ** 2).mean()) for name, r in rows.items()}
    loss = {n: (r[:, 2] - r[:, 1]) ** 2 for n, r in rows.items()}
    gap = np.bincount(rows["true"][:, 0].astype(int), loss["overstated"] - loss["true"])
    lead = float(gap.mean() / (gap.std(ddof=1) / sqrt(len(gap))))
    good, table = _judged(rows["true"])
    bad, _ = _judged(rows["overstated"])
    shown = ", ".join(f"{b['chance']:.2f} and {b['happened']:.2f}" for b in table[1:])
    return [
        Check("calibration", f"true chances in {worlds} invented seasons", good < LIMIT, good,
              f"under {LIMIT:g} standard errors in every bin",
              f"chance and share that happened: {shown}"),
        Check("calibration", "chances made too sure are caught", bad > LIMIT, bad,
              f"over {LIMIT:g} standard errors in some bin"),
        Check("calibration", "true chances score better than ones too sure", lead > 2, lead,
              "over 2 standard errors",
              f"Brier score {score['true']:.4f} and {score['overstated']:.4f}"),
    ]  # fmt: skip


def coverage(quick: bool) -> list[Check]:
    """How often an interval holds what it is an interval for."""
    season, ids = synthetic.four(), synthetic.four().competition.ids
    given = Matrix({(a, b): 0.35 + 0.1 * i for i, a in enumerate(ids) for b in ids if a != b})
    exact = season.simulate(exact=True, provider=given)
    runs = 100 if quick else 400
    truth = {t: exact.probability(exact.team(t).champion) for t in ids}
    inside = 0
    for seed in range(runs):
        drawn = season.simulate(500, seed=seed, provider=given)
        # One team from each run: the four chances of one run are not four trials.
        t = ids[seed % len(ids)]
        low, high = drawn.estimate(drawn.team(t).champion).interval
        inside += low <= truth[t] <= high
    share, slack = inside / runs, LIMIT * sqrt(0.95 * 0.05 / runs)
    found = [Check("coverage", f"95% intervals of a sampled chance, {runs} times",
                   abs(share - 0.95) < slack, share, f"0.95, give or take {slack:.3f}")]  # fmt: skip
    # The same of a difference, between seasons whose ties leave different ones to answer from.
    bare = Matrix({}, default=0.5)
    margins = Matrix({}, default=Law([-1, 1], [0.5, 0.5], margin=[-1, 1]))

    def gap(**how):
        one, two = (season.simulate(provider=p, **how) for p in (bare, margins))
        return one.compare(two).probability(one.team(ids[0]).champion)

    target, inside = gap(exact=True).delta, 0
    for seed in range(runs):
        change = gap(draws=500, seed=seed)
        inside += abs(change.delta - target) <= 1.96 * change.standard_error
    share = inside / runs
    found.append(Check("coverage", f"95% intervals of a difference, {runs} times",
                       abs(share - 0.95) < slack, share, f"0.95, give or take {slack:.3f}"))  # fmt: skip
    # Where each season's wins fall in what was forecast for them, spread evenly if it is right.
    worlds, u = (100 if quick else 400), np.random.default_rng(1)
    places = []
    for world in range(worlds):
        season, provider = _known(3.0, 5_000 + world)
        team = season.competition.ids[world % 4]
        truth = season.simulate(1, seed=2_000_000 + world, provider=provider(1.0))
        future = season.simulate(1_000, seed=world, provider=provider(1.0))
        won = truth.mean(truth.team(team).wins).value
        spread = future.distribution(future.team(team).wins)
        below = float(spread.probabilities[spread.values < won].sum())
        places.append(below + u.random() * spread.probability(won))
    ordered = np.sort(places)
    steps = np.arange(1, worlds + 1) / worlds
    gap = float(max((steps - ordered).max(), (ordered - steps + 1 / worlds).max()))
    limit = 1.95 / sqrt(worlds)
    found.append(Check("coverage", f"where wins fall in their forecast, {worlds} seasons",
                       gap < limit, gap, f"under {limit:.3f} from an even spread",
                       f"{np.mean([0.1 <= p <= 0.9 for p in places]):.2f} in the middle 0.80"))  # fmt: skip
    return found


def data(root, manifest) -> list[Check]:
    """Each archive against its manifest. One that is not here is not a failure."""
    if manifest is None:
        return [Check("data", "archives", None, "not looked at", "", "give a manifest and a root")]
    found = []
    for name, held in load(manifest).items():
        wrong = held.verify(root)
        absent = all("holds n" in w for w in wrong) and len(wrong) == len(held.pins)
        files = sum(p.files for p in held.pins)
        found.append(Check(
            "data", name, None if absent else not wrong,
            "not here" if absent else f"{files} files" if not wrong else f"{len(wrong)} differ",
            "the bytes that were pinned", "" if absent else "; ".join(wrong[:3]),
        ))  # fmt: skip
    return found


def timing(quick: bool) -> list[Check]:
    season = synthetic.nba_format()
    found = []
    for draws in (1_000,) if quick else (1_000, 10_000):
        began = time.perf_counter()
        season.simulate(draws, seed=42)
        found.append(Check("timing", f"{draws:,} seasons of thirty teams", None,
                           round(time.perf_counter() - began, 3), "seconds"))  # fmt: skip
    for event, rules, policy in _policies():
        began, n = time.perf_counter(), 50
        for d in range(n):
            play(rules, policy, event, draw=d, seed=77)
        found.append(Check("timing", f"one {event.sport} game, action by action", None,
                           round(1000 * (time.perf_counter() - began) / n, 2), "milliseconds"))  # fmt: skip
    return found


def resources(quick: bool) -> list[Check]:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak /= 2**20 if sys.platform == "darwin" else 2**10
    return [Check("resources", "most memory held by this run", None, round(peak), "MB")]


PARTS: Mapping[str, Callable] = {
    "identity": identity,
    "coherence": coherence,
    "integrity": integrity,
    "accuracy": accuracy,
    "calibration": calibration,
    "coverage": coverage,
    "timing": timing,
    "resources": resources,
}


def evaluate(*, quick: bool = False, areas=AREAS, manifest=None, root=".") -> Evaluation:
    """Run every check of some areas. ``quick`` takes smaller samples, with wider allowances."""
    unknown = set(areas) - set(AREAS)
    if unknown:
        raise ValueError(f"no area {sorted(unknown)}. There are {AREAS}")
    found = []
    for area in AREAS:
        if area in areas:
            found += data(root, manifest) if area == "data" else PARTS[area](quick)
    machine = {
        "machine": platform.machine(),
        "system": platform.system(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "quick": quick,
    }
    return Evaluation(tuple(found), machine)


def main(argv=None) -> int:
    root = argparse.ArgumentParser(
        prog="python -m statseye.engine.evaluate",
        description="Check the season engine on invented seasons and pinned answers.",
    )
    root.add_argument("--quick", action="store_true", help="smaller samples, wider allowances")
    root.add_argument("--area", action="append", choices=AREAS, help="only these. May be repeated")
    root.add_argument("--manifest", type=Path, help="pins of the archives to look at")
    root.add_argument("--root", type=Path, default=Path("."), help="where the archives are")
    root.add_argument("--out", type=Path, help="write every check to this JSON file")
    args = root.parse_args(argv)
    told = evaluate(
        quick=args.quick, areas=args.area or AREAS, manifest=args.manifest, root=args.root
    )
    print(told)
    if args.out:
        args.out.write_text(json.dumps(told.to_dict(), indent=1) + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    return 0 if told.ok else 1


__all__ = ["AREAS", "Check", "Evaluation", "contents", "evaluate", "pins"]

if __name__ == "__main__":
    raise SystemExit(main())
