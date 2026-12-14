"""Weekly player ratings and expanding, release-gated team residuals."""

from collections import defaultdict, deque

import numpy as np
from scipy.sparse.linalg import cg

from research.arena.data import require
from research.walkforward.clock import Ridge, blocks, monday
from research.walkforward.longrun import lagged, predict

DAY = 86400


def anchor(g, f):
    x = np.column_stack((g["gx"], g["bonus"], g["strength"][:, 1:]))
    t = g["cut"]
    error = g["spread"] - f["spread_ridge"]
    valid = np.isfinite(error)
    h = lagged(
        np.column_stack((g["home"], g["away"])),
        t,
        np.where(valid, g["release"], np.inf),
        np.where(valid, error, 0)[:, None],
    )
    y, last = predict(np.column_stack((x, h)), g["spread"][:, None], t, g["release"])
    require((last <= t).all(), "late anchor")
    return y[:, 0]


class Ratings:
    def __init__(self, n, ridge):
        self.gram = np.zeros((n, n))
        self.rhs = np.zeros(n)
        self.ridge = ridge
        self.beta = np.zeros(n)
        self.last = None

    def update(self, week, rows, history, release):
        if self.last is not None:
            decay = 0.5 ** ((week - self.last) / (365 * DAY))
            self.gram *= decay
            self.rhs *= decay
        self.last = week
        for i in rows:
            require(release[i] <= week, "late rating")
            if i not in history:
                continue
            ids, gram, rhs = history[i]
            weight = 0.5 ** ((week - release[i]) / (365 * DAY))
            self.gram[np.ix_(ids, ids)] += weight * gram
            self.rhs[ids] += weight * rhs
        # Explicit L2 prior, with no decay applied to the penalty.
        system = self.gram.copy()
        system.flat[:: len(self.beta) + 1] += self.ridge
        self.beta, info = cg(system, self.rhs, x0=self.beta, rtol=1e-10)
        require(info == 0 and np.isfinite(self.beta).all(), "player fit failed")


def rotation(projected, teams, history):
    if projected is None or min(len(history[k]) for k in teams) < 5:
        return None
    players, w = projected
    ids = np.unique(np.concatenate([players] + [ids for k in teams for ids, _ in history[k]]))
    current = np.zeros((len(ids), 2))
    current[np.searchsorted(ids, players)] = w
    previous = np.zeros(len(ids))
    for team, sign in zip(teams, (1, -1), strict=True):
        for p, weights in history[team]:
            previous[np.searchsorted(ids, p)] += sign * np.asarray(weights) / len(history[team])
    return ids, current, current - previous[:, None]


def features(g, base, projected, boxes, overlaps, n, delay):
    cut = g["cut"]
    ready = g["ready"] + delay
    release = g["release"] + delay
    history = defaultdict(lambda: deque(maxlen=10))
    impact, price = Ratings(n, 40), Ratings(n, 4)
    # Prior forecast designs are frozen at their prediction time, before labels arrive.
    prices = {}
    x = np.full((len(cut), 5), np.nan)
    week = monday(cut)
    weekly = iter(zip(blocks(week, ready), blocks(week, release), strict=True))
    for t, rows, available in blocks(cut, ready):
        for i in available:
            for team, p, w in boxes.get(i, ()):
                history[team].append((p, w))
        if impact.last != monday(t):
            (start, _, scores), (when, _, lines) = next(weekly)
            require(start == when == monday(t), "misaligned week")
            impact.update(start, scores, overlaps, ready)
            observations = {}
            for i in lines:
                if i in prices:
                    ids, v = prices.pop(i)
                    observations[i] = (ids, np.outer(v, v), v * (g["spread"][i] - base[i]))
            price.update(start, lines, observations, release)
        for i in rows:
            result = rotation(projected.get(i), (g["home"][i], g["away"][i]), history)
            if result is None:
                continue
            ids, w, change = result
            beta = impact.beta[ids]
            x[i] = [*(beta @ w), *(beta @ change), price.beta[ids] @ change[:, 1]]
            prices[i] = (ids, change[:, 1])
    return x


def correct(cut, release, x, target, base, minimum=500):
    usable = np.isfinite(x).all(1) & np.isfinite(base)
    model = Ridge(x.shape[1], 1, lam=200)
    out = base.copy()
    for _, rows, train in blocks(cut, np.where(usable, release, np.inf)):
        if len(train):
            model.add(x[train], (target[train] - base[train])[:, None])
        if model.n >= minimum:
            ix = rows[usable[rows]]
            if len(ix):
                out[ix] += model.predict(x[ix])[:, 0]
    return out


def forecast(g, f, projected, boxes, overlaps, n, delay=0):
    base = anchor(g, f)
    x = features(g, base, projected, boxes, overlaps, n, delay)
    out = dict(lagged=base, W2=f["combined"])
    for name, cols in (("simple", [0, 2]), ("impact", [1, 3]), ("full", [1, 3, 4])):
        out[name] = correct(g["cut"], g["release"] + delay, x[:, cols], g["spread"], base)
    out["sports"] = correct(g["cut"], g["ready"] + delay, x[:, [1, 3]], g["margin"], f["combined"])
    return out, x
