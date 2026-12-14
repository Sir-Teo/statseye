"""Hold out current-season possession updates and isolate classes of player features."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments, weekly
from research.dispersion.forecasts import cumulative, design, original
from research.frontier.counts import STATS5
from research.redistribution.score import comparison

from .data import HERE, ROOT, save
from .fit import load, ratings
from .players import context, original_panel


def embargo(cut):
    years = np.arange(2015, 2032)
    stops = np.array([datetime(int(y), 7, 1, tzinfo=UTC).timestamp() for y in years])
    require(cut.min() > stops.min() and cut.max() < stops.max(), "extend calendar")
    return stops[np.searchsorted(stops, cut, side="right")]


def rotate(clubs):
    order = np.argsort(clubs, kind="stable")
    _, start, n = np.unique(clubs[order], return_index=True, return_counts=True)
    shuffled = np.roll(order, -1)
    shuffled[start + n - 1] = order[start]
    x = np.empty_like(order)
    x[order] = shuffled
    require(np.array_equal(clubs, clubs[x]), "cross team placebo")
    return x


def columns(n):
    base = np.arange(n)
    offense = np.r_[2:6, 10:14, 18:22]
    defense = offense + 4
    out = dict(
        W13=[],
        full=np.arange(26),
        individual=np.arange(2, 10),
        teammates=np.arange(10, 18),
        opponent=np.arange(18, 26),
        without_pace=np.arange(2, 26),
        offense=np.r_[0, 1, offense],
        defense=np.r_[0, 1, defense],
        context=np.r_[0, 1, 10:26],
        rotated=np.arange(26, 52),
        prior_possessions=np.arange(52, 78),
    )
    return {k: (np.r_[base, n + np.asarray(v, dtype=int)], (0, 1, 2)) for k, v in out.items()}


def run():
    d, a, index, base, risk = original_panel()
    p = load()
    x, own, log = ratings(p, embargo=embargo(p["cut"]))
    historical = context(p, d, None, dict(x=x, own=own))
    fixed = context(p, d, "full")
    random = fixed[rotate(p["club"][-len(fixed) :])]
    release = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    slow = np.maximum(release, embargo(d["cut"]))
    pin = json.loads((ROOT / "players.json").read_text())
    require(checksum(ROOT / "players.npz") == pin["score_file"], "W17 scores drift")
    with np.load(ROOT / "players.npz") as f:
        anchor = {k: f[k] for k in ("W13", "full")}
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    scores = {}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, index, base, j, stat)
        y = d["y"][:, j]
        f = cumulative(pmf)
        g, h = moments(f, y)
        work, _ = design(d, risk, j, stat, pmf)
        z = np.column_stack((work, fixed, random, historical))
        specs = columns(work.shape[1])
        params, _ = weekly(d["cut"], release, z, g, h, specs)
        yearly, windows = weekly(
            d["cut"],
            slow,
            z,
            g,
            h,
            {"preseason_base": specs["W13"], "preseason_full": specs["prior_possessions"]},
        )
        require(all(w["latest"] <= w["week"] for w in windows), "early fit")
        for k, v in {**params, **yearly}.items():
            if k not in scores:
                scores[k] = np.full_like(anchor["W13"], np.nan)
            for start in range(0, len(f), 8192):
                ids = np.arange(start, min(len(f), start + 8192))
                m = ids[use[ids]]
                if len(m):
                    scores[k][m, j - 1] = rps(apply(f[m], v[m]), y[m])
            if k in anchor:
                require(
                    np.allclose(scores[k][use, j - 1], anchor[k][use, j - 1], atol=1e-10, rtol=0),
                    "score mismatch",
                )
        print(stat, flush=True)
        del f, pmf, z, params, yearly
    reports = {}
    for name, m in dict(
        primary=use & (d["year"] <= 2026),
        prior=use & (d["year"] == 2025),
        later=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
    ).items():
        weekly_fit = {k: v for k, v in scores.items() if not k.startswith("preseason")}
        annual = {k: v for k, v in scores.items() if k.startswith("preseason")}
        reports[name] = dict(
            weekly=comparison(d, weekly_fit, m, "W13", True),
            annual=comparison(d, annual, m, "preseason_base", True),
        )
        print(
            name,
            {
                k: round(100 * v["delta"], 5)
                for r in reports[name].values()
                for k, v in r["pairs"].items()
            },
        )
    save(
        "isolation",
        dict(
            plan=checksum(HERE / "isolation.md"),
            players=checksum(ROOT / "players.json"),
            reports=reports,
            rating_windows=log,
            fit_windows=windows,
        ),
    )


if __name__ == "__main__":
    run()
