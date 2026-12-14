"""W175. Decompose the change in population and threshold weighting."""

import json

import numpy as np

from research.allocation import data
from research.allocation.minutes import forecasts
from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.data import interval, resample
from research.redistribution.score import distributions

from .archive import HERE, ROOT
from .pricing import STATS, expected
from .quotes import decision, inputs


def listed(d, index, mask, n):
    """Average across strikes within a player-game-stat cell, before any aggregation."""
    out = np.full((n, len(STATS), 2), np.nan)
    for j, k in enumerate(STATS):
        use = mask & (d["stat"] == k) & d["played"]
        ids = index[use]
        require((ids >= 0).all(), "missing candidate")
        count = np.bincount(ids, minlength=n)
        active = count > 0
        for h, model in enumerate(("W12", "late")):
            err = (d[model][use] - d["actual"][use]) ** 2
            out[active, j, h] = np.bincount(ids, weights=err, minlength=n)[active] / count[active]
    return out


def compare(d, values):
    report = {}
    frame = dict(event=d["event"], cut=d["cut"])
    for k, v in values.items():
        np.testing.assert_array_equal(np.isfinite(v[:, :, 0]), np.isfinite(v[:, :, 1]))
        count = np.isfinite(v[:, :, 0]).sum(0)
        means = np.nanmean(v, axis=0)
        change = means[:, 1] / means[:, 0] - 1
        report[k] = dict(
            cells=count.tolist(),
            base=means[:, 0].tolist(),
            model=means[:, 1].tolist(),
            relative=change.mean(),
            by_stat=change.tolist(),
        )
        frame[k] = np.nan_to_num(v).reshape(len(v), -1)

    def columns(part):
        for k in values:
            yield from part[k].T

    for group, draws, _ in resample(frame, columns):
        blocks = draws.reshape(len(draws), len(values), len(STATS), 2)
        require((blocks[:, :, :, 0] > 0).all(), "empty stat resample")
        for i, k in enumerate(values):
            changes = (blocks[:, i, :, 1] / blocks[:, i, :, 0] - 1).mean(1)
            report[k][group] = interval(changes, len(values))
    return report


def run():
    tab, a, bars = inputs()
    tight, _ = decision(a, tab, bars, 14)
    d, w4 = data.load()
    means = expected(d, forecasts())
    scores = distributions(d, dict(W4=w4, W12=means["W12"], late=means["late"]))
    mask = (d["year"] == 2027) & (d["y"][:, 0] > 0)
    sub = {k: d[k][mask] for k in ("event", "cut", "pid")}
    ref = np.stack([scores[k][mask] for k in ("W12", "late")], axis=-1)
    pos = {k: i for i, k in enumerate(zip(sub["event"], sub["pid"], strict=True))}
    index = np.array([pos.get(k, -1) for k in zip(tab["event"], tab["pid"], strict=True)])
    np.testing.assert_array_equal(index >= 0, tab["played"])
    values = {"all_rps": ref}
    raw = {}
    for label, use in (
        ("listed", np.ones(len(index), bool)),
        ("tight", np.isin(np.arange(len(index)), tight["index"])),
    ):
        cells = listed(tab, index, use, len(ref))
        values[label + "_rps"] = np.where(np.isfinite(cells), ref, np.nan)
        values[label + "_strikes"] = cells
        score = use & tab["played"]
        raw[label] = {
            k: ((tab[k][score] - tab["actual"][score]) ** 2).mean() for k in ("W12", "late")
        }
    report = compare(sub, values)
    prior = json.loads((data.HERE / "regulars.json").read_text())["results"]["2027"][
        "relative_w12"
    ]["soft"]
    require(abs(report["all_rps"]["relative"] - prior) < 1e-12, "W166 RPS mismatch")
    write(
        ROOT / "coverage.json",
        dict(
            plan=checksum(HERE / "coverage.md"),
            payout=checksum(HERE / "payout.json"),
            stats=STATS,
            raw=raw,
            results=report,
        ),
    )
    print({k: r["relative"] for k, r in report.items()})


if __name__ == "__main__":
    run()
