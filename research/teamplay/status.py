"""W206. Compare fixed versus revised availability for the main source of uncertainty."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from statseye_lab.team import TeamAllocation

from .data import HERE, ROOT, load
from .games import rosters, saved
from .players import losses, rates, scale


def anchored(p, q, reserve, total):
    model = TeamAllocation(q, p, reserve, limit=len(total) - 1)
    prob, law, other = model.revise(total)
    matrix = np.stack(law)
    mean = prob @ (matrix @ np.arange(matrix.shape[1])) + other @ np.arange(len(other))
    require(abs(mean - total @ np.arange(len(total))) < 1e-8, "score drift")
    return matrix, prob, other


def fixed(p, q, reserve, total, j):
    # Mix joint probabilities of appearance AND points before conditioning.
    mass = np.zeros_like(p, dtype=float)
    extra = np.zeros_like(reserve, dtype=float)
    for flag, weight in ((0, 1 - q[j]), (1, q[j])):
        if weight == 0:
            continue
        branch = q.copy()
        branch[j] = flag
        matrix, prob, other = anchored(p, branch, reserve, total)
        mass += weight * prob[:, None] * matrix
        extra += weight * other
    chance = mass.sum(1)
    require(abs(chance[j] - q[j]) < 1e-10, "fixed chance drift")
    mean = mass.sum(0) @ np.arange(p.shape[1]) + extra @ np.arange(len(extra))
    require(abs(mean - total @ np.arange(len(total))) < 1e-8, "mixture drift")
    conditional = np.divide(mass, chance[:, None], out=p.copy(), where=chance[:, None] > 0)
    return conditional, np.minimum(chance, 1)


def run():
    g, d, t = load()
    target = saved(g)["team"]
    q = d["15"]
    p = scale(d["points"], rates(d["m30"], d["m15"]))
    models = dict(minutes=(p, q))
    for name in ("late", "fixed"):
        models[name] = (np.empty_like(p), np.empty_like(q))
    selected = np.zeros(len(q), bool)
    importance = q * (1 - q) * (p @ np.arange(p.shape[1])) ** 2
    for i, ix in enumerate(rosters(d)):
        j = np.argmax(importance[ix])
        selected[ix[j]] = True
        args = (p[ix], q[ix], t["prior"][i], target[i])
        models["late"][0][ix], models["late"][1][ix], _ = anchored(*args)
        models["fixed"][0][ix], models["fixed"][1][ix] = fixed(*args, j)
    require(selected.sum() == len(target), "missing focus player")
    loss = losses(d, models)
    report = {}
    for year in (2026, 2027):
        sample = d["year"] == year
        results = report[str(year)] = {}
        for label, metric, mask in [
            ("focus", "rps", selected),
            ("appearance", "appearance", selected),
            ("all", "rps", np.ones(len(q), bool)),
            ("teammates", "rps", ~selected),
        ]:
            use = mask & sample
            frame = dict(cut=d["cut"][use] + 900, event=d["event"][use])
            scores = {k: v[use] for k, v in loss[metric].items()}
            results[label] = dict(
                n=int(use.sum()),
                means={k: v.mean() for k, v in scores.items()},
                tests=paired(
                    frame, scores, [("fixed", "late"), ("fixed", "minutes"), ("late", "minutes")]
                ),
            )
        delta = (models["late"][1] - q)[sample & selected]
        results["mean_absolute_revision"] = abs(delta).mean()
        print(year, results["focus"]["tests"]["fixed_vs_late"], flush=True)
    write(
        ROOT / "status.json",
        dict(
            plan=checksum(HERE / "status.md"), games=checksum(HERE / "games.json"), results=report
        ),
    )


if __name__ == "__main__":
    run()
