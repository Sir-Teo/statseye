"""Protocol B1. Keep changes isolated from A1 and from default inference."""

import json
import time
from pathlib import Path

import numpy as np
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingRegressor

from statseye.core import canonical, digest, parse_json
from statseye.learn import ROLE, _fit, scores
from statseye.predict import validate

from .data import HERE, checksum, load, require
from .games import kalman, no_report
from .metrics import binary, fold_indices, intervals, losses, peak_mib, timer
from .players import boost
from .rotation import VERSION, evaluate

HASH = "4069044cff4125696717b19a3c4765bdc748068a4e126f1f6d5b1e475177cc8c"


def portable(estimator):
    # Version-specific export. The runtime takes numeric finite features only.
    trees = []
    for predictors in estimator._predictors:
        (tree,) = predictors
        nodes = []
        for item in tree.nodes:
            require(not item["is_categorical"], "categorical split not supported")
            nodes.append(
                [float(item["value"])]
                if item["is_leaf"]
                else [
                    int(item["feature_idx"]),
                    float(item["num_threshold"]),
                    int(item["left"]),
                    int(item["right"]),
                ]
            )
        trees.append(nodes)
    return {"bias": float(estimator._baseline_prediction.item()), "trees": trees}


def fit_pair(x, y):
    played = y > 0
    return boost(True).fit(x, played), boost().fit(x[played], y[played])


def trainers(a, b, control):
    body = {
        "version": VERSION,
        "keys": list(ROLE),
        "control": control["model_id"],
        "reported": {"entry": portable(a[0]), "duration": portable(a[1])},
        "no_report": {"entry": portable(b[0]), "duration": portable(b[1])},
    }
    return {**body, "id": digest(canonical(body))}


def infer(pair, x):
    return pair[0].predict_proba(x)[:, 1], np.maximum(0, pair[1].predict(x))


def check_parity(model, z, blind, expected):
    # Check every regular and outage decision. Also catches column and leaf ordering errors.
    actual = np.array(
        [evaluate(model, line, missing=bool(flag)) for line, flag in zip(z, blind, strict=True)]
    )
    diff = np.max(np.abs(actual - np.column_stack(expected)))
    require(diff < 1e-10, "portable predictions differ")
    return float(diff)


def rotations(d, old, year, folder, tag, cost):
    tr, te = fold_indices(d, year)
    a, b = tr[d["pg"]], te[d["pg"]]
    x, y = d["px"][a], d["py"][a, 0]
    test = d["px"][b]
    pg = d["pg"][b]
    n = len(test)
    prev = old["year"] == year
    require(
        np.array_equal(old["event"][prev], d["event"][pg])
        and np.array_equal(old["player"][prev], d["pids"][b]),
        "mismatched player rows",
    )
    with timer(cost, "full_fit"):
        full = fit_pair(x, y)
    with timer(cost, "blind_fit"):
        blind = fit_pair(no_report(x), y)
    with timer(cost, "predict_both"):
        p, m = infer(full, test)
        q, r = infer(blind, no_report(test))
    no_news = test[:, ROLE.index("team_report")] == 0
    require(np.allclose(p * m, old["min_two_stage"][prev], atol=1e-10, rtol=0), "A1 drift")
    result = {
        "minutes": d["py"][b, 0],
        "missing": no_news,
        "cut": d["cut"][pg],
        "year": d["year"][pg],
        "event": d["event"][pg],
        "player": d["pids"][b],
    }
    for key, u, v in [("play", p, q), ("min", p * m, q * r)]:
        base = old[key + "_linear"][prev]
        result[key + "_base"] = base
        result[key + "_tree"] = u
        result[key + "_linear_gate"] = np.where(no_news, base, u)
        result[key + "_specialist"] = np.where(no_news, v, u)
        if tag == "nba" and year != 2027:
            result[key + "_blind"] = v
            result[key + "_outage"] = old["missing_" + key + "_linear"][prev]
            result[key + "_raw_outage"] = old[
                "missing_" + ("play_boost" if key == "play" else "min_two_stage")
            ][prev]
    if tag == "nba":
        control = parse_json((folder.parent / "models" / f"nba-{year}.json").read_text())
        validate(control)
        require(
            control["target"] == year
            and control["lead_seconds"] == 1800
            and control["first"] == 2022
            and control["mode"] == "historical",
            "unexpected control",
        )
        package = trainers(full, blind, control)
        path = folder / f"minutes-{year}.json"
        path.write_text(canonical(package))
        actual = parse_json(path.read_text())
        with timer(cost, "portable_inference"):
            err = check_parity(
                actual, test, no_news, (np.where(no_news, q, p), np.where(no_news, r, m))
            )
            err = max(err, check_parity(actual, no_report(test), np.ones(n, dtype=bool), (q, r)))
        cost.update(
            portable_pairs=n * 2,
            max_abs_difference=err,
            model_bytes=path.stat().st_size,
            model_sha=checksum(path),
        )
    return result


def player_summary(rows):
    def metrics(mask, outage=False):
        if outage:
            names = {
                "base": "outage",
                "tree": "raw_outage",
                "linear_gate": "outage",
                "specialist": "blind",
            }
        else:
            names = {k: k for k in ("base", "tree", "linear_gate", "specialist")}
        actual = rows["minutes"][mask]
        y = actual > 0
        return {
            "count": int(mask.sum()),
            "minutes": {
                k: float(abs(rows["min_" + v][mask] - actual).mean()) for k, v in names.items()
            },
            "appearance": {
                k: float(np.mean((rows["play_" + v][mask] - y) ** 2)) for k, v in names.items()
            },
        }

    y = rows["minutes"]
    overall = {
        "total": metrics(np.ones(len(y), dtype=bool)),
        "no_team_news": metrics(rows["missing"]),
        "team_news": metrics(~rows["missing"]),
        "seasons": {str(n): metrics(rows["year"] == n) for n in np.unique(rows["year"])},
    }
    if "min_outage" in rows:
        overall["outage"] = metrics(np.ones(len(y), dtype=bool), True)
    for key in ("min", "play"):

        def score(name, key=key):
            pred = rows[key + "_" + name]
            return (pred - (y > 0)) ** 2 if key == "play" else abs(pred - y)

        overall[key + "_family"] = intervals(
            rows["year"],
            rows["cut"],
            score("base"),
            {k: score(k) for k in ("linear_gate", "specialist")},
        )
    return overall


def teachers(d, old, year, filtered, tag, cost):
    tr, te = fold_indices(d, year)
    eligible = tr & np.isfinite(d["spread"]) & (d["released"] <= d["freeze"])
    x = np.column_stack([d["gx"], *filtered])
    names = tuple(map(str, range(x.shape[1])))
    line = d["spread"][eligible]
    y = (d["margin"][eligible] > 0).astype(float)
    score = _fit(line[:, None], y, ("spread",), 1, binary=True)[0]

    def convert(value):
        return expit(score["intercept"] + score["weights"]["spread"] * value)

    with timer(cost, "linear_teacher_fit"):
        linear = _fit(x[eligible], line[:, None], names, 50)[0]
    with timer(cost, "tree_teacher_fit"):
        tree = HistGradientBoostingRegressor(
            max_iter=80,
            learning_rate=0.05,
            max_leaf_nodes=7,
            min_samples_leaf=80,
            l2_regularization=10,
            random_state=521,
            early_stopping=False,
        ).fit(x[eligible], line)
    result = {k: d[k][te] for k in ("cut", "year", "margin", "event", "close")}
    cost.update(eligible=int(eligible.sum()), training=int(tr.sum()))
    select = old["year"] == year
    require(np.array_equal(result["event"], old["event"][select]), "teacher alignment")
    for prefix in ("", "missing_"):
        z = x[te].copy()
        if prefix:
            z[:, 6:9] = 0
        base = old[prefix + "incumbent"][select]
        with timer(cost, "predict"):
            first = convert(scores(linear, z, names))
            second = convert(tree.predict(z))
        result.update(
            {
                prefix + "base": base,
                prefix + "ridge": first,
                prefix + "boost": second,
                prefix + "pool": (base + first + second) / 3,
            }
        )
    return result


def teacher_summary(rows):
    y = rows["margin"] > 0

    def compute(mask, prefix=""):
        return {
            k: binary(rows[prefix + k][mask], y[mask]) for k in ("base", "ridge", "boost", "pool")
        }

    all_rows = np.ones(len(y), dtype=bool)
    comp = intervals(
        rows["year"],
        rows["cut"],
        losses(rows["base"], y),
        {k: losses(rows[k], y) for k in ("ridge", "boost", "pool")},
    )
    report = {
        "total": compute(all_rows),
        "outage": compute(all_rows, "missing_"),
        "seasons": {str(s): compute(rows["year"] == s) for s in np.unique(rows["year"])},
        "family": comp,
    }
    market = np.isfinite(rows["close"])
    if market.any():
        report["market"] = {**compute(market), "close": binary(rows["close"][market], y[market])}
    return report


def run(tag, years, folder):
    require(checksum(HERE / "followup.md") == HASH, "changed B1 protocol")
    d = load(folder, tag)
    filtered = [kalman(d)]
    if tag != "nfl":
        filtered.append(kalman(d, correct=True))
    groups = {"primary": years[:2], "partial": [2027]} if tag == "nba" else {"transfer": years}
    output = {
        "source": {p.name: checksum(p) for p in sorted(HERE.glob("*.py"))},
        "input": checksum(folder / f"{tag}.npz"),
    }
    for kind in ("games", "players"):
        if kind == "players" and tag == "nfl":
            continue
        with np.load(folder / f"{kind}-{tag}.npz", allow_pickle=False) as saved:
            old = {
                k: saved[k]
                for k in saved.files
                if not k.startswith(("mae_", "rps_", "missing_mae", "missing_rps"))
            }
        costs = {}
        folds = {}
        for year in years:
            c = {}
            folds[year] = (
                teachers(d, old, year, filtered, tag, c)
                if kind == "games"
                else rotations(d, old, year, folder, tag, c)
            )
            costs[str(year)] = c
        output[kind] = {"cost": costs, "parent": checksum(folder / f"{kind}-{tag}.npz")}
        for label, targets in groups.items():
            combined = {
                k: np.concatenate([folds[y][k] for y in targets]) for k in folds[targets[0]]
            }
            path = folder / f"b1-{kind}-{tag}-{label}.npz"
            np.savez(path, **combined)
            summary = (teacher_summary if kind == "games" else player_summary)(combined)
            output[kind][label] = {**summary, "evidence": checksum(path)}
    return output


if __name__ == "__main__":
    from argparse import ArgumentParser

    from threadpoolctl import threadpool_limits

    from .contest import TARGETS

    parser = ArgumentParser()
    parser.add_argument("tag", choices=TARGETS)
    parser.add_argument("--folder", type=Path, default=Path(".data/arena"))
    args = parser.parse_args()
    t = time.perf_counter()
    with threadpool_limits(limits=1):
        report = run(args.tag, TARGETS[args.tag], args.folder)
    report.update(protocol=HASH, peak_mib=peak_mib(), wall_seconds=time.perf_counter() - t)
    (args.folder / f"b1-{args.tag}.json").write_text(
        json.dumps(report, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )
    print(args.tag, report["peak_mib"], report["wall_seconds"])
