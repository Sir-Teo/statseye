"""W659 once more, with ``adapt.fit`` as it ships.

    python -m research.climb.both_ships count
    python -m research.climb.both_ships verify

The count of ``both`` was made with who wins found as it was before W645, as that study had not been named in this
package's list of those that take ``fit`` as it is. Nothing else differs: the windows, settings and rule are the frozen ones.
"""

import json
import sys

from .both import FROZEN, HERE, measure, settings

RESULT = HERE / "results64.json"

if __name__ == "__main__":
    assert json.loads(FROZEN.read_text()) == json.loads(json.dumps(settings()))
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
        print("largest difference from the second W659 count", worst)
        if worst > 1e-9:
            raise SystemExit("the second W659 count is not reproduced")
