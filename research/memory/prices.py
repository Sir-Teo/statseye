"""W215. Test personal production forecasts against the same price and fill rules."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.quotes import LEADS, decision, inputs

from .data import HERE, ROOT, load
from .market import attach, evaluate
from .personal import VARIANTS, saved


def run():
    d, w4, previous = load()
    names = ("W166", *VARIANTS)
    tab, a, bars = inputs()
    attach(tab, d, w4, dict(W166=previous["W166"], **saved(d)), names)
    old = json.loads((HERE / "market.json").read_text())["results"]
    results = {}
    for h in LEADS:
        frame, _ = decision(a, tab, bars, h)
        ref = old[str(h)]
        require((frame["cut"] >= frame["t30"] + 900).all(), "unavailable update")
        r = evaluate(frame, bars, h, names, revision="personal")
        for key in ("conditional", "payout"):
            for k in ("W166", "midpoint"):
                require(r[key]["all"]["mse"][k] == ref[key]["all"]["mse"][k], "baseline drift")
        for lag in (1, 3, 5):
            key = "W166/" + str(lag)
            np.testing.assert_equal(
                r["execution"]["outcomes"][key], ref["execution"]["outcomes"][key]
            )
        results[str(h)] = r
        print(h, r["conditional"]["all"]["mse"], r["payout"]["all"]["mse"], flush=True)
    passed = {
        k: all(v["execution"]["passed"][k] for v in results.values()) for k in (*names, "revision")
    }
    write(
        ROOT / "prices.json",
        dict(
            plan=checksum(HERE / "validation.md"),
            personal=checksum(HERE / "personal.json"),
            market=checksum(HERE / "market.json"),
            results=results,
            passed=passed,
        ),
    )


if __name__ == "__main__":
    run()
