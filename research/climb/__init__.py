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
FOURTH = (0.0924396493772, 0.399996650752, 0.11783539186, -0.0473711095901,
          -0.0665927596259, 0.0202200208034, 0.00227575524856)


def longer(on=True):
    """``fit`` with the searches it had until W647, or as it is."""
    _adapt.WAYS = (*NOW[0][:3], FOURTH) if on else NOW[0]
    _adapt.LEAST, _adapt.ALSO, _adapt.STEP, _adapt.ENOUGH, _adapt.SEEN = (100, 4, 0.7, 0.1, 50) if on else NOW[1:]


NOW = _adapt.WAYS, _adapt.LEAST, _adapt.ALSO, _adapt.STEP, _adapt.ENOUGH, _adapt.SEEN
if asked() not in ("", "leaner"):
    longer()
