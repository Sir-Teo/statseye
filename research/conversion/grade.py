"""W392–396. Paired probabilities and conditional and marginal performance."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.linked.data import compare
from research.workload.calendar import sample
from statseye.conversion import conversion_joint
from statseye.counts import balanced_subset
from statseye.remainder import _shift

from .data import HERE, PANELS, ROOT, load

ARMS = ("primary", "pooled", "beta", "ratio", "mix")
PAIRS = [(k, ref) for k in ARMS for ref in ("independent", "balanced")] + [
    ("balanced", "independent")
]


def balanced(a, b, *, weighted=False):
    """Batched balanced_subset, units=1, reserve=.001."""
    out = np.zeros((*a.shape, a.shape[1]))
    remaining = a.copy()
    cap = 0.999 * a[:, ::-1].cumsum(1)[:, ::-1]
    target = b[:, ::-1].cumsum(1)[:, ::-1]
    above = np.zeros(len(a))
    for j in range(a.shape[1] - 1, 0, -1):
        eligible = remaining[:, j:]
        avail = eligible.sum(1)
        desired = np.minimum(cap[:, j], target[:, j]) - above
        weight = np.divide(np.clip(desired, 0, avail), avail, out=np.zeros(len(a)), where=avail > 0)
        chosen = eligible * weight[:, None]
        if weighted:
            use = (weight > 0) & (weight < 1)
            row = eligible[use]
            amount = np.minimum(desired[use], avail[use])
            w = 1.0 + np.arange(j, a.shape[1])
            odds = (amount / (avail[use] - amount)) / w[-1]
            for _ in range(16):
                v = odds[:, None] * w
                inv = 1 / (1 + v)
                take = row * (v * inv)
                gap = amount - take.sum(1)
                if (abs(gap) <= 1e-13 * amount).all():
                    break
                odds += gap / ((row * w * inv * inv).sum(1))
            require((abs(gap) <= 1e-11 * amount).all(), "allocation did not converge")
            chosen[use] = np.minimum(take, row)
        out[:, j:, j] = chosen
        eligible -= chosen
        above += chosen.sum(1)
    out[:, :, 0] = remaining
    return out


def candidates(a, b, primary, pooled):
    grid = np.arange(a.shape[1])
    r = np.clip((b @ grid) / (a @ grid), 0.01, 0.99)
    control = balanced(a, b)
    np.testing.assert_allclose(control[0], balanced_subset(a[0], b[0]), rtol=0, atol=1e-12)
    direct = conversion_joint(a, primary)
    yield "independent", a[:, :, None] * b[:, None, :]
    yield "balanced", control
    yield "primary", direct
    yield "pooled", conversion_joint(a, pooled)
    yield "beta", conversion_joint(a, primary, concentration=40)
    yield "ratio", conversion_joint(a, r)
    yield "mix", 0.5 * (direct + control)


def grade(d, p, role=None, build=candidates):
    losses = defaultdict(lambda: defaultdict(list))
    a, b = d["a"], d["b"]
    bad = []
    for start in range(0, len(a), 256):
        ix = slice(start, start + 256)
        q = {k: v[ix] for k, v in p.items()}
        rows = np.arange(len(a[ix]))
        for k, joint in build(**q):
            np.testing.assert_allclose(joint.sum(2), q["a"], rtol=0, atol=1e-11)
            require((joint >= 0).all(), "negative mass")
            if k == "independent":
                bad.append(np.triu(joint, k=1).sum((1, 2)))
            else:
                require(not np.triu(joint, k=1).any(), "impossible success")
            actual = joint[rows, a[ix], b[ix]]
            require((actual > 0).all(), "unsupported observation")
            conditional = joint[rows, a[ix]] / q["a"][rows, a[ix], None]
            marginal = joint.sum(1)
            scores = score(marginal, b[ix])
            for name, v in dict(
                joint=-np.log(actual), conditional=score(conditional, b[ix])["rps"], **scores
            ).items():
                losses[name][k].append(v)
            if role is not None:
                # Retain the official support and allow for downward scorer changes.
                final = _shift(marginal, d["observed"][ix], 0, role.shape[1])
                final = (1 - 1e-6) * final + 1e-6 / role.shape[1]
                for metric, v in score(final, d["official"][ix]).items():
                    losses["official_" + metric][k].append(v)
    out = {name: {k: np.concatenate(v) for k, v in group.items()} for name, group in losses.items()}
    if role is not None:
        for metric, v in score(role, d["official"]).items():
            out["official_" + metric]["role"] = v
    return out, float(np.concatenate(bad).mean()) if bad else None


def differences(d, vals, lag, early, pairs):
    frame = {k: d[k] for k in ("event", "cut")}
    arms = {k + "_vs_" + ref: (vals[ref], vals[k]) for k, ref in pairs}
    tests = compare(frame, arms)
    for k, ref in pairs:
        r = tests[k + "_vs_" + ref]
        gap = vals[k] - vals[ref]
        r.update(
            early=float(gap[early].mean()),
            late=float(gap[~early].mean()),
            delay=float((lag[k] - lag[ref]).mean()),
        )
        r["passed"] = bool(
            max(
                r["early"],
                r["late"],
                r["delay"],
                r["week"]["interval"][1],
                r["game"]["interval"][1],
            )
            < 0
        )
    return dict(means={k: float(v.mean()) for k, v in vals.items()}, tests=tests)


def evaluate(name, loader=load, fit_file="fit.json", data_file="data.json"):
    raw, _ = loader(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    path = ROOT / (name + "-fit.npz")
    ref = json.loads((HERE / fit_file).read_text())
    require(
        ref["source"] == checksum(HERE / data_file) and ref[name]["file"] == checksum(path),
        "different forecasts",
    )
    role = None
    if name in PANELS[:2]:
        tab, reader = sample(name)
        np.testing.assert_array_equal(d["index"], tab["index"])
        role = reader(tab, "fg3m")["role"]
    with np.load(path) as f:
        early = f["early"]

        def replay(prefix):
            return grade(d, {k: f[prefix + k] for k in ("a", "b", "primary", "pooled")}, role)

        base, bad = replay("")
        lag, delayed_bad = replay("lag_")
    results = {}
    for m, v in base.items():
        pairs = (
            PAIRS
            if not m.startswith("official")
            else [(k, "role") for k in (*ARMS, "independent", "balanced")]
        )
        results[m] = differences(d, v, lag[m], early, pairs)
        key = "primary_vs_" + ("role" if m.startswith("official") else "balanced")
        t = results[m]["tests"][key]
        print(name, m, round(t["base"], 6), round(t["model"], 6), t["passed"], flush=True)
    return dict(impossible=bad, delayed_impossible=delayed_bad, results=results)


def run():
    report = {k: evaluate(k) for k in PANELS}
    passes = {}
    for k in ARMS:
        passes[k] = {}
        for key, metrics in (("joint", ["joint"]), ("marginal", ["rps", "exact"])):
            passes[k][key] = all(
                panel["results"][m]["tests"][k + "_vs_" + ref]["passed"]
                for panel in report.values()
                for m in metrics
                for ref in ("independent", "balanced")
            )
    print(passes)
    write(
        ROOT / "grade.json", dict(source=checksum(HERE / "fit.json"), panels=report, passed=passes)
    )


if __name__ == "__main__":
    run()
