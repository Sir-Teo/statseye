"""W324, W328. Calendar-filtered NFL snapshots and direct NBA transfer."""

import json
import sys
from collections import defaultdict
from datetime import UTC, datetime

import numpy as np
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier

from research.arena.data import checksum, require
from research.combinations.source import write
from research.field.checkpoints import fit_checkpoints, game_weights
from research.realtime import model as nba
from research.walkforward.clock import blocks, monday

from .data import HERE, ROOT
from .states import METHOD, load

TRANSFER = int(datetime(2024, 9, 1, tzinfo=UTC).timestamp())


def ratings(d, delay):
    out = np.zeros(len(d["event"]))
    state = defaultdict(float)
    year = None
    for _start, now, past in blocks(d["tip"], d["tip"] + delay):
        for i in past:
            residual = d["h"][i] - d["a"][i] - out[i]
            move = 0.06 * np.clip(residual, -28, 28)
            state[d["home"][i]] += move
            state[d["away"][i]] -= move
        current = int(d["year"][now[0]])
        if year != current:
            for k in state:
                state[k] *= 0.5
            year = current
        for i in now:
            h, a = (d[k][i] for k in ("home", "away"))
            out[i] = state[h] - state[a] + 2 * (not d["neutral"][i])
    return out


def design(d, power):
    """Signed columns, including venue in the extended model."""
    i = d["index"]
    t, m, s, r, u, y, diff = (
        d[k] for k in ("clock", "lead", "side", "down", "distance", "yard", "timeouts")
    )
    w = power[i]
    basic = nba.features(m / 2, t * (120 / 900), -s, w / 2)
    z = (50 - y) / 30
    late = np.sqrt(180 / (t + 30))
    gap = np.sign(m)
    close = abs(m) <= 8
    last = t <= 120
    possession = m * s
    distance = np.log1p(u) / 2
    venue = d.get("venue", ~d["neutral"])[i].astype(float)
    custom = [
        s * z,
        s * z * late,
        s * (y <= 35),
        s * (y <= 10),
        s * (r == 1),
        s * (r == 3),
        s * (r == 4),
        s * distance,
        s * distance * (r >= 3),
        s * z * (r == 4),
        s * late * (r == 4),
        gap * (abs(m) == 3),
        gap * (abs(m) == 7),
        gap * (abs(m) == 8),
        gap * (abs(m) > 8),
        gap * (abs(m) > 3) * late,
        gap * (abs(m) > 8) * late,
        s * (possession > 0) * last,
        s * (possession > 0) * last * close,
        s * (possession < 0) * last * (y <= 35),
        s * last * (abs(m) <= 3),
        diff / 2,
        diff * last / 2,
        diff * late * close / 2,
        venue * t / 900,
        w * t / 7200,
    ]
    return np.column_stack((basic, *custom))


def transfer():
    d, x = nba.training()
    keep = d["valid"] & (d["ready"] <= TRANSFER)
    y = d["margin"][keep] > 0
    beta = nba.fit(x[keep], y)
    return beta, int(keep.sum())


def fit_week(x, i, train, labels, warm):
    return fit_checkpoints(x[train], labels[i[train]], i[train], initial=warm)


def boost(x, train, rows, labels, i):
    # Duplicate the reflected game and split tied targets into two half-weight rows.
    y = labels[i[train]]
    w = game_weights(i[train])
    part = np.r_[np.flatnonzero(y > 0), np.flatnonzero(y < 1)]
    won = np.arange(len(part)) < (y > 0).sum()
    weights = w[part] * np.where(y[part] == 0.5, 0.5, 1)
    f = x[train[part]]
    model = HistGradientBoostingClassifier(
        learning_rate=0.06,
        max_iter=100,
        max_leaf_nodes=15,
        min_samples_leaf=40,
        l2_regularization=2,
        early_stopping=False,
        random_state=323,
    )
    model.fit(np.vstack((f, -f)), np.r_[won, ~won], sample_weight=np.tile(weights / 2, 2))
    return 0.5 * (model.predict_proba(x[rows])[:, 1] + model.predict_proba(-x[rows])[:, 0])


def estimate(d, delay, limited=None):
    i = d["index"]
    strength = ratings(d, delay)
    x = design(d, strength)
    spread = design(d, d["spread"])
    data = dict(score=x[:, :7], context=x[:, :13], field=x, spread=spread)
    pred = {k: np.full(len(i), np.nan) for k in (*data, "boost")}
    labels = 0.5 + 0.5 * np.sign(d["h"] - d["a"])
    ready = d["tip"] + delay
    week = monday(d["tip"])
    season = d["year"]
    fit = d["train"]
    memo = {}
    audit = {}
    records = np.flatnonzero(season >= 2020)
    for year in np.unique(season[records]):
        weeks = np.unique(week[season == year])
        if limited is not None:
            weeks = np.intersect1d(weeks, limited)
            if not len(weeks):
                continue
        for t in weeks:
            rows = np.flatnonzero(week[i] == t)
            train = fit[ready[i[fit]] <= t]
            require(
                ready[i[train]].max() <= t < d["tip"][i[rows]].min() + 1
                and not np.isin(i[train], i[rows]).any(),
                "late training",
            )
            for key, features in data.items():
                model = fit_week(features, i, train, labels, memo.get(key))
                memo[key] = model.slopes
                pred[key][rows] = model.predict(np.full(len(rows), 0.5), features[rows])
            audit[str(t)] = dict(
                train=len(train),
                games=len(np.unique(i[train])),
                latest=int(ready[i[train]].max()),
                beta=dict(memo),
            )
        rows = np.flatnonzero(season[i] == year)
        before = int(week[season == year].min())
        train = fit[(season[i[fit]] < year) & (ready[i[fit]] <= before)]
        pred["boost"][rows] = boost(x, train, rows, labels, i)
        print(delay, year, len(train), len(weeks), flush=True)
    return pred, audit


def run(hours=12):
    d = load()
    delay = hours * 3600
    pred, audit = estimate(d, delay)
    pivot = int(datetime(2025, 11, 16, 19, tzinfo=UTC).timestamp())
    week = monday(d["tip"])
    pending = d["tip"] + delay > pivot
    modified = dict(
        d,
        h=np.where(pending, d["a"], d["h"]),
        a=np.where(pending, d["h"], d["a"]),
        public=1 - d["public"],
        vegas=1 - d["vegas"],
    )
    # Audit entire checkpoint sequences on the lead-in, straddling week and later week.
    dates = monday(pivot) + np.array([-1, 0, 3]) * 604800
    alternative, _ = estimate(modified, delay, dates)
    i = d["index"]
    early = np.isin(week[i], dates[:2]) & (d["tip"][i] <= pivot)
    require(early.any() and (pending[i] & early).any(), "no pending questions")
    for key, p in pred.items():
        require(np.isfinite(p[d["year"][i] >= 2020]).all(), "missing forecast")
        np.testing.assert_allclose(p[early], alternative[key][early], rtol=0, atol=1e-6)
    late = week[i] == dates[-1]
    require(np.max(abs(pred["field"][late] - alternative["field"][late])) > 1e-5, "inert refit")
    beta, n = transfer()
    eligible = d["tip"][i] > TRANSFER
    direct = np.full(len(i), np.nan)
    direct[eligible] = expit(design(d, ratings(d, delay))[eligible, :13] @ beta)
    key = "model" if hours == 12 else "delayed"
    path = ROOT / (key + ".npz")
    np.savez_compressed(path, **pred, direct=direct)
    write(
        ROOT / (key + ".json"),
        dict(
            method=METHOD,
            states=checksum(HERE / "states.json"),
            hours=hours,
            audit=int(early.sum()),
            pending=int((pending[i] & early).sum()),
            file=checksum(path),
            fits=audit,
            transfer=dict(games=n, beta=beta.tolist(), cut=TRANSFER),
        ),
    )


def forecasts(key="model"):
    path = ROOT / (key + ".npz")
    pin = json.loads((HERE / (key + ".json")).read_text())
    require(
        checksum(path) == pin["file"] and checksum(HERE / "states.json") == pin["states"],
        "prediction drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else 12)
