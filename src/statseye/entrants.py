"""A separate, experimental probability estimate for a single league debut.

Call challenger(model, game, model.components(game)) before learning the date.
Blend and both of its components continue to learn exactly as before.
"""

from collections import Counter, defaultdict, deque
from itertools import groupby
from typing import NamedTuple

from . import any_sport
from .adaptive import Chances
from .league_blend import Blend
from .skill import Contest


def experience_group(home_games: int, away_games: int) -> str:
    """One category per fixture, based on appearances before the forecast date."""
    few, many = sorted((home_games, away_games))
    if many < 5:
        return "both_new"
    if few == 0:
        return "debut"
    return "limited" if few < 5 else "established"


class _Evidence(NamedTuple):
    home: bool
    promoted: bool
    wins: int
    losses: int
    opponent_wins: int
    opponent_losses: int


class _Summary(NamedTuple):
    records: dict[str, tuple[int, int]]
    cohorts: dict[str, tuple[int, int]]


def _evidence(model: Blend, game: Contest, batch: "DebutForecasts") -> _Evidence | None:
    """Summarize only the already released history, without moving either model."""
    if game.at < model._adaptive._ready:
        raise ValueError("Forecast a date after the last result")
    home, away = any_sport.names(game)
    h, a = model.counts[home], model.counts[away]
    if experience_group(h, a) != "debut":
        return None
    opponent = home if h else away
    promoted = model._adaptive._late() and model._adaptive._opening(game)
    cohort = "promoted" if promoted else "other"

    if batch._summary is None:
        batch._summary = _summarize(model)
    return _Evidence(
        not h, promoted, *batch._summary.cohorts[cohort], *batch._summary.records[opponent]
    )


def _summarize(model: Blend) -> _Summary:
    # Blend classifies entrants once, on their first date. An initial roster
    # without enough prior matches has no cohort labels.
    entrants = model._mix.entrants
    history = model._quick.games if model._quick is not None else model._warmup
    seen: Counter[str] = Counter()
    wins: Counter[str] = Counter()
    losses: Counter[str] = Counter()
    # Each row holds the number played, won and lost on a single date.
    recent: dict[str, deque[tuple[int, int, int]]] = defaultdict(deque)
    count: Counter[str] = Counter()
    for _, day in groupby(history, key=lambda g: g.contest.at):
        today: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for result in day:
            one, two = any_sport.names(result.contest)
            for team, other, margin in ((one, two, result.margin), (two, one, -result.margin)):
                tally = today[team]
                tally[0] += 1
                tally[1] += margin > 0
                tally[2] += margin < 0
                cohort = entrants.get(team)
                if cohort and seen[team] < 12 and seen[other] >= 5:
                    wins[cohort] += margin > 0
                    losses[cohort] += margin < 0
        for team, (played, won, lost) in today.items():
            seen[team] += played
            queue = recent[team]
            queue.append((played, won, lost))
            count[team] += played
            # Keep the entire date of the 30th most recent appearance.
            while count[team] - queue[0][0] >= 30:
                count[team] -= queue.popleft()[0]
    return _Summary(
        {team: (sum(r[1] for r in q), sum(r[2] for r in q)) for team, q in recent.items()},
        {group: (wins[group], losses[group]) for group in ("promoted", "other")},
    )


class DebutForecasts:
    """Reuse the same history for several queries before learning the next day.

    The first eligible game summarizes the released results once. There is no
    cache on Blend. Construct a new batch after every learning step.
    """

    def __init__(self, model: Blend):
        self._model = model
        self._prior = model.prior
        self._summary: _Summary | None = None

    def __call__(self, game: Contest, components: tuple[Chances, Chances, Chances]) -> Chances:
        if self._model.prior != self._prior:
            raise ValueError("Create a new batch after adding results")
        base = components[2]
        evidence = _evidence(self._model, game, self)
        if evidence is None:
            return base
        return _adjust(base, evidence, promoted_wins=self._model._mix.profile.promoted_wins)


def _adjust(base: Chances, evidence: _Evidence, *, promoted_wins: int = 4) -> Chances:
    """Average Blend with a regularized, venue-neutral odds estimate."""
    # Blend already discounts promotions. Use a smaller second discount
    # in soccer, where new names can also arrive from higher divisions.
    initial = promoted_wins if evidence.promoted else 6
    wins = evidence.wins + initial
    losses = evidence.losses + 12 - initial
    # Divide entrant win odds by opponent win odds, with five prior wins
    # and five prior losses for the opponent. Ties affect neither odds.
    up = wins * (evidence.opponent_losses + 5)
    down = losses * (evidence.opponent_wins + 5)
    if not evidence.home:
        up, down = down, up
    scale = (base.home + base.away) / (up + down)
    return Chances((base.home + scale * up) / 2, base.draw, (base.away + scale * down) / 2)


def challenger(
    model: Blend, game: Contest, components: tuple[Chances, Chances, Chances]
) -> Chances:
    """Return the Debut alternative for the same game and cutoff as components.

    Pass the tuple returned by model.components(game). Keep Blend unchanged
    except for a debut against a side with at least five earlier appearances.
    """
    return DebutForecasts(model)(game, components)
