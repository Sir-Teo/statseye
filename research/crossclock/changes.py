"""W249. Does a direction-symmetric response to relative movement travel better?"""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.evaluate import signals, simulate
from research.combinations.source import write
from research.flow.archive import OFFSETS
from research.lateprops.grade import paired
from research.walkforward.clock import monday
from statseye.transfer import transfer_replay

from .archive import HERE, ROOT
from .hockey import verify
from .totals import MODELS, data, features, forecasts

CONTROLS = ("carry", "own", "solo")


def changes(a):
    """Compute weighted changes within the same game and issue time only."""
    change = np.clip(a["own"][:, 4:7], -0.02, 0.02)
    seen = a["own"][:, 7:10] == 0
    other = np.zeros_like(change)
    group = (a["game"][1:] != a["game"][:-1]) | (a["time"][1:] != a["time"][:-1])
    for ix in np.split(np.arange(len(change)), np.flatnonzero(group) + 1):
        price = a["base"][ix]
        w = np.exp(-abs(price[:, None] - price[None, :]) / 0.15)
        np.fill_diagonal(w, 0)
        other[ix] = (w @ change[ix]) / np.maximum(w @ seen[ix], 1e-12)

    def interact(x):
        return np.column_stack([x, x * (a["own"][:, 3:4] > 0), x * ~a["tight"][:, None]])

    solo = interact(change)
    return dict(a, solo=solo, relative=np.column_stack([solo, interact(other)]))


def replay(panels, first):
    def both(k):
        return np.concatenate([a[k] for a in panels.values()])

    at, ready, q = map(both, ("time", "release", "base"))
    y = both("future")[:, 0] - q
    league = np.concatenate([np.full(len(a["time"]), k) for k, a in panels.items()])
    preds = {k: np.full_like(q, np.nan) for k in ("solo", *MODELS)}
    domains, issued, released = [np.tile(v, 2) for v in (league, at, ready)]
    for name in ("solo", "relative"):
        x = both(name)
        for b in transfer_replay(
            np.vstack((x, -x)),
            domains,
            issued,
            released,
            np.r_[y, -y],
            fit_at=monday(issued),
            penalty=1000,
        ):
            if b.boundary < first + 14 * 86400:
                continue
            use = b.indices < len(q)
            ix = b.indices[use]
            for k in ("local",) if name == "solo" else MODELS:
                delta = getattr(b, k)
                np.testing.assert_allclose(delta[use], -delta[~use], rtol=0, atol=1e-10)
                preds["solo" if name == "solo" else k][ix] = np.clip(
                    q[ix] + np.clip(delta[use], -0.05, 0.05), 0, 1
                )
    return {s: {k: v[league == s] for k, v in preds.items()} for s in panels}


def evaluate(d, a, p):
    out = {}
    eligible = np.isfinite(p["carry"])
    for v in p.values():
        np.testing.assert_array_equal(np.isfinite(v), eligible)
    for key, mask in (("all", eligible), ("tight", eligible & a["tight"])):
        ok = mask & np.isfinite(a["future"][:, 0])
        losses = {k: ((v[ok] - a["future"][ok, 0]) * 100) ** 2 for k, v in p.items()}
        frame = dict(event=a["game"][ok], cut=a["time"][ok])
        tests = paired(frame, losses, [(k, ref) for k in MODELS for ref in (*CONTROLS, "linked")])
        out[key] = dict(n=int(ok.sum()), mse={k: v.mean() for k, v in losses.items()}, tests=tests)
    raw = dict(bars=d["bars"].reshape(-1, 1, 1, len(OFFSETS), 5), paid=d["paid"].reshape(-1, 1, 1))
    out["execution"] = {}
    for k in MODELS:
        orders, best = signals(a, 0, p[k])
        out["execution"][k] = dict(
            best=best,
            scenarios={
                f"lag{lag}_volume{int(v)}": simulate(raw, a, 0, orders, lag, v)
                for lag in (1, 3)
                for v in (False, True)
            },
        )
    return out


def run():
    verify()
    raw = data()
    path = ROOT / "hockey.npz"
    require(checksum(path) == json.loads((HERE / "hockey.json").read_text())["panel"], "NHL drift")
    with np.load(path) as f:
        raw["nhl"] = dict(f)
    first = max(d["cut"].min() + 1800 for d in raw.values())
    results = {}
    for delay in (0, 1):
        panels = {k: changes(features(d, delay)) for k, d in raw.items()}
        old, _ = forecasts(panels, first)
        p = replay(panels, first)
        pivot = np.median(np.unique(np.concatenate([a["time"] for a in panels.values()])))
        alt = {}
        for s, a in panels.items():
            future = a["future"].copy()
            future[a["release"] > pivot] = 0.72
            alt[s] = dict(a, future=future)
        check = replay(alt, first)
        rows = {}
        for s, a in panels.items():
            prior = a["time"] <= pivot
            for k, v in p[s].items():
                np.testing.assert_array_equal(v[prior], check[s][k][prior])
                require((abs(v - check[s][k]) > 1e-9).any(), "weak label mutation")
            arms = dict(p[s], own=old[s]["own"], carry=old[s]["carry"], linked=old[s]["local"])
            rows[s] = evaluate(raw[s], a, arms)
            print(delay, s, rows[s]["all"]["mse"], flush=True)
        results[str(delay)] = rows
    passed = {
        k: all(
            row["all"]["tests"][k + "_vs_" + ref][g]["interval"][1] < 0
            for rows in results.values()
            for row in rows.values()
            for ref in CONTROLS
            for g in ("week", "game")
        )
        for k in MODELS
    }
    print(passed, flush=True)
    write(
        ROOT / "changes.json",
        dict(
            plan=checksum(HERE / "changes.md"),
            source=checksum(HERE / "replication.json"),
            passed=passed,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
