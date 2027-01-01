"""Where do Quick and Blend differ after a swing in form? See swing.md."""

import argparse
import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from statseye import any_sport
from statseye.adaptive import league_days
from statseye.gui.history import _outcome
from statseye.gui.league import _Form

from .archive import inventory
from .paired import Comparison, changed_picks
from .report import clusters, scores
from .sports import VERSIONS


def replay(history):
    """Same restart cohort and same whole-date cutoff as the release comparison."""
    _, league, sport, rows, years = history
    days = defaultdict(list)
    for row in rows:
        if int(row["season"]) in years:
            days[row["date"]].append(row)
    previous = None
    forecasts, outcomes, swings = [], [], []
    for day in league_days(days):
        season = day.games[0].contest.season
        if any(g.contest.season != season for g in day.games):
            raise ValueError("Mixed seasons on one date")
        if season != previous:
            model = VERSIONS["v18"][1](sport=sport, promotion=sport in ("soccer", "handball"))
            form = _Form()
            previous = season
        if model.prior >= 2 and model.prior > model.draws:
            for g in day.games:
                c = g.contest
                swings.append(form.swung(season, *any_sport.names(c)))
                forecasts.append(model.components(c))
                outcomes.append(_outcome(g.margin))
        model.learn_day(day.games)
        form.learn(day.games)
    p = np.asarray(forecasts).reshape((-1, 3, 3))
    if not np.isfinite(p).all() or (p < 0).any() or (abs(p.sum(2) - 1) > 1e-10).any():
        raise ValueError("Invalid probabilities")
    return league, sport, p, np.asarray(outcomes, dtype=int), np.asarray(swings, dtype=bool)


def summarize(rows):
    league = np.concatenate([np.repeat(k, len(p)) for k, _, p, _, _ in rows])
    sport = np.concatenate([np.repeat(s, len(p)) for _, s, p, _, _ in rows])
    p, y, swings = (np.concatenate(items) for items in list(zip(*rows, strict=True))[2:])
    values = scores(p, y)
    different = changed_picks(p[:, [0, 2]])
    gap = np.diff(np.sort(p[:, 2], axis=1)[:, -2:]).ravel()
    results = Comparison()
    results.rows[0] = [
        "sample",
        "group",
        "games",
        "quick_half_brier",
        "quick_log_loss",
        "quick_correct",
        "blend_half_brier",
        "blend_log_loss",
        "blend_correct",
        "net_picks",
        "different_favorites",
    ]
    for key, mask in [("restart", np.ones(len(y), bool)), ("swing", swings), ("other", ~swings)]:
        if not mask.any():
            continue
        parts = [("pooled", mask)]
        parts.extend((name, mask & (sport == name)) for name in np.unique(sport))
        for name, lo, hi in [
            ("gap-0-2", 0, 0.02),
            ("gap-2-5", 0.02, 0.05),
            ("gap-5-10", 0.05, 0.10),
            ("gap-10+", 0.10, np.inf),
        ]:
            part = mask & different & (gap >= lo) & (gap < hi)
            parts.append((name, part))
        for name, part in parts:
            if not part.any():
                continue
            q, _, b = values[part].mean(0)
            net = (values[part, 2, 2] - values[part, 0, 2]).sum()
            results.rows.append(
                [
                    key,
                    str(name),
                    str(part.sum()),
                    *(f"{x:.9f}" for x in (*q, *b)),
                    f"{net:g}",
                    str(different[part].sum()),
                ]
            )
        for row in clusters(values[mask], league[mask]):
            if row["control"] == "quick":
                print(key, row["measure"], row["clusters"], row["low95"], row["high95"])
    return results


def verify(rows):
    if {r[0] for r in rows[1:] if r[1] == "pooled"} != {"restart", "swing", "other"}:
        raise ValueError("Incomplete restart comparison")
    with Path(__file__).with_name("archive-v16.csv").open(newline="") as f:
        archive = {(r["sample"], r["model"]): r for r in csv.DictReader(f)}
    for sample, group, count, *metrics in rows[1:]:
        if group != "pooled" or sample == "other":
            continue
        for i, model in enumerate(("Quick", "Blend")):
            ref = archive[sample, model]
            values = metrics[3 * i : 3 * i + 3]
            if count != ref["games"] or any(
                abs(float(x) - float(ref[k])) > 5.1e-8
                for x, k in zip(values, ("half_brier", "log_loss", "correct"), strict=True)
            ):
                raise ValueError(f"Archive mismatch for {sample} {model}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    histories = sorted(inventory(Path(".data")), key=lambda h: -len(h.rows))
    with ProcessPoolExecutor(args.workers) as pool:
        results = summarize(list(pool.map(replay, histories)))
    verify(results.rows)
    if args.check:
        results.check(__file__)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
