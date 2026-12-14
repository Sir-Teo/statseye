"""Run one architecture family and save per-case evidence in the ignored data folder."""

import argparse
import json
import platform
import time
from pathlib import Path

import numpy as np
import scipy
import sklearn
from threadpoolctl import threadpool_limits

from .data import HERE, PROTOCOL, checksum, load, require
from .metrics import peak_mib

TARGETS = {"nba": [2025, 2026, 2027], "older": [2020, 2021], "nfl": [2022, 2023, 2024, 2025]}


def run(kind, tag, folder):
    if kind == "games":
        from . import games as experiment
    else:
        from . import players as experiment

        require(tag != "nfl", "no NFL player sample")
    t = time.perf_counter()
    data = load(folder, tag)
    years = TARGETS[tag]
    predictions, keys, elapsed = experiment.run(data, years, tag, folder)
    groups = {"primary": years[:2], "partial": [2027]} if tag == "nba" else {"transfer": years}
    reports = {k: experiment.report(predictions, keys, v) for k, v in groups.items()}
    filename = folder / f"{kind}-{tag}.npz"
    np.savez(filename, **predictions)
    obj = {
        "protocol": PROTOCOL,
        "input": checksum(folder / f"{tag}.npz"),
        "evidence": checksum(filename),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "sklearn": sklearn.__version__,
        "platform": platform.platform(),
        "kind": kind,
        "tag": tag,
        "reports": reports,
        "timing_seconds": elapsed,
        "peak_mib": peak_mib(),
        "wall_seconds": time.perf_counter() - t,
        "source": {p.name: checksum(p) for p in sorted(HERE.glob("*.py"))},
    }
    if kind == "players" and tag == "nba":
        obj["probabilities"] = checksum(folder / "prop-probabilities.npz")
    (folder / f"{kind}-{tag}.json").write_text(
        json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(kind, tag, round(obj["wall_seconds"], 2), round(obj["peak_mib"], 1), "MiB", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=("games", "players"))
    p.add_argument("tag", choices=TARGETS)
    p.add_argument("--folder", type=Path, default=Path(".data/arena"))
    args = p.parse_args()
    with threadpool_limits(limits=1):
        run(args.kind, args.tag, args.folder)
