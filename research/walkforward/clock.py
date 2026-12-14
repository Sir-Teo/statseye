"""Grouped as-of replay and incremental sufficient statistics."""

from pathlib import Path

import numpy as np

from research.arena.data import require

ROOT = Path(".data/walkforward")
HERE = Path(__file__).parent


def monday(t):
    return (t + 259200) // 604800 * 604800 - 259200


def blocks(cut, release, weekly=False):
    cut = np.asarray(cut)
    release = np.asarray(release)
    require(
        cut.shape == release.shape
        and cut.ndim == 1
        and np.isfinite(cut).all()
        and (cut < release).all(),
        "invalid release time",
    )
    order = np.argsort(cut, kind="stable")
    groups = np.flatnonzero(np.diff(cut[order])) + 1
    labels = np.argsort(release, kind="stable")
    release_sorted = release[labels]
    cursor = 0
    for ix in np.split(order, groups):
        if len(ix) == 0:
            continue
        t = cut[ix[0]]
        boundary = monday(t) if weekly else t
        stop = np.searchsorted(release_sorted, boundary, side="right")
        yield t, ix, labels[cursor:stop]
        cursor = stop


class Ridge:
    """Fit a standardized ridge against released observations, with an unpenalized intercept."""

    def __init__(self, nx, ny, lam=50):
        self.n = 0
        self.lam = lam
        self.xx = np.zeros((nx, nx))
        self.xy = np.zeros((nx, ny))
        self.x = np.zeros(nx)
        self.y = np.zeros(ny)
        self.coef = None

    def add(self, x, y):
        if not len(x):
            return
        require(
            len(x) == len(y) and np.isfinite(x).all() and np.isfinite(y).all(),
            "unavailable feature or target",
        )
        self.n += len(x)
        self.xx += x.T @ x
        self.xy += x.T @ y
        self.x += x.sum(axis=0)
        self.y += y.sum(axis=0)
        self.coef = None

    def predict(self, x):
        require(self.n > 0, "empty fit")
        if self.coef is None:
            gram = self.xx - np.outer(self.x, self.x / self.n)
            diag = np.maximum(np.diag(gram) / self.n, 1e-6)
            beta = np.linalg.solve(
                gram + self.lam * np.diag(diag), self.xy - np.outer(self.x, self.y / self.n)
            )
            self.coef = (beta, (self.y - self.x @ beta) / self.n)
        return x @ self.coef[0] + self.coef[1]
