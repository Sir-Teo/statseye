"""How the way a file of scores is told did on past seasons of other leagues.

It was counted once, from a plan written first: ``research/owned``. ``others.json`` is what came of
it over the sports with enough seasons, made by ``python -m research.owned.others``. It says nothing
of the league of a file, which stays "Never measured".
"""

import json
from functools import cache
from pathlib import Path

COUNTED = Path(__file__).with_name("others.json")

ASKS = {
    "points": "how many points each side ends with",
    "first": "who ends first",
    "last": "who ends last",
    "top": "who ends in the top quarter of the table",
    "games": "who wins the games until the next look",
}
GONE = {0.1: "a tenth", 0.25: "a quarter", 0.5: "half", 0.75: "three quarters", 0.9: "nine tenths"}
LESS = (
    "The chances to end last were too sure with a tenth, half and nine tenths of the season gone: "
    "6%, 13% and 30% further off than if each had been right",
    "In basketball the chances to end in the top quarter were too sure at every moment, by 5 to 24%",
    "The 80% ranges for points were too narrow in American football with a tenth of the season "
    "gone (86% stated, 79% held) and in basketball with half of it gone (85% and 80%)",
    "Most of these leagues had been read by earlier studies here, and the usual start of the "
    "ratings was tuned on some of them. Only one, the NHL to 1999, was new",
    "Their tables went by points, then margins, then lot, and each file had the two seasons before",
)
"""What went less well, or tells less than it seems to."""


@cache
def _read() -> dict:
    return json.loads(COUNTED.read_text("utf-8"))


def told() -> dict:
    """What the page shows beside "Never measured"."""
    return {**_read(), "asks": ASKS, "less": LESS,
            "gone": [[share, words] for share, words in GONE.items()]}  # fmt: skip
