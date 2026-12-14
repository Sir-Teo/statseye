"""Ablations after the initial matchup experiment. Keep the W19 predictions fixed."""

import json

import numpy as np
from scipy.spatial.distance import cdist

from research.arena.data import checksum, require
from research.possessions.players import original_panel

from .state import DAY, HERE, ROOT, pool, save, surprises


def league(cut, release, style, errors, chunk=128):
    """Exact Gaussian similarity over all available appearances, bounded working set."""
    require(np.all(cut < release) and np.all(np.diff(cut) >= 0), "invalid order")
    old = np.argsort(release, kind="stable")
    source = style[old]
    times = release[old]
    values = errors[old].reshape(len(cut), -1)
    out = np.zeros_like(values)
    for i in range(0, len(cut), chunk):
        rows = slice(i, i + chunk)
        t = cut[rows]
        stop = np.searchsorted(times, t[-1], side="right")
        if stop:
            # Factor decay about the first cutoff of this batch, then mask later labels.
            weights = cdist(style[rows], source[:stop], "sqeuclidean")
            weights *= -0.5
            np.exp(weights, out=weights)
            weights *= np.exp2((times[:stop] - t[0]) / (60 * DAY))
            weights *= np.exp2((t[0] - t) / (60 * DAY))[:, None]
            weights[:, np.searchsorted(times, t[0], side="right") :] *= (
                t[:, None] >= times[np.searchsorted(times, t[0], side="right") : stop]
            )
            out[rows] = pool(values[:stop], weights, 750.0)
    return out.reshape(errors.shape)


def prepare():
    pin = json.loads((HERE / "state.json").read_text())
    require(checksum(ROOT / "state.npz") == pin["file"], "state mismatch")
    d = dict(np.load(ROOT / "state.npz"))
    raw, *_ = original_panel()
    require(
        all(np.array_equal(d[k], raw[k]) for k in ("pid", "event", "cut", "ready", "y")),
        "panel drift",
    )
    minutes = raw["mu"][:, 0]
    errors = surprises(d["y"], minutes, d["centers"], d["sd"])
    release = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    path = ROOT / "league.npz"
    np.savez(path, league=league(d["cut"], release, d["style"], errors), minutes=minutes)
    save(
        "league",
        dict(
            file=checksum(path),
            state=checksum(HERE / "state.json"),
            control=checksum(HERE / "control.md"),
        ),
    )


if __name__ == "__main__":
    prepare()
