"""Manage the local StatsEye NBA worker on macOS."""

import argparse
import os
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LABEL = "local.statseye.nba"
DOMAIN = f"gui/{os.getuid()}"


def login_config(action, directory, target):
    """Enable or disable restart at login for this checkout without replacing other jobs."""
    spec = (directory / (LABEL + ".plist")).read_bytes()
    if plistlib.loads(spec)["WorkingDirectory"] != str(ROOT):
        raise ValueError("wrong workspace")
    if target.is_symlink() or (target.exists() and target.read_bytes() != spec):
        raise ValueError(f"refusing to change a different login item at {target}")
    if action == "enable-login":
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(spec)
    else:
        target.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("start", "stop", "status", "enable-login", "disable-login")
    )
    args = parser.parse_args()
    if args.action in ("enable-login", "disable-login"):
        login_config(
            args.action,
            ROOT / ".data/live",
            Path.home() / "Library/LaunchAgents" / (LABEL + ".plist"),
        )
        return
    if args.action != "start":
        command = "bootout" if args.action == "stop" else "print"
        subprocess.run(["launchctl", command, DOMAIN + "/" + LABEL], check=True)
        return
    data = ROOT / ".data"
    directory = data / "live"
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / (LABEL + ".plist")
    shadow = data / "arena/minutes-2027.json"
    trial = data / "arena/starter-2027.json"
    for item in (trial, shadow, data / "models/nba-2027.json", data / "dec13.sqlite"):
        if not item.is_file():
            raise FileNotFoundError(item)
    spec = dict(
        Label=LABEL,
        WorkingDirectory=str(ROOT),
        RunAtLoad=True,
        ProgramArguments=[
            sys.executable,
            "-m",
            "statseye.live",
            "run",
            "--exchange",
            "--shadow",
            str(shadow),
            "--trial",
            str(trial),
        ],
        KeepAlive={"SuccessfulExit": False},
        ThrottleInterval=120,
        StandardOutPath=str(directory / "worker.log"),
        StandardErrorPath=str(directory / "worker.err"),
        ProcessType="Background",
    )
    config.write_bytes(plistlib.dumps(spec))
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(config)], check=True)


if __name__ == "__main__":
    main()
