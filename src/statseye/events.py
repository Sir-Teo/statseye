"""Small exact outcome spaces for related binary forecasts. Requires NumPy."""

from dataclasses import dataclass
from math import fsum, isfinite

import numpy as np


def patterns(n: int):
    """Binary rows. Column zero is the least significant bit."""
    if type(n) is not int or not 1 <= n <= 12:
        raise ValueError("expected 1 to 12 questions")
    return ((np.arange(1 << n)[:, None] >> np.arange(n)) & 1).astype(bool)


def basketball_support(strikes):
    """Return feasible bits in mapping order. Each hit means count >= integer strike."""
    if not strikes or not set(strikes) <= {"pts", "reb", "ast", "fg3m", "pra"}:
        raise ValueError("unsupported stat set")
    events = patterns(len(strikes))
    lo, hi = {}, {}
    for k, col in zip(strikes, events.T, strict=True):
        value = strikes[k]
        if type(value) is not int or not 1 <= value <= 10**6:
            raise ValueError("invalid count threshold")
        lo[k] = np.where(col, value, 0)
        hi[k] = np.where(col, np.inf, value - 1)
    p = np.maximum(lo.get("pts", 0), 3 * lo.get("fg3m", 0))
    min_sum = p + lo.get("reb", 0) + lo.get("ast", 0)
    max_sum = sum(hi.get(k, np.inf) for k in ("pts", "reb", "ast"))
    # All other points can be scored in units of one, so every sum in
    # the resulting interval can be realized with the minimum threes.
    return np.broadcast_to(
        (p <= hi.get("pts", np.inf))
        & (min_sum <= hi.get("pra", np.inf))
        & (max_sum >= lo.get("pra", 0)),
        (len(events),),
    ).copy()


@dataclass(frozen=True, slots=True, eq=False)
class BinarySpace:
    """Full probability vector over bit patterns, with structural zeros allowed."""

    mass: np.ndarray

    def __post_init__(self):
        p = np.asarray(self.mass, dtype=float)
        if (
            p.ndim != 1
            or len(p) < 2
            or len(p) > 4096
            or (len(p) & (len(p) - 1))
            or (p < 0).any()
            or not np.isfinite(p).all()
            or not np.isclose(p.sum(), 1, atol=1e-10, rtol=0)
        ):
            raise ValueError("invalid probability vector")
        a = p.copy()
        a.setflags(write=False)
        object.__setattr__(self, "mass", a)

    @property
    def n(self):
        return len(self.mass).bit_length() - 1

    def marginal(self):
        return self.mass @ patterns(self.n)

    @classmethod
    def forest(cls, probabilities, edges=()):
        """Exact tree factorization. Edges are (i, j, probability of both hits)."""
        p = np.asarray(probabilities, dtype=float)
        if p.ndim != 1 or not np.all((p > 0) & (p < 1)):
            raise ValueError("strictly interior marginal probabilities required")
        bits = patterns(len(p))
        parts = np.where(bits, p, 1 - p)
        graph = [[] for _ in p]
        labels = list(range(len(p)))
        for i, j, both in edges:
            if (
                type(i) is not int
                or type(j) is not int
                or not 0 <= i < len(p)
                or not 0 <= j < len(p)
                or labels[i] == labels[j]
            ):
                raise ValueError("invalid or cyclic edge")
            labels = [labels[i] if v == labels[j] else v for v in labels]
            # Avoid dividing by a product of two potentially tiny marginals.
            a, b = p[i], p[j]
            if not isfinite(both) or both < 0 or both > min(a, b) + 1e-12 * min(a, b):
                raise ValueError("inconsistent edge")
            both = min(a, b, both)
            miss = fsum((1, -a, -b, both))
            if miss < -1e-14:
                raise ValueError("inconsistent edge")
            table = np.array([[max(0, miss), b - both], [a - both, both]])
            graph[i].append((j, table))
            graph[j].append((i, table.T))
        mass = np.ones(len(bits))
        visited = set()
        for root in range(len(p)):
            if root in visited:
                continue
            mass *= parts[:, root]
            visited.add(root)
            pending = [root]
            while pending:
                node = pending.pop()
                for child, joint in graph[node]:
                    if child in visited:
                        continue
                    row = bits[:, node].astype(int)
                    col = bits[:, child].astype(int)
                    mass *= joint[row, col] / parts[:, node]
                    pending.append(child)
                    visited.add(child)
        return cls(mass)

    def restrict(self, support):
        s = np.asarray(support)
        if s.dtype != bool or s.shape != self.mass.shape or not self.mass[s].sum() > 0:
            raise ValueError("invalid or empty support")
        return BinarySpace(np.where(s, self.mass, 0) / self.mass[s].sum())

    def project(self, targets, *, penalty=0.01):
        """Softly match marginals. Use None or NaN for each unobserved target."""
        p = np.asarray(targets, dtype=float)
        if (
            p.shape != (self.n,)
            or not isfinite(penalty)
            or penalty <= 0
            or np.any((p < 0) | (p > 1))
        ):
            raise ValueError("invalid target or penalty")
        use = np.isfinite(p)
        if not use.any():
            return self
        ok = self.mass > 0
        logp = np.log(self.mass[ok])
        x = patterns(self.n)[ok][:, use].astype(float)
        goal = p[use]
        beta = np.zeros(len(goal))

        def evaluate(b):
            v = logp + x @ b
            peak = v.max()
            raw = np.exp(v - peak)
            z = raw.sum()
            return peak + np.log(z) - goal @ b + 0.5 * penalty * (b @ b), raw / z

        for _ in range(80):
            loss, q = evaluate(beta)
            mean = q @ x
            gradient = mean - goal + penalty * beta
            if np.max(np.abs(gradient)) <= 1e-9:
                result = np.zeros_like(self.mass)
                result[ok] = q
                return BinarySpace(result)
            centered = x - mean
            hessian = centered.T @ (centered * q[:, None]) + penalty * np.eye(len(goal))
            direction = np.linalg.solve(hessian, gradient)
            step = 1.0
            for _ in range(40):
                proposal = beta - step * direction
                if evaluate(proposal)[0] <= loss - 1e-4 * step * (gradient @ direction) + 1e-14:
                    beta = proposal
                    break
                step *= 0.5
            else:
                raise ArithmeticError("line search failed")
        raise ArithmeticError("event projection did not converge")

    def leave_one_out(self, observed, *, penalty=0.01):
        """Estimate each question from its prior and the other observations."""
        values = np.asarray(observed, dtype=float)
        if values.shape != (self.n,) or np.any((values < 0) | (values > 1)):
            raise ValueError("invalid observed probabilities")
        out = np.empty(self.n)
        for j in range(self.n):
            targets = values.copy()
            targets[j] = np.nan
            out[j] = self.project(targets, penalty=penalty).marginal()[j]
        return out
