"""W531–540. Forecast both workloads and both success counts together."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.reconcile.transfer import windows
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye.copula import RankCopula
from statseye_lab.efficiency import workload_joint
from statseye_lab.rankgrid import observed_ranks

from .source import HERE, PANELS, ROOT, inputs

PLAN = "f3516db7e7194c7c4a3684433f4731f9b8a14e2b1826e97ac8b795889882a5b5"
NAMES = ("base", "attempts", "made", "miss", "joint", "alternative")
PAIRS = [
    ("mix", "base"),
    ("mix", "attempts"),
    ("joint", "attempts"),
    ("alternative", "attempts"),
    ("miss", "attempts"),
]


def failures(p):
    """Move mass from opportunities and successes to failures and successes."""
    n = p.shape[-1]
    j, k = np.tril_indices(n)
    out = np.zeros_like(p)
    out[:, j - k, k] = p[:, j, k]
    return out


def factors(p, curve, a, b):
    n = len(a)
    base = np.empty(n)
    out = {}
    for start in range(0, n, 256):
        ix = slice(start, start + 256)
        x, y = a[ix], b[ix]
        joint = workload_joint(p[ix], curve[ix])
        base[ix] = joint[np.arange(len(x)), x, y]
        miss = failures(joint)
        for name, table, r, s, bins in [
            ("attempts", joint, x, y, (6, 1)),
            ("made", joint.transpose(0, 2, 1), y, x, (6, 1)),
            ("miss", miss, x - y, y, (6, 1)),
            ("joint", joint, x, y, (3, 3)),
            ("alternative", miss, x - y, y, (3, 3)),
        ]:
            v = observed_ranks(table, r, s, bins=bins)
            if name not in out:
                out[name] = np.empty((n, v.shape[1]))
            out[name][ix] = v
    return out, -np.log(base)


def replay(left, right, week, ready):
    require((ready > week).all(), "feedback before forecast")
    models = {k: RankCopula(bins=left[k].shape[1]) for k in NAMES[1:]}
    ratios = np.ones((len(week), len(NAMES)))
    prior = np.zeros(len(NAMES))
    w = np.empty_like(ratios)
    last = -np.inf
    for t in np.unique(week):
        past = (last < ready) & (ready <= t)
        current = week == t
        prior += 0.25 * np.log(ratios[past]).sum(0)
        p = np.exp(prior - prior.max())
        w[current] = 0.95 * p / p.sum() + 0.05 / len(p)
        for j, (k, model) in enumerate(models.items(), 1):
            u, v = left[k], right[k]
            model.learn(u[past], v[past], 0.5)
            model.learn(v[past], u[past], 0.5)
            ratios[current, j] = ((u[current] @ model.density) * v[current]).sum(1)
        last = t
    require((ratios > 0).all(), "invalid likelihood")
    scores = {k: -np.log(ratios[:, j]) for j, k in enumerate(NAMES)}
    scores["mix"] = -np.log((w * ratios).sum(1))
    return scores, w


def trial(d, f, lag):
    prefix = "lag_" if lag else ""
    week = monday(d["cut"])
    ready = d["ready"] + lag
    sides = [
        factors(f[prefix + "a"][:, j], f[prefix + "curve"][:, j], d["a"][:, j], d["b"][:, j])
        for j in (0, 1)
    ]
    (u, a), (v, b) = sides
    loss, w = replay(u, v, week, ready)
    if not lag:
        pivot = np.median(week)
        altered = {
            k: np.where((ready > pivot)[:, None], np.eye(1, x.shape[1])[0], x) for k, x in u.items()
        }
        # Stored forecasts and realized likelihoods differ for pending rows.
        # Their unavailable likelihoods must not change any earlier weights.
        _, other = replay(altered, v, week, ready)
        np.testing.assert_array_equal(w[week <= pivot], other[week <= pivot])
        require((other != w).any(), "inert clock mutation")
    return {k: a + b + values for k, values in loss.items()}, w


def run(name, reference):
    d, f = inputs(name)
    normal, w = trial(d, f, 0)
    late, _ = trial(d, f, 172800)
    pools = windows(d) if name == "extra" else [("all", np.ones(len(d["a"]), bool), d)]
    results = {}
    for k, use, frame in pools:
        ref = reference[name]["samples"][k]["means"]
        means = {key: float(v[use].mean()) for key, v in normal.items()}
        np.testing.assert_allclose(
            means["attempts"] - means["base"], ref["checker"] - ref["separate"], atol=1e-11, rtol=0
        )
        tests = compare(frame, use, dict(normal=normal, delay=late), PAIRS, 50)
        results[k] = dict(
            n=int(use.sum()),
            means=means,
            tests=tests,
            mean_weights=dict(zip(NAMES, w[use].mean(0).tolist(), strict=True)),
        )
        print(
            name,
            k,
            round(means["mix"] - means["base"], 5),
            [t for t, v in tests.items() if v["passed"]],
            flush=True,
        )
    return results


if __name__ == "__main__":
    require(checksum(HERE / "four.md") == PLAN, "protocol drift")
    ref = json.loads((HERE / "grade.json").read_text())["results"]
    write(
        ROOT / "four.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "grade.json"),
            results={k: run(k, ref) for k in PANELS},
        ),
    )
