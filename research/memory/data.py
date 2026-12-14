"""W207. Construct as-of histories on frozen NBA forecast rows."""

import json
from pathlib import Path

import duckdb
import numpy as np

from research.allocation import data, minutes, regulars
from research.allocation.counts import scale
from research.arena.data import checksum, require
from research.lateprops import pricing
from research.walkforward.clock import blocks
from statseye.memory import DecayBank, History

HERE = Path(__file__).parent
ROOT = Path(".data/memory")
DAY = 86400


def versions():
    return {
        k: checksum(HERE.parent / k)
        for k in (
            "memory/plan.md",
            "memory/sources.sha256",
            "allocation/regulars.json",
            "lateprops/sports.json",
            "allocation/snap_models.json",
            "../src/statseye/memory.py",
        )
    }


def boxes(d):
    paths = []
    for line in (HERE / "sources.sha256").read_text().splitlines():
        digest, path = line.split()
        require(checksum(Path(path)) == digest, "changed box log")
        paths.append(path)
    with duckdb.connect(config={"threads": 1}) as db:
        rows = db.execute(
            """select game_id, player_id, team_id, min, pts, reb, ast, fg3m, fga,
            fg3a, fgm, ftm, fta, oreb, pf, tov, stl, blk, plus_minus
            from read_parquet(?) where game_id like '002%' and min>0""",
            [paths],
        ).fetchall()
    log = {(e, p): (t, v) for e, p, t, *v in rows}
    require(len(log) == len(rows), "ambiguous player appearance")
    v = np.zeros((len(d["event"]), 16))
    switched = []
    for j, (e, p, team) in enumerate(zip(d["event"], d["pid"], d["team"], strict=True)):
        entry = log.get((e, p))
        if entry is None:
            continue
        t, z = entry
        if t != team:
            switched.append((str(e), str(p)))
            continue
        v[j] = z
    np.testing.assert_allclose(v[:, :6], d["y"][:, [0, 1, 2, 3, 4, 6]], atol=1e-8, rtol=0)
    tab = pricing.load()
    prices = set(zip(tab["event"], tab["pid"], strict=True))
    return v, dict(
        positive=int((v[:, 0] > 0).sum()),
        other_team=switched,
        overlapping_markets=sorted(prices.intersection(switched)),
    )


def inputs():
    d, w4 = data.load()
    q = minutes.forecasts()
    m = regulars.predict(d, q)[0]["soft"]
    base = scale(d["base"], m)
    return d, w4, base


def history(keys, cut, ready, observed, x, e, horizons):
    """All equal deadlines see exactly the same eligible observations."""
    labels, ids = np.unique(keys, return_inverse=True)
    bank = DecayBank(len(labels), x.shape[1], horizons)
    shape = (len(x), len(horizons), x.shape[1])
    sums = np.empty(shape)
    volume = np.empty(shape)
    for t, ix, past in blocks(cut, ready):
        if len(past):
            bank.release(ids[past], x[past], exposure=e[past], observed_at=observed[past], at=t)
        h = bank.snapshot(ids[ix], at=t)
        sums[ix] = h.numerator
        volume[ix] = h.exposure
    return History(sums, volume)


def flatten(x):
    return x.reshape(len(x), -1)


def context(d, base):
    p = d["15"]
    m = base[:, 0]
    delta = d["30"] - p
    mate = minutes.total(d["club"], delta * d["base"][:, 0])[d["club"]] - delta * d["base"][:, 0]
    current = np.column_stack(
        [
            base[:, :8],
            m * m,
            p,
            p * p,
            delta,
            mate,
            abs(mate),
            m - d["base"][:, 0],
            m * mate,
            d["status15"],
        ]
    )
    return current


def increments(d, base, v):
    p = d["15"]
    y = d["y"]
    active = y[:, 0] > 0
    # Unconditional play errors are observed for every candidate. Observe
    # conditional production errors only when the player actually appeared.
    x = np.column_stack([active - p, np.where(active[:, None], y[:, :8] - base[:, :8], np.nan)])
    minutes_played, pts, reb, ast, three, fga, three_a, fg, ft, fta, oreb, pf, tov, stl, blk, pm = (
        v.T
    )
    attempts = np.column_stack([fga - three_a, three_a, fta])
    made = np.column_stack([fg - three, three, ft])
    require(((made >= 0) & (made <= attempts)).all(), "shot decomposition")
    np.testing.assert_array_equal(made @ np.array([2, 3, 1]), pts)
    counts = np.column_stack([attempts, oreb, reb - oreb, ast, pf, tov, stl, blk, pm, made])
    exposure = np.column_stack([np.repeat(minutes_played[:, None], 11, axis=1), attempts])
    return x, counts, exposure


def team_key(d):
    return np.char.add(np.char.add(d["team"], "/"), d["pid"])


def assemble(d, base, h, s):
    current = context(d, base)
    m = base[:, 0]
    err = np.column_stack([flatten(h.rate(strength=2)), np.log1p(h.exposure[:, :, 1])])
    # Production per 36 minutes and make rates per attempt have different units.
    prior = np.r_[np.array([9, 5, 4, 1.5, 4.5, 3.5, 3, 2, 1, 0.7, 0]) / 36, [0.54, 0.36, 0.78]]
    rates = s.rate(prior, np.r_[np.full(11, 72), [40, 80, 40]])
    volume = rates[:, :, :11] * 36
    acc = rates[:, :, 11:]
    attempts_x = np.column_stack(
        [flatten(volume[:, :, :3]), flatten(volume[:, :, :3] * m[:, None, None] / 36)]
    )
    misc = np.column_stack([flatten(volume[:, :, 3:]), np.log1p(s.exposure[:, :, 0])])
    conversion = np.column_stack([flatten(acc), flatten((acc - prior[-3:]) * volume[:, :, :3])])
    return dict(context=current, errors=err, attempts=attempts_x, misc=misc, conversion=conversion)


def features(d, base, v, lag=0):
    ts = d["cut"] + 900, d["ready"] + lag, d["cut"] + 1800
    x, counts, exposure = increments(d, base, v)
    h = history(team_key(d), *ts, x, np.ones_like(x), np.array([8, 60]) * DAY)
    s = history(d["pid"], *ts, counts, exposure, np.array([8, 60, 365]) * DAY)
    return assemble(d, base, h, s)


def load():
    pin = json.loads((HERE / "fit.json").read_text())
    path = ROOT / "means.npz"
    require(pin["versions"] == versions() and checksum(path) == pin["file"], "role model drift")
    d, w4, base = inputs()
    with np.load(path) as f:
        for key in ("event", "pid", "team", "cut"):
            np.testing.assert_array_equal(f[key], d[key])
        means = {k: f[k] for k in pin["models"]}
    np.testing.assert_array_equal(means["W166"], base)
    return d, w4, means
