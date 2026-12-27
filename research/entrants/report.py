"""Verify continuous replay controls and publish only aggregate comparisons."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import numpy as np

from research.entrants.replay import METHODS
from research.league_blend.report import MEASURES, scores, write

HISTORIES = {
    "original": (213, 153418),
    "soccer": (98, 34959),
    "america": (122, 58221),
    "synthetic": (576, 69120),
}
CANDIDATE = METHODS.index("debut")
ALTERNATIVES = [i for i in range(len(METHODS)) if i != CANDIDATE]


def averages(means):
    return {
        f"{method}_{measure}": means[i, j]
        for i, method in enumerate(METHODS)
        for j, measure in enumerate(MEASURES)
    }


def observations(records):
    p = np.array([r["probabilities"] for r in records])
    y = np.array([r["outcome"] for r in records])
    if (
        p.shape != (len(records), len(METHODS), 3)
        or not np.isfinite(p).all()
        or p.min() < 0
        or p.max() > 1
        or abs(p.sum(2) - 1).max() > 1e-10
        or not np.array_equal(p[:, CANDIDATE, 1], p[:, 2, 1])
        or not np.isin(y, [0, 1, 2]).all()
    ):
        raise ValueError("Invalid recorded forecasts or outcomes")
    return p, scores(p, y)


def check(replays):
    with Path(__file__).with_name("controls.csv").open() as f:
        expected = {(r["source"], r["group"]): r for r in csv.DictReader(f)}
    seen = set()
    for source, (n_years, n_games) in HISTORIES.items():
        matches = [r for r in replays if r["source"] == source]
        counts = Counter()
        for r in matches:
            key = r["league"]
            for raw, n in r["coverage"].items():
                year = int(raw) - (source == "soccer")
                if (key, year) in seen or n < 1:
                    raise ValueError("Duplicate or absent season")
                seen.add((key, year))
                counts[key, year] = n
            if any(
                e["league"] != key
                or e["source"] != source
                or e["prior"] < 2
                or int(e["year"]) not in {int(x) for x in r["coverage"]}
                for e in r["events"]
            ):
                raise ValueError("Debut assigned to a different replay")
        if (len(counts), sum(counts.values())) != (n_years, n_games):
            raise ValueError(f"Expected {n_years} seasons and {n_games} games for {source}")
        if source == "synthetic":
            if {r["league"] for r in matches} != {str(i) for i in range(2400, 2592)} or any(
                r["games"] != 336 for r in matches
            ):
                raise ValueError("Unexpected simulation coverage")
            continue
        for group in ("all", "debut"):
            target = expected[source, group]
            if group == "all":
                n = sum(r["games"] for r in matches)
                observed = sum(np.array(r["means"]) * r["games"] for r in matches) / n
            else:
                debuts = [e for r in matches for e in r["events"] if e["prior"] >= 20]
                n = len(debuts)
                _, values = observations(debuts)
                observed = values.mean(0)[:3]
            expected_means = [[float(target[f"{m}_{k}"]) for k in MEASURES] for m in METHODS[:3]]
            if n != int(target["games"]) or not np.allclose(
                observed, expected_means, rtol=0, atol=1e-10
            ):
                raise ValueError(f"Control mismatch for {source} {group}")
    if any(r["source"] not in HISTORIES for r in replays):
        raise ValueError("Unrecognized archive")


def intervals(values, labels):
    _, index, counts = np.unique(labels, return_inverse=True, return_counts=True)
    n = len(counts)
    difference = values[:, CANDIDATE, None, :] - values[:, ALTERNATIVES, :]
    total = np.zeros((n, len(ALTERNATIVES), len(MEASURES)))
    np.add.at(total, index, difference)
    if n >= 2:
        draw = np.random.default_rng(2901).multinomial(n, np.full(n, 1 / n), size=20000)
        means = (draw @ total.reshape(n, -1)) / (draw @ counts)[:, None]
        lo, hi = np.quantile(
            means.reshape(-1, len(ALTERNATIVES), len(MEASURES)), [0.025, 0.975], axis=0
        )
    for i, control in enumerate(ALTERNATIVES):
        for j, measure in enumerate(MEASURES):
            yield dict(
                control=METHODS[control],
                measure=measure,
                clusters=n,
                games=len(values),
                delta=total[:, i, j].sum() / len(values),
                low95=lo[i, j] if n >= 2 else "",
                high95=hi[i, j] if n >= 2 else "",
                better_clusters=int(
                    ((1 if measure == "correct" else -1) * total[:, i, j] > 0).sum()
                ),
            )


def groups(records, original):
    yield "all", records
    if records[0]["source"] == "synthetic":
        for i, name in enumerate(("weaker", "average", "stronger")):
            yield name, [r for r in records if (int(r["league"]) // 2) % 3 == i]
    else:
        yield "promotion", [r for r in records if r["promoted"]]
        yield "ordinary", [r for r in records if not r["promoted"]]
        yield (
            "new_soccer_competitions",
            [r for r in records if r["source"] == "soccer" and r["league"] not in original],
        )
    yield "no_peer_results", [r for r in records if not r["peers"]]
    yield "with_peer_results", [r for r in records if r["peers"]]


def _row(sample, group, p, values):
    base = p[:, 2, :]
    alt = p[:, CANDIDATE, :]

    def favorites(a):
        return a == a.max(axis=1, keepdims=True)

    return dict(
        sample=sample,
        group=group,
        games=len(base),
        changed=int(np.any(base != alt, axis=1).sum()),
        changed_favorites=int(np.any(favorites(base) != favorites(alt), axis=1).sum()),
        **averages(values.mean(0)),
    )


def summarize(replays, output):
    check(replays)
    output.mkdir(parents=True, exist_ok=True)
    coverage = [
        dict(source=r["source"], league=r["league"], season=y, games=n)
        for r in replays
        for y, n in r["coverage"].items()
        if r["source"] != "synthetic"
    ]
    write(output, "coverage", coverage)
    original = {r["league"] for r in replays if r["source"] == "original"}
    totals, by_league, ci, whole = [], [], [], []
    for sample, sources in [
        ("original", {"original"}),
        ("extension", {"america", "soccer"}),
        ("soccer", {"soccer"}),
        ("america", {"america"}),
        ("combined", {"original", "soccer", "america"}),
        ("synthetic", {"synthetic"}),
    ]:
        selected = [r for r in replays if r["source"] in sources]
        games = sum(r["games"] for r in selected)
        prior = sum(np.array(r["means"]) * r["games"] for r in selected)
        events = [e for r in selected for e in r["events"]]
        records = [r for r in events if r["prior"] >= 20]
        early = [r for r in events if r["prior"] < 20]
        p, values = observations(records)
        delta = values[:, CANDIDATE, :] - values[:, 2, :]
        overall = np.vstack((prior, prior[2] + delta.sum(0))) / games
        whole.append(
            dict(
                sample=sample,
                games=games,
                debut=len(records),
                before_20=len(early),
                **{
                    f"{m}_{k}": overall[i, j]
                    for i, m in enumerate(METHODS[:4])
                    for j, k in enumerate(MEASURES)
                },
            )
        )
        for group, subset in [*groups(records, original), ("before_20", early)]:
            if not subset:
                continue
            labels = np.array([r["league"] for r in subset])
            p, values = observations(subset)

            totals.append(_row(sample, group, p, values))
            if group == "all" and sample != "synthetic":
                for label in np.unique(labels):
                    which = labels == label
                    by_league.append(
                        dict(league=label, **_row(sample, group, p[which], values[which]))
                    )
            for rec in intervals(values, labels):
                ci.append(dict(sample=sample, group=group, **rec))
            if group == "all":
                print(sample, len(values), *(f"{v:.6f}" for v in values[:, :4, 0].mean(0)))
    for name, table in [
        ("summary", totals),
        ("by_league", by_league),
        ("intervals", ci),
        ("whole_history", whole),
    ]:
        write(output, name, table)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records", type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    with args.records.open() as file:
        summarize([json.loads(line) for line in file], args.out)
