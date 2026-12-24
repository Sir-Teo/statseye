"""The season application, started beside the page and ended with it.

It is the command ``python -m statseye.engine.season app`` in a process of its own, on a port that
is free. It ends when whoever started it does, however that ends: it waits for its input to be
closed.
"""

import os
import re
import signal
import subprocess
import sys
from pathlib import Path
from threading import Lock, Thread

STARTING = "starting"


class Beside:
    """``state`` is ``off``, ``starting``, ``open`` or ``failed``."""

    def __init__(self):
        self.state, self.address = "off", None
        self._process, self._one = None, Lock()

    def start(self) -> None:
        with self._one:
            if self.state in (STARTING, "open") and self._process.poll() is None:
                return
            self.state, self.address = STARTING, None
            root = str(Path(__file__).resolve().parents[2])
            paths = os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))
            self._process = subprocess.Popen(
                [sys.executable, "-u", "-m", __name__], text=True, encoding="utf-8",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                env={**os.environ, "PYTHONPATH": paths, "PYTHONIOENCODING": "utf-8"},
                start_new_session=True,
            )  # fmt: skip
            Thread(target=self._follow, args=(self._process,), daemon=True).start()

    def _follow(self, process) -> None:
        for line in process.stdout:
            if found := re.search(r"http://127\.0\.0\.1:\d+/", line):
                self.address, self.state = found[0], "open"
        process.wait()
        if process is self._process:
            self.state, self.address = "failed" if self.state == STARTING else "off", None

    def told(self) -> dict:
        return dict(state=self.state, address=self.address)

    def close(self) -> None:
        with self._one:
            if self._process is None:
                return
            self._process.stdin.close()
            try:
                self._process.wait(8)
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()


def _until_closed() -> None:
    """End this process as Ctrl-C would, once nobody holds its input any more."""
    import _thread

    while sys.stdin.read(1):
        pass
    _thread.interrupt_main()


def main() -> int:
    from ..engine.season.__main__ import main as season

    # A program begun in the background of a script passes on that this is not listened to.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    Thread(target=_until_closed, daemon=True).start()
    try:
        return season(["app", "--port", "0"])
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["Beside"]
