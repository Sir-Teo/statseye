"""W365–368. Joint probability, conditional accuracy and teammate spillover."""

from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.linked.data import compare, interval, resample
from statseye_lab.exposure import ExposureBridge, tilt_workloads

from .calendar import HERE, PANELS, ROOT, sample

OWN = [
    ("linked", "base"),
    ("gentle", "base"),
    ("rank", "base"),
    ("linked", "rank"),
    ("linked", "gentle"),
]
MATES = [("all", "base"), ("some", "base")]
UNITS = dict(pts=2, pra=2)


def redistribute(d):
    a = d["work"]
    grid = np.arange(a.shape[1])
    mu = a @ grid
    groups = defaultdict(list)
    for i, (game, team) in enumerate(zip(d["event"], d["team"], strict=True)):
        groups[game, team].append(i)
    replacements = dict(all=a.copy(), some=a.copy())
    anchor = np.zeros(len(mu), bool)
    gap = np.zeros_like(mu)
    failed = 0
    budget = 0.0
    for members in groups.values():
        main = min(members, key=lambda i: (-mu[i], d["pid"][i]))
        anchor[main] = True
        rest = [i for i in members if i != main]
        diff = mu[main] - d["bin"][main]
        gap[members] = diff
        total = mu[rest].sum()
        if not rest or total + diff < 0 or total + diff > len(rest) * grid[-1]:
            failed += 1
            continue
        for name, share in (("all", 1.0), ("some", 0.5)):
            q = tilt_workloads(a[rest], total + share * diff)
            replacements[name][rest] = q
            budget = max(budget, float(abs((q @ grid).sum() - total - share * diff)))
    require(budget < 1e-8, "exposure budget drift")
    return (
        ~anchor,
        gap >= 6,
        replacements,
        dict(teams=len(groups), unchanged=failed, max_error=budget),
    )


def rank(p, q, z):
    """Condition a .35 common-uniform and .65 independent mixture on the bin."""
    a = np.arange(len(z))
    width = p[a, z]
    end = p.cumsum(1)[a, z]
    top = q.cumsum(1)
    overlap = np.maximum(
        0, np.minimum(top, end[:, None]) - np.maximum(top - q, (end - width)[:, None])
    )
    return 0.65 * q + 0.35 * overlap / width[:, None]


def predict(d, q, k, replacements):
    p = d["work"]
    z = d["bin"]
    output = dict(base=q, rank=rank(p, q, z))
    for name in ("linked", "gentle", "all", "some"):
        output[name] = np.empty_like(q)
    high = 0
    for start in range(0, len(p), 128):
        ix = slice(start, start + 128)
        for name, strength in (("linked", 1.0), ("gentle", 0.5)):
            bridge = ExposureBridge(p[ix], q[ix], d[k][ix], unit=UNITS.get(k, 1), strength=strength)
            high = max(high, bridge.iterations)
            output[name][ix] = bridge.given(z[ix])
            if name == "linked":
                for arm, v in replacements.items():
                    output[arm][ix] = bridge.change(v[ix])
    for v in output.values():
        require((v > 0).all(), "non-positive forecast")
        np.testing.assert_allclose(v.sum(1), 1, rtol=0, atol=1e-9)
    return output, high


def scores(d, reader, replacements):
    joint = np.log(d["work"][np.arange(len(d["bin"])), d["bin"]])
    result = {}
    high = {}
    for j, k in enumerate(STATS, 1):
        q = reader(d, k)["role"]
        pred, high[k] = predict(d, q, k, replacements)
        result[k] = {}
        for name, p in pred.items():
            loss = score(p, d["y"][:, j].astype(int))
            result[k][name] = dict(rps=loss["rps"], log=loss["exact"], joint=loss["exact"] - joint)
        print(k, high[k], flush=True)
    return result, high


def contrast(d, loss, mask, pairs, metric, extra):
    names = sorted(set(v for pair in pairs for v in pair))
    frame = dict(event=d["event"][mask], cut=d["at"][mask])
    early = d["early"][mask]
    values = {name: np.column_stack([loss[k][name][metric][mask] for k in STATS]) for name in names}
    frame.update(values)

    def metrics(part):
        yield np.ones(len(part["event"]))
        for name in names:
            yield from part[name].T

    def diff(a, b):
        return (a / b - 1 if metric == "rps" else a - b).mean(-1)

    def group(ix):
        totals = {name: v[ix].mean(0) for name, v in values.items()}
        return dict(
            n=int(ix.sum()),
            games=len(set(frame["event"][ix])),
            means={name: dict(zip(STATS, v.tolist(), strict=True)) for name, v in totals.items()},
            changes={
                a + "_vs_" + b: dict(
                    delta=float(diff(totals[a], totals[b])),
                    better=int((totals[a] < totals[b]).sum()),
                )
                for a, b in pairs
            },
        )

    parts = dict(
        all=np.ones_like(early), early=early, late=~early, **{k: v[mask] for k, v in extra.items()}
    )
    out = {k: group(ix) for k, ix in parts.items() if ix.any()}
    for g, draws, n in resample(frame, metrics):
        means = (draws[:, 1:] / draws[:, :1]).reshape(len(draws), len(names), len(STATS))
        for a, b in pairs:
            delta = diff(means[:, names.index(a)], means[:, names.index(b)])
            out["all"]["changes"][a + "_vs_" + b][g] = dict(
                interval=interval(delta, len(pairs)), clusters=n
            )
    return out


def passes(r, key):
    v = r["all"]["changes"][key]
    return (
        v["better"] >= 4
        and all(v[k]["interval"][1] < 0 for k in ("game", "week"))
        and all(r[k]["changes"][key]["delta"] < 0 for k in ("early", "late"))
    )


def evaluate(key):
    d, reader = sample(key)
    mates, large, alternatives, budget = redistribute(d)
    loss, high = scores(d, reader, alternatives)
    allrows = np.ones_like(mates)
    own = {
        m: contrast(d, loss, allrows, OWN, m, dict(small=d["bin"] <= 2, foul=d["foul"] >= 3))
        for m in ("joint", "log", "rps")
    }
    rest = {m: contrast(d, loss, mates, MATES, m, dict(large=large)) for m in ("log", "rps")}
    errors = {
        k: abs(v @ np.arange(v.shape[1]) - d["bin"])[mates]
        for k, v in dict(base=d["work"], **alternatives).items()
    }
    f = dict(event=d["event"][mates], cut=d["at"][mates])
    minutes = compare(f, {k: (errors["base"], errors[k]) for k in alternatives})
    for k, row in minutes.items():
        for part, ix in dict(early=d["early"], late=~d["early"], large=large).items():
            row[part] = float((errors[k] - errors["base"])[ix[mates]].mean())
    passed = {
        a + "_vs_" + b: all(passes(own[m], a + "_vs_" + b) for m in ("joint", "rps"))
        for a, b in OWN
    }
    passed.update(
        {
            k + "_vs_base": all(passes(r, k + "_vs_base") for r in rest.values())
            and all(row[g]["interval"][1] < 0 for g in ("game", "week"))
            and max(row["early"], row["late"]) < 0
            for k, row in minutes.items()
        }
    )
    print(key, passed, flush=True)
    return dict(
        budget=budget, iterations=high, player=own, teammates=rest, minutes=minutes, passed=passed
    )


def run():
    results = {k: evaluate(k) for k in PANELS}
    passed = {
        k: all(v["passed"][k] for v in results.values()) for k in results["earlier"]["passed"]
    }
    write(
        ROOT / "study.json",
        dict(source=checksum(HERE / "calendar.json"), results=results, passed=passed),
    )


if __name__ == "__main__":
    run()
