"""W209. Test role forecasts at historical quotes with delayed feedback and fills."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conditional.adaptive import adaptive
from research.dynamic.transfer import probability
from research.lateprops.execution import simulate
from research.lateprops.grade import paired, summarize
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.redistribution.score import combine

from .data import HERE, ROOT, load
from .score import MAIN


def attach(tab, d, w4, models, names=MAIN):
    key = dict(zip(zip(d["event"], d["pid"], strict=True), range(len(d["pid"])), strict=True))
    require(len(key) == len(d["pid"]), "duplicate player candidate")
    idx = np.array([key.get(pair, -1) for pair in zip(tab["event"], tab["pid"], strict=True)])
    mask = idx >= 0
    np.testing.assert_array_equal(mask, tab["known"])
    rows = idx[mask]
    np.testing.assert_array_equal(tab["t30"][mask], d["cut"][rows])
    a, positions, means = combine(d, dict(W4=w4, **{k: models[k] for k in names}))
    for k in names:
        x = np.full(len(idx), np.nan)
        x[mask] = probability(
            a, means[k], 2027, positions[rows], tab["stat"][mask], tab["strike"][mask]
        )
        tab["model_" + k] = x
    np.testing.assert_array_equal(tab["model_W166"], tab["late"])


def evaluate(d, bars, h, names=MAIN, revision="full"):
    q = d["midpoint"]
    raw = {k: d["model_" + k] for k in names}
    conditional = {k: (v - d["actual"]) ** 2 for k, v in dict(midpoint=q, **raw).items()}
    conditional_pairs = [(k, "midpoint") for k in names] + [(k, "W166") for k in names[1:]]
    payout = {}
    audit = {}
    pivot = np.median(np.unique(d["cut"]))
    early = d["cut"] <= pivot
    corrupt = dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"]))
    for k, x in raw.items():
        # A missing roster abstains at midpoint across every strategy.
        driver = dict(normal_all=x)
        p, w = adaptive(d, driver)
        late, _ = adaptive(d, driver, lag=48 * 3600)
        altered, _ = adaptive(corrupt, driver)
        np.testing.assert_array_equal(p[early], altered[early])
        changed = int((p != altered).sum())
        require(changed > 0, "inactive settlement test")
        payout[k] = p
        audit[k] = dict(
            mean_weight=w.mean(),
            early=int(early.sum()),
            changed=changed,
            delayed_mse=((late - d["paid"]) ** 2).mean(),
        )
    gap = np.nan_to_num(raw[revision] - raw["W166"])
    payout["revision"] = np.clip(q + np.clip(gap, -0.08, 0.08), 0, 1)
    errors = {k: (v - d["paid"]) ** 2 for k, v in dict(midpoint=q, **payout).items()}
    tests = paired(d, errors, [*conditional_pairs, ("revision", "midpoint")])
    execution = simulate(d, execution_data(d, bars, h), payout, tests, audit=h == 14)
    return dict(
        n=len(q),
        played=int(d["played"].sum()),
        conditional=summarize(d, conditional),
        conditional_tests=paired(d, conditional, conditional_pairs),
        payout=summarize(d, errors),
        tests=tests,
        audit=audit,
        execution=execution,
    )


def run():
    tab, a, bars = inputs()
    attach(tab, *load())
    reports = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        prior, _ = decision(a, tab, bars[:, : 31 - h], h)
        for k in d:
            np.testing.assert_array_equal(d[k], prior[k])
        require((d["cut"] >= d["t30"] + 900).all(), "unavailable update")
        r = reports[str(h)] = evaluate(d, bars, h)
        print(h, r["payout"]["all"]["mse"], r["execution"]["passed"], flush=True)
    passed = {
        k: all(row["execution"]["passed"][k] for row in reports.values())
        for k in (*MAIN, "revision")
    }
    write(
        ROOT / "market.json", dict(fit=checksum(HERE / "fit.json"), passed=passed, results=reports)
    )


if __name__ == "__main__":
    run()
