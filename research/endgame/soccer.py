"""W308. Transfer a joint transition to soccer and control for venue and team quality."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.teamplay.transfer import GRID, PIN, fixtures, forecast
from research.walkforward.clock import blocks
from statseye.finish import Finish

from .data import HERE, ROOT

DESIGN = "c4753f3ed94bc19e077370cc42832bc540d5423449b45892d37d974f824ee246"
PAIRS = [("lead", "history"), ("lead", "poisson"), ("adjusted", "poisson"), ("adjusted", "pooled")]


def poisson_table(mu):
    rates = np.asarray(mu)
    require(np.isfinite(rates).all() and (rates > 0).all(), "bad team rates")
    x = np.ones((*rates.shape, len(GRID)))
    x[:, :, 1:] = np.cumprod(rates[:, :, None] / GRID[1:], axis=2)
    x /= x.sum(2, keepdims=True)
    return x[:, 0, :, None] * x[:, 1, None, :]


def predictions(d, delay):
    use = d["season"] >= "2324"
    prior = forecast(d, delay)[:, :, 1]
    count = use.sum()
    out = {
        k: np.empty((count, len(GRID), len(GRID)))
        for k in ("history", "lead", "pooled", "adjusted")
    }
    out["poisson"] = poisson_table(prior[use])
    order = np.cumsum(use) - 1
    lead = d["goals"][:, 0, 0] - d["goals"][:, 1, 0]
    group = np.clip(lead, -3, 3) + 3
    y = d["goals"][:, :, 1]
    for league in np.unique(d["league"]):
        idx = np.flatnonzero(d["league"] == league)
        day = d["day"][idx]
        emp = Finish(20, 3, prior=100, reflect=False)
        actual = np.zeros((7, 2))
        expected = np.zeros((7, 2))
        for t, now, past in blocks(day, day + delay):
            if len(past):
                prev = idx[past]
                require((d["day"][prev] + delay <= t).all(), "late scoring inputs")
                emp.update(lead[prev], *y[prev].T)
                np.add.at(actual, group[prev], y[prev])
                np.add.at(expected, group[prev], prior[prev])
            ix = idx[now]
            ix = ix[use[ix]]
            if not len(ix):
                continue
            v = order[ix]
            out["history"][v] = emp.joint(lead[ix], conditional=False)
            out["lead"][v] = emp.joint(lead[ix])
            out["adjusted"][v] = poisson_table(
                prior[ix] * (100 + actual[group[ix]]) / (100 + expected[group[ix]])
            )
            out["pooled"][v] = poisson_table(
                prior[ix] * (100 + actual.sum(0)) / (100 + expected.sum(0))
            )
    for p in out.values():
        np.testing.assert_allclose(p.sum((1, 2)), 1, atol=1e-12)
        require((p > 0).all(), "invalid table")
    return out


def scores(goals, prob):
    h, a = goals[:, :, 1].T
    first = goals[:, 0, 0] - goals[:, 1, 0]
    sign = np.sign(first + h - a)
    margin = GRID[:, None] - GRID[None, :]
    win = (prob * (np.sign(margin + first[:, None, None]) == sign[:, None, None])).sum((1, 2))
    total = GRID[:, None] + GRID[None, :]
    idx = total + 41 * np.arange(len(goals))[:, None, None]
    pmf = np.bincount(idx.ravel(), weights=prob.ravel(), minlength=41 * len(goals)).reshape(-1, 41)
    rps = ((pmf.cumsum(1) - (np.arange(41) >= (a + h)[:, None])) ** 2).sum(1)
    return dict(exact=-np.log(prob[np.arange(len(h)), h, a]), result=-np.log(win), total=rps)


def run():
    require(checksum(HERE / "soccer.md") == DESIGN, "changed plan")
    d, missing = fixtures()
    use = d["season"] >= "2324"
    panel = {k: v[use] for k, v in d.items()}
    require(len(panel["event"]) == 5255, "calendar drift")
    frame = dict(cut=panel["day"] * 86400, event=panel["event"])
    pivot = int(np.median(panel["day"]))
    early = panel["day"] <= pivot
    results = {}
    for delay in (2, 4):
        pred = predictions(d, delay)
        # Keep every halftime input fixed. Only unreleased second halves change.
        fake = d["goals"].copy()
        late = d["day"] + delay > pivot
        fake[late, :, 1] = (fake[late, :, 1] + 1) % 4
        other = predictions(dict(d, goals=fake), delay)
        loss = {}
        for k, p in pred.items():
            np.testing.assert_array_equal(p[early], other[k][early])
            require((p != other[k]).any(), "mutation inactive")
            loss[k] = scores(panel["goals"], p)
        del other, pred
        results[str(delay)] = {}
        for metric in ("exact", "result", "total"):
            v = {k: z[metric] for k, z in loss.items()}
            breakdown = {}
            for key in ("league", "season"):
                by = panel[key]
                breakdown[key] = {
                    str(g): {k: value[by == g].mean() for k, value in v.items()}
                    for g in np.unique(by)
                }
            tests = paired(frame, v, PAIRS)
            passed = {
                k: all(
                    tests[a + "_vs_" + b][unit]["interval"][1] < 0
                    and all(x[a] < x[b] for x in breakdown["league"].values())
                    for a, b in PAIRS
                    if k == a
                    for unit in ("week", "game")
                )
                for k in ("lead", "adjusted")
            }
            means = {k: s.mean() for k, s in v.items()}
            print(delay, metric, means, passed, flush=True)
            results[str(delay)][metric] = dict(means=means, tests=tests, passed=passed, **breakdown)
    write(
        ROOT / "soccer.json",
        dict(
            design=DESIGN,
            source=checksum(PIN),
            games=int(use.sum()),
            missing=missing,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
