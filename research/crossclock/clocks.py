"""Compare complete ladders as of each deadline, with the T−30 reconstruction as a control."""

import json
from collections import Counter

import numpy as np

from research.arena.data import checksum, require
from research.bridge.ladder import load
from research.combinations.source import write
from research.flow.archive import OFFSETS
from research.flow.features import quotes
from research.teammates.gamebook import records

from .archive import D2, HERE, ROOT

LEADS = (90, 30, 15, 5)


def panel():
    pin = json.loads((HERE / "archive.json").read_text())
    require(
        pin["plan"] == checksum(HERE / "plan.md")
        and pin["source"] == checksum(D2 / "game-archive.json")
        and pin["panel"] == checksum(ROOT / "totals.npz")
        and pin["sources"] == checksum(ROOT / "sources.json"),
        "total panel drift",
    )
    with np.load(ROOT / "totals.npz") as f:
        total = dict(f)
    matched = load()
    np.testing.assert_array_equal(matched["cut"], total["cut"])
    spread = matched["spread"].copy()
    reverse = matched["level"] < 0
    spread[reverse] = spread[reverse][:, :, [1, 0, 2, 3, 4]]
    n = len(total["event"])
    levels = np.column_stack((np.zeros(n), matched["level"], total["level"]))
    bars = np.concatenate((matched["winner"][:, :1], spread, total["bars"]), axis=1)
    families = ["winner"] + ["margin"] * spread.shape[1] + ["total"] * total["level"].shape[1]
    require(
        bars.shape == (n, len(families), len(OFFSETS), 5) and levels.shape == bars.shape[:2],
        "shape drift",
    )
    return total["event"], total["cut"], families, levels, bars


def snapshot(families, levels, bars):
    prices, age = quotes(bars[:, :, -3:])
    prices, age = prices[:, :, -1], age[:, :, -1]
    spread = prices.sum(2) - 1
    out = []
    for i in range(len(levels)):
        matches = []
        for j in np.flatnonzero(spread[i] <= 0.050000001):
            yes, no = prices[i, j]
            width = spread[i, j]
            require(0 < yes < 1 and 0 < no < 1 and width >= -1e-9, "invalid book")
            value = levels[i, j]
            matches.append(
                (
                    families[j],
                    abs(float(value)),
                    -1 if value < 0 else 1,
                    float((yes + 1 - no) / 2),
                    float(0.01 * max(1.0, 100 * width) ** 2 * (1 + age[i, j])),
                )
            )
        out.append(matches)
    return out


def check(actual, expected):
    require(len(actual) == len(expected), "coverage drift")
    for x, y in zip(sorted(actual), sorted(expected), strict=True):
        require(
            x[:3] == y[:3] and abs(x[3] - y[3]) < 1e-12 and abs(x[4] - y[4]) < 1e-12,
            "T−30 mismatch",
        )


def build():
    events, cut, families, levels, bars = panel()
    expected = records(dict(event=events, cut=cut))
    panels = {}
    coverage = {}
    for h in LEADS:
        t = int(np.flatnonzero(OFFSETS == 30 - h)[0])
        rows = snapshot(families, levels, bars[:, :, : t + 1])
        panels[str(h)] = dict(zip(events, rows, strict=True))
        if h == 30:
            for event, row in panels[str(h)].items():
                check(row, expected[event])
        kinds = Counter(f[0] for v in rows for f in v)
        games = Counter(z for v in rows for z in set(f[0] for f in v))
        coverage[str(h)] = dict(
            contracts=dict(kinds),
            games=dict(games),
            both=sum(
                any(r[0] == "total" for r in v) and any(r[0] != "total" for r in v) for v in rows
            ),
        )
        print(h, coverage[str(h)], flush=True)
    path = ROOT / "panels.json"
    write(path, dict(panels=panels, cut=dict(zip(events, cut.tolist(), strict=True))))
    write(
        ROOT / "clocks.json",
        dict(
            archive=checksum(HERE / "archive.json"),
            spreads=checksum(HERE.parent / "bridge/collection.json"),
            winners=checksum(HERE.parent / "flow/archive.json"),
            file=checksum(path),
            coverage=coverage,
        ),
    )


def read(g):
    path = ROOT / "panels.json"
    pin = json.loads((HERE / "clocks.json").read_text())
    require(
        pin["archive"] == checksum(HERE / "archive.json") and pin["file"] == checksum(path),
        "stale book",
    )
    p = json.loads(path.read_text())
    np.testing.assert_array_equal([p["cut"][k] for k in g["event"]], g["cut"])
    return p["panels"]


if __name__ == "__main__":
    build()
