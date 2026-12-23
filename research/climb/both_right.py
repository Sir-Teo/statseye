"""W659 a third time, with three of the files of prices put right.

    python -m research.climb.both_right count
    python -m research.climb.both_right verify

In both counts before, a baseball game was given the visitors' runs of the next game and a closing total of neither,
and some games of the NBA and NHL in 2020 and 2021 were dated a year early. It was found while W660 was prepared.
``both._book`` puts it right. The seasons, sizes and rule are the frozen ones; the windows move where the number of games did.
"""

import json
import sys

from .both import FROZEN, HERE, measure, settings

RESULT = HERE / "results66.json"

if __name__ == "__main__":
    kept, now = json.loads(FROZEN.read_text()), json.loads(json.dumps(settings()))
    assert {k: v for k, v in kept.items() if k != "windows"} == {k: v for k, v in now.items() if k != "windows"}
    if sys.argv[1] == "count":
        from .ground import show

        if RESULT.exists():
            raise SystemExit("already counted")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the third W659 count", worst)
        if worst > 1e-9:
            raise SystemExit("the third W659 count is not reproduced")
