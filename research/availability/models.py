"""Released-label log-odds corrections and paired scores on a common roster."""

import numpy as np

from research.arena.data import require
from research.lateprops.grade import paired
from research.walkforward.clock import monday
from statseye.offset import OddsUpdate


def design(a, h):
    p = a[f"prior{h}"]
    flags = a[f"status{h}"]
    uncertain = flags[:, 1:4].any(1)
    role = np.minimum(a["role"] / 30, 1.5)
    x = np.column_stack(
        [np.ones(len(p)), p, p * (1 - p), role, a["recent"] / 30, a["fraction"], flags]
    )
    return p, x, uncertain


def metadata(a, h):
    p, x, uncertain = design(a, h)
    tab = a["listing30" if h == "blind" else f"listing{h}"]
    count = tab[:, :5].sum(1)
    present = count > 0
    products = tab[:, :5] > 0
    age = np.minimum(tab[:, -1] / 24, 1)
    evidence = np.column_stack([present, products, products.mean(1), np.log1p(count) / 3, age])
    combined = np.column_stack([x, evidence, evidence * uncertain[:, None], present * p])
    return p, dict(sports=x, listed=present[:, None], combined=combined), uncertain


def replay(a, lead, p, arms, warmup, delay=0):
    cut = a["cut"] + (30 - lead) * 60
    ready = a["ready"] + delay * 3600
    require((ready > cut).all() and (p > 0).all() and (p < 1).all(), "clock or probabilities")
    y = a["minutes"] > 0
    boundary = monday(cut)
    use = boundary >= a["cut"].min() + 1800 + warmup * 86400
    preds = {k: np.full(len(p), np.nan) for k in arms}
    preds["W9"] = np.where(use, p, np.nan)
    audit = {}
    pivot = np.median(np.unique(boundary[use]))
    changed = {k: 0 for k in arms}
    flipped = np.where(ready > pivot, ~y, y)
    for t in np.unique(boundary[use]):
        ix = boundary == t
        past = ready <= t
        require(
            past.any() and not np.intersect1d(a["event"][ix], a["event"][past]).size,
            "training overlap",
        )
        audit[str(int(t))] = dict(
            rows=int(past.sum()), latest=int(ready[past].max()), first=int(cut[ix].min())
        )
        for k, x in arms.items():
            fit = OddsUpdate.fit(p[past], x[past], y[past])
            forecast = fit.predict(p[ix], x[ix])
            preds[k][ix] = forecast
            if t <= pivot or t == boundary.max():
                control = OddsUpdate.fit(p[past], x[past], flipped[past]).predict(p[ix], x[ix])
                if t <= pivot:
                    np.testing.assert_array_equal(forecast, control)
                else:
                    changed[k] = int((abs(control - forecast) > 1e-10).sum())
    require(all(changed.values()), "ineffective label mutation")
    return preds, dict(
        fits=audit, pivot=pivot, unchanged=int((use & (boundary <= pivot)).sum()), changed=changed
    )


def compare(a, h, loss, pairs, mask):
    frame = dict(event=a["event"][mask], cut=a["cut"][mask] + (30 - h) * 60)
    selected = {k: v[mask] for k, v in loss.items()}
    return dict(
        n=int(mask.sum()),
        games=len(set(frame["event"])),
        means={k: v.mean() for k, v in selected.items()},
        tests=paired(frame, selected, pairs),
    )


def grade(a, h, p, uncertain, extra=None):
    y = a["minutes"] > 0
    scores = {}
    pairs = [(k, ref) for k in p for ref in ("W9", "sports") if k != ref and k != "W9"]
    loss = {k: (y - v) ** 2 for k, v in p.items()}
    log = {k: -np.log(np.where(y, v, 1 - v)) for k, v in p.items()}
    for year in np.unique(a["year"]):
        use = (a["year"] == year) & np.isfinite(p["W9"])
        groups = dict(all=use, uncertain=use & uncertain, regular=use & (a["role"] >= 20))
        if extra:
            groups.update({k: use & m for k, m in extra.items()})
        rows = {}
        for key, m in groups.items():
            if not m.any():
                continue
            rows[key] = compare(a, h, loss, pairs, m)
            rows[key]["absent"] = int((~y & m).sum())
            rows[key]["calibration"] = {k: float(v[m].mean() - y[m].mean()) for k, v in p.items()}
        rows["log"] = compare(a, h, log, pairs, use)
        rows["passed"] = {
            k: all(
                rows["all"]["tests"][k + "_vs_" + ref][g]["interval"][1] < 0
                for ref in ("W9", "sports")
                for g in ("game", "week")
            )
            for k in p
            if k not in ("sports", "W9")
        }
        scores[str(year)] = rows
    return scores
