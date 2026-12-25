"""What the application tells of this count beside "Never measured": ``python -m research.owned.others``.

The lines over all sports from ``results.json``, and nothing worked out anew.
"""

import json
from collections import Counter

from research.owned import data, evaluate
from statseye.engine.season import others


def made() -> dict:
    body = json.loads(evaluate.RESULTS.read_text("utf-8"))
    lines = [x for x in body["lines"] if x["scope"] == "all"]
    of = lambda ids: dict(Counter(data.LEAGUES[i.rsplit(" ", 1)[0]].sport for i in ids))  # noqa: E731
    every = {i for x in body["lines"] for i in x["seasons"]}
    return {
        "seasons": body["seasons"], "leagues": len(data.LEAGUES), "sports": len(of(every)),
        "over": of(max((x["seasons"] for x in lines), key=len)),
        "lines": [{
            "what": x["what"], "share": x["share"], "word": x["word"], "nearer": x["nearer"],
            "seasons": len(x["seasons"]),
            **{w: [round(v, 6) for v in x["apart"][w]] for w in (evaluate.ALIKE, evaluate.CARRIED)},
            **({"said": round(x["said"], 4), "held": round(x["held"] / x["answers"], 4)}
               if "said" in x else {}),
        } for x in lines],
    }  # fmt: skip


if __name__ == "__main__":
    others.COUNTED.write_text(json.dumps(made(), indent=1) + "\n", "utf-8")
