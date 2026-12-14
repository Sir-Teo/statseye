"""W161. Learn who can absorb minutes using weekly conditional residuals."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.redistribution.score import comparison, distributions
from research.walkforward.clock import Ridge, blocks

from .counts import scale
from .data import HERE, ROOT, load
from .minutes import first, forecasts, reconcile, subsets, total


def attribution(d):
    c = d["club"]
    ix = first(c)
    before = total(c, d["status30"].sum(1)) > 0
    changed = total(c, (d["status30"] != d["status15"]).any(1)) > 0
    refresh = total(c, d["30"] != d["15"]) > 0
    groups = dict(
        first=changed & ~before,
        revised=changed & before,
        refresh=~changed & refresh,
        static=~changed & ~refresh,
    )
    audit = {}
    y = d["y"][:, 0]
    for year in (2025, 2026, 2027):
        row = audit[str(year)] = {}
        for name, mask in groups.items():
            teams = mask & (d["year"][ix] == year)
            m = teams[c]
            row[name] = dict(
                teams=int(teams.sum()),
                players=int(m.sum()),
                games=len(set(d["event"][m])),
                squared_error_change=float(
                    sum(
                        (d["15"][m] * d["base"][m, 0] - y[m]) ** 2
                        - (d["30"][m] * d["base"][m, 0] - y[m]) ** 2
                    )
                ),
            )
    return audit, np.where(changed[c], d["15"], d["30"])


def design(d, q):
    c = d["club"]
    a = d["15"]
    m = d["base"][:, 0]
    change = d["30"] - a
    mate = total(c, change * m)[c] - change * m
    gap = total(c, a * (q - m))[c]
    role = d["role"]
    z = np.column_stack([m, m**2, a, role[:, 0], role[:, 9], role[:, 10]])
    terms = np.column_stack([gap, mate, abs(mate), change, abs(change)])
    return np.column_stack(
        [
            role,
            z[:, :3],
            a**2,
            q - m,
            terms,
            (terms[:, :, None] * z[:, None, :]).reshape(len(q), -1),
        ]
    )


def regress(x, y, q, cut, ready):
    out = q.copy()
    model = Ridge(x.shape[1], 1, lam=2000)
    for _, ix, train in blocks(cut, ready, weekly=True):
        past = train[y[train] > 0]
        model.add(x[past], (y[past] - q[past])[:, None])
        if model.n >= 5000:
            out[ix] = np.clip(q[ix] + np.clip(model.predict(x[ix])[:, 0], -6, 6), 0, 48)
    return out


def predict(d, q):
    c = d["club"]
    a = d["15"]
    y = d["y"][:, 0]
    m = q["raw"]
    ref = q["learned15"]
    f = 0.15 + (1 - m / 48) ** 2
    target = total(c, a * ref)
    x = design(d, ref)
    cut, ready = d["cut"], d["ready"]
    r = regress(x, y, ref, cut, ready)
    at = datetime(2026, 1, 12, tzinfo=UTC).timestamp()
    fake = regress(x, np.where(ready > at, 1, y), ref, cut, ready)
    np.testing.assert_array_equal(fake[cut <= at], r[cut <= at])
    require((fake[cut > at] != r[cut > at]).any(), "perturbation inert")
    delayed = regress(x, y, ref, cut, ready + 48 * 3600)
    return dict(
        learned15=ref,
        protect=reconcile(c, a, m, f, target),
        free=r,
        constrained=reconcile(c, a, r, f, target),
        delayed=delayed,
        constrained_delay=reconcile(c, a, delayed, f, target),
    )


def run():
    d, w4 = load()
    q = forecasts()
    audit, status = attribution(d)
    pred = predict(d, q)
    y = d["y"][:, 0]
    errors = {k: (d["15"] * v - y) ** 2 for k, v in pred.items()}
    errors["status_only"] = (status * q["raw"] - y) ** 2
    errors["update15"] = (d["15"] * q["raw"] - y) ** 2
    arms = ("protect", "free", "constrained")
    use = {k: errors[k] for k in ("learned15", *arms)}
    means = {
        k: scale(d["base"], v)
        for k, v in dict(
            preserve15=q["preserve15"],
            learned15=pred["learned15"],
            free=pred["free"],
            constrained=pred["constrained"],
        ).items()
    }
    scores = distributions(d, dict(W4=w4, **means))
    del scores["W4"]
    pin = json.loads((HERE / "counts.json").read_text())
    require(
        checksum(ROOT / "counts.npz") == pin["file"]
        and checksum(HERE / "minutes.json") == pin["minutes"],
        "count drift",
    )
    with np.load(ROOT / "counts.npz") as f:
        np.testing.assert_array_equal(f["preserve15"], scores["preserve15"])
    results = {}
    for name in ("primary", "2025", "2026", "2027", "regular", "mate15", "own15"):
        mask = subsets(d)[name]
        played = mask & (y > 0)
        results[name] = dict(
            n=int(mask.sum()),
            played=int(played.sum()),
            mse={k: v[mask].mean() for k, v in errors.items()},
            mae={k: abs((d["15"] * v - y)[mask]).mean() for k, v in pred.items()},
            conditional={k: abs(v[played] - y[played]).mean() for k, v in pred.items()},
            tests=comparison(d, use, mask, "learned15"),
            rps=comparison(d, scores, played, "preserve15", True),
        )
    gate = {
        k: bool(
            results["primary"]["tests"]["pairs"][k]["simultaneous"][1] < 0
            and all(
                results[g]["tests"]["pairs"][k]["delta"] < 0
                for g in ("2025", "2026", "2027", "regular")
            )
        )
        for k in arms
    }
    file = ROOT / "roles.npz"
    np.savez_compressed(file, **pred)
    write(
        ROOT / "roles.json",
        dict(
            plan=checksum(HERE / "followup.md"),
            counts=checksum(HERE / "counts.json"),
            file=checksum(file),
            audit=audit,
            results=results,
            gate=gate,
        ),
    )
    print(gate, results["primary"]["mse"], results["primary"]["rps"])


if __name__ == "__main__":
    run()
