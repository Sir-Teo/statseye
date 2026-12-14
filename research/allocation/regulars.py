"""W166. Protect high-minute roles without an unmeasured cost to the bench."""

import numpy as np
from scipy.special import expit

from research.arena.data import checksum
from research.combinations.source import write
from research.redistribution.score import comparison, distributions

from .counts import scale
from .data import HERE, ROOT, load
from .minutes import forecasts, reconcile, subsets, total
from .transfer import protect


def predict(d, q):
    c = d["club"]
    a = d["15"]
    m = q["raw"]
    target = total(c, a * q["learned15"])
    reg = m >= 25
    lo = total(c, a * m * reg)
    hi = lo + 48 * total(c, a * ~reg)
    feasible = np.clip(target, lo, hi)
    gap = target - feasible
    ref = reconcile(c, a, m, protect(m), target)
    return dict(
        protect=ref,
        restore=np.where(reg, m, ref),
        lock=reconcile(c, a, m, protect(m) * (~reg), feasible),
        soft=reconcile(c, a, m, protect(m) * expit((25 - m) / 4), target),
    ), gap


def run():
    d, w4 = load()
    q = forecasts()
    pred, gap = predict(d, q)
    means = {k: scale(d["base"], v) for k, v in pred.items()}
    scores = distributions(d, dict(W4=w4, slots=d["base"], **means))
    del scores["W4"]
    baseline = scores.pop("slots")
    with np.load(ROOT / "counts.npz") as f:
        np.testing.assert_array_equal(baseline, f["slots"])
    y = d["y"][:, 0]
    a = d["15"]
    errors = {k: (v * a - y) ** 2 for k, v in pred.items()}
    raw = (a * q["raw"] - y) ** 2
    groups = subsets(d)
    groups["bench"] = groups["primary"] & ~groups["regular"]
    results = {}
    for group in ("primary", "regular", "bench", "mate15", "own15", "2025", "2026", "2027"):
        m = groups[group]
        played = m & (y > 0)
        mse = {k: v[m].mean() for k, v in errors.items()}
        counts = {
            k: (v[played].mean(0) / baseline[played].mean(0) - 1).mean() for k, v in scores.items()
        }
        results[group] = dict(
            n=int(m.sum()),
            mse=mse,
            raw_mse=raw[m].mean(),
            mae={k: abs((v * a - y)[m]).mean() for k, v in dict(raw=q["raw"], **pred).items()},
            vs_raw=comparison(d, dict(raw=raw, **errors), m, "raw"),
            vs_w12=comparison(d, dict(slots=baseline, **scores), played, "slots", True),
            relative_w12=counts,
            minutes=comparison(d, errors, m, "protect"),
            counts=comparison(d, scores, played, "protect", True),
        )
    gate = {
        k: {
            family: bool(
                results["primary"][family]["pairs"][k]["simultaneous"][1] < 0
                and all(
                    results[g][family]["pairs"][k]["delta"] < 0
                    for g in ("regular", "bench", "2025", "2026", "2027")
                )
            )
            for family in ("minutes", "counts")
        }
        for k in ("restore", "lock", "soft")
    }
    write(
        ROOT / "regulars.json",
        dict(
            plan=checksum(HERE / "regulars.md"),
            transfer=checksum(HERE / "transfer.json"),
            shortfalls=int((gap != 0).sum()),
            largest=abs(gap).max(),
            gate=gate,
            results=results,
        ),
    )
    print(gate, results["primary"]["minutes"])


if __name__ == "__main__":
    run()
