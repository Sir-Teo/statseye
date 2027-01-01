"""Reliability of tennis favorites and prior appearances. See confidence.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

from .opponents import check_control, paired_forecasts, report
from .report import scores
from .sports import inputs


def evaluate(job, *, version="v8"):
    tour, first, last, lag = job
    _, seasons = inputs(tour, first, last)
    days, before, after, y, few = map(
        np.asarray, zip(*paired_forecasts(seasons, last, lag, version=version), strict=True)
    )
    pair = np.stack((before, after), axis=1)
    if not np.all(np.isfinite(pair)) or np.any(pair < 0) or np.any(abs(pair.sum(2) - 1) > 1e-12):
        raise ValueError("Invalid probabilities")

    if not np.array_equal(
        before == before.max(1, keepdims=True), after == after.max(1, keepdims=True)
    ):
        raise ValueError("Changed a favorite")
    return days, scores(pair, y), few, pair.max(2)


def reliability(values, few, confidence):
    """Bin by earlier experience. Use the control to define high confidence."""
    print("Group, games, control and trial mean favorite probability, observed rate, loss changes")
    returning = (few >= 1) & (few < 5)
    high = confidence[:, 0] >= 0.8
    for label, mask in [
        ("short", few < 5),
        ("high within short", (few < 5) & high),
        ("high on debut", (few == 0) & high),
        ("one to four", returning),
        ("high with one to four", returning & high),
        ("below 60% with one to four", returning & (confidence[:, 0] < 0.60)),
        ("middle", (few >= 5) & (few < 20)),
        ("long", few >= 20),
    ]:
        if mask.any():
            print(
                label,
                mask.sum(),
                confidence[mask].mean(0),
                values[mask, 0, 2].mean(),
                (values[mask, 1, :2] - values[mask, 0, :2]).mean(0),
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    controls = {"v8": "v7", "v20": "v19", "v21": "v20", "v28": "v27"}
    parser.add_argument("--version", choices=controls, default="v8")
    args = parser.parse_args()
    control = controls[args.version]
    print("Comparison", control, "to", args.version)
    jobs = [
        (tour, first, last, lag)
        for first, last in [(2025, 2025), (2026, 2026), (2025, 2026)]
        for lag in ([1] if last == 2025 else [1, 3])
        for tour in ("atp", "wta")
    ]
    groups = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for job, results in zip(
            jobs, pool.map(partial(evaluate, version=args.version), jobs), strict=True
        ):
            groups[job[1:]].append(results)
            _, v, few, conf = results
            print(job, len(v), v.mean(0).flatten(), "predicted", conf.mean(0))
            reliability(v, few, conf)
    expected = {
        (2025, 2025, 1): 5865,
        (2026, 2026, 1): 5510,
        (2026, 2026, 3): 5484,
        (2025, 2026, 1): 5515,
        (2025, 2026, 3): 5515,
    }
    for k, group in groups.items():
        days, values, few, conf = map(np.concatenate, zip(*group, strict=True))
        if len(values) != expected[k]:
            raise ValueError(f"Unexpected coverage for {k}")
        print(k)
        report(days, values)
        reliability(values, few, conf)
        if k[1:] == (2026, 1):
            check_control(k[0] == k[1], values, control)
            old, new = values.mean(0)
            if not (new[:2] < old[:2]).all():
                raise ValueError(f"Expected both losses to fall in {k}")


if __name__ == "__main__":
    main()
