"""Start one bounded historical import in this login session."""

import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

from .replay import ROOT
from .verify import inputs


def run(grade=False):
    folder = ROOT.resolve()
    folder.mkdir(exist_ok=True, parents=True)
    name = "grade" if grade else "acquisition"
    manifest = folder / (name + ".plist")
    args = (
        ["research.uncertainty.verify", "--wait", "--pin", inputs()]
        if grade
        else ["research.uncertainty.archive"]
    )
    config = dict(
        Label="local.statseye.uncertainty." + ("grade" if grade else "archive"),
        WorkingDirectory=str(Path.cwd()),
        RunAtLoad=True,
        KeepAlive=False,
        ProcessType="Background",
        ProgramArguments=[sys.executable, "-u", "-m", *args],
        StandardOutPath=str(folder / (name + ".log")),
        StandardErrorPath=str(folder / (name + ".err")),
        EnvironmentVariables=dict(
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
            MKL_NUM_THREADS="1",
            VECLIB_MAXIMUM_THREADS="1",
            STATSEYE_OFFLINE="1" if grade else "0",
        ),
    )
    manifest.write_bytes(plistlib.dumps(config))
    subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(manifest)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--grade", action="store_true")
    run(parser.parse_args().grade)
