"""The season application, started beside the page and ended with it.

It is the command ``python -m statseye.engine.season app`` in a process of its own, on a port that
is free. It ends when whoever started it does, however that ends: it waits for its input to be
closed.

With a season of somebody's own file it is told the rows of that file. They go through the pipe that
is its input, as one line, and it holds them in memory. Nothing of them is written to a disk or
stands in the arguments of the process, which others on this computer could read.
"""

import json
import os
import re
import signal
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from threading import Lock, Thread

STARTING = "starting"


def check(given: Mapping) -> None:
    """Refuse a file that is no season to show, with a sentence. Nothing is learned for it."""
    from ..engine.season.own import League

    League(**{k: v for k, v in given.items() if k != "name"})


class Beside:
    """``state`` is ``off``, ``starting``, ``open`` or ``failed``. ``said`` is the last thing it said
    of what it is doing."""

    def __init__(self):
        self.state, self.address, self.said, self._given = "off", None, "", None
        self._process, self._one = None, Lock()
        # A follower must be free to drain stdout while start or close waits for the child.
        self._status = Lock()

    def start(self, given: Mapping | None = None) -> None:
        """Start it with the invented competitions, or with what ``own.place`` takes. One that runs
        with the same is left as it is. One that runs with something else is ended first."""
        with self._one:
            if self._process is not None and self._process.poll() is None:
                if given == self._given:
                    return
                self._end()
            root = str(Path(__file__).resolve().parents[2])
            paths = os.pathsep.join(filter(None, (root, os.environ.get("PYTHONPATH"))))
            process = subprocess.Popen(
                [sys.executable, "-u", "-m", __name__, *(["own"] if given else [])],
                text=True, encoding="utf-8",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                env={**os.environ, "PYTHONPATH": paths, "PYTHONIOENCODING": "utf-8"},
                start_new_session=True,
            )  # fmt: skip
            with self._status:
                self._process, self._given = process, given
                self.state, self.address, self.said = STARTING, None, ""
            Thread(target=self._follow, args=(process, given), daemon=True).start()

    def _follow(self, process, given: Mapping | None) -> None:
        try:
            if given is not None:
                process.stdin.write(json.dumps(given) + "\n")
                process.stdin.flush()
        except (OSError, ValueError):
            pass  # It has ended, or was closed, and what follows says so.
        for line in process.stdout:
            with self._status:
                if process is not self._process:
                    continue
                if found := re.search(r"http://127\.0\.0\.1:\d+/", line):
                    self.address, self.state = found[0], "open"
                elif line.strip():
                    self.said = line.strip()[:400]
        process.wait()
        with self._status:
            if process is self._process:
                self.state, self.address = "failed" if self.state == STARTING else "off", None

    def told(self) -> dict:
        with self._status:
            return dict(state=self.state, address=self.address, said=self.said)

    def close(self) -> None:
        with self._one:
            if self._process is not None:
                self._end()

    def _end(self) -> None:
        with self._status:
            process, self._process = self._process, None
            self.state, self.address, self.said, self._given = "off", None, "", None
        try:
            process.stdin.close()
        except OSError:
            pass  # It was not listening any more.
        try:
            process.wait(8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def _until_closed() -> None:
    """End this process as Ctrl-C would, once nobody holds its input any more."""
    import _thread

    while sys.stdin.read(1):
        pass
    _thread.interrupt_main()


def _own(given: Mapping) -> int:
    """The season application with the season of one file in it."""
    from ..engine.season.application import Application
    from ..engine.season.own import place
    from ..engine.season.server import serve

    app = Application([place(**given, tell=print)], patience=0.8)
    print("playing out the rest of the season")
    app.world(app.select())  # The first page is there at once.
    serve(app, 0)
    return 0


def main(asked: list[str] | None = None) -> int:
    from ..engine.season.__main__ import main as season

    # A program begun in the background of a script passes on that this is not listened to.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    own = (sys.argv[1:] if asked is None else asked) == ["own"]
    line = sys.stdin.readline() if own else ""
    if own and not line.endswith("\n"):
        return 0  # Whoever began it has ended before all of it was said.
    given = json.loads(line) if own else None
    Thread(target=_until_closed, daemon=True).start()
    try:
        if own:
            return _own(given)
        return season(["app", "--port", "0"])
    except (KeyboardInterrupt, BrokenPipeError):
        return 0  # Whoever began it may have gone, and then nobody reads that it has stopped.


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["Beside", "check"]
