"""Coherent joint probabilities on a bounded integer score grid (fit extra)."""

from dataclasses import dataclass

import numpy as np


def _vector(values, length):
    x = np.broadcast_to(np.asarray(values, dtype=float), (length,))
    if not np.isfinite(x).all():
        raise ValueError("nonfinite score parameter")
    return x


class ScoreGrid:
    """Reusable layout. Rows are signed margins, columns the smaller team score."""

    def __init__(self, margin_bound: int, total_bound: int):
        if (
            type(margin_bound) is not int
            or type(total_bound) is not int
            or not 1 <= margin_bound <= total_bound
        ):
            raise ValueError("invalid score grid bounds")
        self.margin_bound = margin_bound
        self.total_bound = total_bound
        self.margins = np.arange(-margin_bound, margin_bound + 1)
        m = self.margins[:, None]
        low = np.arange(total_bound // 2 + 1)
        self.home = low + np.maximum(m, 0)
        self.away = low + np.maximum(-m, 0)
        self.total = self.home + self.away
        self.valid = self.total <= total_bound
        self.side_bound = (total_bound + margin_bound) // 2
        for x in (self.margins, self.home, self.away, self.total, self.valid):
            x.setflags(write=False)

    def product(self, home_pmf, away_pmf):
        """Condition independent team scores on membership in the truncated grid."""
        n = self.side_bound + 1

        def side(values, indices):
            p = np.asarray(values, dtype=float)
            if (
                p.ndim != 1
                or not 1 <= len(p) <= n
                or not np.isfinite(p).all()
                or (p < 0).any()
                or not np.isclose(p.sum(), 1, atol=1e-10, rtol=0)
            ):
                raise ValueError("invalid team probabilities")
            return np.pad(p, (0, int(indices.max()) + 1 - len(p)))[indices]

        mass = side(home_pmf, self.home) * side(away_pmf, self.away)
        mass[~self.valid] = 0
        if not mass.sum() > 0:
            raise ValueError("no product mass on grid")
        return JointScore(self, mass / mass.sum())

    def normal(self, margin_pmf, location, scale):
        """Specify one total location/scale per possible margin, or broadcast a scalar."""
        n = len(self.margins)
        p = np.asarray(margin_pmf, dtype=float)
        if (
            p.shape != (n,)
            or not np.isfinite(p).all()
            or (p < 0).any()
            or not np.isclose(p.sum(), 1, rtol=0, atol=1e-10)
        ):
            raise ValueError("invalid margin probabilities")
        mu = _vector(location, n)
        sd = _vector(scale, n)
        if (sd <= 0).any():
            raise ValueError("invalid score scale")
        with np.errstate(over="ignore", invalid="ignore", under="ignore"):
            log_mass = -0.5 * ((self.total - mu[:, None]) / sd[:, None]) ** 2
            log_mass[~self.valid] = -np.inf
            mass = np.exp(log_mass - log_mass.max(1, keepdims=True))
            mass *= (p / mass.sum(1))[:, None]
        return JointScore(self, mass)


@dataclass(frozen=True, slots=True, eq=False)
class JointScore:
    """Probability of every score pair, with no Monte Carlo noise."""

    grid: ScoreGrid
    mass: np.ndarray

    def __post_init__(self):
        a = np.array(self.mass, dtype=float, copy=True)
        if (
            a.shape != self.grid.valid.shape
            or not np.isfinite(a).all()
            or (a < 0).any()
            or np.any(a[~self.grid.valid])
            or not np.isclose(a.sum(), 1, rtol=0, atol=1e-10)
        ):
            raise ValueError("invalid joint mass")
        a.setflags(write=False)
        object.__setattr__(self, "mass", a)

    def exact(self, home: int, away: int):
        if any(
            not isinstance(x, (int, np.integer)) or isinstance(x, bool) or x < 0
            for x in (home, away)
        ):
            raise ValueError("expected nonnegative integer scores")
        home, away = int(home), int(away)
        b = self.grid.margin_bound
        if abs(home - away) > b or home + away > self.grid.total_bound:
            return 0.0
        return float(self.mass[home - away + b, min(home, away)])

    def probability(self, condition):
        """Sum a boolean predicate of (home score, away score) over the joint grid."""
        mask = np.asarray(condition(self.grid.home, self.grid.away))
        if mask.dtype != bool or mask.shape != self.mass.shape:
            raise ValueError("expected one boolean per score pair")
        return float(self.mass[mask].sum())

    def pmf(self, target: str):
        """Margin starts at -margin_bound. Home, away and total start at zero."""
        if target == "margin":
            return self.mass.sum(1)
        if target not in ("total", "home", "away"):
            raise ValueError("unknown score target")
        b = self.grid.total_bound if target == "total" else self.grid.side_bound
        return np.bincount(
            getattr(self.grid, target).ravel(), weights=self.mass.ravel(), minlength=b + 1
        )[: b + 1]

    def mix(self, other, chance):
        """Blend two score laws using P(other | margin), preserving the common margin law."""
        if self.grid is not other.grid or not np.allclose(
            self.pmf("margin"), other.pmf("margin"), rtol=1e-10, atol=0
        ):
            raise ValueError("expected the same grid and margin probabilities")
        w = _vector(chance, len(self.grid.margins))[:, None]
        if np.any((w < 0) | (w > 1)):
            raise ValueError("invalid mixture probability")
        return JointScore(self.grid, self.mass * (1 - w) + other.mass * w)

    def with_margin(self, probabilities):
        """Replace the margin forecast, retaining score probabilities conditional on each margin."""
        p = np.asarray(probabilities, dtype=float)
        before = self.pmf("margin")
        if (
            p.shape != before.shape
            or not np.isfinite(p).all()
            or (p < 0).any()
            or np.any((p > 0) & (before == 0))
        ):
            raise ValueError("unsupported margin probabilities")
        conditional = np.divide(
            self.mass, before[:, None], out=np.zeros_like(self.mass), where=before[:, None] > 0
        )
        return JointScore(self.grid, p[:, None] * conditional)

    def tilt_scores(self, weights):
        """Apply shared nonnegative team-score weights, preserving each margin."""
        g = self.grid
        w = _vector(weights, g.side_bound + 1)
        if (w < 0).any():
            raise ValueError("negative weights")
        # Unreachable cells can have side scores outside the valid range.
        w = np.pad(w, (0, int(g.home.max()) - g.side_bound))
        mass = self.mass * w[g.home] * w[g.away]
        before = self.pmf("margin")
        after = mass.sum(1)
        if np.any((after == 0) & (before > 0)):
            raise ValueError("weights remove a supported margin")
        mass *= np.divide(before, after, out=np.zeros_like(before), where=after > 0)[:, None]
        return JointScore(g, mass)
