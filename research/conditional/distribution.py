"""W185–186. Rebuild whole conditional player distributions from related markets."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, mass, score
from research.calibration.props import inputs as history
from research.combinations.source import write
from research.lateprops.quotes import inputs
from research.linked.data import interval, resample
from research.possessions.market import tail
from statseye.conditioning import adjust_mass, location_scale

from .forecast import HERE, ROOT, player_groups, snapshot, surface
from .transfer import earlier

MODES = ("same", "cross", "all")
PAIRS = [(k, "W24") for k in MODES] + [("all", "same")]


def players(tab):
    data, pin = history()
    use = data["year"] == 2027
    d = {k: v[use] for k, v in data.items()}
    pos = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(pos) == len(d["cut"]), "nonunique player")
    ix = np.array([pos.get(key, -1) for key in zip(tab["event"], tab["pid"], strict=True)])
    np.testing.assert_array_equal(ix >= 0, tab["known"])
    np.testing.assert_array_equal(d["cut"][ix[ix >= 0]], tab["t30"][ix >= 0])
    priors = {k: mass(CACHE, pin, k)[use] for k in STATS}
    for k, v in priors.items():
        choose = tab["known"] & (tab["stat"] == k)
        np.testing.assert_array_equal(
            tail(v[ix[choose]], tab["strike"][choose]), tab["W24"][choose]
        )
    return d, ix, priors


def condition(d, tab, ix, q, var, s, audit):
    times, _, correlation = s
    n, m = len(d["cut"]), len(STATS)
    shifts = {k: np.zeros((n, m, 2)) for k in MODES}
    counts = np.zeros((n, m), int)
    ids = np.array([STATS.index(k) for k in tab["stat"]])
    checks = 0
    for rows in player_groups(tab):
        i = ix[rows[0]]
        t = np.searchsorted(times, d["cut"][i])
        require(i >= 0 and (ix[rows] == i).all() and times[t] == d["cut"][i], "misaligned forecast")
        stat = ids[rows]
        observed = q[rows]
        avail = np.isfinite(observed)
        if not avail.any():
            continue
        counts[i] = np.bincount(stat[avail], minlength=m)
        prior = tab["W24"][rows]
        noise = 0.01 * var[rows]
        for k in MODES:
            shifts[k][i] = location_scale(prior, stat, observed, noise, correlation[t], mode=k)
        if audit:
            for j in np.unique(stat):
                drop = stat == j
                other = location_scale(
                    prior,
                    stat,
                    np.where(drop, 0.99, observed),
                    np.where(drop, 12.0, noise),
                    correlation[t],
                    mode="cross",
                )
                np.testing.assert_array_equal(other[j], shifts["cross"][i, j])
                checks += 1
    missing = counts == 0
    np.testing.assert_array_equal(shifts["same"][missing], np.zeros((missing.sum(), 2)))
    np.testing.assert_allclose(shifts["cross"][missing], shifts["all"][missing], atol=1e-12, rtol=0)
    return counts, shifts, checks


def distributions(priors, shifts):
    for j, k in enumerate(STATS):
        base = priors[k]
        yield k, "W24", base
        for mode, w in shifts.items():
            p = base.copy()
            for i in np.flatnonzero((w[:, j] != 0).any(1)):
                p[i] = adjust_mass(base[i], *w[i, j])
            require(
                (p >= 0.05 * base).all() and np.allclose(p.sum(1), 1, atol=1e-12, rtol=0),
                "invalid distribution",
            )
            yield k, mode, p


def losses(d, priors, shifts):
    played = d["y"][:, 0] > 0
    loss = {k: {} for k in ("rps", "exact")}
    for k, name, p in distributions(priors, shifts):
        j = STATS.index(k)
        y = d["y"][played, j + 1]
        np.testing.assert_array_equal(y, y.astype(int))
        values = score(p[played], y.astype(int))
        for metric, x in values.items():
            require(np.isfinite(x).all(), "nonfinite score")
            loss[metric].setdefault(name, np.empty((len(x), len(STATS))))[:, j] = x
    return loss


def change(values, model, ref, metric):
    if metric == "rps":
        return (values[model] / values[ref] - 1).mean(axis=-1)
    return (values[model] - values[ref]).mean(axis=-1)


def compare(frame, loss, mask, metric, stats=STATS):
    n = mask.sum(0)
    require((n > 0).all(), "empty stat")
    values = {k: np.where(mask, v, 0) for k, v in loss.items()}
    mean = {k: v.sum(0) / n for k, v in values.items()}
    out = dict(
        counts=dict(zip(stats, n.tolist(), strict=True)),
        means={k: dict(zip(stats, v, strict=True)) for k, v in mean.items()},
        tests={},
    )
    for a, b in PAIRS:
        out["tests"][a + "_vs_" + b] = dict(delta=change(mean, a, b, metric))

    def metrics(part):
        yield from part["mask"].T
        for k in values:
            yield from part[k].T

    for group, draws, num in resample(dict(frame, mask=mask, **values), metrics):
        sample = draws.reshape(len(draws), len(values) + 1, len(stats))
        count = sample[:, 0]
        require((count > 0).all(), "empty bootstrap stat")
        draw = {k: sample[:, j] / count for j, k in enumerate(values, 1)}
        for a, b in PAIRS:
            diff = change(draw, a, b, metric)
            out["tests"][a + "_vs_" + b][group] = dict(
                clusters=num, interval=interval(diff, len(PAIRS))
            )
    return out


def grade(d, priors, shifts, counts, lead):
    played = d["y"][:, 0] > 0
    loss = losses(d, priors, shifts)
    frame = dict(event=d["event"][played], cut=d["cut"][played] + (30 - lead) * 60)
    own = counts[played] > 0
    covered = own.any(1)
    subset = dict(
        full=np.ones_like(own),
        covered=np.broadcast_to(covered[:, None], own.shape),
        missing=~own & covered[:, None],
    )
    report = dict(
        appearances=int(played.sum()),
        covered_players=int(covered.sum()),
        quoted_stats=int(own.sum()),
        extra_stats=int(subset["missing"].sum()),
    )
    for k, mask in subset.items():
        report[k] = {metric: compare(frame, v, mask, metric) for metric, v in loss.items()}
    return report


def run():
    tab, a, bars = inputs()
    d, ix, priors = players(tab)
    s = surface()
    q, v = snapshot(bars, 14)
    _, past, pv = earlier(tab, a)
    fresh = np.where(bars[:, 16, 4] == 1, q, np.nan)
    results = {}
    for name, lead, price, var in [
        ("T14", 14, q, v),
        ("T30", 30, past, pv),
        ("fresh", 14, fresh, v),
    ]:
        counts, shifts, checks = condition(d, tab, ix, price, var, s, name == "T14")
        path = ROOT / f"distribution_{name}.npz"
        np.savez_compressed(
            path,
            event=d["event"],
            pid=d["pid"],
            cut=d["cut"] + (30 - lead) * 60,
            counts=counts,
            **shifts,
        )
        result = grade(d, priors, shifts, counts, lead)
        results[name] = dict(file=checksum(path), checks=checks, **result)
        print(name, result["covered_players"], result["extra_stats"], checks, flush=True)
        for subset in ("full", "missing"):
            for k in ("rps", "exact"):
                print(
                    subset,
                    k,
                    {a: round(v["delta"], 7) for a, v in result[subset][k]["tests"].items()},
                    flush=True,
                )
    write(
        ROOT / "distribution.json",
        dict(
            plan=checksum(HERE / "validation.md"),
            forecast=checksum(HERE / "forecast.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
