"""Translate changed-player forecasts into teammate projections using the W8 protocol."""

import json

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.arena.rotation import raw
from research.revisions.archive import selections
from research.revisions.economics import simulate, uncertainty
from research.revisions.evaluate import scores
from research.revisions.models import eligible, first, fixed, load, pos
from research.revisions.project import probabilities, rebuild
from research.revisions.select import team_report
from statseye.learn import ROLE
from statseye.nba_features import ABSENCE

from .data import COLS, HERE, NAMES, NBA, ROOT, archive, at, save, snapshot
from .fit import history, panel, roster


def loss(status, actual, cleared):
    if status not in ABSENCE:
        return 0.0
    return float(np.clip(1 - actual / max(cleared, 0.05), 0, 1))


def clear(z, start):
    out = z.copy()
    out[:, [ROLE.index(k.lower()) for k in NAMES]] = 0
    out[:, ROLE.index("available")] = 1
    out[:, start + 3 : start + 14] = 0
    return out


def reweight(profile, pid, weights, roles, points, x):
    out = profile.copy()
    other = {k: v for k, v in weights.items() if k != pid}
    mins = [w * x[roles[k], ROLE.index("role_min")] for k, w in other.items()]
    out[ROLE.index("other_minutes")] = sum(mins)
    out[ROLE.index("other_max")] = max(mins, default=0.0)
    out[ROLE.index("other_points")] = sum(w * points[k] for k, w in other.items())
    return out


def changes(d, reports):
    news, _ = archive(d)
    with np.load(NBA / "older.npz") as f:
        offset = len(f["pg"])
    pin = json.loads((HERE / "fit.json").read_text())
    require(checksum(ROOT / "forecasts.npz") == pin["file"], "fit drift")
    native = np.load(ROOT / "forecasts.npz")["30_full"]
    models = {}
    for y in (2026, 2027):
        path = ROOT / f"forest-{y}.json"
        require(checksum(path) == pin["fits"][str(y)]["model"], "forest drift")
        models[y] = json.loads(path.read_text())["full"]
    checked = 0
    contexts = []
    diagnostics = []
    for b in reports:
        items = at(news[b["event"]], b["ts"])
        require(len(items) >= 2 and items[-1][0] == b["ts"], "report alignment")
        roles = {p: i - offset for p, i in b["roles"].items()}
        ids = np.array(list(roles))
        idx = np.array(list(roles.values()))
        g = d["pg"][idx]
        require(
            idx.min() >= 0
            and np.array_equal(ids, d["pids"][idx])
            and np.all(d["event"][g] == b["event"])
            and np.all(d["year"][g] == b["year"]),
            "profile drift",
        )
        h = d["history"][idx]
        points = dict(zip(ids, h[:, 1], strict=True))
        model = models[b["year"]]
        weights = {}
        forecasts = {}
        for vintage, rows in (("old", items[:-1]), ("new", items)):
            status = b[vintage]
            require(team_report(rows[-1][1], b["club"]) == status, "report drift")
            path = snapshot(rows, b["club"], ids, h[:, 0], h[:, 1], b["ts"])
            x = d["px"][idx].copy()
            if vintage == "new" and b["tip"] - b["ts"] == 1800:
                require(
                    np.allclose(x[:, COLS], path[:, : len(COLS)], atol=1e-9, rtol=0), "T-30 drift"
                )
            else:
                x[:, COLS] = path[:, : len(COLS)]
            z = roster(x, h, path, np.zeros(len(h), int))
            healthy = clear(z, history(x, h).shape[1])
            weights[vintage] = {p: ABSENCE.get(status.get(p), 0) for p in roles}
            forecasts[vintage] = {}
            for j, p in enumerate(ids):
                if p not in b["changed"]:
                    continue
                actual = expit(raw(model, z[j]))
                cleared = expit(raw(model, healthy[j]))
                if vintage == "new" and b["tip"] - b["ts"] == 1800:
                    require(abs(actual - native[idx[j]]) < 1e-10, "portable drift")
                    checked += 1
                forecasts[vintage][p] = actual
                weights[vintage][p] = loss(status[p], actual, cleared)
        for p, pred in forecasts["new"].items():
            diagnostics.append((b["year"], d["py"][roles[p], 0] > 0, forecasts["old"][p], pred))
        contexts.append((roles, points, weights))
    require(checked > 0, "no portable check")
    year, y, old, new = np.array(diagnostics).T
    stats = {}
    for group in (2026, 2027):
        m = year == group
        stats[group] = dict(n=int(m.sum()), old=binary(old[m], y[m]), new=binary(new[m], y[m]))
    return contexts, dict(checked=checked, changed=stats)


def projections(market):
    reports, rows = selections()
    d = panel()
    x = d["px"]
    require(
        np.array_equal(market["ticker"], [r["ticker"] for r in rows])
        and np.array_equal(market["ts"], [reports[r["b"]]["ts"] for r in rows]),
        "contract drift",
    )
    contexts, audit = changes(d, reports)
    out = {}
    for vintage in ("old", "new"):
        static, learned = [], []
        for row in rows:
            j, p = row["b"], row["pid"]
            roles, points, weights = contexts[j]
            profile = rebuild(x, roles, points, reports[j][vintage], p)
            static.append(profile)
            learned.append(reweight(profile, p, weights[vintage], roles, points, x))
        for name, features in (("static", static), ("learned", learned)):
            prob = np.full(len(rows), np.nan)
            for year in (2026, 2027):
                m = market["year"] == year
                prob[m] = probabilities(
                    year, np.stack(features)[m], market["stat"][m], market["k"][m]
                )
            if name == "static":
                require(np.allclose(prob, market[vintage], atol=1e-9, rtol=0), "W8 drift")
            else:
                out[vintage] = prob
    return dict(market, **out), audit


def evaluate(d, updated, delay, ref):
    q = d["mid"][:, pos(delay)]
    p = dict(midpoint=q)
    for name, sample in (("static", d), ("learned", updated)):
        values = fixed(sample, q)
        for scale in ("full", "half"):
            p[name + "_" + scale] = values[scale]
    use = first(d["ticker"], d["ts"], d["common"] & eligible(d, delay))
    masks = dict(
        common=use,
        prior=use & (d["year"] == 2026),
        recent=use & (d["year"] == 2027),
        tight=use & eligible(d, delay, 0.01),
        expanded=first(d["ticker"], d["ts"], (d["year"] == 2027) & eligible(d, delay)),
    )
    results = {}
    for name, mask in masks.items():
        exact = simulate(d, mask, p, delay)
        if name != "tight":
            require(exact["static_full"] == ref[name]["exact"]["full"], "W8 economics drift")
        valid = mask & np.isfinite(d["y"])
        paired = {}
        if valid.any():
            errors = {k: (v[valid] - d["y"][valid]) ** 2 for k, v in p.items()}
            paired = intervals(
                d["year"][valid],
                d["ready"][valid] - 45000,
                errors["static_full"],
                {"learned_full": errors["learned_full"]},
            )
        results[name] = dict(
            score=scores(updated, mask, p),
            vs_static=paired,
            exact=exact,
            intervals=uncertainty(d, mask, p["learned_full"], delay),
        )
    return results


def run():
    d = load()
    updated, audit = projections(d)
    ref = json.loads((HERE.parent / "revisions/results.json").read_text())["results"]
    results = {t: evaluate(d, updated, t, ref[str(t)]) for t in (0, 2, 5)}
    save("spillover", dict(plan=checksum(HERE / "spillover.md"), audit=audit, results=results))
    print(audit, results[2]["common"]["score"]["scores"])


if __name__ == "__main__":
    run()
