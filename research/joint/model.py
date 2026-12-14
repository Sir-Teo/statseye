"""Learn total error conditional on possible margins, keeping the margin forecast fixed."""

import numpy as np

from research.arena.data import require
from research.walkforward.clock import blocks
from statseye.joint import ScoreGrid


def design(margin, location, scale):
    m = margin / scale
    size = np.abs(m)
    innovation = np.where(location < 0, -1, 1) * (margin - location) / scale
    return np.stack([size, size**2, innovation], axis=-1)


class Adjust:
    def __init__(self, nominal):
        self.n = 0
        self.ss = 100.0 * nominal**2
        self.xy = np.zeros(3)
        self.xx = np.zeros((3, 3))
        self.x = np.zeros(3)
        self.y = 0.0

    def learn(self, x, err, issued_sd):
        y = err / issued_sd
        self.ss += err**2
        self.xy += x * y
        self.xx += np.outer(x, x)
        self.x += x
        self.y += y
        self.n += 1

    def parameters(self):
        sd = np.sqrt(self.ss / (100 + self.n))
        if self.n < 100:
            return sd, np.zeros(4)
        mean = self.x / self.n
        gram = self.xx - np.outer(mean, self.x)
        beta = np.linalg.solve(gram + 500 * np.eye(3), self.xy - mean * self.y)
        return sd, np.r_[self.y / self.n - mean @ beta, beta]


def settings(d, nominal, scale):
    # Learn the design at release. Build a conditional forecast for every
    # hypothetical margin later, without looking at the margin that will occur.
    model = Adjust(nominal)
    params = np.empty((len(d["x"]), 5))
    for _, ix, past in blocks(d["cut"], d["ready"]):
        for j in past:
            x = design(d["margin"][j], d["x"][j], scale)
            model.learn(x, d["total"][j] - d["mu"][j], params[j, 0])
        sd, beta = model.parameters()
        params[ix] = np.r_[sd, beta]
    return params


def issue(grid, p, mu, x, scale, params):
    sd, a, *beta = params
    shift = np.clip(a + design(grid.margins, x, scale) @ beta, -1, 1)
    return grid.normal(p, mu + sd * shift, sd)


def configuration(league):
    if league == "nba":
        return ScoreGrid(100, 400), 18.0, 13.0
    if league == "nfl":
        return ScoreGrid(100, 160), 14.0, 14.0
    raise ValueError("unsupported preset")


def weights(d, grid, scale, params):
    # Only need the expected histogram once a historical outcome is released.
    n = grid.side_bound + 1
    observed = np.zeros(n)
    expected = np.zeros(n)
    result = np.empty((len(params), n))
    for _, ix, past in blocks(d["cut"], d["ready"]):
        for j in past:
            pred = issue(grid, d["p"][j], d["mu"][j], d["x"][j], scale, params[j])
            expected += pred.pmf("home") + pred.pmf("away")
            h, a = d["home_score"][j], d["away_score"][j]
            observed[h] += 1
            observed[a] += 1
        result[ix] = np.clip((observed + 5) / (expected + 5), 1 / 3, 3)
    require(abs(expected.sum() - observed.sum()) < 1e-7, "missing score mass")
    return result


def fit(d):
    grid, nominal, scale = configuration(d["league"])
    t, m = d["total"], d["margin"]
    require(
        np.all(
            (t <= grid.total_bound)
            & (t >= np.abs(m))
            & (np.abs(m) <= grid.margin_bound)
            & (t == np.floor(t))
            & (m == np.floor(m))
            & ((t - m) % 2 == 0)
        ),
        "invalid scores",
    )
    data = dict(d, home_score=((t + m) / 2).astype(int), away_score=((t - m) / 2).astype(int))
    params = settings(data, nominal, scale)
    return params, weights(data, grid, scale, params)
