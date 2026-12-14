"""Dedicated outage models and forward-only market calibration."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, load, require
from research.arena.games import no_report
from research.arena.metrics import fold_indices, intervals
from research.arena.players import rps
from statseye.learn import PLAY, ROLE, _fit, scores

from .archive import PLAN, ROOT
from .counts import BASE, STATS5
from .gamebook import verify
from .robustness import mixture, predict, train_model

PROTOCOL = "4b26f21d66890856b89e70e5f69587a947df5a3e89b88cd25ccbc3b32847f169"


def outage():
    d = load(BASE, "nba")
    with np.load(BASE / "b1-players-nba-primary.npz") as a:
        ref = {k: a[k] for k in ("cut", "year", "event", "player", "play_blind", "play_outage")}
    with np.load(ROOT / "stress.npz") as a:
        require(np.array_equal(a["cut"], ref["cut"]), "outage alignment")
        played = a["played"]
        baseline = a["missing_all_base"]
        conditional = a["missing_conditional_base"]
    records = []
    for year in [2025, 2026]:
        train, test = fold_indices(d, year)
        a = train[d["pg"]]
        b = test[d["pg"]]
        eligible = d["py"][a, 0] > 0
        x = no_report(d["px"][a])
        z = no_report(d["px"][b])
        v = d["py"][b, 1:]
        mask = ref["year"] == year
        require(
            np.array_equal(ref["event"][mask], d["event"][d["pg"][b]])
            and np.array_equal(ref["player"][mask], d["pids"][b]),
            "B1 changed",
        )
        model = train_model(x[eligible], d["py"][a, 1:][eligible])
        pmfs = predict(model, z)
        fit = _fit(x[:, : len(PLAY)], eligible, PLAY, 25, binary=True)[0]
        linear = expit(scores(fit, z, ROLE))
        ps = dict(
            conditional=np.ones(len(v)),
            unchanged=ref["play_outage"][mask],
            logistic=linear,
            tree=ref["play_blind"][mask],
        )
        records.append(
            {
                k: np.column_stack(
                    [rps(mixture(p, pmfs[stat]), v[:, i]) for i, stat in enumerate(STATS5)]
                )
                for k, p in ps.items()
            }
        )
    losses = {k: np.concatenate([r[k] for r in records]) for k in records[0]}
    np.savez(ROOT / "outage.npz", **losses)
    appearance = intervals(
        ref["year"][played],
        ref["cut"][played],
        conditional[played],
        {"retrained": losses.pop("conditional")[played]},
        relative=True,
    )
    return dict(
        conditional=appearance,
        all=intervals(ref["year"], ref["cut"], baseline, losses, relative=True),
        seasons={
            str(y): {
                k: float(
                    (v[ref["year"] == y].mean(0) / baseline[ref["year"] == y].mean(0) - 1).mean()
                )
                for k, v in losses.items()
            }
            for y in (2025, 2026)
        },
    )


def forward(cut, market, prob, y):
    week = (cut + 3 * 86400) // 604800
    dates = np.unique(week)
    starts = dates * 604800 - 3 * 86400
    outputs = np.full((len(cut), 2), np.nan)
    records = []
    x = np.column_stack((np.ones(len(y)), market - 0.5, prob - market))
    for w, start in zip(dates, starts, strict=True):
        if start < cut.min() + 21 * 86400:
            continue
        train = cut + 1800 + 43200 <= start
        test = week == w
        require(np.any(train) and not np.any(train & test), "overlap")
        coefs = []
        for j in (0, 1):
            features = x[:, : 2 + j]
            a = features[train]
            coef = np.linalg.solve(
                a.T @ a + 25 * np.eye(a.shape[1]), a.T @ (y[train] - market[train])
            )
            outputs[test, j] = np.clip(market[test] + features[test] @ coef, 0.01, 0.99)
            coefs.append(coef.tolist())
        records.append(
            dict(start=int(start), train=int(train.sum()), test=int(test.sum()), coefs=coefs)
        )
    return outputs, records


def calibration():
    with np.load(ROOT / "kalshi.npz") as d:
        cut, q, p, y, event = (d[k] for k in ("cut", "market", "opportunity", "y", "event"))
    predictions, folds = forward(cut, q, p, y)
    mask = np.isfinite(predictions[:, 1])
    require(len(folds) > 1, "too few forward folds")
    probs = dict(market=q, independent=p, calibrated=predictions[:, 0], augmented=predictions[:, 1])
    losses = {k: (v[mask] - y[mask]) ** 2 for k, v in probs.items()}
    year = np.full(mask.sum(), 2027)
    return dict(
        folds=folds,
        n=int(mask.sum()),
        games=len(set(event[mask])),
        brier={k: float(v.mean()) for k, v in losses.items()},
        vs_market=intervals(
            year, cut[mask], losses["market"], {k: losses[k] for k in ("calibrated", "augmented")}
        ),
        vs_calibrated=intervals(
            year, cut[mask], losses["calibrated"], {"augmented": losses["augmented"]}
        ),
    )


if __name__ == "__main__":
    verify()
    require(checksum(Path(__file__).with_name("diagnostics.md")) == PROTOCOL, "D3 plan")
    report = dict(plan=PLAN, diagnostics=PROTOCOL, outage=outage(), calibration=calibration())
    (ROOT / "diagnostics.json").write_text(json.dumps(report, indent=2, allow_nan=False))
