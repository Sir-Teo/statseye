"""A paired trial of draw probabilities using the gap in margin ratings. See gap.md."""

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import exp

import numpy as np

from . import width
from .records import season_check
from .replay import jobs as archive_jobs
from .report import EXPECTED
from .sports import SEASONS, inputs
from .unknown import HISTORIES

BANKS = {**width.BANKS, "unseen": range(9600, 9984)}
ARCHIVE = {
    "full": EXPECTED["continuous"],
    "pairs": EXPECTED["pairs"],
    "opening": EXPECTED["2-19"] + EXPECTED["20-99"],
}


def candidates(model, game):
    base = model.forecast(game)
    m = model._match(game)
    if not m.draws:
        return (base,) * 4
    mix = model._mix
    trend = min(1, abs(mix._trend(m)))
    gap = 0
    if m.margin_logit is not None:
        margin = 1 / (1 + exp(-m.margin_logit))
        _, _, win = mix._project(m)
        gap = 0.65 * ((2 * win - 1) ** 2 - (2 * margin - 1) ** 2)
    weight = base.draw * (1 - base.draw) * min(1, 10 * m.draws / m.prior)
    balance = weight * 8 * gap * (1 - trend) / (32 + m.draws)
    surprise = -weight * 0.075 * trend

    return width.adjusted(base, balance, surprise)


def evaluate(job):
    mode, key = job
    if mode not in ARCHIVE:
        return width.evaluate(job, trial=candidates)
    name, _, years = key
    _, seasons = inputs(name, years[0], years[-1])
    if list(seasons) != list(years) or not all(seasons.values()):
        raise ValueError("Unexpected season coverage")
    opening = mode == "opening"
    meta, p = width.replay(
        seasons, years[0], False, minimum=2 if opening else 20, trial=candidates, opening=opening
    )
    return width.scored(mode, "nba" if name == "nba_recent" else name, meta, p)


def archive_report(mode, groups):
    labels = np.concatenate([np.repeat(key, len(m)) for key, m, _, _ in groups])
    n = np.concatenate([m[:, 0] for _, m, _, _ in groups])
    values = np.concatenate([v for _, _, v, _ in groups])
    if len(np.unique(labels)) != 13 or len(n) != ARCHIVE[mode]:
        raise ValueError("Unexpected archive coverage")
    if mode == "opening" and (n < 20).sum() != EXPECTED["2-19"]:
        raise ValueError("Unexpected opening count")
    for key, mask in [
        ("all", n >= 2),
        ("2-19", n < 20),
        ("20-99", (n >= 20) & (n < 100)),
        ("100+", n >= 100),
    ]:
        if mask.any():
            v = values[mask]
            print(
                mode,
                key,
                len(v),
                *(f"{x:.9f}" for x in v.mean(0)[:2].flat),
                "picks",
                (v[:, 1, 2] - v[:, 0, 2]).sum(),
                flush=True,
            )
    wins, interval = season_check(values[:, :2, :3], labels)
    print(mode, "improved", *wins, "interval", *interval.flat)
    print(mode, "balance and surprise alone", *(f"{x:.9f}" for x in values.mean(0)[2:].flat))
    half, loss, picks, _ = (values[:, 1] - values[:, 0]).sum(0)
    return half <= 0 and loss <= 0 and picks >= 0


def failed_comparisons(passed):
    required = {*HISTORIES, *BANKS, "pooled", "full"} - {"development"}
    if passed.keys() != {*HISTORIES, *BANKS, *ARCHIVE, "pooled"}:
        raise ValueError("Missing comparison")
    return sorted(k for k in required if not passed[k])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    tasks = {**dict.fromkeys(HISTORIES, SEASONS), **BANKS}
    tasks.update({mode: archive_jobs("continuous" if mode == "full" else mode) for mode in ARCHIVE})
    results = defaultdict(list)
    passed = {}

    def report(mode, groups):
        if mode in ARCHIVE:
            return archive_report(mode, groups)
        return width.report(mode, groups, banks=BANKS, control="v13", parts="balance and surprise")

    with ProcessPoolExecutor(args.workers) as pool:
        jobs = [(mode, key) for mode, group in tasks.items() for key in group]
        for mode, key, meta, values, draw in pool.map(evaluate, jobs):
            results[mode].append((key, meta, values, draw))
            if len(results[mode]) == len(tasks[mode]):
                passed[mode] = report(mode, results[mode])
    passed["pooled"] = report("pooled", results["validation"] + results["fresh"])
    print("Failed comparisons", failed_comparisons(passed))


if __name__ == "__main__":
    main()
