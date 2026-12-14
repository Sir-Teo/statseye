"""Manage the macOS E1 worker, independently of the NBA collector."""

import argparse
import os
import plistlib
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".data/race"
LABEL = "local.statseye.race"
DOMAIN = f"gui/{os.getuid()}"


def configuration():
    python = ROOT / ".data/arena-env/bin/python"
    for path in (python, DATA / "frozen/manifest.json", ROOT / ".data/live/observations.sqlite"):
        if not path.is_file():
            raise FileNotFoundError(path)
    return plistlib.dumps(
        dict(
            Label=LABEL,
            WorkingDirectory=str(ROOT),
            RunAtLoad=True,
            ProgramArguments=[str(python), "-m", "research.race.service", "run"],
            EnvironmentVariables={
                k: "1"
                for k in (
                    "OPENBLAS_NUM_THREADS",
                    "OMP_NUM_THREADS",
                    "MKL_NUM_THREADS",
                    "VECLIB_MAXIMUM_THREADS",
                )
            },
            KeepAlive=dict(SuccessfulExit=False),
            ThrottleInterval=60,
            ProcessType="Background",
            StandardOutPath=str(DATA / "worker.log"),
            StandardErrorPath=str(DATA / "worker.err"),
        )
    )


def install(target, body):
    if target.is_symlink() or (target.exists() and target.read_bytes() != body):
        raise ValueError("launch configuration belongs to another job")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as out:
            out.write(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("start", "stop", "status", "enable-login", "disable-login")
    )
    action = parser.parse_args().action
    target = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")
    local = DATA / (LABEL + ".plist")
    if action == "start":
        install(local, configuration())
        subprocess.run(["launchctl", "bootstrap", DOMAIN, str(local)], check=True)
    elif action == "enable-login":
        install(target, configuration())
    elif action == "disable-login":
        if target.exists():
            if target.is_symlink() or target.read_bytes() != local.read_bytes():
                raise ValueError("different login configuration")
            target.unlink()
    else:
        subprocess.run(
            ["launchctl", "print" if action == "status" else "bootout", DOMAIN + "/" + LABEL],
            check=True,
        )


if __name__ == "__main__":
    main()
