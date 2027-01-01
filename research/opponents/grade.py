"""W508–520. Joint workload, conversion and total count forecasts."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.pairs import grade
from research.reconcile.transfer import windows
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye.copula import RankCopula, ranks
from statseye_lab.efficiency import workload_joint
from statseye_lab.orderstats import couple, fit_strength, likelihood_ratios, order_laws

from .source import PANELS, PLAN, ROOT, inputs

PAIRS = [
    ("volume", "separate"),
    ("volume", "checker"),
    ("via", "base"),
    ("direct", "base"),
    ("via", "direct"),
    ("via_sum", "base_sum"),
    ("direct_sum", "base_sum"),
]


def weights(ratios, week, ready):
    require((ready > week).all(), "premature outcome")
    out = np.zeros(len(week))
    for t in np.unique(week):
        out[week == t] = fit_strength(ratios[ready <= t])
    return out


def checker(p, y, week, ready):
    portions = []
    for x, z in zip(p.transpose(1, 0, 2), y.T, strict=True):
        a = np.arange(len(x))
        prob = x[a, z]
        portions.append(ranks(x.cumsum(1)[a, z] - prob, prob))
    first, second = portions
    model = RankCopula()
    out = np.empty(len(week))
    last = -np.inf
    for t in np.unique(week):
        enter = (ready > last) & (ready <= t)
        model.learn(first[enter], second[enter], 0.5)
        model.learn(second[enter], first[enter], 0.5)
        ix = week == t
        out[ix] = ((first[ix] @ model.density) * second[ix]).sum(1)
        last = t
    return out


def convert(laws, rates):
    """Integrate over all possible attempts, even for the observed side."""
    width = laws.shape[-1]
    out = np.empty_like(laws)
    for i in range(0, len(laws), 256):
        ix = slice(i, i + 256)
        kernel = workload_joint(np.full_like(rates[ix], 1 / width), rates[ix]) * width
        out[ix] = laws[ix] @ kernel
    return out


def totals(p):
    n, a, b = p.shape
    keys = np.arange(a)[:, None] + np.arange(b)
    size = a + b - 1
    offsets = keys + np.arange(n)[:, None, None] * size
    return np.bincount(offsets.ravel(), weights=p.ravel(), minlength=n * size).reshape(n, size)


def scores(laws, target, strength, total=False):
    left, right = laws
    n = len(target)
    mass = np.empty(n)
    combined = np.empty(n)
    error = 0.0
    for i in range(0, n, 256):
        ix = slice(i, i + 256)
        table = couple(left[ix], right[ix], strength[ix])
        error = max(
            error,
            abs(table.sum(2) - left[ix].mean(1)).max(),
            abs(table.sum(1) - right[ix].mean(1)).max(),
        )
        a, b = target[ix].T
        mass[ix] = table[np.arange(len(a)), a, b]
        if total:
            combined[ix] = score(totals(table), a + b)["rps"]
    require(error < 1e-10 and (mass > 0).all(), "invalid joint")
    return -np.log(mass), combined if total else None, error


def trial(d, f, lag):
    pre = "lag_" if lag else ""
    p = f[pre + "a"]
    week = monday(d["cut"])
    ready = d["ready"] + lag
    a, b = d["a"], d["b"]
    volume = [order_laws(x) for x in p.transpose(1, 0, 2)]
    for laws, x in zip(volume, p.transpose(1, 0, 2), strict=True):
        np.testing.assert_allclose(laws.mean(1), x, atol=1e-11, rtol=0)
    via = [
        convert(laws, r)
        for laws, r in zip(volume, f[pre + "curve"].transpose(1, 0, 2), strict=True)
    ]
    direct = [order_laws(x.mean(1)) for x in via]
    coef = {}
    for k, laws, y in (("volume", volume, a), ("direct", direct, b)):
        ratios = likelihood_ratios(*laws, *y.T)
        w = coef[k] = weights(ratios, week, ready)
        if not lag:
            pivot = np.median(week)
            alt = ratios.copy()
            alt[ready > pivot] = [0.01, 3.0]
            new = weights(alt, week, ready)
            np.testing.assert_array_equal(w[week <= pivot], new[week <= pivot])
            require((w != new).any(), "inactive audit")
    none = np.zeros(len(a))
    losses = {}
    maximum = 0.0
    for k, laws, y, w, add in (
        ("separate", volume, a, none, False),
        ("volume", volume, a, coef["volume"], False),
        ("base", via, b, none, True),
        ("via", via, b, coef["volume"], True),
        ("direct", direct, b, coef["direct"], True),
    ):
        ll, rps, err = scores(laws, y, w, add)
        losses[k] = ll
        maximum = max(maximum, err)
        if add:
            losses[k + "_sum"] = rps
    losses["checker"] = losses["separate"] - np.log(checker(p, a, week, ready))
    return losses, coef, maximum


def summary(d, use, normal, late, coef):
    tests = compare(d, use, dict(normal=normal, delay=late), PAIRS, 70)
    means = {k: float(x[use].mean()) for k, x in normal.items()}
    out = dict(
        n=int(use.sum()),
        events=len(set(d["event"][use])),
        means=means,
        strength={k: float(x[use].mean()) for k, x in coef.items()},
        tests=tests,
    )
    print(out["n"], out["strength"], [k for k, v in tests.items() if v["passed"]], flush=True)
    return out


def run(name):
    print(name, flush=True)
    d, f = inputs(name)
    normal, coef, e = trial(d, f, 0)
    late, _, err = trial(d, f, 172800)
    pools = windows(d) if name == "extra" else [("all", np.ones(len(d["event"]), bool), d)]
    return dict(
        unpaired=d["unpaired"],
        max_error=max(e, err),
        samples={k: summary(frame, use, normal, late, coef) for k, use, frame in pools},
    )


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    write(
        ROOT / "grade.json",
        dict(
            plan=PLAN,
            source=checksum(grade.INPUT / "source.json"),
            extra=checksum(grade.HERE / "extra.json"),
            results={name: run(name) for name in PANELS},
        ),
    )
