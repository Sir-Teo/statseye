"""One-shot local paper worker. The job does not register for subsequent logins."""

import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

from .collect import DIR as ROOT
from .collect import STOP

LABEL = "local.statseye.capacity.20261214"


def run():
    if time.time() >= STOP:
        raise ValueError("trial closed")
    ROOT.mkdir(parents=True, exist_ok=True)
    folder = ROOT.resolve()
    manifest = folder / "pilot.plist"
    config = dict(
        Label=LABEL,
        WorkingDirectory=str(Path.cwd()),
        RunAtLoad=True,
        KeepAlive=False,
        ProcessType="Background",
        ProgramArguments=[sys.executable, "-u", "-m", "research.capacity.collect", "record"],
        StandardOutPath=str(folder / "pilot.log"),
        StandardErrorPath=str(folder / "pilot.err"),
        EnvironmentVariables=dict(
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            VECLIB_MAXIMUM_THREADS="1",
            MKL_NUM_THREADS="1",
            STATSEYE_OFFLINE="0",
        ),
    )
    manifest.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(manifest)], check=True)


if __name__ == "__main__":
    run()
