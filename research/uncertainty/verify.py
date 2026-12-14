"""W60. Verify the complete import offline before grading, including every source."""

import argparse
import fcntl
import json
import os
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.prior.archive import Cache
from statseye.core import canonical, digest

from .archive import old_bars, one, population
from .execution import run
from .replay import HERE, ROOT


def inputs():
    paths = [
        *HERE.glob("*.py"),
        *HERE.glob("*.md"),
        HERE / "nba.json",
        Path("src/statseye/uncertainty.py"),
        Path("src/statseye/margin.py"),
        *(
            Path("research") / p
            for p in (
                "margins/market.py",
                "margins/model.py",
                "flow/features.py",
                "flow/archive.py",
                "bridge/meta.py",
                "prior/archive.py",
                "edge/execution.py",
                "winners/strength.py",
                "walkforward/longrun.py",
                "walkforward/clock.py",
                "execution/bars.py",
            )
        ),
    ]
    return digest(
        canonical(
            {
                str(p.relative_to(Path.cwd()) if p.is_absolute() else p): checksum(p)
                for p in paths
                if p.name != "README.md"
            }
        )
    )


def validate(rows, old, cache, dest, manifest):
    require(os.environ.get("STATSEYE_OFFLINE") == "1", "offline replay required")
    require(
        checksum(dest) == manifest["panel"] and digest(canonical(rows)) == manifest["selection"],
        "selection or panel drift",
    )
    with np.load(dest) as panel:
        bars = panel["bars"]
        require(bars.shape == (len(rows), 10, 5), "shape drift")
        for item, row in zip(bars, rows, strict=True):
            require(
                np.array_equal(item, one(row, old, cache), equal_nan=True), "bar drift " + row[3]
            )
    require(len(cache.hashes) == len(rows) - manifest["reuse"], "missing request")


def main(wait, pin):
    os.environ["STATSEYE_OFFLINE"] = "1"
    with (ROOT / "acquisition.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH | (0 if wait else fcntl.LOCK_NB))
        state = json.loads((ROOT / "progress.json").read_text())
        require(
            "error" not in state and state["completed"] == state["contracts"], "incomplete archive"
        )
        require(pin is None or inputs() == pin, "grader changed")
        manifest = json.loads((ROOT / "archive.json").read_text())
        require(all(state[k] == v for k, v in manifest.items()), "manifest mismatch")
        if (HERE / "archive.json").is_file():
            require(manifest == json.loads((HERE / "archive.json").read_text()), "archive drift")
        cache = Cache(ROOT / "candles")
        validate(population(), old_bars(), cache, ROOT / "prior.npz", manifest)
        require(
            cache.hashes == json.loads((ROOT / "sources.json").read_text()), "source hashes changed"
        )
        print("Verified", len(cache.hashes), "responses", flush=True)
        run(True)
        evidence = dict(
            grader=inputs(),
            archive=checksum(ROOT / "archive.json"),
            report=checksum(ROOT / "earlier.json"),
        )
        (ROOT / "verified.json").write_text(canonical(evidence) + "\n")
        print(evidence, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--pin")
    args = parser.parse_args()
    main(args.wait, args.pin)
