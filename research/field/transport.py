"""W331–333. No NFL coefficients or feature choices learned from college results."""

from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from . import college, states
from .campus import DESIGN
from .data import HERE, ROOT
from .grade import METRICS, confidence, evaluate
from .model import design, fit_week, ratings

TEST = (2024, 2025, 2026)
PAIRS = [
    ("nfl_field", "nfl_score"),
    ("nfl_field", "nfl_context"),
    ("nfl_field", "local_score"),
    ("local_context", "local_score"),
    ("local_field", "local_score"),
    ("local_rating", "local_field"),
    ("nfl_field", "local_field"),
]


def august(year):
    return int(datetime(year, 8, 1, tzinfo=UTC).timestamp())


def fit(d, x, cut, delay):
    i = d["index"]
    use = d["train"]
    train = use[d["tip"][i[use]] + delay <= cut]
    y = 0.5 + 0.5 * np.sign(d["h"] - d["a"])
    model = fit_week(x, i, train, y, None)
    return model, dict(
        n=len(np.unique(i[train])),
        rows=len(train),
        last=int(d["tip"][i[train]].max() + delay),
        beta=model.slopes,
    )


def predictions(d, nfl, delay, only_local=False):
    g, _, ix = d["anchors"].T
    season = d["year"][g]
    require(d["tip"][g[season >= 2024]].min() >= august(2024), "too early for transfer")
    bare = design(d, 2 * (~d["neutral"]))
    domestic = design(d, ratings(d, delay))
    models = {}
    out = {}
    if not only_local:
        source = design(nfl, ratings(nfl, 43200))
        for name, n in (("score", 7), ("context", 13), ("field", bare.shape[1])):
            key = "nfl_" + name
            model, models[key] = fit(nfl, source[:, :n], august(2024), 43200)
            out[key] = np.full(len(g), np.nan)
            j = season >= 2024
            out[key][j] = model.predict(np.full(j.sum(), 0.5), bare[ix[j], :n])
    for year in TEST:
        cut = august(year)
        j = season == year
        require(np.all(d["tip"][g[j]] >= cut), "future season")
        for key, x in (
            ("local_score", bare[:, :7]),
            ("local_context", bare[:, :13]),
            ("local_field", bare),
            ("local_rating", domestic),
        ):
            model, models[key + str(year)] = fit(d, x, cut, delay)
            if key not in out:
                out[key] = np.full(len(g), np.nan)
            out[key][j] = model.predict(np.full(j.sum(), 0.5), x[ix[j]])
    return out, models


def check(d, nfl, p, delay):
    pivot = int(datetime(2025, 10, 11, 18, tzinfo=UTC).timestamp())
    pending = d["tip"] + delay > pivot
    alt = dict(
        d,
        h=np.where(pending, d["a"], d["h"]),
        a=np.where(pending, d["h"], d["a"]),
        vendor=1 - d["vendor"],
    )
    changed, _ = predictions(alt, nfl, delay, True)
    g = d["anchors"][:, 0]
    early = (d["tip"][g] <= pivot) & (d["year"][g] >= 2024)
    require((early & pending[g]).any(), "no pending games in check")
    for k, a in changed.items():
        np.testing.assert_array_equal(a[early], p[k][early])
    late = d["year"][g] == 2026
    require(
        np.max(abs(changed["local_rating"][late] - p["local_rating"][late])) > 0.01, "no response"
    )
    return dict(unchanged=int(early.sum()), pending=int((early & pending[g]).sum()))


def grade(d, p, w):
    g, window, x = d["anchors"].T
    season = d["year"][g]
    use = (season >= 2024) & (window == w)
    pred = {k: a[use] for k, a in p.items()}
    games = g[use]
    r = dict(all=evaluate(d, games, pred, PAIRS if w == 120 else ()))
    for year in TEST:
        mask = season[use] == year
        r[str(year)] = evaluate(d, games[mask], {k: v[mask] for k, v in pred.items()})
    close = abs(d["lead"][x[use]]) <= 8
    r["close"] = evaluate(d, games[close], {k: v[close] for k, v in pred.items()})
    published = d["vendor"][x[use]]
    valid = (published >= 0) & (published <= 1)
    r["matched"] = evaluate(
        d, games[valid], dict(vendor=published[valid], **{k: v[valid] for k, v in pred.items()})
    )
    if w == 120:
        r["passed"] = {
            k + "_vs_" + ref: confidence(r["all"], k + "_vs_" + ref)
            and all(
                r[str(year)][m]["means"][k] < r[str(year)][m]["means"][ref]
                for m in METRICS
                for year in TEST
            )
            for k, ref in PAIRS
        }
    print(
        w,
        r["all"]["n"],
        {k: round(v, 6) for k, v in r["all"]["brier"]["means"].items()},
        r.get("passed"),
        flush=True,
    )
    return r


def run():
    d = college.load()
    nfl = states.load()
    p, models = predictions(d, nfl, 43200)
    audit = check(d, nfl, p, 43200)
    q, alt = predictions(d, nfl, 216000, True)
    later = check(d, nfl, q, 216000)
    for k in ("local_score", "local_context", "local_field"):
        np.testing.assert_array_equal(q[k], p[k])
    p["late_rating"] = q["local_rating"]
    output = {str(w): grade(d, p, w) for w in states.WINDOWS}
    path = ROOT / "transport.npz"
    np.savez_compressed(path, **p)
    write(
        ROOT / "transport.json",
        dict(
            design=DESIGN,
            nfl=checksum(HERE / "states.json"),
            college=checksum(HERE / "college.json"),
            file=checksum(path),
            fitted=models,
            delayed=alt,
            audit=audit,
            late_audit=later,
            results=output,
        ),
    )


if __name__ == "__main__":
    run()
