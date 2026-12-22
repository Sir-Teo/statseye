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
