"""Check the league replay inventory, then write aggregates without match records."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .replay import COLUMNS, METHODS, jobs

MEASURES = ("brier", "log", "correct")
EXPECTED = {
    "continuous": 153053,
    "pairs": 150712,
    "2-19": 3562,
    "20-99": 16822,
    "development": 16128,
    "validation": 16128,
    "fresh": 64512,
}


def read(root, mode):
    tasks = jobs(mode)
    blocks = []
    inputs = {}
    for key, sport, years in tasks:
        name = f"{key}-{years[0]}-{years[-1]}"
        details = json.loads((root / mode / f"{name}.json").read_text())
        if (
            details["league"],
            details["sport"],
            details["years"],
            details["methods"],
            details["columns"],
        ) != (key, sport, years, list(METHODS), list(COLUMNS)):
            raise ValueError(f"Unexpected block metadata for {name}")
        size = details["count"]
        with np.load(root / mode / f"{name}.npz") as scores:
            meta, p = scores["meta"], scores["p"]
        if (
            p.shape != (size, len(METHODS), 3)
            or meta.shape != (size, len(COLUMNS))
            or not np.isfinite(p).all()
            or np.min(p) < 0
            or np.max(p) > 1
            or np.max(abs(p.sum(2) - 1)) > 1e-10
            or np.any(np.diff(meta[:, 1]) < 0)
        ):
            raise ValueError(f"Invalid forecast batch for {name}")
        group = "nba" if key == "nba_recent" else key
        if sport == "other":
            group = str(years[0])
        else:
            if set(details["manifest"]) != set(map(str, years)) or set(meta[:, 0]) != set(years):
                raise ValueError(f"Season mismatch in {name}")
            for year in years:
                if (group, year) in inputs:
                    raise ValueError(f"Repeated league-season in {name}")
                inputs[group, year] = details["manifest"][str(year)]
        blocks.append((meta, p, np.repeat(group, size), np.repeat(sport, size)))
    if inputs and (len(inputs) != 213 or sum(r["input"] for r in inputs.values()) != 153418):
        raise ValueError("Expected all 213 historical seasons")
    return inputs, tuple(np.concatenate(part) for part in zip(*blocks, strict=True))


def scores(p, y):
    """One row per game and model. Equal share of credit if the top picks tie."""
    truth = np.eye(3)[y]
    brier = 0.5 * np.sum((p - truth[:, None, :]) ** 2, axis=2)
    observed = (p * truth[:, None, :]).sum(2)
    loss = -np.log(np.maximum(1e-9, observed))
    picks = p == p.max(2, keepdims=True)
    correct = (picks * truth[:, None, :]).sum(2) / picks.sum(2)
    return np.stack((brier, loss, correct), axis=2)


def brier_parts(p, y):
    """Split half Brier into draw error and error in home minus away probability."""
    draw = p[:, :, 1] - (y == 1)[:, None]
    # Home and away errors sum to minus the draw error. Their difference
    # has target +1 for a home win, 0 for a draw and -1 for an away win.
    gap = p[:, :, 0] - p[:, :, 2] - (1.0 - y[:, None])
    return np.stack((0.75 * draw**2, 0.25 * gap**2), axis=2)


def summary(values):
    averages = values.mean(0)
    return dict(
        games=len(values),
        **{
            method + "_" + measure: averages[i, j]
            for i, method in enumerate(METHODS)
            for j, measure in enumerate(MEASURES)
        },
    )


def clusters(values, labels, samples=20000):
    """Resample complete leagues (complete seeds for the simulations) on both sides."""
    groups, index, n = np.unique(labels, return_inverse=True, return_counts=True)
    count = len(groups)
    diffs = values[:, 2:3, :] - values[:, :2, :]
    totals = np.zeros((count, 2, 3))
    np.add.at(totals, index, diffs)
    avg = totals.sum(0) / len(labels)
    if count >= 2:
        draw = np.random.default_rng(405).multinomial(
            count, np.full(count, 1 / count), size=samples
        )
        delta = (draw @ totals.reshape(count, 6)) / (draw @ n)[:, None]
        low, high = np.quantile(delta.reshape(-1, 2, 3), [0.025, 0.975], axis=0)
    for i, control in enumerate(METHODS[:2]):
        for j, measure in enumerate(MEASURES):
            direction = 1 if measure == "correct" else -1
            yield dict(
                control=control,
                measure=measure,
                clusters=count,
                games=len(labels),
                average_delta=avg[i, j],
                low95=low[i, j] if count >= 2 else "",
                high95=high[i, j] if count >= 2 else "",
                better_clusters=int((direction * totals[:, i, j] > 0).sum()),
            )


def selections(mode, meta, unit):
    _, prior, few, many, returning, first, jump, _ = meta.T
    yield "all", prior >= 2
    if mode not in ("2-19", "20-99"):
        yield "20-99", prior < 100
        yield "100+", prior >= 100
    yield "debut", (few == 0) & (many >= 5)
    yield "limited", (few >= 1) & (few < 5) & (many >= 5)
    yield "both_new", many < 5
    yield "established", few >= 5
    yield "returning", returning == 1
    yield "first_draw", first == 1
    if mode in ("development", "validation", "fresh"):
        yield "after_jump", jump == 1
        yield "stable", unit.astype(int) % 2 == 0
    elif mode in ("pairs", "continuous"):
        yield "without_mlb", unit != "mlb"


def summarize(mode, data, output):
    meta, p, unit, sport = data
    if len(meta) != EXPECTED[mode]:
        raise ValueError(f"{mode} has {len(meta)} matches")
    simulation = mode in ("development", "validation", "fresh")
    values = scores(p, meta[:, -1])
    for group, mask in selections(mode, meta, unit):
        if not mask.any():
            continue
        sample = values[mask]
        key = dict(mode=mode, group=group)
        row = dict(**key, **summary(sample))
        for i, method in enumerate(METHODS[:3]):
            row[method + "_zero_draws"] = int(((p[:, i, 1] == 0) & (meta[:, -1] == 1) & mask).sum())
        output["summary"].append(row)
        for ci in clusters(sample, unit[mask]):
            output["intervals"].append(dict(**key, **ci))
        if simulation:
            continue
        for level, column in (("league", unit), ("sport", sport)):
            for name in np.unique(column[mask]):
                output["groups"].append(
                    dict(**key, level=level, name=name, **summary(values[mask & (column == name)]))
                )
    if simulation:
        return
    for name in np.unique(unit):
        ix = unit == name
        for year in np.unique(meta[ix, 0]):
            output["seasons"].append(
                dict(
                    mode=mode, league=name, year=year, **summary(values[ix & (meta[:, 0] == year)])
                )
            )
        for i, method in enumerate(METHODS[:3]):
            pred = p[ix, i].max(axis=1)
            hits = values[ix, i, 2]
            cuts = np.array([0.50, 0.55, 0.60, 0.65, 0.70, 0.80, 0.90])
            bands = np.searchsorted(cuts, pred, side="right")
            for band in [None, *np.unique(bands)]:
                sel = np.ones(len(bands), dtype=bool) if band is None else bands == band
                lower = "all" if band is None else float(cuts[band - 1]) if band else 0
                output["confidence"].append(
                    dict(
                        mode=mode,
                        league=name,
                        method=method,
                        lower=lower,
                        games=sel.sum(),
                        mean_forecast=pred[sel].mean(),
                        wins=hits[sel].mean(),
                    )
                )
    allgames = next(r for r in output["summary"] if r["mode"] == mode and r["group"] == "all")
    for level in ("league", "sport"):
        rows = [
            r
            for r in output["groups"]
            if r["mode"] == mode and r["group"] == "all" and r["level"] == level
        ]
        if sum(r["games"] for r in rows) != len(meta):
            raise ValueError(f"{level} counts do not add up")
        for key in ("quick_brier", "adaptive_brier", "blend_brier", "blend_log", "blend_correct"):
            if abs(sum(r[key] * r["games"] for r in rows) / len(meta) - allgames[key]) > 1e-10:
                raise ValueError(f"{level} totals disagree on {key}")


def write(folder: Path, name: str, rows: list[dict]):
    with (folder / f"{name}.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def report(root, out):
    output = defaultdict(list)
    reference = None
    for mode in ("continuous", "pairs", "opening", "simulation", "fresh"):
        inputs, data = read(root, mode)
        if inputs:
            if reference is not None and inputs != reference:
                raise ValueError("The histories did not use identical inputs")
            reference = inputs
        if mode == "opening":
            for label, keep in [("2-19", data[0][:, 1] < 20), ("20-99", data[0][:, 1] >= 20)]:
                summarize(label, tuple(x[keep] for x in data), output)
        elif mode == "simulation":
            for label, keep in [
                ("development", data[2].astype(int) < 600),
                ("validation", data[2].astype(int) >= 600),
            ]:
                summarize(label, tuple(x[keep] for x in data), output)
        else:
            summarize(mode, data, output)
    output["inputs"] = [dict(league=k, year=y, **r) for (k, y), r in sorted(reference.items())]
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in output.items():
        write(out, name, rows)
    for row in output["summary"]:
        if row["group"] == "all":
            print(row["mode"], row["games"], *(f"{row[key + '_brier']:.6f}" for key in METHODS[:3]))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    report(args.root, args.out)
