"""W372. Prefix-only rotation cues and per-player delayed role summaries."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import archive, plays
from research.realtime.archive import seconds
from research.walkforward.clock import monday

from .calendar import HERE, ROOT

PLAN = "d87c0ff16aaf629c46461fbe6c07f5f3f9a6e8762f4ab2b45b6416d23b6fdd94"
BASE = (
    "minutes",
    "prior_minutes",
    "q1",
    "q2",
    "first",
    "second",
    "finish",
    "recent",
    "broken",
    "lead",
    "total",
    "foul",
)


def timing(seq):
    rows = defaultdict(list)
    for v in seq:
        quarter = v["period"]["number"]
        require(quarter in (1, 2), "late play")
        if v["type"]["text"].lower() != "substitution":
            continue
        ids = [
            r["athlete"]["id"] for r in v.get("participants", []) if r.get("athlete", {}).get("id")
        ]
        if len(ids) != 2 or "enters the game for" not in v["text"].lower():
            continue
        t = (quarter - 1) * 12 + 12 - seconds(v["clock"]["displayValue"]) / 60
        for pid, sign in zip(ids, (1, -1), strict=True):
            rows[pid].append((t, quarter, sign))
    return rows


def cues(moves, q1, q2, finish):
    ins = [t for t, q, s in moves if s == 1]
    outs = [t for t, q, s in moves if s == -1]
    first = [s for _, q, s in moves if q == 1]
    closed = int(first[-1] == 1) if first else int(q1 > 0)
    end = 24 if finish else max(outs, default=12 if closed else 0)
    last = max((t for t, q, s in moves if q == 2 and s == 1), default=12)
    return [
        len(moves),
        min(ins, default=0),
        min(outs, default=0),
        max(ins, default=0),
        max(outs, default=0),
        closed,
        24 - end,
        (24 - last) * finish,
        int(q2 == 0),
        sum(q == 2 for _, q, s in moves),
    ]


def collect():
    require(checksum(HERE / "predict.md") == PLAN, "rotation design changed")
    d = plays.load()
    groups = defaultdict(dict)
    for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True)):
        groups[e][p] = i
    panel = np.full((len(d["at"]), 10), np.nan)
    for prefix in ("previous_", ""):
        mapping = plays.names(prefix)
        for event, _, body in archive.summaries(prefix):
            if event not in groups:
                continue
            end, at = archive.marker(body["plays"])
            moves = timing(body["plays"][: end + 1])
            lookup = {pid: key for key, pid in plays.athletes(body, mapping).items()}
            for pid, i in groups[event].items():
                require(at == d["at"][i], "clock changed")
                panel[i] = cues(moves[lookup[pid]], d["q1"][i], d["q2"][i], d["finish"][i])
    require(np.isfinite(panel).all(), "missing rotations")
    path = ROOT / "timing.npz"
    np.savez_compressed(path, index=d["index"], timing=panel)
    write(
        ROOT / "timing.json",
        dict(
            plan=PLAN,
            plays=checksum(archive.HERE / "plays.json"),
            file=checksum(path),
            rows=len(panel),
            games=len(groups),
        ),
    )


def load(d):
    pin = json.loads((HERE / "timing.json").read_text())
    path = ROOT / "timing.npz"
    require(
        pin["plan"] == PLAN == checksum(HERE / "predict.md")
        and pin["file"] == checksum(path)
        and pin["plays"] == checksum(archive.HERE / "plays.json"),
        "rotation drift",
    )
    with np.load(path) as f:
        ix = np.searchsorted(f["index"], d["index"])
        np.testing.assert_array_equal(f["index"][ix], d["index"])
        return f["timing"][ix]


def teammate(d):
    groups = np.unique(np.column_stack((d["event"], d["team"])), axis=0, return_inverse=True)[1]
    high = d["foul"] >= 3
    n = d["prior_minutes"]
    x = np.column_stack(
        (
            np.ones(len(n)),
            n,
            n * high,
            high,
            d["minutes"] < 6,
            d["minutes"] >= 15,
            n * (d["minutes"] < 6),
            d["finish"],
        )
    )
    totals = np.column_stack([np.bincount(groups, weights=v)[groups] for v in x.T])
    return totals - x


def previous(d, moves, remaining, ready):
    x = np.column_stack(
        (
            *[
                d[k]
                for k in (
                    "minutes",
                    "prior_minutes",
                    "q1",
                    "q2",
                    "first",
                    "second",
                    "finish",
                    "recent",
                    "foul",
                )
            ],
            moves,
        )
    )
    history = np.column_stack(
        (x, remaining, remaining < 0.5, remaining <= 2, remaining - 0.5 * d["prior_minutes"])
    )
    output = np.zeros((len(x), 2 * x.shape[1] + 9))
    groups = defaultdict(list)
    deadline = monday(d["at"])
    for i in np.argsort(d["at"], kind="stable"):
        key = (d["pid"][i], d["team"][i], d["year"][i])
        allrows = groups[key]
        indices = [j for j in allrows if ready[j] <= deadline[i]][-15:]
        if indices:
            z = history[indices]
            avg = z.mean(0)
            output[i] = np.r_[
                len(indices),
                avg,
                x[i] - avg[: x.shape[1]],
                np.std(z[:, -4]),
                np.std(z[:, 0]),
                z[-1, -4],
                z[-1, 0],
            ]
        allrows.append(i)
    return output


def designs(d, moves, delay=0):
    ready = d["ready"] + delay
    y = d["y"][:, 0] - d["minutes"]
    h = previous(d, moves, y, ready)
    pivot = int(np.median(d["at"]))
    altered = previous(d, moves, np.where(ready > pivot, y + 7, y), ready)
    early = d["at"] <= pivot
    np.testing.assert_array_equal(h[early], altered[early])
    require((h[~early] != altered[~early]).any(), "inactive label perturbation")
    base = np.column_stack(
        (*[d[k] for k in BASE], abs(d["lead"]), d["minutes"] - 0.5 * d["prior_minutes"])
    )
    rotation = np.column_stack((base, moves, teammate(d)))
    return dict(timing=rotation, history=np.column_stack((rotation, h))), h[:, 0]


if __name__ == "__main__":
    collect()
