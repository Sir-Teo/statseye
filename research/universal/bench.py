"""Replay all seven competitions on identical decision and feedback contracts."""

import json
from dataclasses import asdict
from datetime import timedelta
from math import log

import numpy as np

from statseye.core import canonical, digest
from statseye.online import evaluate
from statseye.strength import MODELS, Strength

from .data import FIRST, HERE, NBA, ROOT, RULES, SOCCER, check, load

PAIRS = (("filter", "history"), ("history", "scores"), ("filter", "scores"), ("filter", "closing"))


def run_once(games, **scenario):
    league = games[0].key.scope.competition
    rules = RULES[league]
    rows = [v for g in games for v in (g.question(), g.result(**scenario))]
    return evaluate(
        sorted(rows, key=lambda r: r.at),
        lambda: Strength(rules),
        models=MODELS,
        version="w20-" + digest(canonical(asdict(rules))),
    )


def losses(p, y):
    a = np.asarray(p)
    obs = np.arange(len(p)) == y
    return [
        -log(p[y]),
        float(((a - obs) ** 2).sum() / 2),
        float((np.cumsum(a - obs)[:-1] ** 2).sum()),
    ]


def compare(games):
    league = games[0].key.scope.competition
    test = [g for g in games if int(g.key.scope.season) >= FIRST[league]]
    pivot = test[len(test) // 2].tip + timedelta(hours=1)
    baseline = run_once(games)
    delayed = run_once(games, delay=48)
    blind = run_once(games, hide=True)
    stress = run_once(games, stress=pivot)
    prior = pending = changed = 0
    for k, v in baseline.forecasts.items():
        q = v.question
        f = stress.forecasts[k]
        if q.at <= pivot:
            check(f.forecast_id == v.forecast_id, "future result changed prediction")
            prior += 1
            pending += int(baseline.results[k].at > pivot)
        else:
            changed += int(v.probabilities != f.probabilities)
        b = blind.forecasts[k].probabilities
        check(b["scores"] == b["history"] == v.probabilities["scores"], "price ablation drift")
        check(set(q.data) == {"participants", "neutral"}, "unexpected model input")
    check(changed > 0 and pending > 0, "ineffective stress")
    audit = dict(
        questions=len(games),
        prior=prior,
        pending=pending,
        changed=changed,
        pivot=pivot.isoformat(),
        forecast_hash=digest(canonical([v.forecast_id for v in baseline.forecasts.values()])),
        missing_prices=sum(g.expected is None for g in games),
    )
    data = []
    for g in test:
        row = baseline.forecasts[g.key]
        truth = baseline.results[g.key]
        y = row.question.classes.index(truth.outcome)
        check(g.closing is not None, "unmatched benchmark")
        prob = dict(
            row.probabilities,
            closing=g.closing,
            delayed=delayed.forecasts[g.key].probabilities["filter"],
            blind=blind.forecasts[g.key].probabilities["filter"],
        )
        data.append(
            dict(
                season=g.key.scope.season,
                league=league,
                week=(g.tip.date().toordinal() - 1) // 7,
                tight=abs(g.closing[0] - g.closing[-1]) <= 0.2,
                priced=g.priced,
                draw=g.margin == 0,
                scores={k: losses(v, y) for k, v in prob.items()},
            )
        )
    report = baseline.report(select=lambda q: int(q.key.scope.season) >= FIRST[league])
    check(report["paired"] == len(test), "coverage")
    for name in MODELS:
        s = report["scores"][name]
        check(
            np.allclose(
                [s["log_loss"], s["half_brier"], s["rps"]],
                np.mean([x["scores"][name] for x in data], axis=0),
                rtol=0,
                atol=1e-10,
            ),
            "metric mismatch",
        )
    return data, audit


def resample(data, pairs=PAIRS):
    keys = [(r["league"], r["season"], r["week"]) for r in data]
    groups = {k: i for i, k in enumerate(sorted(set(keys)))}
    idx = np.array([groups[k] for k in keys])
    blocks = np.zeros((len(groups), len(pairs) + 1))
    blocks[:, 0] = np.bincount(idx)
    for i, (left, right) in enumerate(pairs, 1):
        blocks[:, i] = np.bincount(
            idx, weights=[r["scores"][left][0] - r["scores"][right][0] for r in data]
        )
    rng = np.random.default_rng(20261214)
    draws = np.zeros((4000, len(pairs) + 1))
    for league, season in sorted({k[:2] for k in keys}):
        ix = [i for k, i in groups.items() if k[:2] == (league, season)]
        n = len(ix)
        draws += rng.multinomial(n, np.full(n, 1 / n), size=len(draws)) @ blocks[ix]
    result = {}
    for i, (left, right) in enumerate(pairs, 1):
        v = draws[:, i] / draws[:, 0]
        p = 0.025 / len(pairs)
        result[left + "_vs_" + right] = dict(
            delta=float(blocks[:, i].sum() / len(data)),
            simultaneous=np.quantile(v, [p, 1 - p]).tolist(),
        )
    return dict(weeks=len(groups), pairs=result)


def summary(data, pairs=PAIRS):
    if not data:
        return dict(n=0)
    keys = data[0]["scores"].keys()
    return dict(
        n=len(data),
        draws=sum(r["draw"] for r in data),
        scores={k: np.mean([r["scores"][k] for r in data], axis=0).tolist() for k in keys},
        **resample(data, pairs),
    )


def run():
    groups = {}
    audit = {}
    for k, rows in load().items():
        groups[k], audit[k] = compare(rows)
        print(k, audit[k]["questions"], len(groups[k]), flush=True)
    groups["soccer"] = [r for k in SOCCER for r in groups[k]]
    result = {}
    for k, data in groups.items():
        filters = {"all": data, "tight": [r for r in data if r["tight"]]}
        if k == NBA:
            filters["book"] = [r for r in data if r["priced"]]
            filters["same_season"] = [r for r in data if r["season"] == "2026"]
        result[k] = {label: summary(v) for label, v in filters.items()}
        print(k, {m: round(v[0], 6) for m, v in result[k]["all"]["scores"].items()}, flush=True)
    report = dict(
        plan=digest((HERE / "plan.md").read_text()),
        metrics=["log_loss", "half_brier", "rps"],
        audit=audit,
        results=result,
    )
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "bench.json").write_text(
        json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
