"""The studies of the strength filter, W591 and on. See the README beside this file."""

import re
import sys

from statseye import adapt as _adapt  # This folder has an ``adapt`` of its own.


def asked() -> str:
    """The study that was started from the command line, here or in the process that started this one."""
    for word in (*sys.orig_argv, *sys.argv):
        if came := re.search(r"research[./]climb[./](\w+)", word):
            return came[1]
    return ""


if asked() not in ("", "bolder", "live"):
    _adapt.BOLD = ()  # Studies before W645 were counted with ``fit`` as it was.


def longer(on=True):
    """``fit`` with the searches it had until W647, or with those that were tried in it."""
    _adapt.LEAST, _adapt.ALSO, _adapt.STEP, _adapt.ENOUGH, _adapt.SEEN = (100, 4, 0.7, 0.1, 50) if on else (20, 2, 0.5, 0.2, 50)
    _adapt.WAYS, _adapt._search = (WAYS, _search) if on else (WAYS[:3], _shorter)


def whole_box(on=True):
    """``fit`` with the search beside a game's other numbers that it had until W648, or as it is."""
    _adapt.ALSO, _adapt.STEP, _adapt.ENOUGH = (4, 0.7, 0.1) if on else (2, 0.5, 0.2)


def _shorter(count, size, stop, rounds):
    return _search(count, size, 0.2 if len(size) == 2 else stop, rounds)


WAYS, _search = _adapt.WAYS, _adapt._search
if asked() not in ("", "beside"):
    longer()
