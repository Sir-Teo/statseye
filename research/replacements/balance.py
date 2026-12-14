"""W287. Preserve player marginals and learn pairing on the allowed support."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.memory.data import load
from research.memory.personal import saved
from statseye.evidence import match_partitions

from .data import HERE, ROOT
from .opening import predict, raw, sample

PLAN = "908117f38650ac96aaed0de34be7ea7834da00ac9bee130a2d7ba83b4d99b96e"


def project(history, links, i, j):
    target = [(k, np.bincount(k, weights=history)) for k in (i, j)]
    require((history > 0).all() and (links > 0).all(), "invalid pair support")
    return match_partitions(links, target, tolerance=1e-12, max_iter=2000)


def rebalance(s, forecasts):
    result = forecasts["links"].copy()
    max_error = 0.0
    n0 = left = 0
    for year, n in zip(s["year"], s["sizes"], strict=True):
        right = left + n * n - n + 1
        if year >= 2025:
            rows = slice(left, right)
            i, j = s["left"][rows] - n0, s["right"][rows] - n0
            prior = np.exp(forecasts["history"][rows])
            p = project(prior, np.exp(forecasts["links"][rows]), i, j)
            result[rows] = np.log(p)
            for k in (i, j):
                max_error = max(max_error, float(np.max(abs(np.bincount(k, weights=p - prior)))))
        left = right
        n0 += n
    require(max_error < 1.01e-12, "marginal drift")
    return result, max_error


def score(s, pred, ref):
    adjusted, error = rebalance(s, pred)
    n = s["sizes"]
    h = np.repeat(np.arange(len(n)), n * n - n + 1)
    y = s["y"][s["left"], 0] * s["y"][s["right"], 1]
    loss = {k: np.bincount(h, weights=-y * v) for k, v in dict(**pred, balanced=adjusted).items()}
    results = {}
    for year in (2025, 2026, 2027):
        use = s["year"] == year
        for k in pred:
            np.testing.assert_allclose(
                loss[k][use].mean(), ref[str(year)]["joint"]["means"][k], atol=1e-12, rtol=0
            )
        scores = {}
        for name, m in (
            ("all", use),
            ("single", use & (s["batch"] == 1)),
            ("multi", use & (s["batch"] > 1)),
        ):
            d = {k: s[k][m] for k in ("event", "cut")}
            values = {k: v[m] for k, v in loss.items()}
            tests = paired(d, values, [("balanced", "history"), ("balanced", "links")])
            scores[name] = dict(
                n=int(m.sum()),
                means={k: v.mean() for k, v in values.items()},
                tests=tests,
                passed=all(
                    row[g]["interval"][1] < 0 for row in tests.values() for g in ("week", "game")
                ),
            )
        results[str(year)] = scores
        print(year, scores["all"]["means"], scores["all"]["passed"], flush=True)
    return dict(results=results, max_error=error)


def sources():
    require(checksum(HERE / "balance.md") == PLAN, "protocol drift")
    d, _, _ = load()
    b = saved(d)["personal"]
    path = ROOT.parent / "teammates/lineup.npz"
    require(
        checksum(path) == json.loads((HERE / "opening.json").read_text())["starter"],
        "starter drift",
    )
    with np.load(path) as f:
        for k in ("event", "pid"):
            np.testing.assert_array_equal(d[k], f[k])
        late = f["late"]
    records, first = raw()
    return d, b, late, records, first


def run():
    args = sources()
    pin = json.loads((HERE / "opening.json").read_text())
    results = {}
    for delay in (0, 172800):
        s = sample(*args, delay)
        pred, _ = predict(s)
        results[str(delay)] = score(s, pred, pin["results"][str(delay)]["scores"])
    write(
        ROOT / "balance.json",
        dict(plan=PLAN, opening=checksum(HERE / "opening.json"), cases=results),
    )


if __name__ == "__main__":
    run()
