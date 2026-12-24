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


if asked() not in ("", "bolder", "live", "often", "did", "closing", "elsewhere", "anywhere", "lines", "relined", "ground", "facts", "fades", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly", "alone", "ratio", "pairs", "races", "rough"):
    _adapt.BOLD = ()  # Studies before W645 were counted with ``fit`` as it was.
if asked() not in ("", "often", "did", "closing", "elsewhere", "anywhere", "lines", "relined", "ground", "facts", "fades", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly", "alone", "ratio", "pairs", "races", "rough"):
    _adapt.SIDES = ()  # So were those before W650.
if asked() not in ("", "lines", "relined", "ground", "facts", "fades", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly", "alone", "ratio", "pairs", "races", "rough"):
    _adapt.LINED = 2.0  # And those before W654 were never judged by closing lines.


if asked() in ("both", "both_ships", "both_right", "starts", "counted", "enough", "steady"):
    from statseye import scores as _scores

    _scores.ECHOES = None  # Nothing came back of the last games before W664.
if asked() in ("both", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo"):
    from statseye import scores as _scores

    _scores.GROWS = None  # Margins did not go with how much is expected before W667.
if asked() in ("both", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins"):
    from statseye import scores as _scores

    _scores.LEANS = False  # The spread of totals was drawn to a normal before W668.
if asked() in ("both", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly"):
    from statseye import exact as _exact
    from statseye import scores as _scores

    _scores.TRUST = ()  # And as far for every sport before W669, when the table of scores was made in another way.
    _exact.TIES, _exact.ALONE = True, False
if asked() in ("both", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly", "alone"):
    from statseye import scores as _scores

    _scores.RATIO, _scores.STRAYS = False, None  # Before W670 a margin was taken alone, and as wide as who wins tells.
if asked() not in ("", "pairs", "races", "rough"):
    _adapt.EACH = False  # Before W671 a new pair was a stranger, also where both of it were known.
if asked() == "races":
    from statseye import race as _race

    from .stepwise import least as _least

    _race._least = _least  # Before W674 the settings of races were looked for one by one.


def longer(on=True):
    """``fit`` as it was until W647, or with all that was tried in it. Only the twenty games were kept."""
    _adapt.LEAST = 100 if on else 20
    _adapt.WAYS, _adapt._search = (WAYS, _search) if on else (WAYS[:3], lambda *a: _shorter(*a, met=0.2))


def whole_box(on=True):
    """``fit`` as it is, or with less looking beside a game's other numbers, which W648 did not keep."""
    _adapt._search = _search if on else _shorter


def _shorter(count, size, stop, rounds, ahead=1, met=None):
    if len(size) > 2 and size[-1] == 1.0:  # Beside other numbers: in two of the ways alone.
        rest = [0.0] * (len(size) - 3)
        return _search(lambda at: count([*at[:2], *rest, at[2]]), [0.5, 0.5, 1.0], 0.2, rounds)
    return _search(count, size, met if met and len(size) == 2 else stop, rounds)


WAYS, _search = _adapt.WAYS, _adapt._search
if asked() not in ("", "beside", "seen", "often", "did", "closing", "elsewhere", "anywhere", "lines", "relined", "ground", "facts", "fades", "both_ships", "both_right", "starts", "counted", "enough", "steady", "echo", "margins", "exactly", "alone", "ratio", "pairs"):
    longer()
