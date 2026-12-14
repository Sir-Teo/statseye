"""W305. Substitute historical two-minute finishes for paired random possessions."""

import io
import json
import os
import subprocess
import tempfile

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.paths import engine
from research.paths.data import SLOTS, read
from research.walkforward.clock import monday

from .data import HERE, PLAN, ROOT, load


def compile_sampler():
    ROOT.mkdir(parents=True, exist_ok=True)
    pin = json.loads((engine.HERE / "engine.json").read_text())
    require(checksum(engine.HERE / "path.cpp") == pin["kernel"], "base simulator drift")
    with tempfile.TemporaryDirectory(dir=ROOT) as temp:
        name = temp + "/finish"
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-std=c++17",
                "-O3",
                "-Wall",
                "-Wextra",
                "-Werror",
                str(HERE / "finish.cpp"),
                "-o",
                name,
            ],
            check=True,
        )
        os.replace(name, ROOT / "finish")


def history(d, at, lag=0):
    require(lag >= 0, "negative release lag")
    ix = np.flatnonzero(d["valid"] & (d["ready"] + lag * 3600 <= at))
    require(
        0 < len(ix) <= 100000 and abs(d["lead"][ix, 0]).max() < 128,
        "missing history or oversized lead",
    )
    lead = d["lead"][ix, 0].astype(np.int8).view(np.uint8)
    v = np.column_stack([lead, d["lengths"][ix], d["seq"][ix].reshape(len(ix), 320)]).astype(
        np.uint8
    )
    return v


def simulate(a, indices, bank, *, draws, seed=290, replace=True, trace=False, overrides=None):
    require(
        type(draws) is int
        and 1 <= len(indices) * draws <= 65536
        and (not trace or draws * len(indices) == 1)
        and (not overrides or len(indices) == 1)
        and bank.shape == (len(bank), 322)
        and bank.dtype == np.uint8
        and len(bank) > 0,
        "bad request",
    )
    raw = bank.tobytes() + b"".join(engine.record(a, i, 1, seed, overrides) for i in indices)
    run = subprocess.run(
        [str(ROOT / "finish"), str(len(bank)), str(draws), str(int(replace)), str(int(trace))],
        input=raw,
        capture_output=True,
    )
    if run.returncode:
        raise RuntimeError(run.stderr.decode())
    data = np.frombuffer(run.stdout, dtype="=u2").reshape(len(indices), draws, 12 + 2 * SLOTS * 8)
    m = data[:, :, :12]
    b = data[:, :, 12:].reshape(len(indices), draws, 2, SLOTS, 8)
    engine.audit(m, b)
    return m, b, np.loadtxt(io.BytesIO(run.stderr), dtype=int) if trace else None


def run():
    d = load()
    a = read("pregame")
    dates = dict(zip(d["event"], d["cut"], strict=True))
    boundary = monday(np.array([dates[e] for e in a["event"]]) + 900)
    compile_sampler()
    bank = history(d, boundary.min())
    engine.compile_engine()
    tests = [0, 430, 855, 1552]
    m, b, _ = simulate(a, tests, bank, draws=512, replace=False)
    p, q, _ = engine.simulate(a, tests, draws=512)
    np.testing.assert_array_equal(m, p)
    np.testing.assert_array_equal(b, q)
    meta = np.empty((len(boundary), 512, 12), np.uint16)
    player = np.empty((a["counts"].sum(), 512, 2), np.uint8)
    start = np.r_[0, a["counts"].cumsum()]
    sizes = []
    for t in np.unique(boundary):
        rows = np.flatnonzero(boundary == t)
        bank = history(d, t)
        sizes.append(len(bank))
        for ix in np.array_split(rows, 1 + len(rows) // 32):
            for j, seed in enumerate((290, 291)):
                m, b, _ = simulate(a, ix, bank, draws=256, seed=seed)
                part = slice(256 * j, 256 * (j + 1))
                meta[ix, part] = m
                for pos, i in enumerate(ix):
                    for side in (0, 1):
                        k = 2 * i + side
                        v = b[pos, :, side, : a["counts"][k], :2]
                        require(v.max() < 256, "storage overflow")
                        player[start[k] : start[k + 1], part] = v.transpose(1, 0, 2)
    old = np.concatenate([engine.paths(k)["meta"] for k in ("linked", "repeat")], axis=1)
    np.testing.assert_array_equal(meta[:, :, 6:], old[:, :, 6:])
    path = ROOT / "paths.npz"
    np.savez(path, meta=meta, player=player, event=a["event"])
    write(
        ROOT / "sampler.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "data.json"),
            kernel=checksum(HERE / "finish.cpp"),
            original=checksum(engine.HERE / "engine.json"),
            file=checksum(path),
            games=len(boundary),
            draws=meta.shape[0] * meta.shape[1],
            min_history=min(sizes),
            max_history=max(sizes),
            minutes=float(player[:, :, 0].mean()),
            points=float(player[:, :, 1].mean()),
            overtime=(meta[:, :, 0] > 0).mean(),
            total=meta[:, :, 4:6].sum(2).mean(),
        ),
    )
    print("Complete", meta.shape, flush=True)


if __name__ == "__main__":
    run()
