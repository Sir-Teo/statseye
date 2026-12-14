"""W426. Freeze release-gated correction vectors and check the live feature path."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.halftime.export import FREEZE
from statseye.residual import residual_replay

from .panel import HERE, ROOT, groups, load
from .retained import context, features, labels

PLAN = "734d3bc08f3443e7fc3c666c7f4bccbe9d8caad5f5b750ac792e383792236bb1"
ARMS = ("quotes", "solo", "half", "role")
HORIZONS = {1: "one", 3: "three", 5: "retained"}


def designs(d):
    q = context(d)

    # Only the arms with available W361 priors are used.
    def gap(k):
        return (d[k] - d["market"]).clip(-0.1, 0.1)

    return dict(
        quotes=q,
        solo=gap("role")[:, None],
        role=np.column_stack((q, gap("role"))),
        half=np.column_stack((q, gap("half"))),
    )


def vector(lines, past):
    """One game, including valid wider prices. The caller filters predictions to tight."""
    require(
        all(r["key"] for r in lines) and len({r["key"] for r in lines}) == len(lines),
        "duplicate question",
    )
    n = len(lines)
    require(n > 0, "no quotes")
    bars = np.full((n, 4, 5), np.nan)
    for i, r in enumerate(lines):
        bars[i, 3, :2] = r["asks"]
        for h in (1, 3):
            prior = past[h].get(r["key"])
            if prior is not None:
                require(
                    (prior["pid"], prior["strike"]) == (r["pid"], r["strike"]), "changed strike"
                )
                bars[i, 3 - h, :2] = prior["asks"]
    _, ids = np.unique([r["pid"] for r in lines], return_inverse=True)
    d = dict(
        bars=bars,
        stat=np.full(n, "pts"),
        participant=ids,
        **{
            name: np.array([r[column] for r in lines])
            for name, column in (
                ("market", "mid"),
                ("strike", "strike"),
                ("half", "half"),
                ("role", "role"),
            )
        },
    )
    np.testing.assert_allclose(
        d["market"], (1 + bars[:, 3, 0] - bars[:, 3, 1]) / 2, atol=1e-12, rtol=0
    )
    return designs(d)


def fit(x, t, ready, y):
    require(ready.max() < FREEZE, "future feedback")
    plus = np.vstack([x, np.zeros(x.shape[1])])
    out = np.empty(len(t))
    for batch in residual_replay(
        plus,
        np.r_[t, FREEZE],
        np.r_[ready, FREEZE + 1],
        np.zeros(len(t) + 1),
        np.r_[y.clip(-0.05, 0.05), 0.0],
        penalty=1,
        max_change=0.01,
    ):
        if batch.indices[0] == len(t):
            require(len(batch.indices) == 1 and batch.released == len(t), "incomplete freeze")
            return out, batch.coefficients
        out[batch.indices] = batch.forecast
    raise ValueError("no snapshot")


def issue(lines, past, weights):
    if not lines:
        return []
    x = vector(lines, past)
    pred = {k: {a: x[a] @ np.array(z[a]) for a in ARMS} for k, z in weights.items()}
    result = []
    for i, r in enumerate(lines):
        q = r["mid"]
        if r["width"] <= 0.010000001:
            changes = {
                k: {
                    a: float(np.clip(v[i], max(-q, -0.01), min(1 - q, 0.01)))
                    for a, v in vals.items()
                }
                for k, vals in pred.items()
            }
            result.append(
                dict(key=r["key"], pid=r["pid"], strike=r["strike"], mid=q, changes=changes)
            )
    return result


def verify(d, x, tight):
    points = d["stat"] == "pts"
    n = games = 0
    tight_ids = np.cumsum(tight) - 1
    for game in np.unique(d["event"][points]):
        rows = np.flatnonzero(points & (d["event"] == game))
        lines = []
        past = {1: {}, 3: {}}
        for i in rows:
            ident = dict(key=d["ticker"][i], pid=d["pid"][i], strike=d["strike"][i])
            lines.append(
                dict(
                    **ident,
                    mid=d["market"][i],
                    asks=d["bars"][i, 3, :2],
                    role=d["role"][i],
                    half=d["half"][i],
                )
            )
            for h in past:
                asks = d["bars"][i, 3 - h, :2]
                if np.isfinite(asks).all():
                    past[h][ident["key"]] = dict(**ident, asks=asks)
        z = vector(lines, past)
        keep = tight[rows]
        for k in ARMS:
            np.testing.assert_allclose(z[k][keep], x[k][tight_ids[rows[keep]]], atol=1e-12, rtol=0)
        n += int(keep.sum())
        games += int(keep.any())
    require(n == (tight & points).sum(), "incomplete points")
    return dict(tight_points=n, games=games)


def run():
    require(checksum(HERE / "forward.md") == PLAN, "changed pilot")
    d = load()
    tight = groups(d)["tight"]
    sample = {k: v[tight] for k, v in d.items()}
    x = features(dict(sample, prior=sample["market"]), context(d)[tight])
    check = verify(d, x, tight)
    y = labels(sample)
    ref = json.loads((HERE / "retained.json").read_text())
    src = ROOT / "retained.npz"
    require(ref["file"] == checksum(src), "changed original")
    weights = {}
    history = {}
    with np.load(src) as f:
        np.testing.assert_array_equal(f["ticker"], sample["ticker"])
        t = sample["cut"]
        for h, name in HORIZONS.items():
            z = weights[str(h)] = {}
            predictions = {}
            for arm in ARMS:
                raw, beta = fit(x[arm], t, t + (h + 1) * 60, y[name])
                predictions[arm] = np.clip(raw, -sample["market"], 1 - sample["market"])
                z[arm] = beta.tolist()
            np.testing.assert_array_equal(predictions["role"], f[name])
            history[str(h)] = {}
            for era, m in (("earlier", ~sample["recent"]), ("recent", sample["recent"])):
                ix = m & (sample["stat"] == "pts")
                v = y[name][ix]
                pred = predictions["role"][ix]
                history[str(h)][era] = dict(
                    n=len(v),
                    moved=int((v != 0).sum()),
                    correct=int((pred * v > 0).sum()),
                    mse=dict(
                        zero=(v**2).mean(),
                        **{k: np.mean((a[ix] - v) ** 2) for k, a in predictions.items()},
                    ),
                )
    write(
        ROOT / "freeze.json",
        dict(
            plan=PLAN,
            through=FREEZE,
            source=checksum(HERE / "retained.json"),
            weights=weights,
            points=history,
            check=check,
            n=len(t),
        ),
    )
    print(check, history["5"])


if __name__ == "__main__":
    run()
