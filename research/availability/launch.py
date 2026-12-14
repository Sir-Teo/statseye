"""Start the bounded, offline shadow trial in the current login session."""

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from research.arena.data import require
from research.race.project import Engine
from research.receipt.grade import UNTIL
from statseye.prospective import now

from .data import HERE, ROOT
from .pilot import register

LABEL = "local.statseye.availability.20261214"


def run():
    require(now() < UNTIL, "trial already closed")
    pin = json.loads((HERE / "dress.json").read_text())
    require(register(Engine()) == (pin["trial"], pin["model"]), "trial differs from rehearsal")
    folder = ROOT.resolve()
    path = folder / "pilot.plist"
    path.write_bytes(
        plistlib.dumps(
            dict(
                Label=LABEL,
                WorkingDirectory=str(Path.cwd()),
                RunAtLoad=True,
                KeepAlive=False,
                ProcessType="Background",
                ThrottleInterval=60,
                ProgramArguments=[
                    sys.executable,
                    "-u",
                    "-m",
                    "research.availability.pilot",
                    "--record",
                ],
                StandardOutPath=str(folder / "pilot.log"),
                StandardErrorPath=str(folder / "pilot.err"),
                EnvironmentVariables=dict(
                    OMP_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                    VECLIB_MAXIMUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    STATSEYE_OFFLINE="1",
                ),
            )
        )
    )
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)], check=True)


if __name__ == "__main__":
    run()
