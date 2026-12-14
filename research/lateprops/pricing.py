"""W168. Strike-level conditional probabilities before any filtering by prices."""

import json

import numpy as np

from research.allocation import data, regulars
from research.allocation.counts import scale
from research.allocation.minutes import forecasts, total
from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.calibration.props import CACHE, STATS, inputs, mass
from research.combinations.source import write
from research.dynamic.transfer import probability
from research.edge.archive import settlement
from research.linked.history import identities
from research.possessions.market import tail
from research.redistribution.score import combine

from .archive import HERE, ROOT, W42

MODELS = ("W12", "W24", "protect", "early", "late")


def expected(d, q):
    """Use the same shrinkage rule at each lead with its own coverage model."""
    later, _ = regulars.predict(d, q)
    early, _ = regulars.predict(dict(d, **{"15": d["30"]}), dict(q, learned15=q["learned"]))
    return dict(
        W12=d["base"],
        protect=scale(d["base"], later["protect"]),
        late=scale(d["base"], later["soft"]),
        early=scale(d["base"], early["soft"]),
    )


def attach(contracts, d, w4):
    index = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(index) == len(d["pid"]), "ambiguous candidate")
    ix = np.array(
        [index.get(k, -1) for k in zip(contracts["event"], contracts["pid"], strict=True)]
    )
    ok = ix >= 0
    rows = ix[ok]
    np.testing.assert_array_equal(contracts["t30"][ok], d["cut"][rows])
    q = forecasts()
    a, positions, means = combine(d, dict(W4=w4, **expected(d, q)))
    require((d["year"][rows] == 2027).all(), "wrong evaluation season")
    for k in ("W12", "protect", "early", "late"):
        x = np.full(len(ix), np.nan)
        x[ok] = probability(
            a, means[k], 2027, positions[rows], contracts["stat"][ok], contracts["strike"][ok]
        )
        contracts[k] = x
    before = d["30"]
    after = d["15"]
    own = (d["status15"] != d["status30"]).any(1)
    delta = (before - after) * q["raw"]
    mate = ~own & (abs(total(d["club"], delta)[d["club"]] - delta) >= 10)
    for k, v in dict(p30=before, p15=after, own=own, mate=mate).items():
        result = np.full(len(ix), False if v.dtype == bool else np.nan)
        result[ok] = v[rows]
        contracts[k] = result
    contracts["known"] = ok
    contracts["played"] = ok & (d["y"][ix, 0] > 0)
    contracts["actual"] = np.full(len(ix), np.nan)
    control, pin = inputs()
    pos = {(e, p): i for i, (e, p) in enumerate(zip(control["event"], control["pid"], strict=True))}
    lookup = np.array(
        [pos.get(k, -1) for k in zip(contracts["event"], contracts["pid"], strict=True)]
    )
    np.testing.assert_array_equal(lookup >= 0, ok)
    np.testing.assert_array_equal(control["cut"][lookup[ok]], contracts["t30"][ok])
    contracts["W24"] = np.full(len(ix), np.nan)
    for j, k in enumerate(STATS, 1):
        mask = ok & (contracts["stat"] == k)
        b = mask & contracts["played"]
        contracts["actual"][b] = d["y"][ix[b], j] >= contracts["strike"][b]
        contracts["W24"][mask] = tail(mass(CACHE, pin, k)[lookup[mask]], contracts["strike"][mask])
    for k in MODELS:
        np.testing.assert_array_equal(np.isfinite(contracts[k]), ok)


def verify(d):
    path = data.w12.ROOT / "prices.npz"
    require(
        checksum(path) == json.loads((data.w12.HERE / "market.json").read_text())["file"],
        "W12 drift",
    )
    lookup = {t: i for i, t in enumerate(d["ticker"])}
    with np.load(path) as f:
        ix = np.array([lookup[t] for t in f["ticker"]])
        np.testing.assert_allclose(d["W12"][ix], f["sports_slots"], atol=1e-12, rtol=0)
    return len(ix)


def run():
    a = build(True)
    keys, players, times = identities(a)
    i, j = np.nonzero(keys != "")
    t = a["cut"][i]
    d = dict(
        ticker=keys[i, j],
        pid=players[i],
        event=a["game"][i],
        i=i,
        j=j,
        t30=t,
        stat=a["stat"][i],
        strike=(a["levels"][i, j] + 0.5).astype(int),
    )
    d["paid"] = settlement(d)
    settled, updated = np.array([times[k] for k in d["ticker"]]).T
    d["ready"] = np.maximum.reduce([t + 45000, settled, updated])
    require(
        (settled > t + 1800).all() and np.isfinite(d["ready"]).all(), "invalid settlement clock"
    )
    attach(d, *data.load())
    matched = verify(d)
    played = d["played"]
    no = d["known"] & ~played
    fractional = (d["paid"] > 0) & (d["paid"] < 1)
    audit = dict(
        games=len(set(d["event"])),
        n=len(t),
        known=int(d["known"].sum()),
        played=int(played.sum()),
        dnp=int(no.sum()),
        own=int(d["own"].sum()),
        mate=int(d["mate"].sum()),
        verified=matched,
        fractional=int(fractional.sum()),
        fractional_dnp=int((fractional & no).sum()),
        late=int((d["ready"] > t + 45000).sum()),
        disagreements=int((played & (d["paid"] != d["actual"])).sum()),
    )
    path = ROOT / "sports.npz"
    np.savez_compressed(path, **d)
    write(
        ROOT / "sports.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            source=checksum(W42 / "players.npz"),
            allocation=checksum(data.HERE / "regulars.json"),
            file=checksum(path),
            audit=audit,
        ),
    )
    print(audit)


def load():
    pin = json.loads((HERE / "sports.json").read_text())
    require(
        pin["file"] == checksum(ROOT / "sports.npz")
        and pin["source"] == checksum(W42 / "players.npz")
        and pin["allocation"] == checksum(data.HERE / "regulars.json")
        and pin["plan"] == checksum(HERE / "plan.md"),
        "sports drift",
    )
    with np.load(ROOT / "sports.npz") as f:
        return dict(f)


if __name__ == "__main__":
    run()
