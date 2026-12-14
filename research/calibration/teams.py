"""W62. Compare expanding-RMS distributions with and without rank calibration."""

import json

import numpy as np

from research.arena.data import require
from research.margins.model import compare, fit
from research.margins.transfer import grade, law_for, team
from research.uncertainty.replay import HERE as PREV
from research.uncertainty.replay import density, nba
from research.uncertainty.replay import replay as error_scales
from research.universal.data import FIRST, NBA, NFL, SOCCER, load
from research.walkforward.clock import monday

from .common import audit, replay, save


def prepare(d):
    league = d["league"]
    base = law_for(league)
    scale = error_scales(d)[0][:, 0]
    return distributions(d, base, scale)


def distributions(d, base, scale):
    league = d["league"]
    p = np.empty((len(scale), len(base.support)))
    for year in np.unique(d["year"]):
        mask = d["year"] == year
        past = (d["year"] < year) & (d["ready"] < d["cut"][mask].min())
        law = (
            base if league == NBA or not past.any() else fit(base, d["x"][past], d["margin"][past])
        )
        p[mask] = density(law, d["x"][mask], scale[mask])
    return p


def calibrate(d, p):
    y = d["margin"].astype(int)
    reverse = d["x"] < 0
    oriented = np.where(reverse[:, None], p[:, ::-1], p)
    args = (oriented, np.where(reverse, -y, y) + p.shape[1] // 2, d["cut"], d["ready"])
    q, weights = replay(*args)
    diag = audit(*args, q)
    q = np.where(reverse[:, None], q[:, ::-1], q)
    return q, dict(audit=diag, weights=weights)


def evaluate(d):
    league = d["league"]
    p = prepare(d)
    q, extra = calibrate(d, p)
    y = d["margin"].astype(int)
    test = (
        ((d["year"] >= 2020) & (d["year"] <= 2026)) if league == NBA else d["year"] >= FIRST[league]
    )
    return (
        grade(p[test], y[test], league != NBA),
        grade(q[test], y[test], league != NBA),
        monday(d["cut"][test]),
        d["year"][test],
    ), extra


def summarize(data, previous):
    a, b, week, year = data
    out = {}
    for name in ("exact", "rps", "brier"):
        require(abs(a[name].mean() - previous[name]) < 1e-12, "benchmark drift")
        out[name] = compare(week, a[name], b[name], 6, year)
    seasons = {
        str(t): {k: float((b[k] - a[k])[year == t].mean()) for k in out} for t in np.unique(year)
    }
    return dict(metrics=out, seasons=seasons)


def main():
    rows = load()
    old = json.loads((PREV / "transfer.json").read_text())["reports"]
    old[NBA] = json.loads((PREV / "nba.json").read_text())["report"]
    reports = {}
    pool = []
    for league in (NBA, NFL, *SOCCER):
        if league == NBA:
            d = nba()
        else:
            g = rows[league]
            d = team(g)
            d.update(
                ids=[str(v.key.scope.season) + "/" + v.key.event for v in g],
                sides=[(v.home, v.away) for v in g],
            )
        result, extra = evaluate(d)
        reports[league] = dict(
            **summarize(result, old[league]["all"]["models"]["expanding"]), **extra
        )
        if league in SOCCER:
            pool.append(result)
    data = [{k: np.concatenate([item[i][k] for item in pool]) for k in pool[0][i]} for i in (0, 1)]
    data.extend(np.concatenate([v[i] for v in pool]) for i in (2, 3))
    reports["soccer"] = summarize(data, old["soccer"]["all"]["models"]["expanding"])
    for k in (NBA, NFL, "soccer"):
        print(k, reports[k]["metrics"])
    save("teams", reports=reports)


if __name__ == "__main__":
    main()
