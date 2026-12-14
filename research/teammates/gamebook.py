"""W224. Condition the W70 legal score grid on archived aggregate thresholds."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.model import configuration
from research.lateprops.grade import paired
from research.teamplay.data import load
from research.teamplay.games import grade, saved, team
from statseye.evidence import reconcile_events
from statseye.joint import JointScore

from .roles import HERE, ROOT

BOOK = Path(".data/frontier")
ARMS = ("margin", "total", "all", "balanced")


def records(g):
    path = BOOK / "gamebook.json"
    pin = json.loads((BOOK / "game-archive.json").read_text())
    require(checksum(path) == pin["quotes"], "game market drift")
    clocks = dict(zip(g["event"], g["cut"], strict=True))
    groups = defaultdict(list)
    seen = set()
    for event, cut, kind, line, side, key, bid, ask, age, _ in json.loads(path.read_text()):
        if event not in clocks:
            continue
        require(
            clocks[event] == cut
            and 0 <= age < 600
            and 0 < bid <= ask < 1
            and key not in seen
            and kind in ("margin", "total", "winner")
            and (side == 1 or (side == -1 and kind == "margin")),
            "invalid quote clock, orientation or identity",
        )
        seen.add(key)
        if age <= 120 and ask - bid <= 0.050000001:
            groups[event].append(
                (
                    kind,
                    line,
                    side,
                    (bid + ask) / 2,
                    0.01 * max(1, (ask - bid) * 100) ** 2 * (1 + age / 60),
                )
            )
    return groups


def revise(base, quotes, mode):
    grid = base.grid
    require(mode in ARMS, "unknown book treatment")
    rows = [
        v for v in quotes if mode in ("all", "balanced") or ((v[0] == "total") == (mode == "total"))
    ]
    if not rows:
        return base, 0, 0.0
    n = Counter(r[0] for r in rows)
    flags = []
    prices = []
    variance = []
    for kind, line, side, q, noise in rows:
        value = grid.total if kind == "total" else grid.home - grid.away
        flags.append(side * value > line)
        prices.append(q)
        variance.append(noise * (n[kind] if mode == "balanced" else 1))
    result = reconcile_events(base.mass, flags, prices, variance)
    require(not result.mass[base.mass == 0].any(), "unsupported score")
    return JointScore(grid, result.mass), result.iterations, result.residual


def run():
    g, _, _ = load()
    mask = g["year"] == 2027
    ref = saved(g)["team"].reshape(len(mask), 2, -1)[mask]
    d = {k: v[mask] for k, v in g.items()}
    book = records(d)
    grid = configuration("nba")[0]
    n = len(d["event"])
    outcomes = {k: np.empty_like(ref) for k in ("W70", *ARMS)}
    losses = defaultdict(dict)
    it = 0
    error = 0.0
    coverage = Counter()
    for i, event in enumerate(d["event"]):
        base = team(grid, d, i)
        qs = book[event]
        coverage.update(set(v[0] for v in qs))
        y = (int((d["total"][i] + d["margin"][i]) / 2), int((d["total"][i] - d["margin"][i]) / 2))
        for k in outcomes:
            law, steps, drift = (base, 0, 0.0) if k == "W70" else revise(base, qs, k)
            it = max(it, steps)
            error = max(error, drift)
            outcomes[k][i], values = grade(law, y)
            for metric, value in values.items():
                losses[metric].setdefault(k, np.empty(n))[i] = value
    np.testing.assert_array_equal(outcomes["W70"], ref)
    results = {}
    pairs = [(k, "W70") for k in ARMS] + [("all", k) for k in ("balanced", "margin", "total")]
    frame = dict(cut=d["cut"], event=d["event"])
    for metric, values in losses.items():
        results[metric] = dict(
            means={k: v.mean() for k, v in values.items()}, tests=paired(frame, values, pairs)
        )
        print(metric, results[metric]["means"], flush=True)
    path = ROOT / "gamebook.npz"
    np.savez_compressed(path, event=d["event"], cut=d["cut"], **outcomes)
    write(
        ROOT / "gamebook.json",
        dict(
            plan=checksum(HERE / "gamebook.md"),
            source=checksum(BOOK / "gamebook.json"),
            scores=checksum(HERE / "scores.json"),
            file=checksum(path),
            n=n,
            coverage=dict(coverage),
            quotes=sum(map(len, book.values())),
            iterations=it,
            residual=error,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
