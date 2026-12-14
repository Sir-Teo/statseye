"""W293–294. Separate dependence from marginal probability changes."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import blocks, monday
from statseye.association import binary_joint

from .data import HERE, PLAN, ROOT, read
from .score import align, path_frame, unconditional


def pooled(cut, ready, p, q, y, z):
    # Estimate one common correlation of Bernoulli residuals. Keep
    # it away from the Frechet boundaries when transferring to each row.
    require((ready > cut).all(), "late decisions")
    scale = np.sqrt(p * (1 - p) * q * (1 - q))
    products = (y - p) * (z - q)
    numerator, denominator = 0.0, 25.0
    joint = p * q
    for _, rows, train in blocks(monday(cut), ready):
        if len(train):
            numerator += products[train].sum()
            denominator += scale[train].sum()
        joint[rows] += numerator / denominator * scale[rows]
    lower = np.maximum(p + q - 1, 0)
    upper = np.minimum(p, q)
    mass = np.clip(joint, lower + 0.001 * (upper - lower), upper - 0.001 * (upper - lower))
    return np.stack((1 - p - q + mass, q - mass, p - mass, mass), axis=1).reshape(-1, 2, 2)


def association(won, over):
    counts = np.stack([np.sum((won == a) & (over == b), axis=1) for a in (0, 1) for b in (0, 1)])
    z = np.log(counts + 0.5)
    return z[0] + z[3] - z[1] - z[2]


def evaluate(d, a, won, pts):
    mask = a["x"][1, d["club"], d["slot"], 0] >= 0.70
    club = d["club"][mask]
    i = club // 2
    home = club % 2 == 0
    p = d["p"][i, 101:].sum(1)
    p = np.where(home, p, 1 - p)
    survival = 1 - unconditional(d, "W202", "play")[mask].cumsum(1)[:, :-1]
    line = np.abs(survival - 0.5).argmin(1) + 1
    q = survival[np.arange(len(line)), line - 1]
    require(((q > 0) & (q < 1) & (p > 0) & (p < 1)).all(), "degenerate threshold")
    y = (d["margin"][i] > 0) == home
    z = d["y"][mask, 1] >= line
    frame = dict(event=d["event"][i], cut=d["cut"][i] + 900)
    ready = d["ready"][i]

    def common(y, z):
        return pooled(frame["cut"], ready, p, q, y, z)

    baseline = common(y, z)
    pivot = np.median(monday(frame["cut"]))
    early = monday(frame["cut"]) <= pivot
    altered = common(np.where(ready > pivot, ~y, y), z)
    np.testing.assert_array_equal(baseline[early], altered[early])
    require((altered != baseline).any(), "ineffective audit")
    odds = association(won[i] == home[:, None], pts[mask] >= line[:, None])
    probs = dict(
        independent=binary_joint(p, q, 0),
        pooled=baseline,
        raw=binary_joint(p, q, odds),
        half=binary_joint(p, q, odds / 2),
    )
    results = {}
    for v in probs.values():
        np.testing.assert_allclose(v[:, 1].sum(1), p, atol=1e-12, rtol=0)
        np.testing.assert_allclose(v[:, :, 1].sum(1), q, atol=1e-12, rtol=0)
        require((v > 0).all(), "missing cells")
    for year in (2026, 2027):
        ix = d["year"][i] == year
        f = {k: v[ix] for k, v in frame.items()}
        losses = {
            k: -np.log(v[np.arange(len(p)), y.astype(int), z.astype(int)])[ix]
            for k, v in probs.items()
        }
        tests = paired(
            f,
            losses,
            [(k, ref) for k in ("raw", "half") for ref in ("independent", "pooled")]
            + [("pooled", "independent")],
        )
        result = dict(
            n=int(ix.sum()),
            games=len(set(f["event"])),
            mean_line=line[ix].mean(),
            means={k: v.mean() for k, v in losses.items()},
            tests=tests,
            average_both={k: v[ix, 1, 1].mean() for k, v in probs.items()},
            actual_both=(y & z)[ix].mean(),
            log_odds=odds[ix].mean(),
        )
        print(year, result["means"], flush=True)
        results[str(year)] = result
    passed = {
        k: all(
            r["tests"][k + "_vs_" + ref][g]["interval"][1] < 0
            for r in results.values()
            for ref in ("independent", "pooled")
            for g in ("game", "week")
        )
        for k in ("raw", "half")
    }
    return dict(results=results, passed=passed, audit=int(early.sum()))


def run():
    d = read("evaluation")
    a, order = align(d)
    sims = [path_frame(d, k, order) for k in ("linked", "repeat")]
    r = evaluate(d, a, *(np.column_stack([s[k] for s in sims]) for k in ("winner", "points")))
    write(ROOT / "pairs.json", dict(plan=PLAN, engine=checksum(HERE / "engine.json"), **r))


if __name__ == "__main__":
    run()
