"""Start the single-slate public receipt recorder in the current login only."""

import json
import os
import plistlib
import subprocess
import sys
import time

from research.arena.data import require

from .receipt import DAY, DIRECTORY, TRIAL

LABEL = "local.statseye.receipts." + DAY


def run():
    trial = json.loads(TRIAL.read_text())
    require(time.time() < max(r["tip"] for r in trial["rows"].values()) + 14400, "slate ended")
    require(sys.platform == "darwin", "macOS login session required")
    folder = DIRECTORY.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "receipt.plist"
    path.write_bytes(
        plistlib.dumps(
            dict(
                Label=LABEL,
                WorkingDirectory=str(folder.parents[2]),
                RunAtLoad=True,
                KeepAlive=False,
                ProcessType="Background",
                ProgramArguments=[
                    sys.executable,
                    "-u",
                    "-m",
                    "research.realtime.receipt",
                    "record",
                ],
                StandardOutPath=str(folder / "receipt.log"),
                StandardErrorPath=str(folder / "receipt.err"),
                EnvironmentVariables=dict(
                    OPENBLAS_NUM_THREADS="1", VECLIB_MAXIMUM_THREADS="1", OMP_NUM_THREADS="1"
                ),
            )
        )
    )
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)], check=True)


if __name__ == "__main__":
    run()
