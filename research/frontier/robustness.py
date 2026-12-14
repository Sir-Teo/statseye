"""Recheck inference after export, missing-news behavior and the DNP mixture."""

import json
import time

import numpy as np

from research.arena.data import checksum, load, require
from research.arena.games import no_report
from research.arena.metrics import fold_indices, intervals
from research.arena.players import probabilities, rps
from statseye.learn import ROLE, _fit, _pmfs, scores

from .archive import PLAN, ROOT
from .counts import BASE, STATS5, context, design, fit_threshold, predict_threshold
from .gamebook import EXT, verify


def train_model(x, y):
    features = design(x)
    names = range(features.shape[1])
    means = _fit(features, y, names, 200)
    model = dict(columns=np.array(ROLE), plan=np.array(PLAN))
    for i, stat in enumerate(STATS5):
        m = means[i]
        v = fit_threshold(scores(m, features, names), y[:, i], context(x, stat))
        v["weights"] = np.array(list(m["weights"].values()))
        v["intercept"] = np.array(m["intercept"])
        model.update({stat + "_" + k: value for k, value in v.items()})
    return model


def predict(model, x):
    require(np.array_equal(model["columns"], ROLE) and model["plan"].item() == PLAN, "schema")
    require(x.ndim == 2 and x.shape[1] == len(ROLE) and np.isfinite(x).all(), "bad predictors")
    features = design(x)
    result = {}
    for stat in STATS5:
        v = {
            k.removeprefix(stat + "_"): value
            for k, value in model.items()
            if k.startswith(stat + "_")
        }
        mu = np.maximum(0, features @ v["weights"] + v["intercept"])
        result[stat] = predict_threshold(v, mu, context(x, stat))
    return result


def mixture(p, pmf):
    require(np.all((p >= 0) & (p <= 1)), "invalid participation")
    out = p[:, None] * pmf
    out[:, 0] += 1 - p
    return out


def export(year, x, y):
    path = ROOT / f"opportunity-{year}.npz"
    start = time.monotonic()
    fitted = train_model(x, y)
    seconds = time.monotonic() - start
    np.savez(path, **fitted, year=year)
    with np.load(path, allow_pickle=False) as artifact:
        model = {k: artifact[k] for k in artifact.files}
    return model, dict(train_seconds=seconds, bytes=path.stat().st_size, sha256=checksum(path))


def run():
    d = load(BASE, "nba")
    with np.load(BASE / "players-nba.npz") as a:
        reference = {
            k: a[k]
            for k in (
                "event",
                "player",
                "year",
                "play_linear",
                "missing_play_linear",
                "missing_rps_ridge",
            )
        }
    with np.load(ROOT / "counts-nba.npz") as r:
        primary = r["opportunity"]
    results = []
    costs = {}
    for year in [2025, 2026, 2027]:
        train, test = fold_indices(d, year)
        a = train[d["pg"]] & (d["py"][:, 0] > 0)
        b = test[d["pg"]]
        x, y, z = d["px"][a], d["py"][a, 1:], d["px"][b]
        game = d["pg"][b]
        mask = reference["year"] == year
        require(
            np.array_equal(reference["event"][mask], d["event"][game])
            and np.array_equal(reference["player"][mask], d["pids"][b]),
            "alignment",
        )
        model, costs[year] = export(year, x, y)
        pmf = predict(model, z)
        actual = d["py"][b, 1:]
        normal = np.column_stack([rps(pmf[k], actual[:, i]) for i, k in enumerate(STATS5)])
        error = float(abs(normal - primary[mask]).max())
        require(error < 1e-9, "export drift")
        costs[year]["max_rps_error"] = error
        if year == 2027:
            times = []
            for j in range(200):
                start = time.perf_counter()
                predict(model, z[j * 30 : j * 30 + 30])
                times.append((time.perf_counter() - start) * 1000)
            costs[year]["cpu_ms_30_players_median_p95"] = np.quantile(times, [0.5, 0.95]).tolist()
            continue
        output = dict(year=d["year"][game], cut=d["cut"][game], played=d["py"][b, 0] > 0)
        linear = _fit(x, y, ROLE, 200)
        for missing in (False, True):
            zz = no_report(z) if missing else z
            probs = predict(model, zz) if missing else pmf
            prefix = "missing_" if missing else ""
            play = reference[prefix + "play_linear"][mask]
            batches = {
                k: [] for k in ("conditional_base", "conditional_new", "all_base", "all_new")
            }
            for i, k in enumerate(STATS5):
                m = linear[i]
                bins = _pmfs(y[:, i], scores(m, x, ROLE))
                base = probabilities(bins, np.maximum(0, scores(m, zz, ROLE)))
                for label, q in [("base", base), ("new", probs[k])]:
                    batches["conditional_" + label].append(rps(q, actual[:, i]))
                    batches["all_" + label].append(rps(mixture(play, q), actual[:, i]))
            output.update({prefix + k: np.column_stack(v) for k, v in batches.items()})
        require(
            np.allclose(
                reference["missing_rps_ridge"][mask],
                output["missing_conditional_base"],
                rtol=0,
                atol=1e-9,
            ),
            "outage mismatch",
        )
        results.append(output)
    e = {k: np.concatenate([r[k] for r in results]) for k in results[0]}
    np.savez(ROOT / "stress.npz", **e)
    out = {}
    for scope, mask in [("conditional", e["played"]), ("all", np.ones(len(e["played"]), bool))]:
        base = e[scope + "_base"][mask]
        methods = {
            k: e[k][mask]
            for k in (scope + "_new", "missing_" + scope + "_base", "missing_" + scope + "_new")
        }
        old, new = methods["missing_" + scope + "_base"], methods["missing_" + scope + "_new"]
        out[scope] = dict(
            n=len(base),
            normal=intervals(e["year"][mask], e["cut"][mask], base, methods, relative=True),
            outage=intervals(e["year"][mask], e["cut"][mask], old, {"new": new}, relative=True),
        )
    return dict(plan=PLAN, extension=EXT, costs=costs, results=out)


if __name__ == "__main__":
    verify()
    (ROOT / "robustness.json").write_text(json.dumps(run(), indent=2, allow_nan=False))
