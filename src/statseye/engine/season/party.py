"""Several people on the same things, asked on the same day with the same before them.

    compare(rows, ["Ana", "Ben"])

Nobody is told what the others said until everybody has answered, so what each
of them says is their own. See ``travel.Round``.

Whoever was nearer over a few things may have been lucky. So the mean scores
are over the things that all of them gave a chance for, on the same day, and
before they could know better. And that one person was nearer than another is
said only over ``ENOUGH`` things or more, and where the difference is
``CLEAR`` of its own standard errors. With six people there are fifteen pairs,
and by luck alone one of them would be told apart at most one time in twenty.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations
from math import fsum, sqrt

from ...core import instant
from .settle import NO, YES

MOST = 6
"""How many people can play a round together."""
NAME = 40
"""The longest name, in characters."""
ENOUGH = 30
CLEAR = 3.0


def spaced(name: str) -> str:
    """A name with one space between its parts, and none around it."""
    return " ".join(name.split())


def named(names) -> list[str]:
    """The names of those who play together, as they are kept."""
    if not isinstance(names, (list, tuple)) or not all(isinstance(x, str) for x in names):
        raise ValueError("the players are a list of names")
    names = [spaced(x) for x in names]
    if not 2 <= len(names) <= MOST:
        raise ValueError(f"2 to {MOST} people play a round together")
    if not all(x and len(x) <= NAME and x.isprintable() for x in names):
        raise ValueError(f"everybody has a name, of up to {NAME} characters")
    if len({x.casefold() for x in names}) < len(names):
        raise ValueError("two of them have the same name")
    return names


def compare(rows: Iterable[Mapping], players: Sequence[str]) -> dict:
    """How near each of them was, over what all of them gave a chance for, and where they were
    furthest from each other. Each row has an ``ask``, how it ``stands``, and the ``first``
    answer of each."""
    both, widest = [], None
    for x in rows:
        given = {p: a for p in players if (a := x["first"].get(p)) and a["chance"] is not None}
        days = {}
        for p, a in given.items():
            days.setdefault(instant(a["at"]), {})[p] = a
        for day in days.values():
            low = min(day, key=lambda p: (day[p]["chance"], players.index(p)))
            high = max(day, key=lambda p: (day[p]["chance"], -players.index(p)))
            gap = day[high]["chance"] - day[low]["chance"]
            if gap > 0 and (widest is None or gap > widest["gap"]):
                widest = {"id": x["ask"]["id"], "gap": gap, "low": low, "high": high,
                          "from": day[low]["chance"], "to": day[high]["chance"]}  # fmt: skip
        fair = all(a["before_forecast"] and a["before_results"] for a in given.values())
        if len(given) == len(players) and len(days) == 1 and fair and x["stands"] in (YES, NO):
            both.append(([given[p]["chance"] for p in players], x["stands"] == YES))
    n = len(both)
    body = {"things": n, "needs": ENOUGH, "scores": None, "mean": None, "apart": [],
            "widest": widest}  # fmt: skip
    if not n:
        return body
    scores = [[(p - came) ** 2 for p in chances] for chances, came in both]
    each = [fsum(s[k] for s in scores) / n for k in range(len(players))]
    body["scores"] = dict(zip(players, each, strict=True))
    body["mean"] = {"score": fsum((fsum(c) / len(c) - came) ** 2 for c, came in both) / n,
                    "each": fsum(each) / len(each)}  # fmt: skip
    if n >= ENOUGH:
        for i, j in combinations(range(len(players)), 2):
            apart = [s[j] - s[i] for s in scores]
            mean = fsum(apart) / n
            error = sqrt(fsum((x - mean) ** 2 for x in apart) / (n - 1) / n)
            if abs(mean) > CLEAR * error:
                better, worse = (i, j) if mean > 0 else (j, i)
                body["apart"].append({"better": players[better], "worse": players[worse],
                                      "by": abs(mean), "error": error})  # fmt: skip
    return body


__all__ = ["CLEAR", "ENOUGH", "MOST", "NAME", "compare", "named", "spaced"]
