"""W297–298. Learn residual covariance on released games and test new thresholds."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.lateprops.quotes import decision, inputs
from research.walkforward.clock import blocks, monday

from .data import HERE, ROOT, read
from .overtime import FOLLOW
from .pairs import association
from .score import align, path_frame, unconditional


def covariance(p, q, rho):
    scale = np.sqrt(p * (1 - p) * q * (1 - q))
    lower = np.maximum(p + q - 1, 0)
    upper = np.minimum(p, q)
    bound = 0.001 * (upper - lower)
    both = np.clip(p * q + scale * rho, lower + bound, upper - bound)
    result = np.stack((1 - p - q + both, q - both, p - both, both), axis=1).reshape(-1, 2, 2)
    np.testing.assert_allclose(result[:, 1].sum(1), p, atol=1e-12)
    np.testing.assert_allclose(result[:, :, 1].sum(1), q, atol=1e-12)
    require((result > 0).all(), "invalid joint support")
    return result


def learn(d, delay):
    p, q = d["p"], d["q"]
    target = (d["y"] - p) * (d["z"] - q)
    scale = np.sqrt(p * (1 - p) * q * (1 - q))
    x = d["x"]
    release = d["ready"] + delay * 3600
    require((release > d["cut"]).all() and np.isfinite(x).all(), "invalid inputs")
    result = {k: np.zeros(len(q)) for k in ("independent", "pooled", "constant", "role", "paths")}
    cols = dict(constant=1, role=x.shape[1] - 1, paths=x.shape[1])
    numerator, denominator = 0.0, 25.0
    # Linear projection of the observed covariance on scale times features.
    # A penalty of 100 applies in units where maximum scale equals one.
    gram = 100 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    for t, rows, past in blocks(monday(d["cut"]), release):
        if len(past):
            require(release[past].max() <= t, "late label")
            numerator += target[past].sum()
            denominator += scale[past].sum()
            v = 4 * scale[past, None] * x[past]
            gram += v.T @ v
            rhs += v.T @ (4 * target[past])
        result["pooled"][rows] = numerator / denominator
        for k, n in cols.items():
            result[k][rows] = x[rows, :n] @ np.linalg.solve(gram[:n, :n], rhs[:n])
    return result


def evaluate(d, rho, mask):
    p, q, y, z = (d[k][mask] for k in ("p", "q", "y", "z"))
    f = {k: d[k][mask] for k in ("event", "cut")}
    loss = {}
    for k, r in rho.items():
        tab = covariance(p, q, r[mask])
        log = -np.log(tab[np.arange(len(y)), y.astype(int)])
        loss[k] = (1 - z) * log[:, 0] + z * log[:, 1]
    tests = paired(
        f,
        loss,
        [(k, b) for k in ("constant", "role", "paths") for b in ("pooled", "independent")]
        + [("paths", "role"), ("pooled", "independent")],
    )
    return dict(
        n=len(p),
        games=len(set(f["event"])),
        means={k: v.mean() for k, v in loss.items()},
        tests=tests,
        passed={
            k: all(
                tests[k + "_vs_" + b][g]["interval"][1] < 0
                for b in ("pooled", "independent")
                for g in ("game", "week")
            )
            for k in ("role", "paths", "constant")
        },
    )


def frame(d):
    a, order = align(d)
    x = a["x"][1, d["club"], d["slot"]]
    mask = x[:, 0] >= 0.70
    club = d["club"][mask]
    i = club // 2
    home = club % 2 == 0
    p = d["p"][i, 101:].sum(1)
    p = np.where(home, p, 1 - p)
    tails = 1 - unconditional(d, "W202", "play")[mask].cumsum(1)[:, :-1]
    line = np.abs(tails - 0.5).argmin(1) + 1
    q = tails[np.arange(len(line)), line - 1]
    sims = [path_frame(d, k, order) for k in ("linked", "repeat")]
    won = np.column_stack([v["winner"][i] == home[:, None] for v in sims])
    over = np.column_stack([v["points"][mask] >= line[:, None] for v in sims])
    odds = association(won, over)
    play, start, m, points = x[mask, :4].T
    features = np.column_stack(
        (
            np.ones(len(p)),
            (m - 24) / 10,
            (points - 12) / 10,
            (play - 0.9) * 5,
            start - 0.5,
            abs(p - 0.5) * 2,
            (odds - 0.3) * 2,
        )
    )
    return dict(
        p=p,
        q=q,
        y=(d["margin"][i] > 0) == home,
        z=d["y"][mask, 1] >= line,
        event=d["event"][i],
        cut=d["cut"][i] + 900,
        year=d["year"][i],
        pid=d["pid"][mask],
        ready=d["ready"][i],
        x=features,
    )


def quoted(d, rho):
    tab, book, bars = inputs()
    f, _ = decision(book, tab, bars, 14)
    ids = {(e, p): j for j, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(ids) == len(d["event"]), "ambiguous player")
    rows = np.array([ids.get(k, -1) for k in zip(f["event"], f["pid"], strict=True)])
    keep = (rows >= 0) & (f["stat"] == "pts")
    i = rows[keep]
    np.testing.assert_array_equal(d["cut"][i] + 60, f["cut"][keep])
    ref = {k: d[k][i] for k in ("p", "y", "event")}
    ref.update(q=f["midpoint"][keep], z=f["paid"][keep], cut=f["cut"][keep])
    hard = f["played"][keep] & np.isin(ref["z"], [0.0, 1.0])
    return {
        k: evaluate(ref, {name: v[i] for name, v in rho.items()}, m)
        for k, m in (("all", np.ones(len(i), bool)), ("binary", hard))
    }


def run():
    require(checksum(HERE / "followup.md") == FOLLOW, "design drift")
    d = frame(read("evaluation"))
    prior = json.loads((HERE / "pairs.json").read_text())
    results = {}
    pivot = np.median(monday(d["cut"]))
    early = monday(d["cut"]) <= pivot
    for delay in (0, 48):
        rho = learn(d, delay)
        alt = learn(dict(d, z=np.where(d["ready"] + delay * 3600 > pivot, ~d["z"], d["z"])), delay)
        for k in rho:
            np.testing.assert_array_equal(rho[k][early], alt[k][early])
        require((rho["paths"] != alt["paths"]).any(), "ineffective mutation")
        for y in (2026, 2027):
            r = evaluate(d, rho, d["year"] == y)
            if not delay:
                for key in ("independent", "pooled"):
                    np.testing.assert_allclose(
                        r["means"][key], prior["results"][str(y)]["means"][key], atol=1e-12, rtol=0
                    )
            print(delay, y, r["means"], r["passed"], flush=True)
            results[f"{y}_{delay}"] = r
        if not delay:
            results["contracts"] = quoted(d, rho)
    write(
        ROOT / "transfer.json",
        dict(
            plan=FOLLOW,
            pairs=checksum(HERE / "pairs.json"),
            market=checksum(HERE / "market.json"),
            results=results,
            audit=int(early.sum()),
        ),
    )


if __name__ == "__main__":
    run()
