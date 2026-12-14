"""W305. Paired replay of full-game outputs and one-cent quote decisions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.overtime import durations, group
from research.lateprops.grade import paired
from research.paths import engine, market
from research.paths.data import read
from research.paths.score import align, ecdf, reference, unconditional
from research.teamplay.data import load as teams

from .data import HERE, PLAN, ROOT


def sample(d, order):
    path = ROOT / "paths.npz"
    ref = json.loads((HERE / "sampler.json").read_text())
    require(
        ref["file"] == checksum(path) and checksum(HERE / "finish.cpp") == ref["kernel"],
        "changed draws",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(f["event"], d["event"])
        b = f["player"][order]
        return f["meta"], b[:, :, 0], b[:, :, 1]


def compare(d, g, reference_rate, old, new):
    results = {}
    dr, dm, dp = new
    oldm, oldpts = old
    y = durations(g) > 0
    idx = d["club"] // 2
    ref = {
        "points": reference(unconditional(d, "W202", "play"), 0, 0, 127),
        "margin": reference(g["p"], -100, -160, 160),
        "total": reference(d["total_law"], 0, 0, 400),
    }
    loss = {}
    rate = dict(observed=y, reference=reference_rate)
    for k, (m, pts) in dict(paths=(oldm, oldpts), finish=(dr, dp), reference=(None, None)).items():
        if k == "reference":
            win = g["p"][:, 101:].sum(1)
            cdf = ref
        else:
            h, a = m[:, :, 4:6].astype(int).transpose(2, 0, 1)
            win = ((h > a).sum(1) + 0.5) / (h.shape[1] + 1)
            rate[k] = (m[:, :, 0] > 0).mean(1)
            cdf = dict(
                margin=ecdf(h - a, -160, 160), total=ecdf(h + a, 0, 400), points=ecdf(pts, 0, 127)
            )
        loss[k] = dict(
            winner=-np.log(np.where(g["margin"] > 0, win, 1 - win)),
            ot=(rate[k] - y) ** 2,
            points=((cdf["points"] - (d["y"][:, 1, None] <= np.arange(127))) ** 2).sum(1),
            margin=((cdf["margin"] - (g["margin"][:, None] <= np.arange(-160, 160))) ** 2).sum(1),
            total=((cdf["total"] - (g["total"][:, None] <= np.arange(400))) ** 2).sum(1),
        )
    original = json.loads((engine.HERE / "score.json").read_text())["reports"]
    for year in ("2026", "2027"):
        mask = g["year"] == int(year)
        r = dict(n=int(mask.sum()), rate={k: v[mask].mean() for k, v in rate.items()}, metrics={})
        for key in loss["paths"]:
            i = idx if key == "points" else np.arange(len(mask))
            use = mask[i]
            f = dict(cut=g["cut"][i[use]] + 900, event=g["event"][i[use]])
            v = {k: a[key][use] for k, a in loss.items()}
            tests = paired(f, v, [("finish", "paths"), ("finish", "reference")])
            means = {k: x.mean() for k, x in v.items()}
            if key != "ot":
                for arm, k in (("reference", "reference"), ("paths", "both")):
                    np.testing.assert_allclose(
                        means[arm], original[key][year]["means"][k], rtol=0, atol=1e-12
                    )
            r["metrics"][key] = dict(
                means=means,
                tests=tests,
                passed=all(
                    s[u]["interval"][1] < 0 for s in tests.values() for u in ("week", "game")
                ),
            )
        results[year] = r
        print(
            year, r["rate"], {k: v["means"]["finish"] for k, v in r["metrics"].items()}, flush=True
        )
    return results


def run():
    d = read("evaluation")
    g, _, _ = teams()
    np.testing.assert_array_equal(g["event"], d["event"])
    _, order = align(d)
    new = sample(d, order)
    old = [engine.paths(k) for k in ("linked", "repeat")]
    m = np.concatenate([r["meta"] for r in old], axis=1)
    pts = np.column_stack([r["box"][order, :, 1] for r in old])
    del old
    risk = (g["p"] * g["params"][:, 5:][:, group(np.arange(-100, 101))]).sum(1)
    results = compare(d, g, risk, (m, pts), new)
    book = market.evaluate(d, [dict(minutes=new[1], points=new[2])])
    prior = json.loads((engine.HERE / "market.json").read_text())
    for k in ("quotes", "settlements", "n", "games"):
        require(book[k] == prior[k], "changed market")
    require(book["mse"]["midpoint"] == prior["mse"]["midpoint"], "changed midpoint")
    write(
        ROOT / "score.json",
        dict(plan=PLAN, sampler=checksum(HERE / "sampler.json"), market=book, results=results),
    )
    print(book["mse"], book["execution"]["passed"], flush=True)


if __name__ == "__main__":
    run()
