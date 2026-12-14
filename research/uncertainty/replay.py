"""Grouped W55/W56 replay and paired distribution scoring."""

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.margins.model import compare, fit
from research.margins.transfer import basketball, grade, law_for
from research.universal.data import NBA
from research.walkforward.clock import blocks, monday
from research.walkforward.longrun import sample
from statseye.learn import GAME_KEYS, ROLE
from statseye.uncertainty import ErrorModel

HERE = Path(__file__).parent
ROOT = Path(".data/uncertainty")


def save(name, data):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{name}.json").write_text(
        json.dumps(
            dict(data, plan=checksum(HERE / "plan.md")), indent=2, sort_keys=True, allow_nan=False
        )
        + "\n"
    )


def nba():
    g = sample()
    _, d = next(basketball())
    j = np.flatnonzero(np.isfinite(g["ready"]))
    # The first warm-up games have no W15 prediction. Join by identity to
    # distinguish simultaneous games at the same timestamp.
    with np.load(".data/impact/forecasts.npz") as f:
        j = j[np.isfinite(f["full"][j])]
        require(
            np.array_equal(f["full"][j], d["x"]) and np.array_equal(g["margin"][j], d["margin"]),
            "W15 join",
        )
    d.update(ids=g["event"][j], sides=np.column_stack((g["home"][j], g["away"][j])))
    pg = g["pg"]

    def role(name):
        return g["px"][:, ROLE.index(name)]

    def total(values):
        return np.bincount(pg, weights=values, minlength=len(g["event"]))[j]

    minutes = role("role_min") * role("fraction")
    chance = (
        1
        - role("out")
        - 0.75 * role("doubtful")
        - 0.5 * role("questionable")
        - 0.1 * role("probable")
    )
    expected = minutes * chance
    mass = np.maximum(1, total(expected))
    extra = {k: np.abs(g["gx"][j, i]) for i, k in enumerate(GAME_KEYS)}
    extra.update(
        missing_minutes=total(minutes * (1 - chance)),
        uncertain=total(minutes * role("questionable")),
        report_mass=total(minutes * role("team_report")),
        minutes_noise=total(expected * role("role_sd")) / mass,
        depth=total(expected**2) / mass,
        threes=total(role("fg3a_10") * chance * role("fraction")),
        pace=total(role("fga_10") * chance * role("fraction")),
        fouls=total(role("fta_10") * chance * role("fraction")),
        predicted_total=g["strength"][j, 0],
        profiles=total(np.ones(len(pg))),
    )
    d["extra"] = extra
    return d


def when(x):
    return datetime.fromtimestamp(float(x), UTC)


def replay(d, *, full=False, delay=0):
    extra = d["extra"] if full else {}
    law = law_for(d["league"])
    model = ErrorModel(law.scale, extra=tuple(extra))
    ready = d["ready"] + delay
    n = len(ready)
    out = np.zeros((n, 3))
    impacts = np.zeros((n, len(model.names) + 1))
    for t, rows, past in blocks(d["cut"], ready):
        for i in sorted(past, key=lambda r: (ready[r], d["ids"][r])):
            model.settle(d["ids"][i], when(ready[i]), d["margin"][i])
        for i in rows:
            info = {k: v[i] for k, v in extra.items()}
            r = model.issue(
                d["ids"][i], when(t), str(d["year"][i]), tuple(d["sides"][i]), d["x"][i], info
            )
            out[i] = r.expanding, r.recent, r.predicted
            impacts[i] = [value for _, value in r.contributions]
    require((out > 0).all() and np.isfinite(out).all(), "bad scales")
    return out, dict(terms=["intercept", *model.names], impacts=impacts)


def density(law, x, scale):
    x, scale = np.broadcast_arrays(x, scale)
    require(
        np.isfinite(scale).all() and (scale > 0).all() and np.all(np.abs(x) <= law.bound),
        "invalid scale or location",
    )
    k = np.array(law.support)
    w = np.array([law.weight(int(m)) for m in k])
    logits = -0.5 * ((k - x[..., None]) / scale[..., None]) ** 2
    logits[..., w == 0] = -np.inf
    raw = np.exp(logits - logits.max(axis=-1, keepdims=True)) * w
    return raw / raw.sum(-1, keepdims=True)


def masses(d, scales, select):
    year = d["year"]
    base = law_for(d["league"])
    q = np.empty((int(select.sum()), len(base.support)))
    for season in np.unique(year[select]):
        use = (year == season) & select
        old = (year < season) & (d["ready"] < d["cut"][use].min())
        law = base if d["league"] == NBA else fit(base, d["x"][old], d["margin"][old])
        q[use[select]] = density(law, d["x"][use], scales[use])
    return q


def score(p, y, draw):
    scores = grade(p, y, draw)
    support = np.arange(p.shape[1]) - p.shape[1] // 2
    cdf = p.cumsum(axis=1)
    lo = (cdf < 0.1).sum(1) + support[0]
    hi = (cdf < 0.9).sum(1) + support[0]
    scores.update(
        coverage=(y >= lo) & (y <= hi),
        width=hi - lo,
        interval=hi - lo + 10 * (np.maximum(lo - y, 0) + np.maximum(y - hi, 0)),
    )
    if not draw:
        for name, event, mask in (
            ("close", np.abs(y) <= 5, np.abs(support) <= 5),
            ("blowout", np.abs(y) >= 20, np.abs(support) >= 20),
        ):
            scores[name] = (p[:, mask].sum(1) - event) ** 2
    return scores


def summarize(scores, year, week, methods):
    def means(mask):
        return dict(
            n=int(mask.sum()),
            models={k: {t: float(v[mask].mean()) for t, v in a.items()} for k, a in scores.items()},
        )

    pairs = {}
    for name in methods:
        pairs[name] = {
            k: compare(week, scores["expanding"][k], scores[name][k], 4, year)
            for k in ("exact", "rps")
        }
    return dict(
        all=means(np.ones(len(year), bool)),
        seasons={str(t): means(year == t) for t in np.unique(year)},
        pairs=pairs,
    )


def bins(scale, x, y):
    groups = np.array_split(np.argsort(scale, kind="stable"), 5)
    return [
        dict(
            n=len(j),
            estimated=float(np.sqrt(np.mean(scale[j] ** 2))),
            observed=float(np.sqrt(np.mean((y[j] - x[j]) ** 2))),
        )
        for j in groups
    ]


def run():
    d = nba()
    baseline, _ = replay(d)
    full, a = replay(d, full=True)
    np.testing.assert_array_equal(full[:, :2], baseline[:, :2])
    pivot = np.sort(d["cut"])[len(full) * 3 // 4]
    after = d["ready"] > pivot
    alt, _ = replay(dict(d, margin=np.where(after, 1.0, d["margin"])), full=True)
    same = d["cut"] <= pivot
    changed = np.any(full != alt, axis=1)
    require(
        not changed[same].any() and changed.any() and (same & after).any(), "failed release stress"
    )
    later, _ = replay(d, full=True, delay=48 * 3600)
    scales = dict(
        nominal=np.full(len(full), 13.0),
        expanding=full[:, 0],
        recent=full[:, 1],
        portable=baseline[:, 2],
        full=full[:, 2],
        delayed=later[:, 2],
    )
    sel = d["year"] >= 2020
    main = sel & (d["year"] <= 2026)
    losses = {k: score(masses(d, v, sel), d["margin"][sel], False) for k, v in scales.items()}
    results = summarize(
        {k: {s: x[main[sel]] for s, x in o.items()} for k, o in losses.items()},
        d["year"][main],
        monday(d["cut"][main]),
        ("portable", "full"),
    )
    results["partial"] = {
        k: {s: float(x[~main[sel]].mean()) for s, x in o.items()} for k, o in losses.items()
    }
    results["quintiles"] = {
        k: bins(scales[k][main], d["x"][main], d["margin"][main]) for k in ("portable", "full")
    }
    results["contribution"] = {
        k: float(v) for k, v in zip(a["terms"], np.abs(a["impacts"][main]).mean(0), strict=True)
    }
    audit = dict(
        pivot=int(pivot),
        prior=int(same.sum()),
        pending=int((same & after).sum()),
        changed=int(changed.sum()),
    )
    path = ROOT / "nba.npz"
    ROOT.mkdir(parents=True, exist_ok=True)
    np.savez(path, event=d["ids"], cut=d["cut"], year=d["year"], x=d["x"], y=d["margin"], **scales)
    save("nba", dict(report=results, audit=audit, panel=checksum(path)))
    print(results["all"], results["pairs"], results["quintiles"], audit)


if __name__ == "__main__":
    run()
