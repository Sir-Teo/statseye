"""W290. Chunked CPU path generator with deterministic game-local streams."""

import hashlib
import io
import json
import os
import subprocess
import tempfile

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from .data import HERE, MAX, PLAN, ROOT, SLOTS, read

FIELDS = ("minutes", "points", "rebounds", "assists", "threes", "attempts", "makes", "free_throws")
DRAWS = 256
ARMS = dict(history=(0, 290, 0.35), fixed=(1, 290, 0), linked=(1, 290, 0.35), repeat=(1, 291, 0.35))


def compile_engine():
    ROOT.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as folder:
        binary = folder + "/path"
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++17",
                "-O3",
                "-Wall",
                "-Wextra",
                "-Werror",
                str(HERE / "path.cpp"),
                "-o",
                binary,
            ],
            check=True,
        )
        os.replace(binary, ROOT / "path")


def record(a, i, arm, seed, overrides=None):
    counts = a["counts"][2 * i : 2 * i + 2]
    x = a["x"][arm, 2 * i : 2 * i + 2].copy()
    q = a["q"][arm, 2 * i : 2 * i + 2]
    require(
        x.shape == (2, MAX, 8)
        and q.shape == (2, MAX + 1, MAX + 1)
        and counts.shape == (2,)
        and counts.dtype.kind in "iu"
        and ((counts >= 1) & (counts <= MAX)).all(),
        "roster size",
    )
    require(
        np.isfinite(x).all()
        and (x >= 0).all()
        and (x[:, :, :2] <= 1).all()
        and (x[:, :, 2] <= 48).all()
        and (x <= 200).all()
        and (q >= 0).all()
        and np.allclose(q.sum((1, 2)), 1, atol=1e-9, rtol=0),
        "bad inputs",
    )
    for j, n in enumerate(counts):
        require(
            not x[j, n:].any()
            and not q[j, n + 1 :].any()
            and not q[j, :, n + 1 :].any()
            and not q[j].diagonal()[:n].any(),
            "padding or self-pair",
        )
    # Compute the reference before applying requested scenario overrides.
    quality = np.clip((x[:, :, 3] + 1.84) / (x[:, :, 2] + 4) - 0.46, -0.35, 0.55)
    ref = (x[:, :, 0] * x[:, :, 2] * quality).sum(1)
    for (side, slot), p in (overrides or {}).items():
        require(side in (0, 1) and 0 <= slot < counts[side] and 0 <= p <= 1, "invalid override")
        x[side, slot, 0] = p
    game = a["game"][i]
    require(
        game.shape == (2,) and np.isfinite(game).all() and 0 < game[0] < 500 and abs(game[1]) < 200,
        "game parameters",
    )
    key = hashlib.blake2b(f"{a['event'][i]}|{seed}".encode(), digest_size=8).digest()
    return key + np.concatenate((game, counts, ref, x.ravel(), q.ravel())).astype("=f8").tobytes()


def audit(meta, boxes):
    ot = meta[:, :, 0].astype(int)
    duration = 48 + 5 * ot
    m, p, r, a, three, shots, makes, ft = np.moveaxis(boxes, -1, 0)
    require(
        (m <= duration[:, :, None, None]).all()
        and (m.sum(3) == (5 * duration)[:, :, None]).all()
        and ((m > 0).sum(3) == meta[:, :, 10:12]).all(),
        "minute budget",
    )
    require(
        ((m > 0) | ~boxes.any(axis=4)).all()
        and (makes <= shots).all()
        and (three <= makes).all()
        and (p == 2 * makes + three + ft).all()
        and (a.sum(3) <= makes.sum(3)).all(),
        "illegal box",
    )
    require((r.sum((2, 3)) == (shots - makes).sum((2, 3))).all(), "rebounds")
    require(
        (meta[:, :, 4:6] == p.sum(3)).all()
        and (meta[:, :, 4] != meta[:, :, 5]).all()
        and ((ot > 0) == (meta[:, :, 2] == meta[:, :, 3])).all()
        and (meta[:, :, 4:6] >= meta[:, :, 2:4]).all(),
        "score mismatch",
    )


def simulate(a, indices, *, draws, arm=1, seed=290, strength=0.35, trace=False, overrides=None):
    require(
        type(draws) is int
        and 1 <= draws <= 65536
        and 0 < len(indices)
        and len(indices) * draws <= 65536
        and (not trace or len(indices) * draws == 1)
        and (not overrides or len(indices) == 1)
        and arm in (0, 1)
        and 0 <= strength <= 1,
        "invalid request",
    )
    raw = b"".join(record(a, i, arm, seed, overrides) for i in indices)
    run = subprocess.run(
        [str(ROOT / "path"), str(draws), str(strength), str(int(trace))],
        input=raw,
        capture_output=True,
    )
    if run.returncode:
        raise RuntimeError(run.stderr.decode())
    data = np.frombuffer(run.stdout, dtype="=u2").reshape(len(indices), draws, 12 + 2 * SLOTS * 8)
    meta = data[:, :, :12]
    boxes = data[:, :, 12:].reshape(len(indices), draws, 2, SLOTS, 8)
    audit(meta, boxes)
    timeline = np.loadtxt(io.BytesIO(run.stderr), dtype=int) if trace else None
    return meta, boxes, timeline


def replay(a, name):
    arm, seed, strength = ARMS[name]
    indices = np.arange(len(a["event"]))
    rows = []
    counts = []
    for ix in np.array_split(indices, 1 + len(indices) // 32):
        meta, box, _ = simulate(a, ix, draws=DRAWS, arm=arm, seed=seed, strength=strength)
        # Keep candidate paths only, after auditing all anonymous contributions.
        for j, i in enumerate(ix):
            for t in (0, 1):
                n = a["counts"][2 * i + t]
                v = box[j, :, t, :n, :6]
                require(v.max() < 256, "storage overflow")
                rows.append(v.transpose(1, 0, 2).astype(np.uint8))
        counts.append(meta.copy())
    meta = np.concatenate(counts)
    box = np.concatenate(rows)
    path = ROOT / (name + ".npz")
    np.savez(path, event=a["event"], meta=meta, box=box)
    print(name, len(box), meta[:, :, 1].mean(), meta[:, :, 4:6].sum(2).mean(), flush=True)
    return dict(
        file=checksum(path),
        draws=int(meta.shape[0] * meta.shape[1]),
        pace=meta[:, :, 1].mean(),
        overtime=(meta[:, :, 0] > 0).mean(),
        mean_total=meta[:, :, 4:6].sum(2).mean(),
        changes=meta[:, :, 6:8].mean(),
        first=meta[:, :, 8:10].mean(),
        active=meta[:, :, 10:12].mean(),
    )


def run():
    compile_engine()
    a = read("pregame")
    for ix in ([0, 1, 2], [409, 1012, 1500]):
        m, b, _ = simulate(a, ix, draws=64)
        p, q, _ = simulate(a, ix[::-1], draws=256)
        np.testing.assert_array_equal(m, p[::-1, :64])
        np.testing.assert_array_equal(b, q[::-1, :64])
    results = {k: replay(a, k) for k in ARMS}
    write(
        ROOT / "engine.json",
        dict(
            plan=PLAN,
            data=checksum(HERE / "data.json"),
            kernel=checksum(HERE / "path.cpp"),
            results=results,
        ),
    )


def paths(k):
    path = ROOT / (k + ".npz")
    pin = json.loads((HERE / "engine.json").read_text())
    require(
        checksum(path) == pin["results"][k]["file"]
        and checksum(HERE / "path.cpp") == pin["kernel"]
        and checksum(HERE / "data.json") == pin["data"],
        "path drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
