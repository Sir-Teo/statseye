"""W128. Decompose quote movement and make the missing observation explicit."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, width
from research.signals.replay import score

from .source import HERE, ROOT, panel

CLASSES = ("absent", "better", "same", "worse")


def classify(ask, book):
    require(
        ask.shape == book.shape and ask.ndim == 2 and ask.shape[1] == 2 and np.isfinite(ask).all(),
        "bad quote shape",
    )
    valid = np.isfinite(book).all(1)
    for v in (ask, book[valid]):
        require(((v > 0) & (v < 1)).all() and (width(v) >= -1e-9).all(), "invalid prices")
    delta = book - ask
    states = np.where(delta < -1e-9, 1, np.where(delta > 1e-9, 3, 2))
    return np.where(valid[:, None], states, 0)


def details(d, p):
    q = d["midpoint"]
    future = d["future"][:, 4]
    w = width(future)
    m = mid(future)
    change = future - d["ask"]
    values = {}
    for name, mask in (
        ("exact", np.isfinite(w)),
        ("tight", w <= 0.01000001),
        ("wider", w > 0.01000001),
    ):
        values[name] = dict(
            scores=score(p, m, mask),
            mean_delta=float((m - q)[mask].mean()),
            ask_delta=change[mask].mean(0).tolist(),
            both_worse=int((mask & (change > 1e-9).all(1)).sum()),
        )
    side = (p["full"] < q).astype(int)
    chosen = change[np.arange(len(side)), side]
    signed = (m - q) * np.where(side, -1, 1)
    nonzero = abs(p["full"] - q) > 1e-12
    use = nonzero & np.isfinite(m)
    good = use & (signed > 1e-9)
    values["direction"] = dict(
        n=int(nonzero.sum()),
        observed=int(use.sum()),
        better_midpoint=int(good.sum()),
        better_ask=int((use & (chosen < -1e-9)).sum()),
        positive_mark_above_ask=int((signed[use] > 0.005 + 1e-9).sum()),
        unchanged_ask_on_good=int((good & (abs(chosen) <= 1e-9)).sum()),
        mean_signed=float(signed[use].mean()),
        mean_ask_change=float(chosen[use].mean()),
    )
    return values


def run():
    d = panel()
    path = ROOT / "drift.npz"
    require(checksum(path) == json.loads((HERE / "drift.json").read_text())["file"], "W126 drift")
    with np.load(path) as f:
        np.testing.assert_array_equal(f["ticker"], d["ticker"])
        p = {k: f[k] for k in f if k != "ticker"}
    values = details(d, p)
    counts = {}
    for lag in (1, 3, 5):
        y = classify(d["ask"], d["future"][:, lag - 1])
        counts[str(lag)] = {
            s: dict(zip(CLASSES, np.bincount(v, minlength=4).tolist(), strict=True))
            for s, v in zip(("yes", "no"), y.T, strict=True)
        }
    write(
        ROOT / "books.json",
        dict(
            plan=checksum(HERE / "availability.md"),
            source=checksum(HERE / "drift.json"),
            movement=values,
            counts=counts,
        ),
    )
    print(values["direction"], counts)


if __name__ == "__main__":
    run()
