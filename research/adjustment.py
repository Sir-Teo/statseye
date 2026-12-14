"""Estimate how much of a missed player's role is already reflected in a rolling rating."""

from collections import defaultdict, deque
from time import perf_counter

import numpy as np
from scipy.sparse import csr_matrix
from scipy.special import expit
from sklearn.linear_model import Ridge


def role_rows(rows, roster, reports):
    # History is read only on days BEFORE each listed player's team's game.
    appear = defaultdict(lambda: deque(maxlen=30))
    dates = {}
    output = []
    for _season, date, g, h, v, _neutral, _margin, _line, *_ in rows:

        def missing(team,g=g,date=date):
            burden = []
            for p, state in sorted(reports.get((g, team), {}).items()):
                if not appear[p]:
                    continue
                days = (date - appear[p][-1][0]).days
                assert days > 0
                absent = {"Out": 1.0, "Questionable": 0.5, "Probable": 0.1, "Doubtful": 0.85}.get(
                    state, 0.0
                )
                if not absent:
                    continue
                # Limit influence of distant and tiny samples. Treat an offseason as a gap.
                w = absent * min(1.0, len(appear[p]) / 10) * min(1.0, 45 / days)
                mins, pts = np.mean([r[1:] for r in appear[p]], axis=0)
                burden.append((mins * w, pts * w, max(0, pts - 15) * w))
            rest = min(4, (date - dates[team]).days) if team in dates else 4
            return np.array(
                [
                    sum(a for a, b, c in burden),
                    sum(b for a, b, c in burden),
                    sum(c for a, b, c in burden),
                    int(rest == 1),
                    rest,
                ]
            )

        output.append(missing(h) - missing(v))
        for team in (h, v):
            for p, (m, pts) in roster[g, team].items():
                appear[p].append((date, m, pts))
            dates[team] = date
    return np.array(output)


def innovations(rows, features):
    # For a fixed coefficient beta this is identical to updating team ratings with
    # prior market lines minus beta times the prior context, then adding today's context.
    state = defaultdict(lambda: np.zeros(features.shape[1]))
    delta = []
    last_year = None
    for row, x in zip(rows, features, strict=False):
        season, _, _, h, v, _, _, line, *_ = row
        if season != last_year:
            for t in state:
                state[t] *= 0.5
            last_year = season
        change = x - (state[h] - state[v])
        delta.append(change)
        if line is not None:
            state[h] += 0.2 * change
            state[v] -= 0.2 * change
    return np.array(delta)


def compare(rows, roster, reports, features, preds, paired, losses):
    start = perf_counter()
    raw = role_rows(rows, roster, reports)
    scored = [i for i, r in enumerate(rows) if r[7] is not None and r[6] != 0]
    delta = innovations(rows, raw)[scored]
    baseline = features[:, 13]
    assert len(features) == len(delta)
    x = raw[scored]
    print(
        "Injury adjustments. NBA, no current line. Mean absolute error vs spread and outcome log loss"
    )
    for end in (2025, 2026, 2027):
        train = features[:, 0] < end
        test = features[:, 0] == end
        subset = features[features[:, 0] >= 2025, 0] == end
        d, y, line = features[test, 1], features[test, 2], features[test, 3]

        def estimate(values,train=train,test=test):
            model = Ridge(alpha=50, solver="lsqr", tol=1e-10)
            model.fit(csr_matrix(values[train]), features[train, 3] - baseline[train])
            return baseline[test] + model.predict(csr_matrix(values[test]))

        # Fit the same past spread to probability conversion for all candidates.
        from sklearn.linear_model import LogisticRegression

        cal = LogisticRegression(C=0.1).fit(csr_matrix(features[train, 3:4]), features[train, 2])
        options = {"prior_rating": baseline[test], "direct": estimate(x), "adjusted": estimate(delta)}
        err = {}
        for name, estimated in options.items():
            p = expit(cal.intercept_[0] + cal.coef_[0, 0] * estimated)
            err[name] = losses(y, p)
            miss = abs(estimated - line)
            print(end, name, f"{miss.mean():.4f}", f"{err[name].mean():.6f}")
        print(
            "  adjusted - direct spread error",
            paired(d, abs(options["adjusted"] - line) - abs(options["direct"] - line)),
        )
        print("  adjusted - direct log loss", paired(d, err["adjusted"] - err["direct"]))
        print(
            "  adjusted - learn_spread log loss",
            paired(d, err["adjusted"] - losses(y, preds["learn_spread"][subset])),
        )
    print("Injury feature build, fits and diagnostics seconds", round(perf_counter() - start, 3))
