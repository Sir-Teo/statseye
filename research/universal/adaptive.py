"""Compete multiple memory lengths using losses from their issued predictions."""

import json
from datetime import timedelta
from itertools import product

import numpy as np

from statseye.core import canonical, digest
from statseye.online import evaluate

from .bench import losses, run_once, summary
from .data import FIRST, HERE, NBA, NFL, ROOT, RULES, SOCCER, check, load

RATES, RETAIN = np.array(list(product((0.04, 0.1, 0.2, 0.32, 0.44), (0.25, 0.5, 0.85)))).T
REFERENCE = 7
NAMES = ("history", "equal", "outcome", "price", "residual")
PAIRS = tuple((k, "history") for k in NAMES[1:])
DECAY = 0.5 ** (1 / 500)


def weights(loss, rate):
    w = np.exp(-rate * (loss - loss.min()))
    return w / w.sum()


class Mixture:
    def __init__(self, league, issued, rules=None):
        self.league = league
        self.rules = RULES[league] if rules is None else rules
        self.issued = issued
        self.teams = {}
        self.outcome = np.zeros(len(RATES))
        self.price = np.zeros(len(RATES))
        self.xx = self.xy = 0.0

    def team(self, key, season):
        if key not in self.teams:
            return np.zeros(len(RATES)), 0.0
        last, value, lag = self.teams[key]
        return (value, lag) if last == season else (value * RETAIN, 0.0)

    def current(self, q):
        check(q.key.scope.competition == self.league, "mixed competition")
        info = q.data
        season = q.key.scope.season
        keys = info["participants"]
        (a, u), (b, v) = [self.team(k, season) for k in keys]
        location = 0 if info["neutral"] else self.rules.home / self.rules.scale
        return keys, a, b, location + a - b, u - v

    def predict(self, q):
        _, _, _, mu, x = self.current(q)
        table = np.array([self.rules.probabilities(m) for m in mu])
        w = weights(self.price, 2.0)
        mean = float(w @ mu)
        # Preserve forecast-time design for delayed labels and possible rebuilding.
        self.issued[q.key] = (mu, table, mean, x)
        beta = max(-0.5, min(0.5, self.xy / (self.xx + 20)))
        return dict(
            history=table[REFERENCE],
            equal=table.mean(0),
            outcome=weights(self.outcome, 0.5) @ table,
            price=w @ table,
            residual=self.rules.probabilities(mean + beta * x),
        )

    def learn(self, forecast, r):
        q = forecast.question
        mu, table, mean, x = self.issued[r.key]
        k, a, b, prior, _ = self.current(q)
        self.outcome = self.outcome * DECAY - np.log(table[:, q.classes.index(r.outcome)])
        self.price *= DECAY
        self.xx *= DECAY
        self.xy *= DECAY
        info = r.data
        if info["expected_margin"] is not None:
            target = info["expected_margin"] / self.rules.scale
            self.price += (target - mu) ** 2
            lag = target - mean
            self.xx += x * x
            self.xy += x * lag
            delta = RATES * (target - prior)
        else:
            lag = 0.0
            delta = 0.06 * (info["margin"] / self.rules.scale - prior)
        self.teams[k[0]] = (q.key.scope.season, a + delta, lag)
        self.teams[k[1]] = (q.key.scope.season, b - delta, -lag)


def one(rows, **scenario):
    league = rows[0].key.scope.competition
    records = [item for game in rows for item in (game.question(), game.result(**scenario))]
    issued = {}
    return evaluate(
        sorted(records, key=lambda r: r.at),
        lambda: Mixture(league, issued),
        models=NAMES,
        version="w21-" + league,
    )


def test_league(rows):
    league = rows[0].key.scope.competition
    test = [g for g in rows if int(g.key.scope.season) >= FIRST[league]]
    pivot = test[len(test) // 2].tip + timedelta(hours=1)
    previous = run_once(rows)
    baseline = one(rows)
    delayed = one(rows, delay=48)
    blind = one(rows, hide=True)
    stress = one(rows, stress=pivot)
    prior = pending = changed = 0
    for k, v in baseline.forecasts.items():
        check(
            np.allclose(
                previous.forecasts[k].probabilities["history"],
                v.probabilities["history"],
                rtol=0,
                atol=1e-12,
            ),
            "reference mismatch",
        )
        if v.question.at <= pivot:
            check(stress.forecasts[k].forecast_id == v.forecast_id, "leakage")
            prior += 1
            pending += int(baseline.results[k].at > pivot)
        else:
            changed += int(stress.forecasts[k].probabilities != v.probabilities)
    check(changed and pending, "ineffective test")
    data = []
    for g in test:
        q = baseline.forecasts[g.key]
        y = q.question.classes.index(baseline.results[g.key].outcome)
        predictions = dict(
            q.probabilities,
            closing=g.closing,
            blind=blind.forecasts[g.key].probabilities["price"],
            delayed=delayed.forecasts[g.key].probabilities["price"],
        )
        data.append(
            dict(
                season=g.key.scope.season,
                league=league,
                week=(g.tip.date().toordinal() - 1) // 7,
                tight=abs(g.closing[0] - g.closing[-1]) <= 0.2,
                draw=g.margin == 0,
                scores={k: losses(v, y) for k, v in predictions.items()},
            )
        )
    return data, dict(
        pending=pending,
        prior=prior,
        changed=changed,
        forecast_hash=digest(canonical([v.forecast_id for v in baseline.forecasts.values()])),
    )


def run():
    groups = {}
    audit = {}
    for k, rows in load().items():
        groups[k], audit[k] = test_league(rows)
        print(k, audit[k]["changed"], flush=True)
    groups["soccer"] = [r for k in SOCCER for r in groups[k]]
    result = {}
    pin = json.loads((HERE / "bench.json").read_text())
    for k, data in groups.items():
        result[k] = dict(
            all=summary(data, PAIRS), tight=summary([r for r in data if r["tight"]], PAIRS)
        )
        for split, v in result[k].items():
            check(
                np.allclose(
                    v["scores"]["history"],
                    pin["results"][k][split]["scores"]["history"],
                    atol=1e-12,
                    rtol=0,
                ),
                "baseline drift",
            )
        print(k, {m: round(v[0], 6) for m, v in result[k]["all"]["scores"].items()}, flush=True)
    passed = all(
        result[k]["all"]["pairs"]["price_vs_history"]["simultaneous"][1] < 0
        for k in (NBA, NFL, "soccer")
    )
    report = dict(
        plan=digest((HERE / "adaptive.md").read_text()),
        reference=digest((HERE / "bench.json").read_text()),
        gate=passed,
        audit=audit,
        results=result,
    )
    (ROOT / "adaptive.json").write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
