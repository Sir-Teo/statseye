"""W547–553. Break counts, transfer between tours and winner pricing."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.stages.paired import compare
from research.walkforward.clock import monday
from statseye.copula import RankCopula, ranks
from statseye_lab.orderstats import couple, likelihood_ratios, order_laws, superiority
from statseye_lab.rankgrid import rank_mass

from . import winner
from .grade import convert, totals, weights
from .source import HERE, ROOT, inputs

PLAN = "951c5fe2c9f1eebdab45da51055b646c33f0c17d6ca6c0afd4ab97e9415fe851"
COUNTS = [
    (k + m, ref + m)
    for k, ref in (("own", "base"), ("own", "via"), ("other", "base"))
    for m in ("_log", "_total", "_diff")
]
PRICE = [("own_" + m, k + "_" + m) for k in ("opening", "via") for m in ("brier", "log")]


def prepare(name, lag):
    d, f = inputs(name)
    data = winner.join(name, d)
    pre = "lag_" if lag else ""
    week = monday(d["cut"])
    ready = d["ready"] + lag
    workloads = [order_laws(p) for p in f[pre + "a"].transpose(1, 0, 2)]
    w = weights(likelihood_ratios(*workloads, *d["a"].T), week, ready)
    breaks = [
        convert(law, 1 - r)
        for law, r in zip(workloads, f[pre + "curve"].transpose(1, 0, 2), strict=True)
    ]
    target = d["a"] - d["b"]
    marginal = [law.mean(1) for law in breaks]
    raw = []
    for p, y in zip(marginal, target.T, strict=True):
        i = np.arange(len(p))
        span = p[i, y]
        raw.append(ranks(np.maximum(0, p.cumsum(1)[i, y] - span), span))
    return dict(
        data=data,
        week=week,
        ready=ready,
        w=w,
        exposure=-superiority(*workloads, w),
        laws=breaks,
        target=target,
        marginal=marginal,
        raw=raw,
    )


def densities(src, week):
    left, right = src["raw"]
    model = RankCopula()
    last = -np.inf
    out = np.empty((len(week), 6, 6))
    for t in np.unique(week):
        ix = (src["ready"] > last) & (src["ready"] <= t)
        model.learn(left[ix], right[ix], 0.5)
        model.learn(right[ix], left[ix], 0.5)
        out[week == t] = model.density
        last = t
    np.testing.assert_allclose(out, out.transpose(0, 2, 1), atol=1e-10, rtol=0)
    return out


def audit(q, other):
    week = q["week"]
    n = len(week)
    density = {"own": densities(q, week), "other": densities(other, week)}
    scores = {k: np.empty(n) for k in {k for pair in COUNTS for k in pair}}
    adv = {k: np.empty(n) for k in ("own", "via")}
    for start in range(0, n, 128):
        ix = slice(start, start + 128)
        x, y = q["target"][ix].T
        a, b = [v[ix] for v in q["marginal"]]
        pa, pb = [
            np.stack([rank_mass(row[:, None], bins=(6, 1))[:, 0] for row in v]) for v in (a, b)
        ]
        laws = dict(
            base=a[:, :, None] * b[:, None, :], via=couple(*(v[ix] for v in q["laws"]), q["w"][ix])
        )
        for k, v in density.items():
            laws[k] = pa @ v[ix] @ pb.transpose(0, 2, 1)
        for k, p in laws.items():
            np.testing.assert_allclose(p.sum(2), a, atol=1e-10, rtol=0)
            np.testing.assert_allclose(p.sum(1), b, atol=1e-10, rtol=0)
            scores[k + "_log"][ix] = -np.log(p[np.arange(len(x)), x, y])
            scores[k + "_total"][ix] = score(totals(p), x + y)["rps"]
            scores[k + "_diff"][ix] = score(totals(p[:, :, ::-1]), x - y + b.shape[1] - 1)["rps"]
            if k in adv:
                adv[k][ix] = (np.triu(p, 1) - np.tril(p, -1)).sum((1, 2))
    d = q["data"]
    use = np.isfinite(d["opening"]).all(1)
    x = {k: np.column_stack([q["exposure"], v])[use] for k, v in adv.items()}
    pred = winner.forecast(
        d["opening"][use],
        d["y"][use],
        dict(coupled=x["own"], independent=x["via"]),
        week[use],
        q["ready"][use],
    )
    prices = {}
    for k, j in (
        ("opening", "opening"),
        ("via", "independent"),
        ("own", "coupled"),
        ("counts", "counts"),
    ):
        for metric, v in winner.losses(d["y"][use], pred[j]).items():
            values = prices[k + "_" + metric] = np.full(n, np.nan)
            values[use] = v
    return scores, prices, use


def analyze(name, normal, delay):
    d = normal[name]["data"]
    other = "atp" if name == "wta" else "wta"
    scores, prices, use = audit(normal[name], normal[other])
    late, delayed, mask = audit(delay[name], delay[other])
    np.testing.assert_array_equal(use, mask)
    four = json.loads((HERE / "four.json").read_text())["results"][name]["all"]["means"]
    first = json.loads((HERE / "winner.json").read_text())["results"][name]["samples"]["all"][
        "all"
    ]["scores"]
    np.testing.assert_allclose(
        (scores["own_log"] - scores["base_log"]).mean(),
        four["miss"] - four["base"],
        rtol=0,
        atol=1e-11,
    )
    for m in ("log", "brier"):
        np.testing.assert_allclose(
            prices["via_" + m][use].mean(), first["coupled_" + m], atol=1e-12, rtol=0
        )
    tests = compare(d, np.ones(len(use), bool), dict(normal=scores, delay=late), COUNTS, 26)
    winner_tests = compare(d, use, dict(normal=prices, delay=delayed), PRICE, 26)
    tests.update({"winner_" + k: v for k, v in winner_tests.items()})
    require(len(tests) == 13, "missing contrast")
    balance = use & (d["opening"][:, 1] >= 0.4) & (d["opening"][:, 1] <= 0.6)
    print(name, [k for k, v in tests.items() if v["passed"]], flush=True)
    return dict(
        n=len(use),
        priced=int(use.sum()),
        balanced_n=int(balance.sum()),
        scores={k: v.mean() for k, v in scores.items()},
        prices={k: v[use].mean() for k, v in prices.items()},
        balanced={k: v[balance].mean() for k, v in prices.items()},
        tests=tests,
    )


def run():
    require(checksum(HERE / "breaks.md") == PLAN, "plan drift")
    tours = ("atp", "wta")
    normal, delay = [{name: prepare(name, lag) for name in tours} for lag in (0, 172800)]
    write(
        ROOT / "breaks.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "four.json"),
            results={k: analyze(k, normal, delay) for k in tours},
        ),
    )


if __name__ == "__main__":
    run()
