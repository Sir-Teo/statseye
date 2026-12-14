"""Frozen architectures for binary game forecasts. The target close stays outside model inputs."""

import numpy as np
from scipy.optimize import minimize
from scipy.sparse import csr_matrix
from scipy.special import expit, softmax
from sklearn.ensemble import HistGradientBoostingClassifier

from statseye.learn import GAME_KEYS, ROLE, _fit, scores

from .data import require
from .metrics import binary, early, fold_indices, intervals, losses, ordered_inputs, timer


def context(gx):
    return (
        -0.17 * gx[:, GAME_KEYS.index("lost_points")]
        + 0.3 * np.clip(gx[:, 3], -3, 3)
        - 0.55 * gx[:, 4]
    )


def kalman(data, *, prices=True, correct=False):
    """Random walk over team strengths. A scalar observation updates all correlated teams."""
    ordered_inputs(data)
    teams = sorted(set(data["home"]) | set(data["away"]))
    ids = {t: i for i, t in enumerate(teams)}
    h = np.array([ids[t] for t in data["home"]])
    a = np.array([ids[t] for t in data["away"]])
    adj = context(data["gx"]) if correct else np.zeros(len(h))
    eye = np.eye(len(teams))
    mean = np.zeros(len(teams))
    cov = eye * 16
    out = np.zeros(len(h))
    for s in np.unique(data["year"]):
        mask = np.flatnonzero(data["year"] == s)
        events = []
        for i in mask:
            events.append((data["ready"][i], i, "margin"))
            if prices and np.isfinite(data["released"][i]):
                events.append((data["released"][i], i, "spread"))
        events.sort()
        cursor = 0
        advanced = set()

        def update(limit, cursor, events=events, advanced=advanced):
            nonlocal mean, cov
            while cursor < len(events) and events[cursor][0] <= limit:
                _, j, key = events[cursor]
                cursor += 1
                u, v = h[j], a[j]
                if j not in advanced:
                    cov[u, u] += 0.8**2
                    cov[v, v] += 0.8**2
                    advanced.add(j)
                vector = cov[:, u] - cov[:, v]
                variance = 13.5**2 if key == "margin" else 2.7**2
                gain = vector / (vector[u] - vector[v] + variance)
                innovation = data[key][j] - (mean[u] - mean[v] + data["bonus"][j] + adj[j])
                mean += gain * innovation
                cov -= np.outer(gain, vector)
            return cursor

        for i in mask:
            cursor = update(data["cut"][i], cursor=cursor)
            out[i] = mean[h[i]] - mean[a[i]] + data["bonus"][i]
        update(data["freeze"][i], cursor=cursor)
        mean *= 0.5
        cov = 0.25 * cov + eye * 12
    return out


def pool(probs, won, cut, ready, *, current=None):
    """Exponentially weighted pool. Updates use released log scores only."""
    require(np.all(np.diff(cut) >= 0) and np.all(cut < ready), "invalid pool clock")
    current = probs if current is None else current
    order = np.argsort(ready, kind="stable")
    history = np.zeros(probs.shape[1])
    cursor = 0
    out = np.empty(len(won))
    for i, t in enumerate(cut):
        while cursor < len(order) and ready[order[cursor]] <= t:
            j = order[cursor]
            history += losses(probs[j], won[j])
            cursor += 1
        out[i] = current[i] @ softmax(-0.25 * history)
    return out


def no_report(px):
    arr = px.copy()
    for k in (
        "team_report",
        "out",
        "doubtful",
        "questionable",
        "probable",
        "available",
        "other_minutes",
        "other_max",
        "other_points",
    ):
        arr[:, ROLE.index(k)] = 0
    return arr


def membership(px, pg, n):
    """A row per game. The same player network is used on both sides."""
    keys = (
        "role_min",
        "role_pts",
        "recent_min",
        "pts_rate",
        "reb_rate",
        "ast_rate",
        "fg3m_rate",
        "gap",
        "out",
        "doubtful",
        "questionable",
        "probable",
        "fraction",
    )

    def col(k):
        if k == "role_pts":
            return px[:, ROLE.index("pts_10")] * px[:, ROLE.index("fraction")]
        return px[:, ROLE.index(k)]

    f = np.column_stack([col(k) for k in keys])
    weights = (2 * col("home") - 1) * col("role_min") / 36
    matrix = csr_matrix((weights, (pg, np.arange(len(pg)))), shape=(n, len(pg)))
    return f, matrix


def set_net(data, mask, base, y):
    # A residual Deep Sets logit. Use signed sums of shared nonlinear player embeddings.
    px, pg = players(data, mask)
    f, m = membership(px, pg, len(y))
    center = f.mean(0)
    scale = np.maximum(0.05, f.std(0))
    z = np.column_stack((np.clip((f - center) / scale, -5, 5), np.ones(len(f))))
    rng = np.random.default_rng(113)
    hidden = 10

    def unpack(theta):
        return theta[:-hidden].reshape(-1, hidden), theta[-hidden:]

    def objective(theta):
        w, b = unpack(theta)
        feat = np.tanh(z @ w)
        pooled = m @ feat
        logit = base + pooled @ b
        error = expit(logit) - y
        grad = z.T @ (((m.T @ error)[:, None] * b) * (1 - feat**2))
        penalty = 25
        return (
            (np.logaddexp(0, logit) - y * logit).sum() + 0.5 * penalty * (theta @ theta),
            np.r_[grad.ravel(), pooled.T @ error] + penalty * theta,
        )

    fit = minimize(
        objective,
        rng.normal(0, 0.1, (z.shape[1] + 1) * hidden),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 24},
    )
    require(np.isfinite(fit.fun), "non-finite set network loss")
    w, b = unpack(fit.x)

    def predict(px, pg, n):
        f, m = membership(px, pg, n)
        return m @ np.tanh(np.clip((f - center) / scale, -5, 5) @ w[:-1] + w[-1]) @ b

    return predict


def players(data, mask):
    choose = mask[data["pg"]]
    return data["px"][choose], (np.cumsum(mask) - 1)[data["pg"][choose]]


def season(data, target, filtered, football):
    tr, te = fold_indices(data, target)
    train = data["gx"][tr]
    test = data["gx"][te]
    gone = test.copy()
    gone[:, 6:9] = 0
    y = (data["margin"][tr] > 0).astype(float)
    actual = data["margin"][te] > 0
    outputs = {}
    missing = {}
    duration = {}

    def fit(k, x, a, b):
        names = tuple(str(i) for i in range(x.shape[1]))
        with timer(duration, k + "_fit"):
            model = _fit(x, y, names, 10, binary=True)[0]
        with timer(duration, k + "_predict"):
            score = scores(model, a, names)
            outputs[k] = expit(score)
        missing[k] = expit(scores(model, b, names))
        return scores(model, x, names), score, scores(model, b, names)

    z, base, blank = fit("incumbent", train, test, gone)
    fit("sports", train[:, :9], test[:, :9], gone[:, :9])
    for k, f in filtered.items():
        n = 9 if k == "score_filter" else 10
        fit(k, np.c_[train[:, :n], f[tr]], np.c_[test[:, :n], f[te]], np.c_[gone[:, :n], f[te]])
    with timer(duration, "trees_fit"):
        trees = HistGradientBoostingClassifier(
            max_iter=80,
            max_leaf_nodes=7,
            min_samples_leaf=80,
            l2_regularization=10,
            learning_rate=0.05,
            early_stopping=False,
            random_state=521,
        ).fit(train, y)
    with timer(duration, "trees_predict"):
        outputs["trees"] = trees.predict_proba(test)[:, 1]
    missing["trees"] = trees.predict_proba(gone)[:, 1]
    if not football:
        with timer(duration, "sets_fit"):
            predict = set_net(data, tr, z, y)
        with timer(duration, "sets_predict"):
            px, pg = players(data, te)
            outputs["sets"] = expit(base + predict(px, pg, len(test)))
        missing["sets"] = expit(blank + predict(no_report(px), pg, len(test)))
    choices = [k for k in outputs if k not in {"sports", "score_filter"}]
    with timer(duration, "pool_predict"):
        outputs["pool"] = pool(
            np.column_stack([outputs[k] for k in choices]),
            actual,
            data["cut"][te],
            data["ready"][te],
        )
    # The same weights under a one-event outage. Do not erase already observed past reports.
    missing["pool"] = pool(
        np.column_stack([outputs[k] for k in choices]),
        actual,
        data["cut"][te],
        data["ready"][te],
        current=np.column_stack([missing[k] for k in choices]),
    )
    return outputs, missing, duration


def run(data, years, tag, folder):
    football = tag == "nfl"
    elapsed = {}
    with timer(elapsed, "filters"):
        filtered = {"score_filter": kalman(data, prices=False), "filter": kalman(data)}
        if not football:
            filtered["adjusted"] = kalman(data, correct=True)
    collected = {}
    for year in years:
        out, miss, elapsed[str(year)] = season(data, year, filtered, football)
        for k, x in out.items():
            collected.setdefault(k, []).append(x)
            collected.setdefault("missing_" + k, []).append(miss[k])
    select = np.isin(data["year"], years) & np.isfinite(data["margin"]) & (data["margin"] != 0)
    preds = {k: np.concatenate(xs) for k, xs in collected.items()}
    preds.update({k: data[k][select] for k in ("year", "event", "cut", "margin", "close")})
    preds["early"] = early(data)[select]
    if not football:
        severe = np.zeros(len(data["year"]), bool)
        px = data["px"]
        down = (px[:, ROLE.index("out")] > 0) & (px[:, ROLE.index("role_min")] >= 25)
        severe[data["pg"][down]] = True
        preds["severe"] = severe[select]
    return preds, tuple(out), elapsed


def report(preds, keys, years):
    whole = np.isin(preds["year"], years)
    y = preds["margin"] > 0

    def stats(mask, prefix=""):
        return {
            "count": int(mask.sum()),
            "models": {k: binary(preds[prefix + k][mask], y[mask]) for k in keys},
        }

    result = {
        "total": stats(whole),
        "seasons": {str(n): stats(preds["year"] == n) for n in years},
        "first_month": stats(whole & preds["early"]),
    }
    if "severe" in preds:
        result["outage"] = stats(whole, "missing_")
        result["heavy_absence"] = stats(whole & preds["severe"])
    for label, names, base in [
        (
            "price_family",
            [k for k in keys if k not in {"incumbent", "sports", "score_filter"}],
            "incumbent",
        ),
        ("sports_family", ["score_filter"], "sports"),
    ]:
        result[label] = intervals(
            preds["year"][whole],
            preds["cut"][whole],
            losses(preds[base][whole], y[whole]),
            {k: losses(preds[k][whole], y[whole]) for k in names},
        )
    matched = whole & np.isfinite(preds["close"])
    if np.any(matched):
        result["market"] = {**stats(matched), "market": binary(preds["close"][matched], y[matched])}
    return result
