"""Paired replay of the original release and current Blend on all 433 league-seasons."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from itertools import chain
from pathlib import Path

import numpy as np

from research.entrants.report import HISTORIES
from research.entrants.sources import america, original, soccer
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.gui.history import _outcome
from statseye.gui.league import _Form

from .paired import changed_picks
from .replay import OpponentBlend, RecordBlend, ReleaseBlend
from .report import clusters, scores
from .sports import VERSIONS

# Number of games and the published half Brier for Quick and 0.2.0, at table precision.
RELEASE = {
    "2-19": (7284, 0.288232, 0.280419),
    "20-99": (34053, 0.276085, 0.274266),
    "100+": (202693, 0.251499, 0.251520),
    "restart": (244030, 0.256026, 0.255557),
    "both new": (17381, 0.284269, 0.279038),
    "swing": (53342, 0.245419, 0.245639),
    "continuous": (245707, 0.252674, 0.252574),
}


def inventory(root):
    nfl = root / "nfl.csv"
    histories = list(chain(original(root / "nba", nfl), america(nfl), soccer(root)))
    seen = set()
    sizes = defaultdict(lambda: [0, 0])
    for h in histories:
        counts = defaultdict(int)
        for row in h.rows:
            counts[int(row["season"])] += 1
        for year in h.years:
            key = h.league, year - (h.source == "soccer")
            if key in seen or not counts[year]:
                raise ValueError("Duplicate or empty season")
            seen.add(key)
            sizes[h.source][0] += 1
            sizes[h.source][1] += counts[year]
    if {k: tuple(v) for k, v in sizes.items()} != {
        k: v for k, v in HISTORIES.items() if k != "synthetic"
    }:
        raise ValueError("Archive coverage changed")
    return histories


def compare(job, *, model_type=VERSIONS["v56"][1], reference=ReleaseBlend, keep_favorites=False):
    history, restart = job
    _, league, sport, rows, years = history
    days = defaultdict(list)
    for row in rows:
        if not restart or int(row["season"]) in years:
            days[row["date"]].append(row)
    last = None
    meta, predictions, results = [], [], []
    for day in league_days(days):
        year = int(day.games[0].contest.season)
        if any(int(g.contest.season) != year for g in day.games):
            raise ValueError("Mixed seasons on one date")
        if last is None or (restart and year != last):
            options = dict(sport=sport, promotion=sport in ("soccer", "handball"))
            old, new = reference(**options), model_type(**options)
            form = _Form()
        if last is not None and year < last:
            raise ValueError("Nonchronological seasons")
        last = year
        if new.prior >= (2 if restart else 20) and new.prior > new.draws and year in years:
            for g in day.games:
                c = g.contest
                q, a, b = old.components(c)
                quick, adaptive, current = new.components(c)
                if q != quick or a != adaptive:
                    raise ValueError("Control inputs diverged")
                h, v = any_sport.names(c)
                meta.append(
                    (new.prior, max(new.counts[h], new.counts[v]) < 5, form.swung(c.season, h, v))
                )
                predictions.append((q, a, b, current))
                results.append(_outcome(g.margin))
        old.learn_day(day.games)
        new.learn_day(day.games)
        form.learn(day.games)
    p = np.asarray(predictions).reshape((-1, 4, 3))
    if (
        not np.isfinite(p).all()
        or (p < 0).any()
        or (p > 1).any()
        or (abs(p.sum(2) - 1) > 1e-10).any()
    ):
        raise ValueError("Invalid probabilities")
    if keep_favorites and (changed_picks(p[:, 2:]).any() or (p[:, 2, 1] != p[:, 3, 1]).any()):
        raise ValueError("Archive favorites or draw chances changed")
    return (
        restart,
        league,
        sport,
        np.asarray(meta).reshape((-1, 3)),
        scores(p, np.asarray(results, dtype=int)),
    )


def aggregate(jobs):
    groups = defaultdict(list)
    for restart, league, sport, meta, values in jobs:
        if not len(values):
            continue
        n, both, swing = meta.T
        mode = "restart" if restart else "continuous"
        groups[mode].append((league, values))
        groups[mode + " " + sport].append((league, values))
        if restart:
            for label, mask in (
                ("2-19", n < 20),
                ("20-99", (n >= 20) & (n < 100)),
                ("100+", n >= 100),
                ("both new", both > 0),
                ("swing", swing > 0),
            ):
                if mask.any():
                    groups[label].append((league, values[mask]))
    return groups


def check(summary, reference):
    expected = {}
    for row in reference:
        key = row["sample"], row["model"]
        if key in expected:
            raise ValueError(f"Duplicate snapshot row {key}")
        expected[key] = (
            int(row["games"]),
            *(float(row[k]) for k in ("half_brier", "log_loss", "correct")),
        )
    for key in summary.keys() | expected.keys():
        if expected.get(key) != summary.get(key):
            raise ValueError(
                f"Archive mismatch {key}: expected {expected.get(key)}, got {summary.get(key)}"
            )


def report(groups):
    summary = {}
    if not RELEASE.keys() <= groups.keys():
        raise ValueError("Missing archive group")
    for name in [*RELEASE, *sorted(groups.keys() - RELEASE.keys())]:
        group = groups[name]
        values = np.concatenate([v for _, v in group])
        means = values.mean(0)
        if name in RELEASE and (len(values), *means[[0, 2], 0].round(6)) != RELEASE[name]:
            raise ValueError(f"Release mismatch for {name}: {len(values)}, {means[[0, 2], 0]}")
        for model, row in zip(("Quick", "Adaptive", "Release", "Blend"), means, strict=True):
            summary[name, model] = (len(values), *(round(float(v), 7) for v in row))
        print(name, len(values), "Quick | Adaptive | Release | Blend", flush=True)
        print("Half Brier, log loss, correct", *[f"{x:.7f}" for x in means.flat])
        print(
            "Pick change vs Quick and release",
            *(values[:, 3, 2].sum() - values[:, i, 2].sum() for i in (0, 2)),
        )
        if name in RELEASE:
            units = np.concatenate([np.repeat(k, len(v)) for k, v in group])
            if len(np.unique(units)) != 30:
                raise ValueError("Expected 30 competitions")
            for i, r in enumerate(clusters(values[:, [0, 2, 3]], units)):
                print(
                    "vs",
                    "Quick" if i < 3 else "release",
                    r["measure"],
                    r["better_clusters"],
                    r["low95"],
                    r["high95"],
                )

    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--check", action="store_true", help="Reproduce the archived scores at CSV precision"
    )
    models = {
        "v6": OpponentBlend,
        "v7": RecordBlend,
        "v9": VERSIONS["v9"][1],
        "v14": VERSIONS["v14"][1],
        "v15": VERSIONS["v15"][1],
        "v16": VERSIONS["v16"][1],
        "v19": VERSIONS["v19"][1],
        "v22": VERSIONS["v22"][1],
        "v23": VERSIONS["v23"][1],
        "v24": VERSIONS["v24"][1],
        "v25": VERSIONS["v25"][1],
        "v26": VERSIONS["v26"][1],
        "v27": VERSIONS["v27"][1],
        "v29": VERSIONS["v29"][1],
        "v30": VERSIONS["v30"][1],
        "v31": VERSIONS["v31"][1],
        "v32": VERSIONS["v32"][1],
        "v33": VERSIONS["v33"][1],
        "v34": VERSIONS["v34"][1],
        "v35": VERSIONS["v35"][1],
        "v36": VERSIONS["v36"][1],
        "v37": VERSIONS["v37"][1],
        "v38": VERSIONS["v38"][1],
        "v39": VERSIONS["v39"][1],
        "v40": VERSIONS["v40"][1],
        "v41": VERSIONS["v41"][1],
        "v42": VERSIONS["v42"][1],
        "v43": VERSIONS["v43"][1],
        "v44": VERSIONS["v44"][1],
        "v45": VERSIONS["v45"][1],
        "v46": VERSIONS["v46"][1],
        "v47": VERSIONS["v47"][1],
        "v48": VERSIONS["v48"][1],
        "v49": VERSIONS["v49"][1],
        "v50": VERSIONS["v50"][1],
        "v51": VERSIONS["v51"][1],
        "v52": VERSIONS["v52"][1],
        "v53": VERSIONS["v53"][1],
        "v54": VERSIONS["v54"][1],
        "v55": VERSIONS["v55"][1],
        "v56": VERSIONS["v56"][1],
    }
    parser.add_argument("--version", choices=models, default="v56")
    parser.add_argument("--csv", type=Path, help="Save aggregates to a new file")
    args = parser.parse_args()
    if args.check and args.version == "v6":
        parser.error("Snapshots start at v7")
    print("Comparison model", args.version)
    run = partial(compare, model_type=models[args.version])
    histories = inventory(Path(".data"))
    jobs = sorted(((h, r) for h in histories for r in (True, False)), key=lambda j: -len(j[0].rows))
    with ProcessPoolExecutor(args.workers) as pool:
        summary = report(aggregate(pool.map(run, jobs)))
    if args.check:
        name = "archive.csv" if args.version == "v9" else f"archive-{args.version}.csv"
        if args.version in ("v31", "v32"):
            # Neither tennis nor college football is in this archive.
            name = "archive-v30.csv"
        if args.version in ("v38", "v39"):
            name = "archive-v37.csv"  # Tennis is outside the archive.
        if args.version == "v43":
            name = "archive-v42.csv"  # Tennis is outside the archive.
        if args.version in ("v45", "v46", "v47", "v48", "v49", "v50", "v51"):
            name = "archive-v44.csv"  # Other and tennis are outside the archive.
        if args.version == "v54":
            name = "archive-v53.csv"  # College football is outside the archive.
        with Path(__file__).with_name(name).open() as f:
            check(summary, csv.DictReader(f))
    if args.csv:
        with args.csv.open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(("sample", "model", "games", "half_brier", "log_loss", "correct"))
            for key, (count, *metrics) in summary.items():
                writer.writerow((*key, count, *(f"{x:.7f}" for x in metrics)))


if __name__ == "__main__":
    main()
