"""Ridge-adjusted offensive and defensive player effects from released possessions."""

import json
from collections import defaultdict, deque

import numpy as np
from scipy.sparse import csr_matrix, eye
from scipy.sparse.linalg import cg

from research.arena.data import checksum, require
from research.walkforward.clock import blocks, monday

from .data import HERE, ROOT, save

DAY = 86400
BASE = np.array([1.14, 0.13, 0.9, 0.37])
VARIANTS = ("full", "relaxed", "delayed")


def load():
    pin = json.loads((ROOT / "design.json").read_text())
    require(
        pin["plan"] == checksum(HERE / "plan.md")
        and pin["sources"] == checksum(HERE / "sources.json")
        and pin["file"] == checksum(ROOT / "design.npz"),
        "possession design drift",
    )
    return dict(np.load(ROOT / "design.npz"))


def equations(players, n, totals, side, bonus, count, weight):
    """One offense and one opponent effect per player. Defense is points allowed."""
    ids = players.copy()
    ids[:, 5:] += count
    z = csr_matrix(
        (np.ones(ids.size), ids.ravel(), np.arange(0, ids.size + 1, 10)),
        shape=(len(ids), 2 * count),
    )
    target = totals - n[:, None] * BASE
    target[:, 0] -= n * (1 - 2 * side) * bonus / 200
    return (z.T @ z.multiply((weight * n)[:, None])).tocsr(), z.T @ (weight[:, None] * target)


def solve(gram, rhs, prev):
    system = gram + 3000 * eye(gram.shape[0], format="csr")
    out = np.zeros_like(prev)
    for j, y in enumerate(rhs.T):
        out[:, j], code = cg(system, y, x0=prev[:, j], rtol=1e-9)
        require(code == 0, "player convergence")
    return out


def ratings(d, relaxed=False, lag=0, embargo=None):
    release = d["ready"] + lag
    include = np.isfinite(d["pace"]) if relaxed else d["exact"]
    ready = np.where(include, release, np.inf)
    if embargo is not None:
        ready = np.maximum(ready, embargo)
    n = len(d["person"])
    gram = csr_matrix((2 * n, 2 * n))
    rhs = np.zeros((2 * n, 4))
    beta = np.zeros_like(rhs)
    x = np.zeros((len(ready), 2, 9))
    own = np.zeros((len(d["pg"]), 8))
    hist = defaultdict(lambda: deque(maxlen=10))
    g = d["gi"]
    clubs = np.column_stack([d["home"], d["away"]])
    require(np.all(np.diff(g) >= 0) and np.all(np.diff(d["pg"]) >= 0), "game order")
    player = np.searchsorted(d["pg"], np.arange(len(ready) + 1))
    edges = np.searchsorted(g, np.arange(len(ready) + 1))
    prev = None
    last = -1
    log = []
    for week, rows, added in blocks(monday(d["cut"]), ready):
        if prev is not None:
            decay = 0.5 ** ((week - prev) / (365 * DAY))
            gram *= decay
            rhs *= decay
        prev = week
        if len(added):
            last = int(ready[added].max())
            require(last <= week, "late possession")
            ix = np.concatenate([np.arange(edges[i], edges[i + 1]) for i in added])
            require(np.isin(g[ix], added).all(), "misaligned history")
            w = 0.5 ** ((week - release[g[ix]]) / (365 * DAY))
            a, b = equations(
                d["players"][ix], d["n"][ix], d["y"][ix], d["side"][ix], d["bonus"][g[ix]], n, w
            )
            gram += a
            rhs += b
            for i in added:
                for team in clubs[i]:
                    hist[team].append(d["pace"][i] - 100)
        if player[rows[-1] + 1] == player[rows[0]]:
            continue
        beta = solve(gram, rhs, beta)
        log.append(dict(week=int(week), last=last, added=len(added)))
        for i in rows:
            s = slice(player[i], player[i + 1])
            p = d["player"][s]
            own[s] = 100 * np.column_stack((beta[p], beta[p + n]))
            for side, team in enumerate(clubs[i]):
                h = hist[team]
                x[i, side, 8] = sum(h) / max(1, len(h))
                mask = d["club"][s] == 2 * i + side
                if mask.any():
                    x[i, side, :8] = d["w"][s][mask] @ own[s][mask]
    return x, own, log


def run():
    d = load()
    files = {}
    logs = {}
    for name in VARIANTS:
        x, own, log = ratings(d, name == "relaxed", 2 * DAY if name == "delayed" else 0)
        path = ROOT / (name + ".npz")
        np.savez(path, x=x, own=own)
        logs[name] = log
        files[name] = checksum(path)
        print(name, len(log), np.std(x[np.unique(d["pg"])], axis=(0, 1)), flush=True)
    cutoff = int(np.datetime64("2026-01-12", "s").astype(int))
    earlier = d["cut"] <= cutoff
    future = d["ready"] > cutoff
    require(np.any(earlier & future & d["exact"]), "no pending results")
    alt = dict(d, y=d["y"].copy(), pace=d["pace"].copy(), w=d["w"].copy())
    alt["y"][future[d["gi"]]] += 3
    alt["pace"][future & d["exact"]] += 30
    alt["w"][~earlier[d["pg"]]] = 0
    a, b, _ = ratings(alt)
    with np.load(ROOT / "full.npz") as f:
        require(
            np.array_equal(a[earlier], f["x"][earlier])
            and np.array_equal(b[earlier[d["pg"]]], f["own"][earlier[d["pg"]]]),
            "future effect",
        )
        changed = int(np.any(a != f["x"], axis=(1, 2)).sum())
    require(changed > 0, "ineffective audit")
    save(
        "ratings",
        dict(
            design=checksum(ROOT / "design.json"),
            files=files,
            windows=logs["full"],
            audit=dict(
                cut=cutoff,
                changed=changed,
                prior=int(earlier[d["pg"]].sum()),
                pending=int((earlier & future & d["exact"]).sum()),
            ),
        ),
    )


def features(name):
    ref = json.loads((ROOT / "ratings.json").read_text())
    path = ROOT / (name + ".npz")
    require(
        ref["design"] == checksum(ROOT / "design.json") and checksum(path) == ref["files"][name],
        "rating drift",
    )
    return dict(np.load(path))


if __name__ == "__main__":
    run()
