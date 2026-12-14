"""W324–325, W327–329. Compare all methods on the same immutable states."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired

from .data import HERE, ROOT
from .model import forecasts
from .states import LAGS, METHOD, WINDOWS, load

METRICS = ("brier", "log")
PERIODS = {"early": (2020, 2022), "recent": (2023, 2025), "partial": (2026, 2026)}
PAIRS = (
    [(k, "score") for k in ("context", "field", "boost", "public", "spread", "vegas")]
    + [(k, "context") for k in ("field", "boost")]
    + [
        ("boost", "field"),
        ("field", "public"),
        ("spread", "field"),
        ("spread", "vegas"),
        ("vegas", "public"),
    ]
)


def evaluate(d, games, pred, tests=()):
    require(len(games) > 0 and len(set(games)) == len(games), "cohort missing or duplicate games")
    y = 0.5 + 0.5 * np.sign(d["h"][games] - d["a"][games])
    frame = dict(event=d["event"][games], cut=d["tip"][games])
    out = dict(n=len(games), ties=int((y == 0.5).sum()))
    losses = {k: {} for k in METRICS}
    for k, p in pred.items():
        require(
            p.shape == y.shape and ((p >= 0) & (p <= 1)).all(), "missing or invalid probability"
        )
        losses["brier"][k] = (p - y) ** 2
        losses["log"][k] = -y * np.log(np.maximum(p, 1e-6)) - (1 - y) * np.log(
            np.maximum(1 - p, 1e-6)
        )
    for m, v in losses.items():
        out[m] = dict(
            means={k: float(a.mean()) for k, a in v.items()},
            tests=paired(frame, v, tests) if tests else {},
        )
    return out


def by_period(d, games, pred, tests=()):
    result = dict(all=evaluate(d, games, pred, tests))
    for name, (start, end) in PERIODS.items():
        use = (d["year"][games] >= start) & (d["year"][games] <= end)
        result[name] = evaluate(d, games[use], {k: v[use] for k, v in pred.items()})
    return result


def confidence(row, name):
    return all(
        row[m]["tests"][name][k]["interval"][1] < 0 for m in METRICS for k in ("game", "week")
    )


def stable(group, k, ref):
    return confidence(group["all"], k + "_vs_" + ref) and all(
        group[period][m]["means"][k] < group[period][m]["means"][ref]
        for period in PERIODS
        for m in METRICS
    )


def grade(d, p, which, window, primary):
    ids = d[which]
    games, w, x = ids[:, :3].T
    keep = (w == window) & (d["year"][games] >= 2020)
    games, x = games[keep], x[keep]
    np.testing.assert_array_equal(d["index"][x], games)
    pred = {k: v[x] for k, v in p.items() if k != "direct"}
    pred.update(public=d["public"][x], vegas=d["vegas"][x])
    result = by_period(d, games, pred, PAIRS if primary else ())
    close = abs(d["lead"][x]) <= 8
    result["close"] = evaluate(d, games[close], {k: v[close] for k, v in pred.items()})
    transfer = np.isfinite(p["direct"][x])
    result["transfer"] = evaluate(
        d,
        games[transfer],
        dict(direct=p["direct"][x[transfer]], **{k: v[transfer] for k, v in pred.items()}),
        [("direct", "context"), ("direct", "score"), ("direct", "field")] if primary else (),
    )
    if primary:
        result["passed"] = {
            k: stable(result, k, "score")
            for k in ("context", "field", "boost", "spread", "public", "vegas")
        }
        result["increment"] = {k: stable(result, k, "context") for k in ("field", "boost")}
    return result


def delay_grade(d, p, w):
    same = d["same"]
    rows = same[same[:, 1] == w]
    avail = rows[:, 3:] >= 0
    matched = rows[avail.all(1)]
    games = matched[:, 0]
    pred = {}
    changes = {}
    base = matched[:, 3]
    for j, lag in enumerate(LAGS):
        x = matched[:, 3 + j]
        np.testing.assert_array_equal(games, d["index"][x])
        pred["lag" + str(lag)] = p["field"][x]
        changes[str(lag)] = dict(
            available=int(avail[:, j].sum()),
            lead=int((d["lead"][base] != d["lead"][x]).sum()),
            side=int((d["side"][base] != d["side"][x]).sum()),
        )
    pairs = [("lag" + str(lag), "lag0") for lag in LAGS[1:]]
    return dict(
        anchors=len(rows), changes=changes, **by_period(d, games, pred, pairs if w == 300 else ())
    )


def run():
    d = load()
    result = {}
    for key in ("model", "delayed"):
        p = forecasts(key)
        data = {}
        for w in WINDOWS:
            data[str(w)] = {
                name: grade(d, p, name, w, w == 300 and name == "anchors")
                for name in ("anchors", "wall")
            }
            if key == "model":
                data[str(w)]["fixed"] = delay_grade(d, p, w)
            r = data[str(w)]["anchors"]
            print(
                key,
                w,
                r["all"]["n"],
                {k: round(v, 6) for k, v in r["all"]["brier"]["means"].items()},
                r.get("passed"),
                flush=True,
            )
        result[key] = dict(source=checksum(HERE / (key + ".json")), results=data)
    write(ROOT / "grade.json", dict(method=METHOD, **result))


if __name__ == "__main__":
    run()
