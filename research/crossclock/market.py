"""W242. Prop vs game quote changes on the frozen W235 question set."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.quotes import LEADS, execution_data, inputs
from research.possessions.market import tail
from research.teammates.market import metrics
from research.teammates.peers import lookup, selected

from .archive import HERE, ROOT
from .forecast import BASE, predictions


def panels():
    tab, a, bars = inputs()
    saved = predictions()
    pos = lookup(saved, tab)
    for h in LEADS:
        d, ix = selected(tab, a, bars, h, pos)
        short, other = selected(tab, a, bars[:, : 31 - h], h, pos)
        np.testing.assert_array_equal(ix, other)
        for k in d:
            np.testing.assert_array_equal(d[k], short[k])
        require((d["cut"] >= saved["cut"][ix] + 900).all(), "before T−15")
        raw = {
            k: tail(p[ix], d["strike"])
            for k, p in saved.items()
            if k not in ("cut", "pid", "event")
        }
        yield str(h), d, raw, execution_data(d, bars, h)


def revisions(raw):
    result = {}
    for name in ("D1", "W24"):
        for k, first, last in (
            ("level30", "base", "all30"),
            ("level15", "base", "all15"),
            ("change", "all30", "all15"),
            ("simple", "simple30", "simple15"),
        ):
            result[name + "_" + k] = raw[name + last] - raw[name + first]
    return result


def fixed(q, raw):
    return {k: np.clip(q + np.clip(v, -0.08, 0.08), 0, 1) for k, v in revisions(raw).items()}


def grade(d, p, path):
    payout = metrics(d, p, d["paid"])
    movement = metrics(d, p, path["target"])
    execution = simulate(d, path, p, payout["tests"])
    return dict(payout=payout, movement=movement, execution=execution)


def run():
    ref = json.loads(BASE.read_text())["prices"]
    results = {}
    for h, d, raw, path in panels():
        p = fixed(d["midpoint"], raw)
        result = grade(d, p, path)
        np.testing.assert_allclose(
            result["payout"]["mse"]["D1_level30"],
            ref[h]["settlement"]["mse"]["revision"],
            atol=1e-12,
            rtol=0,
        )
        for delay in (1, 3, 5):
            for scenario in ("exact", "volume", "one"):
                old = ref[h]["execution"]["outcomes"][f"revision/{delay}"][scenario]
                new = result["execution"]["outcomes"][f"D1_level30/{delay}"][scenario]
                for key in ("signals", "games", "matched", "net", "fees", "gross"):
                    np.testing.assert_allclose(old[key], new[key], atol=1e-12, rtol=0)
        results[h] = result
        print(h, result["payout"]["mse"], result["execution"]["passed"], flush=True)
    write(
        ROOT / "market.json",
        dict(
            source=checksum(HERE / "forecast.json"),
            results=results,
            passed={k: all(x["execution"]["passed"][k] for x in results.values()) for k in p},
        ),
    )


if __name__ == "__main__":
    run()
