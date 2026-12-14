"""Separate the effects of quote quality and distributed player residuals."""

import os

import numpy as np

from research.arena.data import checksum, require
from research.walkforward.clock import blocks
from research.walkforward.props import player_lags

from .data import HERE, save
from .pool import regression
from .props import compare, innovation, load, report

NAMES = (
    "all",
    "gap",
    "lags",
    "clean",
    "clean_gap",
    "clean_lags",
    "split",
    "split_all",
    "separate",
    "binary6",
    "count6",
)
PAIRS = tuple((k, "midpoint") for k in NAMES) + (("split", "W17"), ("split", "all"))


def distributed(d, clock):
    values = np.column_stack((d["y"] - d["midpoint"], 0.5 * innovation(d)))
    lag = np.zeros((len(clock), 6, 2))
    history = {}
    keys = list(zip(d["pid"], d["stat"], strict=True))
    for _, ix, added in blocks(d["cut"], clock):
        for j in added:
            memory = history.setdefault(keys[j], np.zeros((6, 2)))
            memory[1:] = memory[:-1].copy()
            memory[0] = values[j]
        for j in ix:
            if keys[j] in history:
                lag[j] = history[keys[j]]
    return lag


def fit(d, delay=0):
    t, y, q = d["cut"], d["y"], d["midpoint"]
    regular = (d["width"] <= 0.05 + 1e-10) & (d["age"] <= 120)
    clock = np.where(np.isfinite(y), d["ready"] + delay, np.inf)
    liquid = np.where(regular, clock, np.inf)
    history = player_lags(d, clock)
    clean = player_lags(d, liquid)
    lag = distributed(d, liquid)
    require(np.array_equal(lag[:, 0, 0], clean[:, 0]), "lag drift")
    g = (d["sports"] - q)[:, None]
    gap = np.column_stack((g[:, 0] * regular, g[:, 0] * ~regular))
    designs = dict(
        all=np.column_stack((g, history)),
        gap=g,
        lags=history,
        clean=np.column_stack((g, clean)),
        clean_gap=g,
        clean_lags=clean,
        split=np.column_stack((gap, clean)),
        split_all=np.column_stack((gap, history)),
        separate=np.column_stack((gap, clean * regular[:, None], clean * ~regular[:, None])),
        binary6=np.column_stack((gap, lag[:, :, 0])),
        count6=np.column_stack((gap, lag[:, :, 1])),
    )
    pred = {}
    for k, x in designs.items():
        release = liquid if k.startswith("clean") else clock
        adjustment = regression(t, release, x, np.ones(len(q)), y - q, 10.0)
        pred[k] = np.clip(q + np.clip(adjustment, -0.08, 0.08), 0.01, 0.99)
    require(
        np.allclose(pred["separate"][regular], pred["clean"][regular], rtol=0, atol=1e-12),
        "separate groups mismatch",
    )
    return pred, {}


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    a, prior = compare(load("prior"), fit, "split")
    b, recent = compare(load("recent"), fit, "split")
    err = float(np.max(abs(a["all"] - a["W17"])))
    require(err < 1e-12, "W17 regression drift")
    out = report(
        a, b, primary="split", names=NAMES, pairs=PAIRS, controls=("W17", "midpoint", "all")
    )
    save(
        "width",
        dict(
            inputs=checksum(HERE / "data.json"),
            plan=checksum(HERE / "width.md"),
            prior_max_error=err,
            audit=dict(prior=prior, recent=recent),
            **out,
        ),
    )


if __name__ == "__main__":
    main()
