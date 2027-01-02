"""Long work in a process of its own, which can be watched and stopped.

A fit takes from a second to minutes and holds the interpreter while it runs. In a process of its
own it slows no page down, and to stop it is to end that process. What is told while it runs is what
it is doing and how long it has been at it. How much is left is not known, so nothing is said of
that.
"""

import signal
import sys
import traceback
from functools import partial
from multiprocessing import get_context
from threading import Lock, Thread
from time import monotonic

from . import answer, history, league, race_history


def _league(function, rows, about="", sport=None, draws="auto", **options):
    """Map positional worker arguments to the model options on both league questions."""
    return function(rows, about, sport=sport, draws=draws, **options)


WORK = {
    "look": answer.look,
    "who": answer.who,
    "adaptive": partial(_league, league.forecast, future_only=True, collect_replay=True),
    "adaptive_history": partial(_league, league.compare),
    "adaptive_promotion": partial(
        _league, league.forecast, promotion=True, future_only=True, collect_replay=True
    ),
    "adaptive_promotion_history": partial(_league, league.compare, promotion=True),
    "adaptive_bands": partial(_league, league.compare, include_early=True),
    "adaptive_promotion_bands": partial(_league, league.compare, promotion=True, include_early=True),
    "rest": answer.rest,
    "cup": answer.cup,
    "race": answer.race,
    "history": partial(history.check, details=True),
    "fixture_history": partial(history.check, details=True, refit=True),
    "race_history": partial(race_history.check, details=True),
}


def sentence(said: object) -> str:
    """What a command says when it stops, as a sentence."""
    text = str(said).strip()
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "?", "!")) else ".")


class _Stopped(Exception):
    """The page went away while the worker was reporting progress."""


def _send(pipe, kind: str, value) -> bool:
    """The page can close its end of the pipe just before the worker stops."""
    try:
        pipe.send((kind, value))
    except (BrokenPipeError, ConnectionResetError):
        return False
    return True


def _run(pipe, what: str, given: tuple) -> None:
    """In the other process."""

    def progress(said):
        if not _send(pipe, "stage", said):
            raise _Stopped

    with pipe:
        try:
            _send(pipe, "done", WORK[what](*given, tell=progress))
        except _Stopped:
            return
        except (SystemExit, ValueError) as why:
            _send(pipe, "refused", sentence(why))
        except MemoryError:
            _send(
                pipe,
                "refused",
                "There is not enough memory for this file. Leave out older seasons.",
            )
        except BaseException as why:
            traceback.print_exc()
            _send(pipe, "refused", f"This went wrong inside StatsEye: {type(why).__name__}: {why}.")


class Job:
    """One piece of work. ``state`` is ``running``, ``done``, ``refused`` or ``stopped``."""

    def __init__(self, what: str, *given):
        self.state, self.stage, self.value, self.said = "running", "Starting", None, None
        self._began, self._took, self._process, self._one = monotonic(), None, None, Lock()
        self._thread = Thread(target=self._follow, args=(what, given), daemon=True)
        self._thread.start()

    def _follow(self, what: str, given: tuple) -> None:
        here, there = get_context("spawn").Pipe(False)
        process = get_context("spawn").Process(target=_run, args=(there, what, given), daemon=True)
        with self._one:
            if self.state != "running":
                return
            _apart(process.start)
            self._process = process
        there.close()
        try:
            while self.state == "running":
                kind, said = here.recv()
                with self._one:
                    if self.state != "running":
                        break
                    if kind == "stage":
                        self.stage = said
                    elif kind == "done":
                        self.value = said
                        self._end("done")
                    else:
                        self.said = said
                        self._end("refused")
        except (EOFError, OSError):
            with self._one:
                if self.state == "running":
                    self.said = ("The work ended before it was done. "
                                 "There may be too little memory "
                                 "for this file: leave out older seasons.")  # fmt: skip
                    self._end("refused")
        finally:
            here.close()
            process.join()

    def _end(self, state: str) -> None:
        self.state, self._took = state, monotonic() - self._began

    def stop(self) -> None:
        with self._one:
            if self.state == "running":
                self._end("stopped")
            if self._process and self._process.is_alive():
                self._process.terminate()

    def wait(self, most: float | None = None) -> "Job":
        self._thread.join(most)
        return self

    def told(self) -> dict:
        took = self._took if self._took is not None else monotonic() - self._began
        return dict(state=self.state, stage=self.stage, seconds=round(took, 1), said=self.said)


def _apart(start) -> None:
    """Start a process that Ctrl-C does not reach. The page's own end ends it."""
    if sys.platform == "win32":
        return start()
    before = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    try:
        start()
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, before)


__all__ = ["Job", "WORK", "sentence"]
