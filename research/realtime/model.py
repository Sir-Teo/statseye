"""W313. Fit frozen weekly winner laws on previously released possession histories."""

import json

import numpy as np
from scipy.special import expit, ndtr

from research.arena.data import checksum, require
from research.combinations.source import write
from research.endgame.pregame import inputs
from research.walkforward.clock import monday

from .acquire import HERE, ROOT
from .archive import METHOD, panel, prefix_arg


def features(m, t, s, strength):
    m, t, s, strength = np.broadcast_arrays(m, t, s, strength)
    require(
        ((t > 0) & (t <= 120)).all()
        and np.isin(s, (-1, 0, 1)).all()
        and np.isfinite(m + strength).all(),
        "bad clock inputs",
    )
    scale = np.sqrt((t + 5) / 30)
    z = m / scale
    sign = np.sign(m)
    return np.stack(
        [
            z.clip(-6, 6),
            np.tanh(z),
            sign / scale,
            sign * (abs(m) == 3),
            sign * (abs(m) == 1),
            sign * (abs(m) == 2),
            sign * (t <= 15),
            strength / 8,
            strength / 8 * scale,
            s / scale,
            s,
            s * (abs(m) <= 3),
            s * (t <= 25),
        ],
        axis=-1,
    )


def normal(m, t):
    sd = 1.9 * np.sqrt(t / 30)
    return (ndtr((m - 0.5) / sd) + ndtr((m + 0.5) / sd)) * 0.5


def fit(x, y):
    n, steps, p = x.shape
    x = x.reshape(-1, p)
    y = np.repeat(y.astype(float), steps)
    beta = np.zeros(p)
    gram = np.eye(p) * steps * 2
    for _ in range(30):
        w = expit(x @ beta)
        delta = np.linalg.solve(
            x.T @ ((w * (1 - w))[:, None] * x) + gram, x.T @ (y - w) - gram @ beta
        )
        beta += delta
        if np.max(abs(delta)) < 1e-9:
            return beta
    raise ArithmeticError("logistic fit failed")


def training():
    d, _, _ = inputs()
    path = ROOT / "clocks.npz"
    ref = json.loads((HERE / "lag.json").read_text())
    require(checksum(path) == ref["panel"], "clock history drift")
    with np.load(path) as f:
        np.testing.assert_array_equal(f["event"], d["event"])
        clock = np.arange(5, 121, 5)
        ix = np.searchsorted(f["clock"], clock)
        np.testing.assert_array_equal(f["clock"][ix], clock)
        x = features(f["lead"][:, ix], clock, f["side"][:, ix], d["location"][:, None] * 48 / 46)
    return d, x


def estimate(q, d, x, outcomes):
    lookup = {e: i for i, e in enumerate(d["event"])}
    i = np.array([lookup[e] for e in q["event"]])[q["index"]]
    target = features(q["margin"], q["seconds"], q["side"], d["location"][i] * 48 / 46)
    week = monday(q["tip"][q["index"]])
    p = dict(normal=normal(q["margin"], q["seconds"]))
    audit = {}
    for k, cols in (("score", 7), ("context", x.shape[2])):
        pred = np.full(len(i), np.nan)
        for t in np.unique(week):
            use = (d["ready"] <= t) & d["valid"]
            rows = week == t
            require(d["ready"][use].max() <= t and not use[i[rows]].any(), "late update")
            beta = fit(x[use, :, :cols], outcomes[use])
            pred[rows] = expit(target[rows, :cols] @ beta)
            audit.setdefault(str(t), dict(games=int(use.sum()), last=int(d["ready"][use].max())))[
                k
            ] = beta.tolist()
        require(np.isfinite(pred).all(), "missing prediction")
        p[k] = pred
    return p, audit


def run(prefix=""):
    q = panel(prefix)
    d, x = training()
    outcomes = d["margin"] > 0
    p, audit = estimate(q, d, x, outcomes)
    pivot = int(np.median(q["tip"]))
    early = q["tip"][q["index"]] <= pivot
    mutated = dict(q, paid=1 - q["paid"], espn=1 - q["espn"], book=np.full_like(q["book"], np.nan))
    alternative, _ = estimate(mutated, d, x, np.where(d["ready"] > pivot, ~outcomes, outcomes))
    for k, v in p.items():
        np.testing.assert_array_equal(v[early], alternative[k][early])
    require((p["context"] != alternative["context"]).any(), "unresponsive audit")
    path = ROOT / (prefix + "prob.npz")
    np.savez(path, **p)
    write(
        ROOT / (prefix + "model.json"),
        dict(
            method=METHOD,
            archive=checksum(HERE / (prefix + "archive.json")),
            lag=checksum(HERE / "lag.json"),
            file=checksum(path),
            audit=int(early.sum()),
            fits=audit,
        ),
    )
    print(len(early), len(audit), int(early.sum()), flush=True)


if __name__ == "__main__":
    run(prefix_arg())
