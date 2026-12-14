"""Reconcile portable forecasts, numerical evaluation and independent market references."""

import argparse
import json
from datetime import UTC, datetime
from math import isclose
from pathlib import Path

from grade_props import run as props

from statseye import Ledger, nba
from statseye.audit import audit, binary_scores, paired_weeks
from statseye.core import instant, parse_json


def price(home, away):
    def implied(v):
        if abs(v) < 100:
            raise ValueError("invalid American odds")
        return (100 if v > 0 else -v) / (100 + abs(v))

    a, b = implied(home), implied(away)
    return a / (a + b)


def reconcile(audit_result, metrics):
    if (
        audit_result["model_id"] != metrics["model_id"]
        or audit_result["graded"] != metrics["games"]
    ):
        raise ValueError("wrong bundle or game count")
    pairs = [(audit_result["minutes_mae_including_dnp"], metrics["minutes_including_dnp"]["mae"])]
    for key in ("candidates", "appearance_brier", "total_appearances", "covered_appearances"):
        pairs.append((audit_result[key], metrics[key]))
    for name, stats in metrics["game_models"].items():
        for metric, value in stats.items():
            pairs.append((audit_result["game_models"][name][metric], value))
    for name, row in metrics["conditional_on_playing"].items():
        pairs.append((audit_result["conditional_mae"][name], row["mae"]))
    if not all(isclose(x, y, rel_tol=1e-9, abs_tol=1e-12) for x, y in pairs):
        raise ValueError("portable and batch scores differ")


def summarize(db, year, models, folds):
    filename = f"season-{year}" + ("-to-dec12" if year == 2027 else "") + ".jsonl"
    end = instant("2026-12-13T05:00:00Z") if year == 2027 else datetime(year, 7, 1, tzinfo=UTC)
    bundle = parse_json((models / f"nba-{year}.json").read_text())
    path = models / filename
    saved = parse_json((models / f"audit-{year}.json").read_text())
    with path.open() as lines:
        result = audit(
            db,
            bundle,
            map(parse_json, lines),
            until=end,
            as_of=end,
            watermark=saved["label_watermark"],
        )
    # Batch IDs and hashes vary with import order. Compare against this ledger's own audit.
    if result != saved:
        raise ValueError("audit mismatch")
    if year != 2027:
        reconcile(result, next(f for f in folds if f["season"] == year))
    obs = []
    market = []
    view = db.view(nba.scope(year), mode="historical", watermark=result["label_watermark"])
    with path.open() as lines:
        for forecast in map(parse_json, lines):
            facts = view.snapshot(forecast["event_id"], end).facts
            label = next(
                (f.data for f in facts if f.kind == "result" and f.source == nba.SOURCE), None
            )
            if not label:
                continue
            y = label["teams"][forecast["home"]]["plus_minus"] > 0
            scores = {k: v["home_win"] for k, v in forecast["games"].items()}
            obs.append((forecast["starts_at"], scores, y))
            closes = next(
                (
                    f.data
                    for f in facts
                    if f.kind == "price_archive" and f.subject == "100" and f.source == nba.SOURCE
                ),
                None,
            )
            if closes and closes["close_home_moneyline"] and closes["close_away_moneyline"]:
                p = price(closes["close_home_moneyline"], closes["close_away_moneyline"])
                market.append((forecast["starts_at"], {**scores, "close": p}, y))
    if market:
        result["closing_comparison"] = {
            name: binary_scores([(s[name], y) for _, s, y in market])["log_loss"]
            for name in ("prior_prices", "close")
        }
        result["closing_comparison"].update(
            games=len(market), paired=paired_weeks(market, "prior_prices", "close")
        )
    return result, obs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(".data/nba"))
    parser.add_argument("--models", type=Path, default=Path(".data/models"))
    parser.add_argument("--db", type=Path, default=Path(".data/dec13.sqlite"))
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("expected an existing ledger")
    folds = {}
    for lead in (1440, 30, 5):
        with (args.models / f"backtest-{lead}.jsonl").open() as f:
            folds[lead] = list(map(parse_json, f))
    observations = []
    years = {}
    with Ledger(args.db) as db:
        for year in (2025, 2026, 2027):
            result, obs = summarize(db, year, args.models, folds[30])
            years[year] = result
            if year < 2027:
                observations.extend(obs)
    report = {
        "audits": years,
        "backtest": folds,
        "props": props(args.data, args.models),
        "pooled": [
            paired_weeks(observations, a, b)
            for a, b in (("sports", "results"), ("prior_prices", "sports"))
        ],
    }
    print(json.dumps(report, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
