"""First individual transfer test with a reversed-order negative control."""

import json
from datetime import timedelta

from statseye.core import canonical, digest
from statseye.online import Resolution, evaluate
from statseye.strength import MODELS, Strength

from .adaptive import NAMES, Mixture
from .bench import losses, summary
from .data import HERE, ROOT, check
from .tour import RULE, TOURS, read

PAIRS = (("price", "history"), ("price", "scores"), ("residual", "history"))
QUOTED = (*PAIRS, ("price", "opening"), ("blend", "opening"), ("closing", "opening"))


def play(rows, base=False, hide=False, lag=0, stress=None):
    k = rows[0][0].key.scope.competition
    trace = {}
    stream = []
    for q, r, *_ in rows:
        data = r.data
        outcome = r.outcome
        if outcome:
            if hide:
                data["expected_margin"] = None
            if stress and r.at > stress:
                outcome = "away" if outcome == "home" else "home"
                data["margin"] *= -1
                data["expected_margin"] = data["margin"] * 0.5
        stream.extend(
            (q, Resolution(q.key, r.at + timedelta(hours=lag), outcome, r.revision, data))
        )
    return evaluate(
        sorted(stream, key=lambda item: item.at),
        lambda: Strength(RULE) if base else Mixture(k, trace, RULE),
        models=MODELS if base else NAMES,
        version="tour-" + ("base-" if base else "mix-") + k,
    )


def compare(tour):
    rows = read(tour)
    test = [v for v in rows if v[0].key.scope.season == "2026"]
    pivot = test[len(test) // 2][0].at + timedelta(hours=1)
    ref = play(rows, base=True)
    full = play(rows)
    flipped = play(read(tour, True))
    blind = play(rows, hide=True)
    late = play(rows, lag=48)
    future = play(rows, stress=pivot)
    previous = pending = changed = 0
    max_gap = 0.0
    for k, v in full.forecasts.items():
        check(
            abs(ref.forecasts[k].probabilities["history"][0] - v.probabilities["history"][0])
            < 1e-12,
            "history drift",
        )
        for name, p in v.probabilities.items():
            max_gap = max(max_gap, abs(p[0] - flipped.forecasts[k].probabilities[name][1]))
        if v.question.at <= pivot:
            check(future.forecasts[k].forecast_id == v.forecast_id, "future effect")
            previous += 1
            pending += int(full.results[k].at > pivot)
        else:
            changed += int(future.forecasts[k].probabilities != v.probabilities)
    check(changed and pending and max_gap < 1e-10, "unverified perturbation or side asymmetry")
    data = []
    quoted = []
    for q, r, opening, close, retired in test:
        if r.outcome is None:
            continue
        k = q.key
        y = q.classes.index(r.outcome)
        pred = dict(
            full.forecasts[k].probabilities,
            scores=ref.forecasts[k].probabilities["scores"],
            blind=blind.forecasts[k].probabilities["price"],
            delayed=late.forecasts[k].probabilities["price"],
        )
        entry = dict(
            season="2026",
            league=tour,
            week=((q.at + timedelta(minutes=30)).date().toordinal() - 1) // 7,
            draw=False,
            retired=retired,
            scores={key: losses(v, y) for key, v in pred.items()},
        )
        data.append(entry)
        if opening is not None and close is not None:
            probs = dict(
                opening=opening, closing=close, blend=0.9 * opening + 0.1 * pred["price"][1]
            )
            extra = {name: losses([1 - p, p], y) for name, p in probs.items()}
            quoted.append(
                dict(entry, tight=0.4 <= close <= 0.6, scores=dict(entry["scores"], **extra))
            )
    report = dict(
        all=summary(data, PAIRS),
        completed=summary([row for row in data if not row["retired"]], PAIRS),
        priced=summary(quoted, QUOTED),
        tight=summary([row for row in quoted if row["tight"]], QUOTED),
    )
    for k, v in report.items():
        print(tour, k, v["n"], {m: round(y[0], 6) for m, y in v["scores"].items()}, flush=True)
    report["audit"] = dict(
        matches=len(rows),
        evaluated_year=len(test),
        walkovers=len(test) - len(data),
        retirements=len(data) - report["completed"]["n"],
        unpaired_prices=len(data) - len(quoted),
        prior=previous,
        pending=pending,
        changed=changed,
        flip_error=max_gap,
        hash=digest(canonical([f.forecast_id for f in full.forecasts.values()])),
    )
    return report


def run():
    reports = {tour: compare(tour) for tour in TOURS}
    passed = all(
        v["all"]["pairs"]["price_vs_history"]["simultaneous"][1] < 0 for v in reports.values()
    )
    result = dict(
        plan=digest((HERE / "tennis.md").read_text()),
        inputs=digest((HERE / "tour.json").read_text()),
        gate=passed,
        reports=reports,
    )
    (ROOT / "tennis.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
