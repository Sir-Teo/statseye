"""The program inside a browser page, where there is no server and no second process.

The page runs Python compiled to WebAssembly in two workers. One holds the files and answers, as the
server does: that is :class:`Front`. The other does the long work, one piece at a time: that is
:func:`labour`. To stop a piece of work is to end its worker, as :mod:`statseye.gui.work` ends a
process. Both halves are told how to reach the other by the page, ``web/engine.js``, and this module
knows nothing of browsers, so that it can be tested without one.

What goes from one worker to the other is pickled, as it is between processes. Both are the same
program in the same page, and nothing from a file of somebody's is ever unpickled.
"""

import json
import pickle
import zlib
from collections.abc import Callable
from itertools import count
from time import monotonic

from . import routes
from .desk import Desk
from .work import WORK, _run


class Errand:
    """A piece of work that another worker does. It is told of as a :class:`~.work.Job` is."""

    def __init__(self, end: Callable[[], None]):
        self.state, self.stage, self.value, self.said = "running", "Starting", None, None
        self._began, self._took, self._end = monotonic(), None, end

    def heard(self, kind: str, value) -> None:
        if self.state != "running":
            return  # It was stopped, and what comes after that is not wanted.
        if kind == "stage":
            self.stage = value
            return
        if kind == "done":
            self.value = value
        else:
            self.said = value
        self.state, self._took = kind, monotonic() - self._began

    def stop(self) -> None:
        if self.state == "running":
            self.heard("stopped", None)
            self._end()

    def told(self) -> dict:
        took = self._took if self._took is not None else monotonic() - self._began
        return dict(state=self.state, stage=self.stage, seconds=round(took, 1), said=self.said)


class Front:
    """The files that are open. ``begin(id, work)`` sends work away and ``end(id)`` calls it off."""

    def __init__(self, begin: Callable[[int, bytes], None], end: Callable[[int], None]):
        self._begin, self._end, self._ids = begin, end, count(1)
        self._under_way: dict[int, Errand] = {}
        self.desk = Desk(run=self._send)

    def _send(self, what: str, *given) -> Errand:
        id = next(self._ids)

        def end():
            self._under_way.pop(id, None)
            self._end(id)

        errand = self._under_way[id] = Errand(end)
        self._begin(id, pickle.dumps((what, given)))
        return errand

    def heard(self, id: int, kind: str, value) -> None:
        """What the other worker says of its work: ``stage``, ``done`` or ``refused``."""
        errand = self._under_way.get(id) if kind == "stage" else self._under_way.pop(id, None)
        if errand is not None:
            errand.heard(kind, pickle.loads(value) if kind == "done" else value)

    def answer(self, method: str, path: str, asked: str, raw: bytes = b"") -> tuple[int, str]:
        """The status and the JSON that the server would send. ``asked`` is an object in JSON."""
        told = {k: str(v) for k, v in json.loads(asked).items() if v is not None}
        if path == "api/known":
            return routes.respond(lambda path: self._known(told["file"], told["what"], raw), path)
        if method == "POST":
            return routes.respond(lambda path: routes.post(self.desk, path, told, raw), path)
        return routes.respond(lambda path: routes.get(self.desk, path, told), path)


    def _known(self, file: str, what: str, learned: bytes) -> dict:
        """Take work that was done when the site was built. It comes with the program, from the same
        place, and is trusted as the program is."""
        errand = Errand(lambda: None)
        errand.heard("done", pickle.loads(zlib.decompress(learned)))
        self.desk.of(file).jobs[what] = errand
        return {}


def learned(what: str, rows: list[dict], about: str = "") -> bytes:
    """What :class:`Front` takes as known of a file: the work, done now. The rows may be more than those of
    the file, where ``about`` names the competition that is its own."""
    return zlib.compress(pickle.dumps(WORK[what](rows, about, tell=lambda said: None)), 9)


class _Pipe:
    def __init__(self, tell: Callable[[str, str | bytes], None]):
        self._tell = tell

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def send(self, said: tuple) -> None:
        kind, value = said
        self._tell(kind, pickle.dumps(value) if kind == "done" else value)


def labour(work: bytes, tell: Callable[[str, str | bytes], None]) -> None:
    """Do one piece of work and tell how it goes."""
    what, given = pickle.loads(work)
    _run(_Pipe(tell), what, given)


__all__ = ["Errand", "Front", "labour", "learned"]
