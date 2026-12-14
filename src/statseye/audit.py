"""Regenerate unmodified, full-window forecasts before grading available outcomes."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import timedelta
from itertools import zip_longest
from math import log
from random import Random

from . import nba
from .core import canonical, digest, instant, stamp
from .ledger import Ledger
from .nba_features import STATS, frames
from .predict import forecast, validate


def binary_scores(observations: list[tuple[float, bool]]) -> dict:
    if not observations:
        return {}
    loss = squared = correct = 0.0
    groups = defaultdict(list)
    for p, y in observations:
        if not 0 < p < 1:
            raise ValueError("binary probabilities must be strictly between zero and one")
        loss -= log(p if y else 1 - p)
        squared += (p - y) ** 2
        correct += int((p >= 0.5) == y)
        groups[int(10 * p)].append((p, y))
    n = len(observations)
    return {
        "count": n,
        "log_loss": loss / n,
        "brier": squared / n,
        "accuracy": correct / n,
        "calibration": [
            {
                "decile": key,
                "count": len(rows),
                "mean": sum(p for p, _ in rows) / len(rows),
                "observed": sum(y for _, y in rows) / len(rows),
            }
            for key, rows in sorted(groups.items())
        ],
    }


def paired_weeks(rows: Iterable[tuple], a: str, b: str) -> dict:
    """Paired differences in binary log loss. Resample complete UTC calendar weeks."""
    weeks = defaultdict(list)
    for at, probs, y in rows:
        left, right = probs[a], probs[b]
        delta = log(right if y else 1 - right) - log(left if y else 1 - left)
        weeks[instant(at).isocalendar()[:2]].append(delta)
    blocks = [(len(v), sum(v)) for _, v in sorted(weeks.items())]
    if not blocks:
        return {}

    def average(sample):
        return sum(delta for _, delta in sample) / sum(n for n, _ in sample)

    result = {
        "model": a,
        "baseline": b,
        "delta_log_loss": average(blocks),
        "weeks": len(blocks),
        "interval_95": None,
    }
    if len(blocks) >= 8:
        rng = Random(1029)
        draws = sorted(average(rng.choices(blocks, k=len(blocks))) for _ in range(4000))
        result["interval_95"] = [draws[99], draws[3899]]
    return result


def audit(
    db: Ledger,
    bundle: dict,
    predictions: Iterable[dict],
    *,
    until,
    as_of,
    since=None,
    watermark=None,
):
    """Require one complete prediction run, with one input watermark and no overrides."""
    validate(bundle)
    if instant(as_of) < instant(until):
        raise ValueError("grading time must cover the full decision window")
    source, mode, year = bundle["source"], bundle["mode"], bundle["target"]
    labels = db.view(nba.scope(year), mode=mode, watermark=watermark)
    iterator = iter(predictions)
    first = next(iterator, None)
    if not isinstance(first, dict) or type(first.get("watermark")) is not int:
        raise ValueError("expected a nonempty run with a watermark")
    pin = first["watermark"]
    if pin > labels.watermark:
        raise ValueError("label watermark is older than forecast watermark")

    def records():
        yield first
        yield from iterator

    expected = frames(
        db,
        first=bundle["first"],
        year=year,
        emit_from=year,
        mode=mode,
        source=source,
        until=until,
        since=since,
        leads=[timedelta(seconds=bundle["lead_seconds"])],
        watermark=pin,
    )
    count = total = covered = candidates = 0
    scores = []
    absolute = defaultdict(float)
    minutes = play_error = 0.0
    run_id = grade_id = ""
    # Every claim must match the frozen input view. Labels come from a separate view.
    for count, (frame, claim) in enumerate(zip_longest(expected, records()), 1):
        if frame is None or claim is None or canonical(forecast(bundle, frame)) != canonical(claim):
            raise ValueError(f"missing, extra or changed forecast at row {count}")
        run_id = digest(canonical([run_id, claim["forecast_id"]]))
        outcome = next(
            (
                f
                for f in labels.snapshot(frame["event_id"], as_of).facts
                if f.kind == "result" and f.source == source
            ),
            None,
        )
        if outcome is None:
            continue
        box = outcome.data
        if set(box["teams"]) != {frame["home"], frame["away"]}:
            raise ValueError("forecast and result participants disagree")
        grade_id = digest(canonical([grade_id, claim["forecast_id"], outcome.to_dict()]))
        probs = {k: v["home_win"] for k, v in claim["games"].items()}
        won = box["teams"][frame["home"]]["plus_minus"] > 0
        scores.append((frame["starts_at"], probs, won))
        total += sum(line["min"] > 0 for line in box["players"].values())
        for team, rotation in claim["rotation"].items():
            for player in rotation["minutes"]:
                pred = claim["players"][player]
                line = box["players"].get(player)
                actual = line["min"] if line and line["team_id"] == team else 0
                candidates += 1
                play_error += (pred["play"] - (actual > 0)) ** 2
                minutes += abs(pred["expected"]["min"] - actual)
                if actual <= 0:
                    continue
                covered += 1
                line["pra"] = line["pts"] + line["reb"] + line["ast"]
                for stat in STATS:
                    absolute[stat] += abs(pred["if_playing"][stat] - line[stat])
    return {
        "model_id": bundle["model_id"],
        "run_id": run_id,
        "grade_id": grade_id,
        "forecast_watermark": pin,
        "label_watermark": labels.watermark,
        "season": year,
        "mode": mode,
        "source": source,
        "since": stamp(since) if since else None,
        "until": stamp(until),
        "as_of": stamp(as_of),
        "verified": count,
        "graded": len(scores),
        "pending_or_unavailable": count - len(scores),
        "game_models": {
            name: binary_scores([(p[name], y) for _, p, y in scores]) for name in bundle["games"]
        },
        "paired": [
            paired_weeks(scores, a, b)
            for a, b in (("sports", "results"), ("prior_prices", "sports"))
        ]
        if scores
        else [],
        "candidates": candidates,
        "covered_appearances": covered,
        "total_appearances": total,
        "appearance_brier": play_error / candidates if candidates else None,
        "minutes_mae_including_dnp": minutes / candidates if candidates else None,
        "conditional_mae": {k: v / covered for k, v in absolute.items()},
    }
