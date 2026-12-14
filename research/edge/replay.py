"""Recompute all historical G1 scorecards from pinned local inputs."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.tight.analysis import paired
from research.tight.fetch import D1, previous
from research.tight.fetch import ROOT as F1

from .archive import delayed, settlement
from .capture import ROOT
from .execution import compare
from .models import forecasts
from .news import historical

HERE = Path(__file__).parent


def run():
    d = previous()
    recent, news = historical(d)
    preds, covered, fits = forecasts(d, recent)
    test = np.isfinite(preds["constant"])
    q, w, age, t, events, y = [d[k] for k in ["midpoint", "width", "age", "cut", "event", "y"]]
    tight = test & (w <= 0.01 + 1e-10) & (age <= 120)
    require(
        test.sum() == 9933
        and tight.sum() == 5209
        and all(np.isfinite(v[test]).all() for v in preds.values()),
        "changed test rows",
    )
    asks = np.column_stack((q + w / 2, 1 - q + w / 2))
    np.savez(ROOT / "forecasts.npz", ticker=d["ticker"], **preds)
    # Evaluate future observations only after each forecast is fixed.
    later = np.load(F1 / "later.npz")
    require(np.array_equal(later["ticker"], d["ticker"]), "late quote drift")
    late = np.where((later["age"] <= 120) & (later["width"] <= 0.05 + 1e-10), later["late"], np.nan)
    future = delayed(d)
    payouts = settlement(d)
    out = dict(
        injuries=news,
        fits=fits,
        inputs={
            f.name: checksum(f)
            for f in (
                HERE / "plan.md",
                ROOT / "winners.json",
                F1 / "history.npz",
                D1 / "pmf.npz",
                F1 / "later.npz",
                ROOT / "forecasts.npz",
                D1 / "archive.json",
            )
        },
        reference=checksum(F1 / "forecasts.npz"),
        payout_disagreements=int(sum(payouts != y)),
        slices={},
    )
    for name, b in dict(
        tight=tight,
        balanced=tight & (abs(q - 0.5) <= 0.05 + 1e-10),
        five=test & (w <= 0.05 + 1e-10) & (age <= 120),
        joint_available=tight & covered,
        news=tight & recent[:, 0],
        player_news=tight & recent[:, 1],
    ).items():
        scores = paired(
            events[b], t[b], y[b], {k: p[b] for k, p in preds.items()}, detail=name == "tight"
        )
        scores.update(
            payout_disagreements=int(sum(payouts[b] != y[b])),
            execution={
                k: compare(p, events, t, asks, b, future, payouts, late) for k, p in preds.items()
            },
        )
        out["slices"][name] = scores
    return out


if __name__ == "__main__":
    result = run()
    (ROOT / "results.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(result["slices"]["tight"]["brier"])
