"""What must hold of every season played out, whatever the sport, the competition or the provider.

    problems(season, provider)                        # [] if everything holds
    problems(season, provider, live={id: law}, recorded={id: actions})
    alike([provider, another, ...], matchups)         # [] if no two that differ share a name

Run it on a competition or a provider of your own before trusting what it
says. It plays the season a few hundred times and looks at:

- whether every ending with a chance is one the rules allow
- whether seasons drawn in parts, or added later, are the same seasons
- whether a path agrees with the condition it was picked under
- whether putting in a result leaves every other game's luck alone, and
  keeps what was known of a game under way
- whether what is said of a game decides the name of the answer
- whether a difference is given with its own error
- whether a game under way goes on from what was recorded, and a story
  that calls itself coherent has the season's own chances
"""

from collections.abc import Iterable, Mapping
from math import sqrt

import numpy as np

from ..future import Unsupported
from ..grammar import current
from .change import replay
from .providers import Law, Matchup, Provider
from .story import tell


def _differ(one, two, rows: int | None = None) -> list[str]:
    """The columns in which two futures' seasons are not the same."""
    found = []
    for name, held in one._held.items():
        other = two._held.get(name)
        if isinstance(held, np.ndarray) and not np.array_equal(held[:rows], other[:rows]):
            found.append(name)
    missing = {n for n, v in one._held.items() if isinstance(v, np.ndarray)} ^ {
        n for n, v in two._held.items() if isinstance(v, np.ndarray)
    }
    return found + sorted(missing)


def _question(future):
    """An event of this competition that may or may not happen, the nearest to an even chance."""
    asked = []
    for team in map(future.team, future.competition.ids):
        for ask in (lambda t: t.champion, lambda t: t.wins >= round(t.wins.mean())):
            try:
                event = ask(team)
                asked.append((abs(future.probability(event) - 0.5), len(asked), event))
            except Unsupported:
                continue
    if not asked or min(asked)[0] >= 0.5:
        raise Unsupported("nothing about this season is open")
    return min(asked)[2]


def _parts(season, future, how) -> list[str]:
    n = future.draws
    ways = {
        "small batches": season.simulate(n, **how, batch=max(1, n // 7)),
        "several workers": season.simulate(n, **how, batch=max(1, n // 5), workers=3),
        "one, and then the rest": season.simulate(1, **how).extend(n),
        "half, and then the rest": season.simulate(n // 2, **how).extend(n),
    }
    found = []
    for name, other in ways.items():
        if moved := _differ(future, other):
            found.append(f"drawn in {name}, {', '.join(moved)} came out another way")
        if other.id != future.id:
            found.append(f"drawn in {name}, the same seasons have another name")
    return found


def _conditions(future) -> list[str]:
    event = _question(future)
    given, found = future.given(event), []
    holds = event.holds(future.columns)
    for path in (given.path(), given.path(given.first_draw(event))):
        if not holds[path.draw]:
            found.append(f"a path given that {event.label} is one in which it does not hold")
    left_out = np.flatnonzero(~holds)
    if len(left_out):
        try:
            given.path(int(left_out[0]))
            found.append(f"a season without {event.label} is shown as one given it")
        except ValueError:
            pass
    if given.id == future.id:
        found.append("a condition does not change the name")
    return found


def _interventions(season, future) -> list[str]:
    plan, found = future.plan, []
    games = [f for f in plan.games if f.id not in plan.forced]
    under_way = [f for f in games if f.id in plan.live]
    for f in [*under_way[:1], *games[:1], *games[-1:]]:
        for winner in f.sides:
            try:
                after = replay(future, season.scenario(force={f.id: winner}))
            except Unsupported:
                continue  # It has no chance of that.
            for other in plan.games:
                k = future._place[other.id]
                if other.id == f.id:
                    right = after._outcome(k) == (1 if winner == f.home else -1)
                else:
                    right = after._outcome(k) == future._outcome(k)
                if not right.all():
                    found.append(f"putting in {f.id} for {winner} changes {other.id}")
            law = plan.live.get(f.id)
            if law is not None and plan.scores:
                way = 1 if winner == f.home else -1
                able = set(law.margin[law.winner == way].tolist())
                if any(after.path(d)._margin(f) not in able for d in range(min(20, after.rows))):
                    found.append(f"{f.id}, under way, ends by a margin it could not once put in")
    return found


def _names(season, future, how) -> list[str]:
    found = []
    for id, law in how["live"].items():
        tilted = law.chance * np.linspace(1, 1.01, len(law.chance))
        if len(law.chance) > 1:
            other = Law(law.winner, tilted / tilted.sum(), law.home, law.away, law.margin)
            again = season.simulate(future.draws, **{**how, "live": {**how["live"], id: other}})
            if again.id == future.id:
                found.append(f"another chance for {id} leaves the name as it was")
    return found


def _left_out(futures, event, blocks: int = 40) -> tuple[float, float]:
    """A difference between two futures, and its error by leaving out blocks of seasons in turn.

    Nothing is assumed of how the difference is made, so this is slow and
    rough, and a fair judge of a formula.
    """
    counts = []
    for future in futures:
        clear = (future._share > 0) & ~future._unknown(event.needs)
        hit = event.holds(future.columns) & clear
        block = np.arange(future.rows) * blocks // future.rows
        counts.append([np.bincount(block, x, blocks) for x in (hit, clear)])
    whole = [hit.sum() / clear.sum() for hit, clear in counts]
    without = [(hit.sum() - hit) / (clear.sum() - clear) for hit, clear in counts]
    gaps = without[1] - without[0]
    spread = float(((gaps - gaps.mean()) ** 2).sum()) * (blocks - 1) / blocks
    return float(whole[1] - whole[0]), sqrt(spread)


def _errors(season, future) -> list[str]:
    """The error of a difference, against one found by leaving out seasons."""
    games = [f for f in future.plan.games if f.id not in future.plan.forced]
    if not games or future.draws < 200:
        return []
    event, found = _question(future), []
    for f in games[:3]:
        try:
            after = replay(future, season.scenario(force={f.id: f.home}))
            change = future.compare(after).probability(event)
        except Unsupported:
            continue
        delta, error = _left_out((future, after), event)
        if abs(delta - change.delta) > 1e-12:
            found.append(f"{f.id} moves {event.label} by {delta:.3g}, and not {change.delta:.3g}")
        # Forty blocks give an error to about a ninth of itself.
        if not error / 2 <= change.standard_error <= error * 2:
            found.append(
                f"{f.id} moves {event.label} with an error of {error:.2g}, "
                f"and {change.standard_error:.2g} is given"
            )
    return found


def _stories(future, recorded) -> list[str]:
    provider, found = future.provider, []
    if not hasattr(provider, "policy") or not future.plan.live.keys() <= recorded.keys():
        return []
    path = future.path()
    story = tell(path, recorded=recorded)
    found += [f"a story told action by action differs: {w}" for w in story.check()]
    for id, actions in recorded.items():
        told = story.game(id)
        if told.recorded != tuple(current(actions)):
            found.append(f"{id} does not go on from what was recorded")
    for told in story.games if story.coherent else ():
        fixture = future.season.fixture(told.fixture) if told.fixture else None
        if fixture is None or fixture.stage != "regular":
            continue
        said = future.plan.live.get(told.slot) or provider.law(future.plan.matchup(fixture))
        t = told.trajectory
        if said.apart(t.policy.law(t.begun, (t.recorded or (None,))[-1])) > 1e-9:
            found.append(f"{told.slot} is called coherent, and its two laws differ")
    return found


def problems(
    season, provider: Provider | None = None, *, live: Mapping | None = None,
    recorded: Mapping | None = None, draws: int = 400, seed: int = 0, **how,
) -> list[str]:  # fmt: skip
    """Everything found wrong, in words. Best empty. Refusals of the season itself are raised."""
    provider = season.provider if provider is None else provider
    live = {id: Law.of(value) for id, value in (live or {}).items()}
    recorded = {id: list(actions) for id, actions in (recorded or {}).items()}
    how = dict(how, seed=seed, provider=provider, live=live)
    future = season.simulate(draws, **how)
    found = []
    for look in (
        lambda: _parts(season, future, how),
        lambda: _conditions(future),
        lambda: _interventions(season, future),
        lambda: _names(season, future, how),
        lambda: _errors(season, future),
        lambda: _stories(future, recorded),
    ):
        try:
            found += look()
        except RuntimeError as why:
            # The engine's own guard: a season drawn again was not the same one.
            found.append(str(why))
    return found


def alike(providers: Iterable[Provider], matchups: Iterable[Matchup]) -> list[str]:
    """Providers that share a name and not their chances, for any of some games."""
    held, matchups, found = {}, list(matchups), []
    for provider in providers:
        said = []
        for m in matchups:
            try:
                said.append(provider.law(m))
            except Unsupported:
                said.append(None)
        for other, theirs in held.get(provider.id, ()):
            for m, one, two in zip(matchups, said, theirs, strict=True):
                if (one is None) != (two is None) or (one and one.to_dict() != two.to_dict()):
                    found.append(
                        f"two providers called {provider.name} {provider.id} differ on "
                        f"{m.away} at {m.home}: {other!r}"
                    )
                    break
        held.setdefault(provider.id, []).append((provider, said))
    return found


__all__ = ["alike", "problems"]
