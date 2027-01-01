"""W256–257. Stress-test the sparse-history failure on all partitions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.crossclock.totals import features
from research.lateprops.grade import paired
from research.walkforward.clock import monday
from statseye_lab.support import FeatureRange

from .evaluate import later
from .walk import FREEZE, HERE, ROOT, Fit, history, panels, predict

METHODS = ("constant", "clip")
REFS = ("all", "carry", "local", "all_control")


def guarded(a, model, ix, support):
    p = predict(a, model, ix)
    raw = a["linked"][ix]
    result = {k: p[k] for k in REFS}
    counts = {}
    short = {k: a[k][ix] for k in ("base", "own", "time")}
    for k in METHODS:
        x = support.transform(raw, mode=k)
        changed = (x != raw).any(axis=1)
        counts[k] = int(changed.sum())
        result[k] = predict(dict(short, linked=x), model, slice(None))["all"]
        np.testing.assert_allclose(result[k][~changed], p["all"][~changed], atol=1e-12, rtol=0)
    return result, counts


def trial(table, s, b, first, bucket):
    a = table[s]
    week = monday(a["time"])
    p = {k: np.full_like(a["base"], np.nan) for k in (*METHODS, *REFS)}
    state = Fit(table, s, bucket)
    support = None
    counts = {k: 0 for k in METHODS}
    available = np.isfinite(a["future"][:, 0])
    if bucket is not None:
        available &= a["bucket"] == bucket
    for t in [*np.unique(week[week >= first + 14 * 86400]), FREEZE]:
        new = available & (a["release"] <= t) & (a["release"] > state.previous)
        if new.any():
            extra = FeatureRange.fit(a["linked"][new])
            support = extra if support is None else support.merge(extra)
        state.advance(table, t)
        require(
            support == FeatureRange.fit(a["linked"][available & (a["release"] <= t)]),
            "support drift",
        )
        if t == FREEZE:
            late = guarded(b, state.export(), slice(None), support)
        else:
            ix = week == t
            v, c = guarded(a, state.export(), ix, support)
            for k, x in v.items():
                p[k][ix] = x
            for k in counts:
                counts[k] += c[k]
    return (p, counts), late


def summarize(a, runs, late, ref):
    ok = np.isfinite(runs[0][0]["carry"]) & np.isfinite(a["future"][:, 0])
    frame = dict(event=a["game"][ok], cut=a["time"][ok])
    _, ix, n = np.unique(frame["event"], return_inverse=True, return_counts=True)
    means = {}
    partitions = {}
    for k in (*METHODS, *REFS):
        v = np.stack([((p[k][ok] - a["future"][ok, 0]) * 100) ** 2 for p, _ in runs])
        means[k] = v.mean(axis=0)
        partitions[k] = v.mean(axis=1)
        if k in REFS:
            np.testing.assert_allclose(means[k].mean(), ref["mse"][k], rtol=0, atol=1e-11)
    tests = paired(frame, means, [(k, r) for k in METHODS for r in REFS])
    if late:
        for t in tests.values():
            t.pop("week")
    return dict(
        n=int(ok.sum()),
        games=len(n),
        issued=int(np.isfinite(runs[0][0]["carry"]).sum()),
        changed={k: [c[k] for _, c in runs] for k in METHODS},
        mse={k: v.mean() for k, v in means.items()},
        game_mean={k: (np.bincount(ix, weights=v) / n).mean() for k, v in means.items()},
        partitions={k: v.tolist() for k, v in partitions.items()},
        worst={k: v.max() for k, v in partitions.items()},
        wins={k: int((partitions[k] < partitions["local"]).sum()) for k in METHODS},
        tests=tests,
    )


def run():
    early, late = history(), later()
    ref = json.loads((HERE / "sensitivity.json").read_text())["results"]
    full = json.loads((HERE / "evaluate.json").read_text())
    first = max(d["cut"].min() + 1800 for d in early.values())
    results = {}
    for delay in (0, 1):
        table = panels(early, delay)
        for s, a in table.items():
            b = features(late[s], delay)
            for tag, keys in (("full", [None]), ("limited", range(10))):
                name = f"{delay}_{s}_{tag}"
                batches = [trial(table, s, b, first, bucket) for bucket in keys]
                results[name] = {}
                for j, (time, tab) in enumerate((("earlier", a), ("later", b))):
                    previous = ref[name][time] if tag == "limited" else full[time][name]["all"]
                    results[name][time] = summarize(tab, [v[j] for v in batches], bool(j), previous)
                print(name, results[name]["earlier"]["wins"], flush=True)
    write(
        ROOT / "support.json",
        dict(
            plan=checksum(HERE / "support.md"),
            source=checksum(HERE / "sensitivity.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
