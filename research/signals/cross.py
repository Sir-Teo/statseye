"""W108. Predict close minus opening from pregame information across sports."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.fixtures.driver import movements
from research.trust.games import panels, prepare
from research.universal.data import SOCCER
from research.walkforward.clock import monday
from statseye.residual import residual_replay

from .archive import HERE, ROOT
from .payout import paired

PAIRS = (("sports", "market"), ("sports", "movement"), ("movement", "price"))


def lean(p):
    return (p[:, -1] - p[:, 0]) / 2


def apply(p, shift):
    adjusted = p.copy()
    delta = np.clip(shift, -p[:, -1], p[:, 0])
    adjusted[:, 0] -= delta
    adjusted[:, -1] += delta
    np.testing.assert_allclose(adjusted.sum(1), 1, atol=1e-12, rtol=0)
    require((adjusted >= 0).all(), "negative probability")
    return adjusted


def forecasts(d, days):
    market = d["market"]
    m = lean(market)
    target = lean(d["close"])
    use = np.isfinite(target) & np.isfinite(d["target"]).all(1)
    cut = d["cut"]
    release = np.where(use, np.maximum(d["ready"], cut + days * 86400), np.inf)
    x = np.column_stack((m, m**3, movements(d, days), lean(d["sports"]) - m))
    p = dict(market=market)
    for i, k in enumerate(("price", "movement", "sports"), 2):
        shift = np.full(len(m), np.nan)
        for b in residual_replay(x[:, :i], cut, release, m, target, max_change=0.08):
            shift[b.indices] = b.forecast - m[b.indices]
        p[k] = apply(market, shift)
    return p


def study(d):
    p = forecasts(d, 7)
    late = forecasts(d, 28)
    pivot = np.median(d["cut"][d["test"]])
    pending = np.maximum(d["ready"], d["cut"] + 7 * 86400) > pivot
    corrupted = d["close"].copy()
    corrupted[pending] = corrupted[pending, ::-1]
    stress = forecasts(dict(d, close=corrupted), 7)
    before = d["cut"] <= pivot
    for k in p:
        np.testing.assert_array_equal(p[k][before], stress[k][before])
    changed = (p["sports"] != stress["sports"]).any(1)
    require(changed.any(), "ineffective mutation")
    valid = d["test"] & np.isfinite(d["target"]).all(1)
    reports = {}
    for key in ("close", "target"):
        use = valid & np.isfinite(d[key]).all(1)
        values = dict(p, delayed=late["sports"])
        reports[key] = dict(
            week=monday(d["cut"][use] + 1800),
            **{k: 0.5 * ((v[use] - d[key][use]) ** 2).sum(1) for k, v in values.items()},
        )
    return reports, dict(prior=int(before.sum()), changed=int(changed.sum()))


def run():
    previous = HERE.parent / "trust/games.json"
    ref = json.loads(previous.read_text())
    parts = {}
    audit = {}
    for league, rows, model in panels():
        d, missing = prepare(league, rows, model)
        require(missing == ref["audit"][league]["missing"], "missing price drift")
        d["league"] = [league] * len(d["cut"])
        parts[league], audit[league] = study(d)
        print(league, audit[league], flush=True)
    result = {}
    for name in ("nba", "atp", "wta", "soccer"):
        group = SOCCER if name == "soccer" else (name,)
        result[name] = {}
        for key, refkey in (("close", "movement"), ("target", "all")):
            columns = [parts[league][key] for league in group]
            losses = {k: np.concatenate([c[k] for c in columns]) for k in columns[0]}
            weeks = losses.pop("week")
            base = ref["results"][name][refkey]
            require(
                len(weeks) == base["n"]
                and abs(losses["market"].mean() - base["scores"]["market"][0]) < 1e-12,
                "W26 drift",
            )
            scores = paired(weeks, losses, PAIRS, 24)
            for s in scores.values():
                s["weeks"] = s.pop("dates")
            result[name][key] = dict(
                n=len(weeks), loss={k: float(v.mean()) for k, v in losses.items()}, scores=scores
            )
            print(name, key, result[name][key]["loss"], flush=True)
    write(
        ROOT / "cross.json",
        dict(
            plan=checksum(HERE / "duration.md"),
            reference=checksum(previous),
            audit=audit,
            results=result,
        ),
    )


if __name__ == "__main__":
    run()
