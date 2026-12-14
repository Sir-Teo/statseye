"""Online least squares over all thresholds of an integer outcome distribution."""

import numpy as np

from research.arena.data import require
from research.frontier.counts import distribution
from research.walkforward.clock import blocks, monday


def directions(f):
    u = 2 * f - 1
    return (f * (1 - f))[..., None] * np.stack((np.ones_like(f), u, u * u - 1 / 7), axis=-1)


def moments(f, y):
    """Store three by three products per case, independent of support size."""
    require(
        f.ndim == 2 and np.all((f >= 0) & (f <= 1)) and (np.diff(f, axis=1) >= -1e-12).all(),
        "invalid CDF",
    )
    require(
        y.shape == (len(f),)
        and (y >= 0).all()
        and np.isfinite(y).all()
        and np.equal(y, np.floor(y)).all(),
        "invalid count",
    )
    gram = np.empty((len(y), 3, 3))
    rhs = np.empty((len(y), 3))
    for start in range(0, len(y), 4096):
        b = slice(start, start + 4096)
        phi = directions(f[b])
        difference = (y[b, None] <= np.arange(f.shape[1])) - f[b]
        gram[b] = phi.transpose(0, 2, 1) @ phi
        rhs[b] = np.einsum("ntk,nt->nk", phi, difference)
    return gram, rhs


class Update:
    def __init__(self, width):
        self.n = 0
        self.width = width
        self.gram = np.zeros((width * 3, width * 3))
        self.rhs = np.zeros(width * 3)

    def add(self, x, g, h):
        require(len(x) == len(h) == len(g) and x.shape[1] == self.width, "feature mismatch")
        self.n += len(x)
        self.rhs += (h.T @ x).ravel()
        for i in range(3):
            for j in range(i + 1):
                r = slice(self.width * i, self.width * (i + 1))
                c = slice(self.width * j, self.width * (j + 1))
                block = x.T @ (x * g[:, i, j, None])
                self.gram[r, c] += block
                if i != j:
                    self.gram[c, r] += block.T

    def fit(self, columns, axes=(0, 1, 2)):
        indices = np.add.outer(np.array(axes) * self.width, columns).ravel()
        reg = np.where(indices % self.width == 0, 1000.0, 6000.0)
        a = self.gram[np.ix_(indices, indices)]
        penalty = reg * np.maximum(a.diagonal() / self.n, 1e-8)
        return np.linalg.solve(a + np.diag(penalty), self.rhs[indices]).reshape(len(axes), -1).T


def apply(f, parameters):
    require(
        parameters.shape == (len(f), 3) and np.isfinite(parameters).all(), "invalid calibration"
    )
    delta = np.einsum("ntk,nk->nt", directions(f), parameters)
    return distribution(f + np.clip(delta, -0.08, 0.08))


def weekly(cut, ready, x, g, h, specs, minimum=5000):
    require(np.isfinite(x).all() and (x[:, 0] == 1).all() and (cut < ready).all(), "bad inputs")
    model = Update(x.shape[1])
    coef = {k: np.zeros((len(cut), 3)) for k in specs}
    log = []
    latest = -1
    for ts, rows, added in blocks(monday(cut), ready):
        if len(added):
            model.add(x[added], g[added], h[added])
            latest = ready[added].max()
        require(latest <= ts <= cut[rows].min(), "future label")
        if model.n >= minimum:
            for k, (columns, axes) in specs.items():
                coef[k][np.ix_(rows, axes)] = x[np.ix_(rows, columns)] @ model.fit(columns, axes)
        log.append(dict(week=int(ts), latest=int(latest), train=model.n, forecast=len(rows)))
    return coef, log
