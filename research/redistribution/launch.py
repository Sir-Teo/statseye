"""Run this trial in the current login session only, without changing other services."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from statseye.prospective import now

from .features import ROOT
from .pilot import UNTIL

LABEL = "local.statseye.redistribution.20261214"


def run():
    if now() >= UNTIL:
        raise RuntimeError("trial period has ended")
    folder = ROOT.resolve()
    manifest = folder / "pilot.plist"
    config = dict(
        Label=LABEL,
        WorkingDirectory=str(Path.cwd()),
        RunAtLoad=True,
        KeepAlive=False,
        ProcessType="Background",
        ThrottleInterval=60,
        ProgramArguments=[sys.executable, "-u", "-m", "research.redistribution.pilot", "--record"],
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
    manifest.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(manifest)], check=True)


if __name__ == "__main__":
    run()
