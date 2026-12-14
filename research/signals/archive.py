"""W99. Collect time-aligned histories without conditioning on later book activity."""

import json
from collections import defaultdict
from pathlib import Path

from research.arena.data import checksum, require
from research.combinations.extend import selected
from research.combinations.later import data
from research.combinations.source import Cache, write

HERE = Path(__file__).parent
ROOT = Path(".data/signals")
PREV = HERE.parent / "combinations"


def rows():
    _, _, main, _ = selected(True)
    cache = Cache()
    later, spec, bars, _ = data(cache)
    require(cache.hashes == json.loads((PREV / "later.json").read_text())["raw"], "later drift")
    return main, later, spec, bars


def paths(fetch, trades):
    groups = defaultdict(set)
    for r in trades:
        for key, _ in r["legs"]:
            groups[r["cut"]].add(key)
    for t, keys in sorted(groups.items()):
        keys = sorted(keys)
        for i in range(0, len(keys), 75):
            selected_keys = keys[i : i + 75]
            markets = fetch.read(
                "/candlesticks",
                market_tickers=",".join(selected_keys),
                start_ts=t - 300,
                end_ts=t + 420,
                period_interval=1,
            )["markets"]
            require(
                len(markets) == len(selected_keys)
                and {m["market_ticker"] for m in markets} == set(selected_keys),
                "missing contract",
            )
            for m in markets:
                require(
                    all(t - 300 <= v["end_period_ts"] <= t + 420 for v in m["candlesticks"]),
                    "off-window bar",
                )
                yield t, m["market_ticker"], m


def run():
    import os

    env = os.getenv("STATSEYE_OFFLINE", "1")
    main, later, *_ = rows()
    os.environ["STATSEYE_OFFLINE"] = env
    fetch = Cache()
    fetch.folder = ROOT / "raw"
    fetch.folder.mkdir(exist_ok=True, parents=True)
    count = 0
    for count, _ in enumerate(paths(fetch, main + later), 1):
        if count % 2000 == 0:
            print(count, len(fetch.hashes), flush=True)
    out = dict(
        plan=checksum(HERE / "plan.md"),
        w91=checksum(PREV / "selection.json"),
        w95=checksum(PREV / "later.json"),
        n=count,
        requests=len(fetch.hashes),
    )
    write(ROOT / "archive.json", dict(out, raw=fetch.hashes))
    print(out, flush=True)


if __name__ == "__main__":
    run()
