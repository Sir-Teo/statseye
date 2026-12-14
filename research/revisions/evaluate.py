"""Event-time response, forecast losses and delayed paper estimates."""

import numpy as np

from research.arena.data import checksum
from research.arena.metrics import binary, intervals

from .economics import simulate, uncertainty
from .models import PRIMARY, eligible, fit, load, pos
from .select import HERE, ROOT, save


def groups(d):
    common = d["common"]
    return dict(
        common=common,
        prior=common & (d["year"] == 2026),
        recent=common & (d["year"] == 2027),
        large=common & (abs(d["delta"]) >= 10),
        missing=common & (d["delta"] > 0),
        returning=common & (d["delta"] < 0),
        tight=common & eligible(d, 0, 0.01),
        expanded=d["year"] == 2027,
    )


def response(d, mask):
    offsets = (-10, -5, -1, 0, 1, 3, 5, 10)
    sample = mask & eligible(d)
    valid = sample.copy()
    counts = {}
    for t in offsets:
        ok = eligible(d, t)
        valid &= ok
        counts[str(t)] = int((sample & ok).sum())
    result = dict(
        candidates=int(mask.sum()),
        valid=int(sample.sum()),
        counts=counts,
        paired=int(valid.sum()),
        games=len(np.unique(d["event"][valid])),
    )
    if not valid.any():
        return result
    q = d["mid"][valid]
    for k, a in (("minutes", d["delta"]), ("forecast", d["new"] - d["old"])):
        sign = np.sign(a[valid])
        paths = {str(t): sign * (q[:, pos(t)] - q[:, pos(0)]) for t in offsets if t}
        paths["prior5"] = -paths["-5"]
        paths["post_minus_prior"] = paths["5"] + paths["-5"]
        result[k] = intervals(d["year"][valid], d["ready"][valid] - 45000, np.zeros(len(q)), paths)
    return result


def scores(d, mask, p):
    valid = mask & np.isfinite(d["y"])
    out = dict(
        eligible=int(mask.sum()),
        n=int(valid.sum()),
        dnp=int((mask & ~valid).sum()),
        games=len(np.unique(d["event"][valid])),
        discrepancies=int((valid & (d["paid"] != d["y"])).sum()),
    )
    if not valid.any():
        return out
    y = d["y"][valid]
    t = d["ready"][valid] - 45000
    years = d["year"][valid]
    all_p = dict(p, old=d["old"], new=d["new"])
    out["scores"] = {k: binary(v[valid], y) for k, v in all_p.items()}
    loss = {k: (v[valid] - y) ** 2 for k, v in all_p.items()}
    out["update"] = intervals(years, t, loss["old"], {"new": loss["new"]})
    out["vs_midpoint"] = intervals(years, t, loss.pop("midpoint"), loss)
    return out


def study(d, universe, delay, subsets):
    use, fixed, valid, online = fit(d, universe, delay)
    output = {}
    for name, sub in subsets.items():
        m = use & sub
        if not m.any():
            continue
        corrected = dict(fixed, **online)
        z = valid & sub
        output[name] = dict(
            fixed=scores(d, m, fixed),
            online=scores(d, z, corrected),
            exact=simulate(d, m, fixed, delay),
            carry=simulate(d, m, {PRIMARY: fixed[PRIMARY]}, delay, True),
            intervals=uncertainty(d, m, fixed[PRIMARY], delay),
            learned=simulate(d, z, online, delay) if z.any() else {},
        )
    return output


def run():
    d = load()
    subsets = groups(d)
    reports = {k: response(d, m) for k, m in subsets.items()}
    rows = {}
    for delay in (0, 2, 5):
        tests = {
            k: m
            for k, m in subsets.items()
            if k != "expanded" and (not delay or k in ("common", "prior", "recent"))
        }
        rows[str(delay)] = dict(
            **study(d, subsets["common"], delay, tests),
            **study(d, subsets["expanded"], delay, dict(expanded=subsets["expanded"])),
        )
    result = dict(
        plan=checksum(HERE / "estimators.md"),
        data=checksum(ROOT / "bars.npz"),
        forecast=checksum(ROOT / "projections.npz"),
        reaction=reports,
        results=rows,
    )
    save("results", result)
    for name, v in rows["0"].items():
        a = v["fixed"]
        print(
            name,
            a["n"],
            {k: round(float(r["brier"]), 6) for k, r in a["scores"].items()},
            v["exact"][PRIMARY]["100/1"],
        )


if __name__ == "__main__":
    run()
