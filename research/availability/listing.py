"""W262. Does a posted player line carry pregame availability information?"""

import numpy as np

from research.arena.data import checksum
from research.combinations.source import write

from .data import HERE, ROOT, TIMES, load
from .models import grade, metadata, replay


def run():
    a = load()
    results = {}
    saved = {}
    for h in (*TIMES, "blind"):
        p, x, uncertain = metadata(a, h)
        present = x["listed"][:, 0]
        active = np.isin(a["event"], a["event"][present])
        lead = 30 if h == "blind" else h
        for delay in (0, 48):
            pred, control = replay(a, lead, p, x, 28, delay)
            scores = grade(
                a, lead, pred, uncertain, dict(listed=present, unlisted=~present, uncovered=~active)
            )
            results[f"{h}_{delay}"] = dict(scores=scores, audit=control)
            if delay == 0:
                for k, v in pred.items():
                    saved[f"{h}_{k}"] = v
                print(h, [d["all"]["means"] for d in scores.values()], flush=True)
    file = ROOT / "listing.npz"
    np.savez_compressed(file, **saved)
    write(
        ROOT / "listing.json",
        dict(source=checksum(HERE / "data.json"), results=results, file=checksum(file)),
    )


if __name__ == "__main__":
    run()
