"""Run this trial in the current login session only, without changing other services."""

import json
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .books import ROOT
from .depth import HERE, identity

LABEL = "local.statseye.retention-depth.20261214"


def run():
    pin = identity()
    if pin != json.loads((HERE / "depth.json").read_text()):
        raise RuntimeError("changed depth inputs")
    folder = ROOT.resolve()
    manifest = folder / "depth.plist"
    config = dict(
        Label=LABEL,
        WorkingDirectory=str(Path.cwd()),
        RunAtLoad=True,
        KeepAlive=False,
        ProcessType="Background",
        ThrottleInterval=60,
        ProgramArguments=[sys.executable, "-u", "-m", "research.retention.depth", "--wait"],
        StandardOutPath=str(folder / "depth.log"),
        StandardErrorPath=str(folder / "depth.err"),
        EnvironmentVariables=dict(
            STATSEYE_OFFLINE="0",
            OMP_NUM_THREADS="1",
            OPENBLAS_NUM_THREADS="1",
            VECLIB_MAXIMUM_THREADS="1",
            MKL_NUM_THREADS="1",
        ),
    )
    manifest.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(manifest)], check=True)


if __name__ == "__main__":
    run()
