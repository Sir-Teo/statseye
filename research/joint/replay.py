"""W66–67. Compare coherent joint probabilities, pregame and then at archived lines."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.margins.model import compare
from research.walkforward.clock import monday

from .data import HERE, ROOT, nba, nfl
from .model import configuration, fit, issue

NAMES = ("base", "dependence", "frequency")


def audit(d, params, weights):
    pivot = np.sort(d["cut"])[3 * len(params) // 4]
    future = d["ready"] > pivot
    prior = d["cut"] <= pivot
    alt = dict(d, total=np.where(future, 3, d["total"]), margin=np.where(future, 1, d["margin"]))
    p, w = fit(alt)
    changes = []
    for v, new in ((params, p), (weights, w)):
        changed = (v != new).any(1)
        require(
            not changed[prior].any() and changed.any(), "future scores affected prior forecasts"
        )
        changes.append(int(changed.sum()))
    return dict(
        pivot=int(pivot),
        prior=int(prior.sum()),
        unresolved=int((prior & future).sum()),
        changes=changes,
    )


def rps(p, k):
    c = p.cumsum()
    return np.sum(c[:k] ** 2) + np.sum((1 - c[k:]) ** 2)


def grade(f, m, t, line):
    total = f.pmf("total")
    h, a = (t + m) // 2, (t - m) // 2
    result = dict(
        exact=-np.log(f.exact(h, a)),
        total_rps=rps(total, t),
        total_log=-np.log(total[t]),
        total_mae=abs(total @ np.arange(len(total)) - t),
        home_rps=rps(f.pmf("home"), h),
        away_rps=rps(f.pmf("away"), a),
    )
    result.update(over=np.nan, both=np.nan)
    if np.isfinite(line) and t != line:
        eligible = 1 - (total[int(line)] if line.is_integer() else 0)
        prob = total[int(line) + 1 :].sum() / eligible
        both = f.probability(lambda home, away: (home > away) & (home + away > line)) / eligible
        result.update(over=(prob - int(t > line)) ** 2, both=(both - int(m > 0 and t > line)) ** 2)
    return result


def forecasts(d, test, params, weights):
    grid, _, scale = configuration(d["league"])
    scores = {k: [] for k in NAMES}
    for j in np.flatnonzero(test):
        p = d["p"][j]
        mu = d["mu"][j]
        base = grid.normal(p, mu, params[j, 0])
        q = issue(grid, p, mu, d["x"][j], scale, params[j])
        for k, f in zip(NAMES, (base, q, q.tilt_scores(weights[j])), strict=True):
            require(np.max(abs(f.pmf("margin") - p)) < 1e-12, "lost margin constraint")
            scores[k].append(
                grade(f, int(d["margin"][j]), int(d["total"][j]), float(d["close_total"][j]))
            )
    return {
        k: {name: np.array([v[name] for v in seq]) for name in seq[0]} for k, seq in scores.items()
    }


def summary(s, year, week, mask):
    def means(sub):
        return {
            k: {name: float(np.nanmean(v[sub])) for name, v in row.items()} for k, row in s.items()
        }

    pairs = {}
    for k in NAMES[1:]:
        pairs[k] = {
            name: compare(week[mask], s["base"][name][mask], s[k][name][mask], 8, year[mask])
            for name in ("exact", "total_rps")
        }
    return dict(
        games=int(mask.sum()),
        graded_lines=int(np.isfinite(s["base"]["over"][mask]).sum()),
        models=means(mask),
        pairs=pairs,
        seasons={str(t): means(mask & (year == t)) for t in np.unique(year[mask])},
    )


def run(d):
    league = d["league"]
    params, weights = fit(d)
    print(league, "fitted", flush=True)
    check = audit(d, params, weights)
    test = d["year"] >= (2020 if league == "nba" else 2021)
    y = d["year"][test]
    w = monday(d["cut"][test])
    scores = forecasts(d, test, params, weights)
    mask = y < 2027
    report = summary(scores, y, w, mask)
    extra = summary(scores, y, w, ~mask) if not mask.all() else None
    print(league, report["pairs"], report["models"], flush=True)
    target = ROOT / (league + ".npz")
    np.savez(
        target,
        params=params,
        weights=weights,
        **{k: d[k] for k in ("event", "cut", "ready", "year", "x", "mu", "p")},
    )
    return dict(full=report, partial=extra, audit=check, forecast=checksum(target))


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    results = dict(plan=checksum(HERE / "plan.md"))
    for factory in (nfl, nba):
        results[factory.__name__] = run(factory())
    (ROOT / "report.json").write_text(
        json.dumps(results, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
