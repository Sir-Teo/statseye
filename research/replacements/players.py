"""W280–281. Score against a personalized and budget-matched control."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.memory.data import load
from research.memory.fit import adjust
from research.memory.personal import saved
from research.redistribution.score import comparison, distributions
from statseye_lab.peers import peer_totals

from .data import HERE, PLAN, ROOT

MODELS = ("W212", "context", "directed", "symmetric", "wrong", "delayed")


def inputs(name="links"):
    file = ROOT / (name + ".npz")
    pin = json.loads((HERE / (name + ".json")).read_text())
    require(
        checksum(file) == pin["file"] and checksum(HERE / "plan.md") == pin["plan"] == PLAN, "drift"
    )
    d, w, _ = load()
    with np.load(file) as f:
        for k in ("cut", "event", "pid"):
            np.testing.assert_array_equal(d[k], f[k])
        z = dict(f)
    return d, w, z


def fit(d, x):
    b = saved(d)["personal"]
    means = dict(W212=b)
    for k in MODELS[1:]:
        delay = k == "delayed"
        v = x["delay_context" if delay else "context"]
        if k != "context":
            extra = x["delay_directed" if delay else k]
            v = np.column_stack((v, extra))
        means[k], log = adjust(d, b, v, 172800 if delay else 0)
        if k == "directed":
            pivot = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
            late = d["ready"] > pivot
            early = d["cut"] + 900 <= pivot
            mutated = dict(d, y=np.where(late[:, None], 0, d["y"]))
            alt = adjust(mutated, b, v)[0]
            np.testing.assert_array_equal(alt[early], means[k][early])
            n = int((alt != means[k]).any(1).sum())
            require(n > 0, "no changes")
            audit = dict(
                pivot=int(pivot),
                early=int(early.sum()),
                pending=int((early & late).sum()),
                changed=n,
                windows=len(log),
                last=log[-1],
            )
    return means, audit


def missing(d, role):
    key = (d["15"] < 0.1) & (role[:, 0] >= 25)
    return peer_totals(d["club"], key) > 0


def grade(d, w, means, role):
    scores = distributions(d, dict(W4=w, **means))
    del scores["W4"]
    main = np.isin(d["year"], [2025, 2026])
    absence = missing(d, role)
    masks = dict(primary=main, missing=main & absence, latest_missing=(d["year"] == 2027) & absence)
    masks.update({str(y): d["year"] == y for y in (2025, 2026, 2027)})
    ref = json.loads((HERE.parent / "memory/personal.json").read_text())
    res = {}
    for name, m in masks.items():
        played = m & (d["y"][:, 0] > 0)
        values = dict(
            minutes={k: (d["15"] * v[:, 0] - d["y"][:, 0]) ** 2 for k, v in means.items()},
            shots={k: (v[:, 6] - d["y"][:, 6]) ** 2 for k, v in means.items()},
            rps=scores,
        )
        result = dict(n=int(m.sum()), played=int(played.sum()))
        for metric, z in values.items():
            use = m if metric == "minutes" else played
            result[metric] = dict(
                means={k: v[use].mean(axis=0).tolist() for k, v in z.items()},
                **{
                    k: comparison(d, z, use, k, metric == "rps")
                    for k in ("W212", "context", "wrong")
                },
            )
        if name in ref["results"]:
            np.testing.assert_allclose(
                result["rps"]["means"]["W212"],
                ref["results"][name]["models"]["personal"]["rps"],
                rtol=0,
                atol=1e-12,
            )
        print(
            name,
            {q: result[q]["context"]["pairs"]["directed"]["delta"] for q in values},
            flush=True,
        )
        res[name] = result
    passed = {}
    for metric in ("minutes", "shots", "rps"):
        passed[metric] = {}
        for k in ("directed", "symmetric", "delayed"):
            ok = all(
                res["primary"][metric][ref]["pairs"][k]["simultaneous"][1] < 0
                and all(res[y][metric][ref]["pairs"][k]["delta"] < 0 for y in ("2025", "2026"))
                for ref in ("W212", "context")
            )
            if metric == "rps":
                ok &= res["primary"][metric]["W212"]["pairs"][k]["delta"] <= -0.001
            passed[metric][k] = bool(ok)
    return res, passed


def run():
    d, w, x = inputs()
    means, audit = fit(d, x)
    file = ROOT / "players.npz"
    np.savez_compressed(file, **{k: d[k] for k in ("event", "pid", "cut")}, **means, role=x["role"])
    results, passed = grade(d, w, means, x["role"])
    write(
        ROOT / "players.json",
        dict(
            file=checksum(file),
            plan=PLAN,
            links=checksum(HERE / "links.json"),
            results=results,
            passed=passed,
            audit=audit,
        ),
    )
    print(passed, flush=True)


if __name__ == "__main__":
    run()
