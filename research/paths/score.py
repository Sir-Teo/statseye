"""W291–292. Paired rank scores and adaptive mixtures on released errors."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import blocks, monday

from .data import HERE, PLAN, ROOT, read
from .engine import ARMS, DRAWS, paths


def align(d):
    a = read("pregame")
    np.testing.assert_array_equal(d["event"], a["event"])
    order = np.lexsort((d["slot"], d["club"]))
    np.testing.assert_array_equal(np.bincount(d["club"]), a["counts"])
    np.testing.assert_array_equal(
        d["slot"][order], np.concatenate([np.arange(n) for n in a["counts"]])
    )
    return a, np.argsort(order)


def path_frame(d, key, order):
    v = paths(key)
    np.testing.assert_array_equal(d["event"], v["event"])
    box = v["box"][order]
    home, away = v["meta"][:, :, 4:6].astype(int).transpose(2, 0, 1)
    return dict(
        winner=home > away,
        margin=home - away,
        total=home + away,
        minutes=box[:, :, 0],
        points=box[:, :, 1],
        shots=box[:, :, 5],
    )


def ecdf(v, lo, hi):
    size = hi - lo + 1
    require(v.min() >= lo and v.max() <= hi, "sample outside grid")
    pos = v.astype(np.int64) - lo + size * np.arange(len(v))[:, None]
    counts = np.bincount(pos.ravel(), minlength=len(v) * size).reshape(-1, size)
    return counts[:, :-1].cumsum(1) / v.shape[1]


def reference(p, offset, lo, hi):
    left = offset - lo
    right = hi - offset + 1 - p.shape[1]
    require(min(left, right) >= 0 and np.allclose(p.sum(1), 1), "bad distribution support")
    return np.pad(p, ((0, 0), (left, right))).cumsum(1)[:, :-1]


def fit(cut, ready, base, sim, y, delay=0):
    # Fit the bounded mixture coefficient by squared loss on released rows.
    require((ready > cut).all(), "release error")
    x = sim - base
    dot = np.einsum("ij,ij->i", x, y - base)
    norm = np.einsum("ij,ij->i", x, x)

    def weights(response):
        num = 0.0
        den = 1.0
        result = np.zeros(len(cut))
        for t, rows, past in blocks(monday(cut), ready + delay):
            if len(past):
                require((ready[past] + delay <= t).all(), "late blend")
                num += response[past].sum()
                den += norm[past].sum()
            result[rows] = np.clip(num / den, 0, 1)
        return result

    w = weights(dot)
    pivot = np.median(np.unique(monday(cut)))
    early = monday(cut) <= pivot
    fake = weights(np.where(ready + delay > pivot, 100.0, dot))
    np.testing.assert_array_equal(w[early], fake[early])
    require(np.any(w != fake), "blend mutation ineffective")
    return base + w[:, None] * x, w


def measure(name, v, y):
    if name == "winner":
        q = np.clip(v[:, 0], 1e-12, 1 - 1e-12)
        return -np.log(np.where(y[:, 0], q, 1 - q))
    return np.sum((y - v) ** 2, axis=1)


def metric(name, d, base, samples, observed, lo=None, hi=None, extra=None):
    idx = d["club"] // 2 if name in ("points", "minutes") else np.arange(len(d["event"]))
    cut, ready = d["cut"][idx] + 900, d["ready"][idx]
    years = d["year"][idx]
    y = observed[:, None] if lo is None else observed[:, None] <= np.arange(lo, hi)
    require(lo is None or (observed.min() >= lo and observed.max() <= hi), "outcome outside grid")
    loss = {"reference": measure(name, base, y)}
    if extra is not None:
        loss["W219"] = measure(name, extra, y)

    def summarize(v):
        if name == "minutes":
            return v.mean(1)[:, None]
        if name == "winner":
            return ((v.sum(1) + 0.5) / (v.shape[1] + 1))[:, None]
        return ecdf(v, lo, hi)

    for k, v in samples.items():
        u = summarize(v)
        loss[k] = measure(name, u, y)
    sim = summarize(np.column_stack([samples["linked"], samples["repeat"]]))
    loss["both"] = measure(name, sim, y)
    weight = {}
    for k, delay in (("learned", 0), ("delayed", 172800)):
        result, w = fit(cut, ready, base, sim, y, delay)
        weight[k] = w
        loss[k] = measure(name, result, y)
    if name != "winner":
        # Unbiased estimate for the ideal, infinite-sample squared error.
        variance = (
            (samples["linked"].var(1, ddof=1) + samples["repeat"].var(1, ddof=1)) / (4 * DRAWS)
            if name == "minutes"
            else (sim * (1 - sim)).sum(1) / (2 * DRAWS - 1)
        )
        loss["fair"] = loss["both"] - variance
    out = {}
    for year in (2026, 2027):
        use = years == year
        frame = dict(cut=cut[use], event=d["event"][idx[use]])
        values = {k: v[use] for k, v in loss.items()}
        pairs = [(k, "reference") for k in ("linked", "both", "learned", "delayed")]
        pairs.extend([("linked", "history"), ("linked", "fixed")])
        if extra is not None:
            pairs.append(("both", "W219"))
        if name != "winner":
            pairs.append(("fair", "reference"))
        out[str(year)] = dict(
            n=int(use.sum()),
            means={k: v.mean() for k, v in values.items()},
            weights={k: v[use].mean() for k, v in weight.items()},
            tests=paired(frame, values, pairs),
            seed_delta=abs(values["linked"] - values["repeat"]).mean(),
        )
        print(name, year, out[str(year)]["means"], flush=True)
    return out


def unconditional(d, key, active):
    p = d[key] * d[active][:, None]
    p[:, 0] += 1 - d[active]
    return p


def run():
    d = read("evaluation")
    a, order = align(d)
    sims = {k: path_frame(d, k, order) for k in ARMS}

    def draw(key):
        return {k: v[key] for k, v in sims.items()}

    w = a["x"][1, d["club"], d["slot"]]
    reports = {}
    reports["winner"] = metric(
        "winner", d, d["p"][:, 101:].sum(1)[:, None], draw("winner"), d["margin"] > 0
    )
    reports["margin"] = metric(
        "margin", d, reference(d["p"], -100, -160, 160), draw("margin"), d["margin"], -160, 160
    )
    reports["total"] = metric(
        "total", d, reference(d["total_law"], 0, 0, 400), draw("total"), d["total"], 0, 400
    )
    reports["minutes"] = metric(
        "minutes", d, (w[:, 0] * w[:, 2])[:, None], draw("minutes"), d["y"][:, 0]
    )
    reports["points"] = metric(
        "points",
        d,
        reference(unconditional(d, "W202", "play"), 0, 0, 127),
        draw("points"),
        d["y"][:, 1],
        0,
        127,
        reference(unconditional(d, "W219", "other_play"), 0, 0, 127),
    )
    games = json.loads((HERE.parent / "teamplay/games.json").read_text())["results"]
    players = json.loads((HERE.parent / "teammates/scores.json").read_text())["results"]
    for year in ("2026", "2027"):
        for k in ("winner", "total"):
            np.testing.assert_allclose(
                reports[k][year]["means"]["reference"],
                games[year][k]["means"]["team"],
                rtol=0,
                atol=1e-10,
            )
        for k, ref in (("reference", "W202"), ("W219", "combined")):
            np.testing.assert_allclose(
                reports["points"][year]["means"][k],
                players[year]["rps"]["means"][ref],
                rtol=0,
                atol=1e-10,
            )
    write(
        ROOT / "score.json", dict(plan=PLAN, engine=checksum(HERE / "engine.json"), reports=reports)
    )


if __name__ == "__main__":
    run()
