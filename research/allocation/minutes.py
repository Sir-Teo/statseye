"""W157–158. Reconcile expected minutes and replay published availability updates."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.combinations.source import write
from research.walkforward.clock import Ridge, blocks

from .data import HERE, LEADS, ROOT, load


def total(c, x):
    return np.bincount(c, weights=x)


def flex(m):
    z = m / 48
    return 0.25 + 4 * z * (1 - z)


def reconcile(c, p, m, f, target, *, cap=48):
    """Batch equivalent of allocate for a common cap and feasible targets."""
    q = m.copy()
    free = (p > 0) & (f > 0)
    for _ in range(1 + np.bincount(c).max()):
        gap = target - total(c, p * np.where(free, m, q))
        denom = total(c, p * f * free)
        step = np.divide(gap, denom, out=np.zeros_like(gap), where=denom > 0)
        values = m + step[c] * f
        clamped = free & ((values < 0) | (values > cap))
        q[free] = np.clip(values[free], 0, cap)
        if not clamped.any():
            break
        free &= ~clamped
    np.testing.assert_allclose(total(c, p * q), target, rtol=0, atol=1e-9)
    return q


def design(c, p, m, role):
    def s(z):
        return total(c, z)

    volume = s(p * m)
    return np.column_stack(
        [
            s(p * 0 + 1),
            s(p),
            s(p > 0.6),
            volume,
            np.maximum(0, 240 - volume),
            s(p * m * m),
            s(p * (1 - p) * m * m),
            s(p * (m >= 25)),
            s(p * (role[:, 8] <= 3)),
            s(p * role[:, 0]),
            s(p * role[:, 9]),
        ]
    )


def covered(x, y, cut, ready, *, prior=240.0, lower=180, upper=245):
    model = Ridge(x.shape[1], 1, lam=200)
    out = np.full(len(cut), float(prior))
    for _, ix, past in blocks(cut, ready, weekly=True):
        model.add(x[past], y[past, None])
        if model.n >= 500:
            out[ix] = np.clip(model.predict(x[ix])[:, 0], lower, upper)
    return out


def first(c):
    return np.unique(c, return_index=True)[1]


def predict(d):
    c = d["club"]
    ix = first(c)
    cut, ready = d["cut"][ix], d["ready"][ix]
    np.testing.assert_array_equal(c[ix], np.arange(len(ix)))
    np.testing.assert_array_equal(ready[c], d["ready"])
    np.testing.assert_array_equal(cut[c], d["cut"])
    y = total(c, d["y"][:, 0])
    m = d["base"][:, 0]
    p = d["30"]
    original = total(c, p * m)
    out = {"raw": m}
    audit = {}

    def add(k, a, f, target):
        maximum = 48 * total(c, a * (f > 0)) + total(c, a * m * (f == 0))
        audit[k] = int((target > maximum).sum())
        out[k] = reconcile(c, a, m, f, np.minimum(target, maximum))

    for k, f in (("prop", m), ("equal", np.ones_like(m)), ("flex", flex(m))):
        add(k, p, f, np.full(len(ix), 240.0))
    for lead in LEADS:
        a = d[str(lead)]
        suffix = "" if lead == 30 else str(lead)
        if suffix:
            add("preserve" + suffix, a, flex(m), original)
        x = design(c, a, m, d["role"])
        est = covered(x, y, cut, ready)
        add("learned" + suffix, a, flex(m), est)
        if not suffix:
            add("delay", p, flex(m), covered(x, y, cut, ready + 48 * 3600))
            at = datetime(2026, 1, 12, tzinfo=UTC).timestamp()
            fake = covered(x, np.where(ready > at, y - 15, y), cut, ready)
            np.testing.assert_array_equal(fake[cut <= at], est[cut <= at])
            require((fake[cut > at] != est[cut > at]).any(), "perturbation inert")
            audit["perturbation_unchanged_teams"] = int((cut <= at).sum())
    return out, audit


def subsets(d):
    main = np.isin(d["year"], [2025, 2026])
    groups = dict(primary=main, news=main & d["changed"], regular=main & (d["base"][:, 0] >= 25))
    groups.update({str(y): d["year"] == y for y in (2025, 2026, 2027)})
    for h in ("15", "5"):
        own = (d["status" + h] != d["status30"]).any(1)
        diff = (d["30"] - d[h]) * d["base"][:, 0]
        mate = ~own & (abs(total(d["club"], diff)[d["club"]] - diff) >= 10)
        groups["own" + h] = main & own
        groups["mate" + h] = main & mate
        groups["other" + h] = main & ~(own | mate)
        groups["unchanged" + h] = main & (d["30"] == d[h])
    return groups


def chance(d, k):
    if k.endswith("15"):
        return d["15"]
    if k.endswith("5"):
        return d["5"]
    return d["30"]


def evaluate(d, out):
    c = d["club"]
    ix = first(c)
    y = d["y"][:, 0]
    arms = dict(out, update15=out["raw"], update5=out["raw"])
    pred = {k: chance(d, k) * a for k, a in arms.items()}
    losses = {k: (a - y) ** 2 for k, a in pred.items()}
    result = {}
    for group, s in subsets(d).items():
        played = s & (y > 0)
        report = dict(n=int(s.sum()), played=int(played.sum()), games=len(np.unique(d["event"][s])))
        if not played.any():
            result[group] = report
            continue
        report["scores"] = {
            k: dict(
                mse=losses[k][s].mean(),
                mae=abs(a[s] - y[s]).mean(),
                played_mse=((arms[k][played] - y[played]) ** 2).mean(),
                played_mae=abs(arms[k][played] - y[played]).mean(),
            )
            for k, a in pred.items()
        }
        if np.array_equal(s[ix][c], s):
            report["team"] = {
                k: dict(mse=(total(c, a - y)[s[ix]] ** 2).mean(), mean=total(c, a)[s[ix]].mean())
                for k, a in pred.items()
            }
            report["actual"] = total(c, y)[s[ix]].mean()
        if group in ("primary", "2025", "2026", "2027"):

            def tests(pairs, s=s):
                return intervals(
                    d["year"][s],
                    d["cut"][s],
                    np.zeros(s.sum()),
                    {k + "-" + b: losses[k][s] - losses[b][s] for k, b in pairs},
                )

            report["W157"] = tests([(k, "raw") for k in ("prop", "equal", "flex", "learned")])
            report["W158"] = tests(
                [
                    (k + h, b)
                    for h in ("15", "5")
                    for k, b in [
                        ("update", "raw"),
                        ("preserve", "update" + h),
                        ("learned", "learned"),
                    ]
                ]
            )
        result[group] = report
    return result


def run():
    d, _ = load()
    out, audit = predict(d)
    results = evaluate(d, out)
    file = ROOT / "minutes.npz"
    np.savez_compressed(file, **out)
    write(
        ROOT / "minutes.json",
        dict(
            data=checksum(HERE / "data.json"),
            file=checksum(file),
            audit=audit,
            publication_lag_control={
                "15": ["raw", "learned"],
                "5": ["update15", "preserve15", "learned15"],
            },
            results=results,
        ),
    )
    print(audit, results["primary"]["W157"], results["primary"]["W158"])


def forecasts():
    pin = json.loads((HERE / "minutes.json").read_text())
    require(
        pin["data"] == checksum(HERE / "data.json")
        and pin["file"] == checksum(ROOT / "minutes.npz"),
        "minutes drift",
    )
    with np.load(ROOT / "minutes.npz") as f:
        return dict(f)


if __name__ == "__main__":
    run()
