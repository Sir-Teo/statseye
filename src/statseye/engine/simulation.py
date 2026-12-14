"""Whole simulated NBA games behind the engine interface.

``NBAPaths`` wraps a sampler that draws complete games: both scores,
overtime and a box score for every listed player. All of it is one block,
so a question may span the result, the total and any players without an
assumption about how they relate.

The adapter adds no modelling. A sampler receives stored pregame inputs, a
draw count, a seed and optional appearance overrides, and returns counts in
the layout below. research/paths/adapter.py supplies the W290 sampler.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from ..core import identifier, instant
from .adapters import AWAY, HOME, _allow, _index, _pick
from .future import Block, Branch, EventKey, Future, Provenance, Unsupported
from .protocols import INTERFACE
from .query import OVERTIMES, RESULT
from .sports import PREGAME, Checkpoint

LIMIT = 65_536
"""Most draws one request may ask for."""
RESERVES = 5
# One row of twelve counts per draw.
OVERTIME, PACE, REGULATION, FINAL = 0, 1, slice(2, 4), slice(4, 6)
# Eight counts per player, in this order. The names match the pregame model's statistics.
STATS = ("min", "pts", "reb", "ast", "fg3m", "fga", "fgm", "ftm")
SIDES = ("home", "away")
SAMPLING = "independent equal-weight draws from one stream per game and seed"

Sampler = Callable[..., tuple[np.ndarray, np.ndarray]]
"""``sampler(index, draws=, seed=, overrides=)`` returns the game rows and the box scores.

The rows have shape (draws, 12). The boxes have shape (draws, 2, slots, 8),
home first, each side's listed players first and its reserves after them.
``overrides`` maps (side, slot) to an appearance probability, or is None.
The same index, seed and draw count must return the same games, and
overrides must reuse the baseline's random streams.
"""


@dataclass(frozen=True, slots=True)
class PathsGame:
    """Stored pregame inputs for one game, and when they were decided."""

    event: EventKey
    index: int
    decided: datetime
    home: str
    away: str
    rosters: tuple[tuple[str, ...], tuple[str, ...]]
    play: tuple[tuple[float, ...], tuple[float, ...]]
    """Each listed player's appearance probability, in roster order."""
    environment: tuple[float, float] = (0.0, 0.0)
    """Expected regulation total and home margin."""

    def __post_init__(self):
        object.__setattr__(self, "decided", instant(self.decided))
        rosters = tuple(tuple(identifier(p) for p in side) for side in self.rosters)
        object.__setattr__(self, "rosters", rosters)
        object.__setattr__(self, "play", tuple(tuple(map(float, side)) for side in self.play))
        named = [p for side in rosters for p in side]
        if len(rosters) != 2 or len(set(named)) != len(named):
            raise ValueError(f"{self.event}: expected two rosters without a repeated player")
        if [len(side) for side in self.play] != [len(side) for side in rosters]:
            raise ValueError(f"{self.event}: one appearance probability per listed player")

    @property
    def available_at(self) -> datetime:
        """When these inputs existed, so conformance checks can cut a list of games."""
        return self.decided


class NBAPaths:
    """Simulated NBA games from stored pregame inputs.

    ``simulate`` draws games for one event. The same event, seed and draw
    count always return the same games, whatever was asked before. With a
    prefix-stable sampler, asking for more draws keeps the earlier ones.
    A scenario uses the same random streams as the baseline, so the two
    can be compared draw by draw.

    ``forecast`` is ``simulate`` with the adapter's default draws and seed.
    Register this adapter after a pregame model to keep that model as the
    forecast and use this one for ``game.simulate()``.
    """

    name = "nba-paths"
    interface = INTERFACE
    interventions = frozenset({"unavailable", "available", "play_probability"})

    def __init__(
        self,
        games: Iterable[PathsGame],
        sampler: Sampler,
        *,
        generator: str,
        inputs: str = "",
        version: str = "W290",
        draws: int = 4096,
        seed: int = 290,
        assumptions: Iterable[str] = (),
        warnings: Iterable[str] = (),
        track: Mapping[str, Mapping] | None = None,
    ):
        self._games = {}
        for game in games:
            if self._games.setdefault(game.event, game) is not game:
                raise ValueError(f"more than one set of inputs for {game.event}")
        self._ids = _index(self._games)
        self._sampler = sampler
        self.generator = generator
        self.inputs = inputs
        self.version = version
        self.draws = self._count(draws)
        self.seed = self._seed(seed)
        self.assumptions = tuple(assumptions)
        self.warnings = tuple(warnings)
        self.track = dict(track or {})

    @staticmethod
    def _count(draws):
        if type(draws) is not int or not 1 <= draws <= LIMIT:
            raise ValueError(f"expected between 1 and {LIMIT:,} draws")
        return draws

    @staticmethod
    def _seed(seed):
        if type(seed) is not int:
            raise ValueError("expected an integer seed")
        return seed

    def supports(self, checkpoint: Checkpoint) -> bool:
        return checkpoint.pregame

    def events(self):
        return tuple(self._games)

    def _game(self, event) -> PathsGame:
        return self._games[
            _pick(event, self._games, self._ids, "no stored simulator inputs for {}")
        ]

    def decision(self, event: EventKey | str, at: datetime | None = None) -> datetime:
        return self._game(event).decided

    def forecast(
        self, event, *, checkpoint=PREGAME, known=None, state=None, scenario=None, at=None
    ) -> Future:
        return self.simulate(
            event,
            checkpoint=checkpoint,
            known=known,
            state=state,
            scenario=scenario,
            at=at,
            draws=None,
            seed=None,
        )

    def simulate(
        self,
        event,
        *,
        checkpoint=PREGAME,
        known=None,
        state=None,
        scenario=None,
        at=None,
        draws=None,
        seed=None,
    ) -> Future:
        _allow(self, scenario)
        game = self._game(event)
        if at is not None and game.decided > at:
            raise Unsupported(
                f"{self.name} decides {game.event} at {game.decided}, after that time"
            )
        draws = self.draws if draws is None else self._count(draws)
        seed = self.seed if seed is None else self._seed(seed)
        overrides = self._overrides(game, scenario)
        rows, boxes = self._sampler(game.index, draws=draws, seed=seed, overrides=overrides or None)
        columns = self._columns(game, np.asarray(rows), np.asarray(boxes), draws)
        play = [list(side) for side in game.play]
        for (side, slot), chance in overrides.items():
            play[side][slot] = chance
        changed = scenario is not None and bool(scenario.used)
        provenance = Provenance(
            sport=game.event.sport,
            competition=game.event.competition,
            season=game.event.season,
            event_id=game.event.event_id,
            home=game.home,
            away=game.away,
            as_of=game.decided,
            checkpoint=str(checkpoint),
            horizon="final",
            adapter=self.name,
            models=((self.name, self.version),),
            references={
                "inputs": self.inputs,
                "simulation": {
                    "seed": seed,
                    "draws": draws,
                    "generator": self.generator,
                    "sampling": SAMPLING,
                    "paired": True,
                },
            },
            scenario=scenario.to_dict() if changed else None,
            assumptions=(
                "every quantity comes from the same simulated games, so questions "
                "may span the result, the scores and any listed players",
                f"minutes no listed player covers go to {RESERVES} unnamed reserves "
                "per team, who count toward team totals only",
                *self.assumptions,
            ),
            warnings=self.warnings,
            inputs={
                f"{player}.play": chance
                for side, chances in zip(game.rosters, play, strict=True)
                for player, chance in zip(side, chances, strict=True)
            },
        )
        explanation = {
            "scoring environment": {
                "regulation total": game.environment[0],
                "home margin": game.environment[1],
            }
        }
        block = Block.draws(columns, f"{self.name} games")
        return Future(
            [Branch(1.0, (block,))], provenance, explanation=explanation, track=self.track
        )

    def _overrides(self, game: PathsGame, scenario) -> dict[tuple[int, int], float]:
        if scenario is None:
            return {}
        wanted = dict.fromkeys(scenario.unavailable, 0.0)
        wanted |= dict.fromkeys(scenario.available, 1.0)
        wanted |= {identifier(p): float(v) for p, v in scenario.play_probability.items()}
        slots = {p: (j, i) for j, side in enumerate(game.rosters) for i, p in enumerate(side)}
        missing = sorted(set(wanted) - set(slots))
        if missing:
            raise Unsupported(
                f"{', '.join(missing)} not among the players simulated for {game.event}"
            )
        return {slots[p]: chance for p, chance in wanted.items()}

    def _columns(self, game: PathsGame, rows, boxes, draws):
        """Name every simulated count. Reject output that is not whole games."""
        sizes = [len(side) for side in game.rosters]
        if (
            rows.shape != (draws, 12)
            or boxes.ndim != 4
            or boxes.shape[:2] != (draws, 2)
            or boxes.shape[2] < max(sizes)
            or boxes.shape[3] != len(STATS)
            or rows.dtype.kind not in "iu"
            or boxes.dtype.kind not in "iu"
        ):
            raise ValueError(f"{self.name}: unexpected sampler output for {game.event}")
        # Narrow unsigned counts wrap around in a subtraction. Widen before any arithmetic.
        rows, boxes = rows.astype(np.int64), boxes.astype(np.int64)
        score = rows[:, FINAL]
        if (rows < 0).any() or (boxes < 0).any():
            raise ValueError(f"{self.name}: negative count for {game.event}")
        if (boxes[..., 1].sum(2) != score).any() or (score[:, 0] == score[:, 1]).any():
            raise ValueError(f"{self.name}: scores disagree with box scores for {game.event}")
        if any(boxes[:, j, n + RESERVES :].any() for j, n in enumerate(sizes)):
            raise ValueError(f"{self.name}: counts outside the rosters for {game.event}")
        if (rows[:, REGULATION] > score).any():
            raise ValueError(f"{self.name}: regulation exceeds the final score for {game.event}")
        columns = {
            RESULT: np.sign(score[:, 0] - score[:, 1]),
            HOME: score[:, 0],
            AWAY: score[:, 1],
            OVERTIMES: rows[:, OVERTIME],
            ("game", "possessions"): rows[:, PACE],
        }
        for j, side in enumerate(SIDES):
            columns["side", side, "regulation_score"] = rows[:, REGULATION][:, j]
            for k, stat in enumerate(STATS[2:], 2):
                columns["side", side, stat] = boxes[:, j, :, k].sum(1)
            for i, player in enumerate(game.rosters[j]):
                box = boxes[:, j, i]
                columns["player", player, "plays"] = (box[:, 0] > 0).astype(np.int64)
                for k, stat in enumerate(STATS):
                    columns["player", player, stat] = box[:, k]
                columns["player", player, "pra"] = box[:, 1:4].sum(1)
        return columns


__all__ = ["LIMIT", "SAMPLING", "STATS", "NBAPaths", "PathsGame", "Sampler"]
