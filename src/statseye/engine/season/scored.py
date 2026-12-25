"""What both sides scored in games whose margins were drawn already, for tables that go by it.

    from statseye.engine.season.scored import Scoring, nodes

    ways = Scoring(found).ways(told, doubt)     # of one game, from what ``scores.Scores`` told of it
    home = ways.home(gap, nodes(z), u)          # for each season: its margin, its scoring and its luck

A season is played out by its margins. Here each gets a score that goes with it: ``home`` less ``gap`` is
what the away side scored. So the parity is right and nobody has less than nothing, and no margin and no
winner is ever another. How likely each score is, given the margin, is read off the table of every score
that ``statseye.exact`` makes from what is told of both sides together and of who wins. Where scores are
so high that such a table is slow to make, the total is drawn from the same two forecasts without it, and
where they land unevenly is then left out.

A side that scores more than it seems does so in all its games. So each season has numbers of its own for
that, and ``nodes`` puts them on a few steps, for each of which there is one table.
"""

from collections.abc import Sequence
from dataclasses import replace

import numpy as np

from ...exact import learn
from ...scores import GRID, Found, Told, _above

WIDE = 100
"""The most different scores of one side that a table of all of them is made for."""
STEPS = np.arange(-2, 3)
"""How far the doubt about both sides' scoring is off in a season, in its own spread. On these steps it varies by 2% more
than the normal it is read from."""
LEFT = 0.25
"""The least share of the variance of a total that is one game's own luck."""
CELLS, MARGINS = 80, 41
"""How finely totals and margins are looked at where there is no table."""


def nodes(z: np.ndarray) -> np.ndarray:
    """Which of ``STEPS`` each standard normal value is on."""
    return np.clip(np.rint(z), STEPS[0], STEPS[-1]).astype(int) - STEPS[0]


class Ways:
    """What the side that scored less may have, for each step and margin: the share below each score."""

    def __init__(self, below: np.ndarray, low: int, most: int):
        self.below, self.low, self.most = below, low, most

    def home(self, gap: np.ndarray, node: np.ndarray, u: np.ndarray) -> np.ndarray:
        gap = gap.astype(np.int64)
        row = self.below[node, np.clip(gap, -self.most, self.most) + self.most]
        less = self.low + np.minimum((u[:, None] >= row).sum(1), row.shape[1] - 1)
        return less + np.maximum(gap, 0)


def _reached(below: np.ndarray, row: np.ndarray, size: int, u: np.ndarray) -> np.ndarray:
    """How many of the ``size`` rising numbers from ``row`` on each ``u`` has reached, by halving."""
    count, step = np.zeros(len(u), np.int64), 1 << (size.bit_length() - 1)
    while step:
        up = count + step
        count = np.where((up <= size) & (below[row + np.minimum(up, size) - 1] <= u), up, count)
        step >>= 1
    return count


class Totals:
    """The same where scores are high: the share of totals below each of ``edges``, by the nearest margin."""

    def __init__(self, below: np.ndarray, edges: np.ndarray, most: float):
        self.below, self.edges, self.most = below, edges, most

    def home(self, gap: np.ndarray, node: np.ndarray, u: np.ndarray) -> np.ndarray:
        gap = gap.astype(np.int64)
        at = np.rint((np.clip(gap, -self.most, self.most) / self.most + 1) * (MARGINS - 1) / 2).astype(int)
        below, size = self.below.ravel(), self.below.shape[2]
        row = (node * self.below.shape[1] + at) * size
        k = np.clip(_reached(below, row, size, u), 1, size - 1)
        low, high = below[row + k - 1], below[row + k]
        part = np.clip((u - low) / np.maximum(high - low, 1e-12), 0, 1)
        one, two = self.edges[node, k - 1], self.edges[node, k]
        total = one + part * (two - one)
        return np.maximum(np.rint((total - np.abs(gap)) / 2), 0).astype(np.int64) + np.maximum(gap, 0)


class Scoring:
    """Where scores land in a sport, from past games.

    ``past`` is what ``scores.fit`` found, or the margins and totals of some games where it could find
    nothing, as where the same is scored in every game.
    """

    def __init__(self, past: Found | Sequence[tuple[float, float]]):
        self.found = past if isinstance(past, Found) else None
        pairs = [(g.game.margin, g.total) for g in past.games] if self.found else past
        margin, total = (np.array(x, np.int64) for x in zip(*pairs, strict=True))
        self.lands = self.same = None
        most, less = (total + abs(margin)) // 2, (total - abs(margin)) // 2
        if most.min() == most.max():
            self.same = int(most[0])
            """Whoever wins has always scored just this much, as where a match is over with it."""
        elif self.found is None:
            self._few(abs(margin), less)
        elif int(most.max() * 1.25 + 3) - max(0, int(less.min() * 0.75 - 3)) < WIDE:
            self.lands = learn(self.found)
            size, low = self.lands.table.high - self.lands.table.low + 1, self.lands.table.low
            # Which cell has each margin with each score of the side that has less. None where it is -1.
            gap, held = np.arange(1 - size, size)[:, None], np.arange(size)[None]
            h, a = held + np.maximum(gap, 0), held + np.maximum(-gap, 0)
            self._cell = np.where(np.maximum(h, a) < size, h * size + a, -1)
            self._low, self._most = low, size - 1

    def _few(self, margin: np.ndarray, less: np.ndarray) -> None:
        """The scores that past games with the nearest margin had, each as likely."""
        some, most = np.unique(margin), int(margin.max())
        rows = []
        for gap in range(-most, most + 1):
            near = less[margin == some[np.argmin(np.abs(some - abs(gap)))]]
            rows.append(np.cumsum(np.bincount(near, minlength=int(less.max()) + 1)) / len(near))
        self._plain = Ways(np.array([rows] * len(STEPS)), 0, most)

    def ways(self, told: Told | None, doubt: float):
        """Of one game: what it may end by, given its margin. ``doubt`` is the part of the spread of its total that all
        games of its sides share."""
        if self.same is not None:
            most = self.same
            less = most - np.abs(np.arange(-most, most + 1))
            below = (np.arange(most + 1) >= less[:, None]).astype(float)
            return Ways(np.array([below] * len(STEPS)), 0, most)
        if self.found is None:
            return self._plain
        total, floor = told.total, 0.05 * self.found.sport.typical
        doubt = min(doubt, np.sqrt(1 - LEFT) * total.spread)
        luck = float(np.sqrt(total.spread**2 - doubt**2))
        some = [Told(told.winner, replace(total, mean=float(max(total.mean + k * doubt, floor)), spread=luck))
                for k in STEPS]  # fmt: skip
        if self.lands is None:
            return self._wide(some)
        rows = []
        for one in some:
            chances = np.append(self.lands.of(one).chances, 0.0)[self._cell]
            rows.append(np.cumsum(chances, axis=1) / chances.sum(1, keepdims=True))
        return Ways(np.array(rows, np.float32), self._low, self._most)

    def _wide(self, some: Sequence[Told]) -> Totals:
        """As ``exact`` begins: the total as told, and the margin given the total."""
        w = some[0].winner
        most = float(np.ceil(abs(w.mean) + 4.5 * w.spread))
        gaps = np.linspace(-most, most, MARGINS)[:, None]
        rows, sides = [], []
        for _, t in some:
            edges = np.linspace(max(0.0, t.mean + GRID[0] * t.spread), t.mean + GRID[-1] * t.spread, CELLS + 1)
            kept = np.maximum(np.diff(np.interp((edges - t.mean) / t.spread, GRID, t.shape)), 1e-12)
            middle = (edges[1:] + edges[:-1]) / 2
            more = np.clip(middle / t.mean, 0.2, 4)
            by = np.sqrt(more)
            here = (_above(gaps + k, w.mean * more, w.spread * by, w.close * by, 0.0) for k in (-1, 1))
            chance = kept * np.maximum(np.subtract(*here), 1e-12) * (middle >= np.abs(gaps))
            chance[~chance.any(1), -1] = 1.0
            below = np.cumsum(chance, axis=1)
            rows.append(np.pad(below / below[:, -1:], ((0, 0), (1, 0))))
            sides.append(edges)
        return Totals(np.array(rows), np.array(sides), most)


__all__ = ["Scoring", "Totals", "Ways", "nodes"]
