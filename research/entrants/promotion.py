"""Compare Debut starting records on the registered histories and synthetic leagues."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from research.entrants.report import HISTORIES
from research.entrants.sources import ALIASES, History, america, original, soccer
from research.league_blend.report import MEASURES, scores
from research.league_blend.sports import VERSIONS
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.entrants import DebutForecasts, _adjust, _evidence
from statseye.gui.history import _outcome

SEEDS = range(3600, 3792)
METHODS = ("Quick", "Adaptive", "Blend", "Debut", "trial")


def jobs(root):
    nfl = root / "nfl.csv"
    yield from original(root / "nba", nfl)
    yield from america(nfl)
    yield from soccer(root)
    for seed in SEEDS:
        rows, _ = league(seed)
        yield History("simulation", str(seed), "soccer", rows, {2020, 2021, 2022})


def compare(history, *, version="v13"):
    source, key, sport, rows, years = history
    days = defaultdict(list)
    for row in rows:
        days[row["date"]].append(row)
    model = VERSIONS[version][1](sport=sport, promotion=sport in ("soccer", "handball"))
    predictions, results = [], []
    coverage = defaultdict(int)
    for day in league_days(days):
        batch = DebutForecasts(model)
        for g in day.games:
            c = g.contest
            year = int(c.season)
            if year not in years:
                continue
            coverage[year] += 1
            if model.prior < 20 or model.prior == model.draws:
                continue
            evidence = _evidence(model, c, batch)
            few, many = sorted(model.counts[name] for name in any_sport.names(c))
            if (evidence is not None) != (few == 0 and many >= 5):
                raise ValueError("Unexpected debut eligibility")
            if evidence is None:
                continue
            parts = model.components(c)
            old = _adjust(parts[2], evidence, promoted_wins=4)
            new = batch(c, parts)
            if (new != old) != (sport == "soccer" and evidence.promoted):
                raise ValueError("Unexpected change in Debut")
            if new.draw != old.draw or old.draw != parts[2].draw:
                raise ValueError("Draw mass changed")
            predictions.append((*parts, old, new))
            results.append(_outcome(g.margin))
        model.learn_day(day.games)
    if set(coverage) != years or model.prior != len(rows):
        raise ValueError("Incomplete history")
    p = np.asarray(predictions).reshape((-1, len(METHODS), 3))
    if (
        not np.isfinite(p).all()
        or (p < 0).any()
        or (p > 1).any()
        or (abs(p.sum(2) - 1) > 1e-10).any()
    ):
        raise ValueError("Invalid forecasts")
    return source, key, dict(coverage), scores(p, np.asarray(results, dtype=int))


def report(group):
    values = np.concatenate(list(group.values()))
    print(len(values), "games, half Brier, log loss, correct")
    for name, v in zip(METHODS, values.mean(0), strict=True):
        print(name, *[f"{x:.7f}" for x in v])
    n = len(group)
    counts = np.array([len(v) for v in group.values()])
    draw = np.random.default_rng(3600).multinomial(n, np.full(n, 1 / n), size=20000)
    for i in (2, 3):
        totals = np.array([(v[:, 4] - v[:, i]).sum(0) for v in group.values()])
        print(
            "vs",
            METHODS[i],
            "picks",
            totals[:, 2].sum(),
            "better Brier",
            int((totals[:, 0] < 0).sum()),
            "of",
            n,
        )
        print(np.quantile(draw @ totals / (draw @ counts)[:, None], [0.025, 0.975], axis=0))


def groups(records):
    out = defaultdict(lambda: defaultdict(list))
    for source, key, _, metrics in records:
        if not len(metrics):
            continue
        tags = [source]
        if source == "simulation":
            tags.append(("weaker", "average", "stronger")[int(key) // 2 % 3])
        else:
            tags.append("combined")
            if source != "original":
                tags.append("extension")
            if source == "soccer" and key not in ALIASES.values():
                tags.append("new divisions")
            if source == "original" and key in ALIASES.values():
                tags.append("original soccer")
        for tag in tags:
            out[tag][key].append(metrics)
    return {tag: {k: np.concatenate(v) for k, v in leagues.items()} for tag, leagues in out.items()}


def verify(records):
    """Audit membership and reproduce the two unchanged inputs at release precision."""
    seen = set()
    with Path(__file__).with_name("controls.csv").open(newline="") as stream:
        expected = {r["source"]: r for r in csv.DictReader(stream) if r["group"] == "debut"}
    if {r[0] for r in records} != {*expected, "simulation"}:
        raise ValueError("Missing or unexpected source")
    for source, target in expected.items():
        sample = [r for r in records if r[0] == source]
        counts = []
        for _, key, coverage, _ in sample:
            for year, n in coverage.items():
                label = key, year - (source == "soccer")
                if label in seen or n < 1:
                    raise ValueError("Duplicate or empty season")
                seen.add(label)
                counts.append(n)
        if (len(counts), sum(counts)) != HISTORIES[source]:
            raise ValueError(f"Incorrect history coverage in {source}")
        values = np.concatenate([r[3] for r in sample])
        means = [
            [float(target[f"{m}_{measure}"]) for measure in MEASURES] for m in ("quick", "adaptive")
        ]
        if len(values) != int(target["games"]) or not np.allclose(
            values.mean(0)[:2], means, rtol=0, atol=1e-10
        ):
            raise ValueError(f"Debut controls changed in {source}")
    simulations = [r for r in records if r[0] == "simulation"]
    if sorted(int(r[1]) for r in simulations) != list(SEEDS) or any(
        r[2] != {2020: 120, 2021: 120, 2022: 120} for r in simulations
    ):
        raise ValueError("Unexpected simulation coverage")


def decision(samples):
    for label in ("original", "extension", "soccer"):
        previous, trial = np.concatenate(list(samples[label].values())).mean(0)[3:]
        if not (trial[:2] < previous[:2]).all():
            yield f"Probability losses did not both fall for {label}"
        if label != "soccer" and not trial[2] >= previous[2]:
            yield f"Pick accuracy fell for {label}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--check", action="store_true", help="Require the recorded decision rule to pass"
    )
    parser.add_argument("--version", choices=("v13", "v14", "v15"), default="v13")
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as pool:
        histories = sorted(jobs(Path(".data")), key=lambda h: -len(h.rows))
        records = list(pool.map(partial(compare, version=args.version), histories))
    verify(records)
    samples = groups(records)
    for label, group in samples.items():
        print(label)
        report(group)
    if args.check and (issues := list(decision(samples))):
        parser.exit(1, "\n".join(issues) + "\n")


if __name__ == "__main__":
    main()
