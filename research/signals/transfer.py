"""W103. Replay the sports residual across the full one-cent ladder."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import ROOT as W42
from research.bridge.transfer import build
from research.calibration.props import inputs as player_inputs
from research.combinations.extend import eastern
from research.combinations.source import write
from research.flow.features import mid
from research.linked.data import subset
from research.linked.ladder import features
from research.linked.movement import interact, issue
from statseye.residual import residual_replay

from .archive import HERE, ROOT
from .expanded import PIN, inputs
from .payout import paired
from .replay import score

PAIRS = (("sports", "price"), ("both", "ladder"), ("sports", "carry"))


def load():
    pin = json.loads((HERE / "expanded.json").read_text())
    file = ROOT / "expanded.npz"
    require(
        pin["history"] == checksum(PIN)
        and pin["plan"] == checksum(HERE / "expansion.md")
        and pin["file"] == checksum(file),
        "W102 drift",
    )
    d = inputs()
    archive, _ = player_inputs()
    clocks = dict(
        zip(zip(archive["event"], archive["pid"], strict=True), archive["cut"], strict=True)
    )
    require(len(clocks) == len(archive["cut"]), "duplicate player prediction")
    issued = np.array([clocks.get(key, -1) for key in zip(d["event"], d["pid"], strict=True)])
    known = issued >= 0
    np.testing.assert_array_equal(issued[known], d["cut"][known])
    np.testing.assert_array_equal(d["sports"][~known], d["midpoint"][~known])
    with np.load(file) as f:
        np.testing.assert_array_equal(f["ticker"], d["ticker"])
        d.update(f)
    d["date"] = np.array([eastern(t) for t in d["cut"]])
    return d


def design(d):
    a = build(True)
    q, x, i, j = features(a, 10, a["cut"])
    with np.load(W42 / "players.npz") as f:
        np.testing.assert_array_equal(f["tickers"][i, j], d["ticker"])
    for k in q:
        np.testing.assert_array_equal(q[k], d[k])
    z = interact(d["stat"], d["sports"] - d["midpoint"])
    return dict(
        price=x["price"],
        sports=np.column_stack((x["price"], z)),
        ladder=x["ladder"],
        both=np.column_stack((x["ladder"], z)),
    )


def predict(d, x, y):
    reference, audit = issue(d, x, y, 5)
    p = d["midpoint"]
    t = d["cut"]
    ready = np.where(np.isfinite(y), t + 360, np.inf)
    out = {"carry": p}
    for k, mat in x.items():
        f = np.full(len(p), np.nan)
        for b in residual_replay(mat, t, ready, p, y, max_change=0.08, bounds=(0, 1)):
            f[b.indices] = b.forecast
        np.testing.assert_allclose(f, reference[k], atol=1e-12, rtol=0)
        out[k] = f
    return out, audit


def breakdown(d, p, y, mask):
    keep = mask & np.isfinite(y)
    loss = {k: (v[keep] - y[keep]) ** 2 for k, v in p.items()}
    _, event = np.unique(d["event"][keep], return_inverse=True)
    dates = d["date"][keep]
    weeks = np.array(dates, dtype="datetime64[D]").astype(int)
    _, week = np.unique((weeks + 3) // 7, return_inverse=True)
    contributions = {}
    for k, r in PAIRS:
        delta = loss[k] - loss[r]
        totals = np.bincount(week, weights=delta)
        games = np.bincount(event, weights=delta)
        contributions[k + "_vs_" + r] = dict(
            weeks=len(totals),
            better=int((totals < 0).sum()),
            equal_game_delta=float(np.mean(games / np.bincount(event))),
            delta_without_best_game=float(
                (games.sum() - games.min()) / (len(delta) - np.bincount(event)[games.argmin()])
            ),
        )
    return dict(
        scores=paired(dates, loss, PAIRS, 6),
        contribution=contributions,
        games=len(set(event)),
        exact=score(p, y, mask),
        flat=score(p, np.where(np.isfinite(y), y, p["carry"]), mask),
        stats={s: score(p, y, mask & (d["stat"] == s)) for s in sorted(set(d["stat"]))},
    )


def run():
    d = load()
    x = design(d)
    y = mid(d["future"][:, 4])
    p, audit = predict(d, x, y)
    outside = d["outside"]
    excluded = subset(d, outside)
    separate, check = predict(excluded, subset(x, outside), y[outside])
    path = ROOT / "transfer.npz"
    np.savez_compressed(path, ticker=d["ticker"], **p)
    result = dict(
        file=checksum(path),
        source=checksum(HERE / "expanded.json"),
        audit=audit,
        all=breakdown(d, p, y, np.ones(len(y), bool)),
        outside=breakdown(d, p, y, outside),
        original=score(p, y, ~outside),
        disjoint=dict(audit=check, exact=score(separate, y[outside], outside[outside])),
    )
    write(ROOT / "transfer.json", result)
    for k in ("all", "outside"):
        print(k, result[k]["exact"], result[k]["scores"])


if __name__ == "__main__":
    run()
