"""Incremental multi-domain ridge with selected shared slopes (fit extra)."""

from dataclasses import dataclass

import numpy as np

from .transfer import _Moments


@dataclass(frozen=True, slots=True)
class LinearForecast:
    """A fixed model in original input units, independent of subsequent updates."""

    intercept: float
    slopes: tuple[float, ...]

    def predict(self, features):
        x = np.asarray(features, dtype=float)
        if x.ndim != 2 or x.shape[1] != len(self.slopes) or not np.isfinite(x).all():
            raise ValueError("expected a finite matrix matching the fitted features")
        result = x @ self.slopes + self.intercept
        if not np.isfinite(result).all():
            raise ArithmeticError("nonfinite forecast")
        return result


class SharedRidge:
    """Retain separate centered statistics per domain and shrink selected slopes.

    Feed only newly released rows via update. The caller owns release clocks,
    duplicate prevention and consistent feature ordering. Features are centered
    and scaled within each source with variance floored at 1e-6. Targets must
    have a common unit. Each intercept is local and unpenalized.
    """

    def __init__(self, columns):
        if type(columns) is not int or columns < 1:
            raise ValueError("positive feature count required")
        self.columns = columns
        self._sources = {}

    @property
    def counts(self):
        return {k: m.n for k, m in self._sources.items()}

    def update(self, name, features, target):
        if not isinstance(name, str) or not name:
            raise ValueError("expected a nonempty domain name")
        x, y = (np.asarray(a, dtype=float) for a in (features, target))
        if x.ndim != 2 or x.shape[1] != self.columns or y.shape != (len(x),):
            raise ValueError("unaligned features and targets")
        if not np.isfinite(x).all() or not np.isfinite(y).all():
            raise ValueError("expected only released finite observations")
        if len(x):
            if name not in self._sources:
                self._sources[name] = _Moments(self.columns + 1)
            self._sources[name].add(np.column_stack((x, y)))

    def freeze(self, *, penalty=500.0, coupling=1500.0, shared=None, control=False):
        """Return a LinearForecast per trained domain.

        Minimize squared error plus penalty times squared local and common
        slopes and coupling times squared deviations from common slopes.
        A Boolean mask selects which standardized slopes participate. Use
        control=True to fix the common vector at zero with the same extra
        regularization, or coupling=0 for independent fits.
        """
        if not self._sources:
            raise ValueError("no released observations")
        if not np.isfinite(penalty) or penalty <= 0 or not np.isfinite(coupling) or coupling < 0:
            raise ValueError("invalid ridge penalties")
        k = self.columns
        mask = np.ones(k, bool) if shared is None else np.asarray(shared)
        if mask.shape != (k,) or mask.dtype != np.bool_:
            raise ValueError("expected one Boolean per feature")
        if type(control) is not bool:
            raise ValueError("expected Boolean control")
        # Eliminate each local coefficient vector first. The remaining
        # system has one variable per shared feature, regardless of league count.
        basis = np.eye(k)[:, mask]
        m = basis.shape[1]
        lhs = (penalty + coupling * len(self._sources)) * np.eye(m)
        rhs = np.zeros(m)
        pieces = {}
        for name, state in self._sources.items():
            gram = state.scatter[:-1, :-1]
            scale = np.sqrt(np.maximum(np.diag(gram) / state.n, 1e-6))
            a = gram / np.outer(scale, scale) + np.diag(penalty + coupling * mask)
            b = state.scatter[:-1, -1] / scale
            solve = np.linalg.solve(a, np.column_stack((b, coupling * basis)))
            local, weight = solve[:, 0], solve[:, 1:]
            lhs -= coupling * weight[mask]
            rhs += coupling * local[mask]
            pieces[name] = (state.mean, scale, local, weight)
        common = np.zeros(m) if control or not m else np.linalg.solve(lhs, rhs)
        models = {}
        for name, (mean, scale, local, weight) in pieces.items():
            slopes = (local + weight @ common) / scale
            intercept = mean[-1] - mean[:-1] @ slopes
            if not np.isfinite(slopes).all() or not np.isfinite(intercept):
                raise ArithmeticError("nonfinite model")
            models[name] = LinearForecast(float(intercept), tuple(slopes.tolist()))
        return models
