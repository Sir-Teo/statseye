"""Set one season to come against another: what a game, a scenario or a week changed.

Conditioning on a result and bringing it about are two questions. The
first keeps the simulated seasons in which it happened. The second plays
the season again with the result put in. They agree where a game tells
nothing about another, and differ where the strengths are drawn, since
then a win is also news of who is strong.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from math import sqrt

import numpy as np

from ...core import stamp
from ..future import ChangeEstimate, Unsupported
from ..query import Event, Quantity
from .snapshot import Season


@dataclass(frozen=True, slots=True)
class Branch:
    """One way a game can go, and the chance asked about if it does."""

    winner: str | None
    """None for a draw."""
    chance: float
    """That it goes this way."""
    then: float | None
    """The chance of what was asked about, given that. None where no season went this way."""
    draws: int | None

    @property
    def standard_error(self) -> float | None:
        if self.then is None:
            return None
        return sqrt(self.then * (1 - self.then) / self.draws) if self.draws else 0.0


@dataclass(frozen=True, slots=True)
class Lever:
    """One game still to come, and how far its result moves a chance."""

    fixture: str
    home: str
    away: str
    starts: datetime | None
    baseline: float
    branches: tuple[Branch, ...]
    method: str = "conditional"
    """``conditional`` on each result, or ``intervention`` when each was put in and played on."""
    paired_error: float | None = None
    """For an intervention, the error of the swing from the same draws on both sides."""

    def _then(self, team) -> Branch:
        return next(b for b in self.branches if b.winner == team)

    @property
    def swing(self) -> float | None:
        """The chance if the home side wins, less the chance if the away side does."""
        one, two = self._then(self.home).then, self._then(self.away).then
        return None if one is None or two is None else one - two

    @property
    def error(self) -> float | None:
        if self.paired_error is not None:
            return self.paired_error
        parts = [self._then(t).standard_error for t in (self.home, self.away)]
        return None if None in parts else sqrt(sum(e * e for e in parts))

    @property
    def moves(self) -> float:
        """How far learning the result moves the chance, on average over how it may go."""
        return sum(
            b.chance * abs(b.then - self.baseline) for b in self.branches if b.then is not None
        )

    @property
    def recovered(self) -> float:
        """The branches put together again. The baseline, where they are conditional."""
        return sum(b.chance * b.then for b in self.branches if b.then is not None)

    @property
    def clear(self) -> bool:
        """Whether the swing stands out from sampling error at three standard errors."""
        return self.swing is not None and abs(self.swing) > 3 * self.error + 1e-12

    def to_dict(self) -> dict:
        return {
            "fixture": self.fixture,
            "home": self.home,
            "away": self.away,
            "starts": None if self.starts is None else stamp(self.starts),
            "baseline": self.baseline,
            "branches": [
                {
                    "winner": b.winner,
                    "chance": b.chance,
                    "then": b.then,
                    "standard_error": b.standard_error,
                    "draws": b.draws,
                }
                for b in self.branches
            ],
            "swing": self.swing,
            "standard_error": self.error,
            "moves": self.moves,
            "clear": self.clear,
            "method": self.method,
        }


def leverage(
    future,
    target: Event,
    *,
    fixtures: Iterable[str] | None = None,
    top: int | None = None,
    intervene: bool = False,
) -> tuple[Lever, ...]:
    """Each game still to come by how far its result moves a chance, the furthest first.

    Also games the team asked about does not play in. Each branch is the
    chance over the seasons in which the game went that way, and the
    branches weighted by their chances give the baseline back. With
    ``intervene`` each named game is put in both ways and the season
    played again from the same random numbers.

    Of many games the one that comes first is partly the luckiest.
    ``clear`` says whether it stands out from sampling error alone.
    """
    if intervene:
        if fixtures is None:
            raise ValueError("name the fixtures to put in: each one plays the season again")
        found = [_put(future, target, id) for id in fixtures]
    else:
        known = [f.id for f in future.plan.games]
        wanted = known if fixtures is None else list(fixtures)
        for id in wanted:
            if id not in future._place:
                raise Unsupported(f"{id} is not one of the games still to come in the table")
        open_ = future._unknown(target.needs)
        share = np.where(open_, 0.0, future._share)
        if not share.sum():
            raise Unsupported(f"a tie leaves {target.label} open in every season")
        share = share / share.sum()
        hit = target.holds(future.columns)
        hits, base = share * hit, float(share[hit].sum())
        found = []
        for id in wanted:
            f, outcome = future.season.fixture(id), future._outcome(future._place[id])
            branches = []
            for way, winner in ((1, f.home), (0, None), (-1, f.away)):
                if way == 0 and not future.competition.draws:
                    continue
                here = outcome == way
                chance = float(share[here].sum())
                then = float(hits[here].sum() / chance) if chance > 0 else None
                count = None if future.exact else int((here & (share > 0)).sum())
                branches.append(Branch(winner, chance, then, count))
            found.append(Lever(id, f.home, f.away, f.starts, base, tuple(branches)))
    found.sort(key=lambda x: (-x.moves, x.fixture))
    return tuple(found if top is None else found[:top])


def _put(future, target, id) -> Lever:
    f = future.season.fixture(id)
    if id not in future._place:
        raise Unsupported(f"{id} is not one of the games still to come in the table")
    if future.conditions:
        raise Unsupported("put results into the whole sample, before any condition")
    outcome, share = future._outcome(future._place[id]), future._share
    branches, made = [], {}
    for way, winner in ((1, f.home), (0, None), (-1, f.away)):
        if way == 0 and not future.competition.draws:
            continue
        after = replay(future, future.season.scenario(force={id: winner}))
        made[winner] = after
        held = after.estimate(target)
        branches.append(
            Branch(winner, float(share[outcome == way].sum()), held.probability, held.draws)
        )
    gap = SeasonComparison(made[f.away], made[f.home]).probability(target)
    base = future.estimate(target).probability
    return Lever(
        id, f.home, f.away, f.starts, base, tuple(branches), "intervention", gap.standard_error
    )


def replay(future, season: Season, *, provider=None):
    """Another season played as this one was: the same seed, draws and things taken as given.

    What had been learned of this one is learned of the other too. It is
    never dropped: where the other no longer plays a game it was about,
    there is no telling what it would mean, and that is refused.
    """
    plan = future.plan
    # A game under way that is put in keeps what was said of how it may end, for its margin.
    live = {id: law for id, law in plan.live.items() if season.fixture(id).status == "in_progress"}
    made = season.simulate(
        future.draws or 1,
        seed=plan.seed,
        provider=plan.provider if provider is None else provider,
        exact=future.exact,
        live=live,
        play=[id for id in plan.play if season.fixture(id).status == "unresolved"],
        partial=plan.partial,
        batch=future._batch,
        workers=future._workers,
    )
    for event in future.learned:
        for key in event.needs:
            if key[0] == "fixture" and key[1] not in made._place:
                raise Unsupported(
                    f"it was given that {event.label}, and {key[1]} is no longer still to come "
                    "once the changes are made"
                )
        made = made.given(event)
    return made


def rewritten(future, season: Season, *, provider=None) -> tuple:
    """``replay`` of a season in which something went another way than it did, with the games it
    had to do without.

    Whoever did not get through in it played on all the same in the
    season that was. Those games have no place in this one, so they are
    left out, and the rounds they were of are played. Where the same two
    meet again in spite of it, what they did counts. Each game left out
    is named and stands among the season's ``changes``.
    """
    from .simulate import Unplaced

    left: list[str] = []
    while True:
        try:
            return replay(future, season, provider=provider), tuple(left)
        except Unplaced as why:
            if not any(c["change"] == "rewrite" for c in season.changes):
                raise  # It is nobody's doing here: the records do not fit the rules.
            gone = [season.fixture(id) for id in why.games]
            left += why.games
            notes = [{"change": "leave out", "fixture": f.id, "stage": f.stage, "home": f.home,
                      "away": f.away} for f in gone]  # fmt: skip
            season = replace(
                season, fixtures=tuple(f for f in season.fixtures if f.id not in why.games),
                changes=(*season.changes, *notes),
            )  # fmt: skip


class SeasonComparison:
    """Two futures of one competition, such as a season and a scenario of it.

    Made with one seed, each simulated season on one side has its twin on
    the other: every game keeps its luck, and only what the change touches
    comes out differently. The error of a difference is then that of the
    differences season by season. It is the error of the difference that
    is reported, also where a tie, a condition or fewer draws leaves the
    two sides with different seasons to answer from.
    """

    def __init__(self, before, after):
        one, two = before.competition, after.competition
        if (one.sport, one.key, one.season, one.ids) != (two.sport, two.key, two.season, two.ids):
            raise ValueError("these are not two futures of one season")
        self.before, self.after = before, after

    @property
    def paired(self) -> bool:
        """Whether both sides drew from the same random numbers."""
        a, b = self.before, self.after
        return not (a.exact or b.exact) and a.seed == b.seed

    def probability(self, event: Event, was: Event | None = None) -> ChangeEstimate:
        """How a chance changed. ``was`` is the same event as the season before has it, where a
        game it is about goes by another name there."""
        one, two = self.before.estimate(event if was is None else was), self.after.estimate(event)
        return self._change(
            event,
            one.probability,
            two.probability,
            one.standard_error,
            two.standard_error,
            was,
        )

    def mean(self, quantity: Quantity, was: Quantity | None = None) -> ChangeEstimate:
        one, two = self.before.mean(quantity if was is None else was), self.after.mean(quantity)
        return self._change(
            quantity,
            one.value,
            two.value,
            one.standard_error,
            two.standard_error,
            was,
        )

    def _change(self, asked, first, second, error1, error2, was=None) -> ChangeEstimate:
        sides = (self.before, asked if was is None else was), (self.after, asked)
        exact = self.before.exact and self.after.exact
        if not self.paired:
            error = sqrt(error1**2 + error2**2)
            return ChangeEstimate(first, second, second - first, error, None, False, exact)
        pulls = np.zeros((2, max(self.before.rows, self.after.rows)))
        for row, (future, of) in zip(pulls, sides, strict=True):
            row[: future.rows] = future._pulls(of)
        error = sqrt(float(((pulls[1] - pulls[0]) ** 2).sum()))
        used = [(f._share > 0) & ~f._unknown(of.needs) for f, of in sides]
        either = np.zeros(pulls.shape[1], bool)
        for k in used:
            either[: len(k)] |= k
        return ChangeEstimate(first, second, second - first, error, int(either.sum()), True, exact)

    def table(self, ask: Callable | None = None) -> dict[str, ChangeEstimate]:
        """Every team's change, the largest first: in the chance of the title unless asked another.

        ``ask`` is given a team's outlook and returns an event or a quantity.
        """
        ask = ask or (lambda team: team.champion)
        found = {}
        for id in self.before.competition.ids:
            what = ask(self.before.team(id))
            found[id] = self.probability(what) if isinstance(what, Event) else self.mean(what)
        return dict(sorted(found.items(), key=lambda kv: (-abs(kv[1].delta), kv[0])))

    def summary(self) -> dict:
        body = {
            "before": self.before.id,
            "after": self.after.id,
            "paired": self.paired,
            "changes": [
                dict(c) for c in self.after.season.changes[len(self.before.season.changes) :]
            ],
            "wins": {t: c._asdict() for t, c in self.table(lambda team: team.wins).items()},
        }
        if self.before.plan.bracket is not None:
            body["makes_playoffs"] = {
                t: c._asdict() for t, c in self.table(lambda team: team.makes_playoffs).items()
            }
            body["champion"] = {t: c._asdict() for t, c in self.table().items()}
        for name in self.before.competition.places:
            held = self.table(lambda team, name=name: team.finishes(name))
            key = name if name == "champion" else f"place:{name}"
            body[key] = {t: c._asdict() for t, c in held.items()}
        return body


CAUSES = ("revisions", "results", "points", "schedule", "rosters", "live", "provider")


@dataclass(frozen=True)
class Explanation:
    """Why a chance changed between two dates, one kind of news at a time.

    The news is put in one kind after another, and each kind has what
    the chance moved when its turn came. What a kind is worth depends on
    what came before it, so it was done in two orders.
    """

    label: str
    before: float
    after: float
    forward: Mapping[str, float]
    """What each kind moved, in the order of ``CAUSES``, or each game where asked by game."""
    backward: Mapping[str, float]
    """The same in the opposite order."""
    news: Mapping[str, int]
    """How many fixtures or teams each kind of news is about."""
    residual: float
    """What is left of the change once all the news is in. It should be nothing."""
    standard_error: float
    note: str = ""
    """From whose point of view it is told, where that was asked for."""

    @property
    def order_dependence(self) -> float:
        """The most any kind's share differs between the two orders."""
        return max((abs(self.forward[k] - self.backward[k]) for k in self.forward), default=0.0)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "before": self.before,
            "after": self.after,
            "forward": dict(self.forward),
            "backward": dict(self.backward),
            "news": dict(self.news),
            "residual": self.residual,
            "order_dependence": self.order_dependence,
            "standard_error": self.standard_error,
            **({"note": self.note} if self.note else {}),
        }

    def __str__(self):
        head = f"{self.label}: {self.before:.4f} to {self.after:.4f}"
        lines = [head + (f", {self.note}" if self.note else "")]
        for cause in self.forward:
            one, two = self.forward[cause], self.backward[cause]
            lines.append(
                f"  {cause} ({self.news[cause]}): {one:+.4f}, or {two:+.4f} in the other order"
            )
        lines.append(f"  left over: {self.residual:+.4f}")
        return "\n".join(lines)


def _news(before: Season, after: Season, changed: bool) -> dict[str, dict]:
    """What is new, by kind: for each fixture its later form, or the rosters."""
    old = {f.id: f for f in before.fixtures}
    new = {f.id: f for f in after.fixtures}
    found: dict[str, dict] = {cause: {} for cause in CAUSES}
    # In the seasons' own order, which is the order the news of each game is put in.
    for id in {**old, **new}:
        one, two = old.get(id), new.get(id)
        if one == two:
            continue
        if one is not None and one.result is not None:
            found["revisions"][id] = two
        elif two is not None and two.result is not None:
            found["results"][id] = two
        elif one is not None and two is not None and _begun(one, two):
            found["live"][id] = two
        else:
            found["schedule"][id] = two
    teams = {**before.rosters, **after.rosters}
    found["rosters"] = {
        t: after.rosters.get(t) for t in teams if before.rosters.get(t) != after.rosters.get(t)
    }
    found["points"] = {n: g for n, g in enumerate(after.given) if g not in before.given}
    found["provider"] = {"provider": True} if changed else {}
    return found


def _begun(one, two) -> bool:
    """Whether all that happened to a game is that it came under way."""
    return two.status == "in_progress" and (one.sides, one.starts, one.stage, one.neutral) == (
        two.sides, two.starts, two.stage, two.neutral,
    )  # fmt: skip


def explain_change(before, after, target: Event) -> Explanation:
    """Why a chance differs between two futures of one season read at two dates.

    Both need the same seed and draws. The earlier season is played
    again with each kind of news put in, in two orders, always from the
    same random numbers. The later one's own provider counts as news.
    """
    return explain_changes(before, after, {None: target})[None]


def _held(future, target) -> float:
    """A chance, or the average of an amount, as some seasons have it."""
    if isinstance(target, Event):
        return future.estimate(target).probability
    return future.mean(target).value


def explain_changes(before, after, targets: Mapping, *, by: str = "kind") -> dict:
    """The same for many chances at once, by name, from the same seasons played again. An amount,
    such as a team's wins, is told by its average in the same way.

    ``by="game"`` puts the news in one game at a time, and says what each
    moved. News that is of no one game, such as a roster, stays a kind.
    """
    if by not in ("kind", "game"):
        raise ValueError('news goes in by "kind" or by "game"')
    whole = SeasonComparison(before, after)
    alike = not (before.conditions or after.conditions) and before.draws == after.draws
    if not (alike and (whole.paired or (before.exact and after.exact))):
        raise Unsupported("play both seasons with one seed and as many draws, without conditions")
    if before.season.cutoff > after.season.cutoff:
        raise ValueError("give the earlier season first")
    news = _news(before.season, after.season, before.provider.id != after.provider.id)
    old, new = before.plan.live, after.plan.live
    # A game that came under way, or was already and now stands another way.
    news["live"] |= {
        id: after.season.fixture(id)
        for id, law in new.items()
        if id in old and old[id].to_dict() != law.to_dict()
    }
    of_games = ("revisions", "results", "schedule", "live")
    # What goes in together, in order: a kind of news, or what there is of one game.
    parts = {cause: [(cause, id) for id in news[cause]] for cause in CAUSES if news[cause]}
    if by == "game":
        told = {}
        for cause, items in parts.items():
            for _, id in items:
                told.setdefault(id if cause in of_games else cause, []).append((cause, id))
        parts = dict(sorted(told.items(), key=lambda part: CAUSES.index(part[1][0][0])))
    play = set(before.plan.play) | set(after.plan.play)

    def walk(order):
        last = {k: _held(before, target) for k, target in targets.items()}
        moved, held = {k: {} for k in targets}, {cause: set() for cause in CAUSES}
        for name in order:
            for cause, id in parts[name]:
                held[cause].add(id)
            season, provider = before.season, before.provider
            fixtures = {f.id: f for f in season.fixtures}
            for kind in of_games:
                fixtures.update({id: f for id, f in news[kind].items() if id in held[kind]})
            rosters = dict(season.rosters)
            if held["rosters"]:
                rosters.update(news["rosters"])
            if held["provider"]:
                provider = after.provider
            season = replace(
                season,
                cutoff=after.season.cutoff,
                fixtures=tuple(f for f in fixtures.values() if f is not None),
                rosters={t: r for t, r in rosters.items() if r is not None},
                given=after.season.given if held["points"] else season.given,
            )
            status = {f.id: f.status for f in season.fixtures}
            live = {
                **new,
                **old,
                **{id: new[id] for id in held["live"]},
            }
            played = season.simulate(
                before.draws or 1,
                seed=before.seed,
                provider=provider,
                exact=before.exact,
                live={id: law for id, law in live.items() if status.get(id) == "in_progress"},
                play=[id for id in sorted(play) if status.get(id) == "unresolved"],
                partial=before.plan.partial or after.plan.partial,
                batch=before._batch,
                workers=before._workers,
            )
            for k, target in targets.items():
                now = _held(played, target)
                moved[k][name], last[k] = now - last[k], now
        return moved, last

    forward, last = walk(list(parts))
    backward, _ = walk(list(parts)[::-1])
    found = {}
    for k, target in targets.items():
        change = whole.probability(target) if isinstance(target, Event) else whole.mean(target)
        found[k] = Explanation(
            label=target.label,
            before=change.before,
            after=change.after,
            forward=forward[k],
            backward={name: backward[k][name] for name in parts},
            news={name: len(parts[name]) for name in parts},
            residual=change.after - last[k],
            standard_error=change.standard_error,
        )
    return found


__all__ = [
    "Branch",
    "Explanation",
    "Lever",
    "SeasonComparison",
    "explain_change",
    "explain_changes",
    "leverage",
    "replay",
    "rewritten",
]
