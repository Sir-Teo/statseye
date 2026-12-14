"""W251 and W253–254. Paired forecasts and fixed-limit decisions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.evaluate import signals, simulate
from research.combinations.source import write
from research.crossclock.totals import features
from research.flow.archive import OFFSETS
from research.flow.features import LEADS
from research.lateprops.grade import paired

from .walk import ARMS, FREEZE, HERE, PLAN, ROOT, Fit, history, panels, predict

PAIRS = [(k, ref) for k in ARMS for ref in ("local", k + "_control", "carry")]


def later():
    manifest = json.loads((HERE / "archive.json").read_text())
    require(manifest["frozen"] == checksum(HERE / "freeze.json"), "frozen models changed")
    out = {}
    for s, r in manifest["panels"].items():
        file = ROOT / f"{s}_later.npz"
        require(checksum(file) == r["sha"], "late date drift")
        with np.load(file) as f:
            out[s] = dict(f)
    return out


def prefix(d, a, delay, models, p):
    """Clear all final scores and all quotes after each observation boundary."""
    checked = 0
    for lead in LEADS:
        end = 30 - lead - delay
        bars = d["bars"].copy()
        bars[:, :, OFFSETS > end, :] = np.nan
        bars[:, :, OFFSETS > end, 4] = 0
        short = features(
            dict(bars=bars, level=d["level"], cut=d["cut"], paid=np.full_like(d["paid"], np.nan)),
            delay,
        )
        ix = a["grid"] == 30 - lead - OFFSETS[0]
        j = short["grid"] == 30 - lead - OFFSETS[0]
        require(np.isnan(short["future"][j]).all(), "future midpoint")
        for key in ("i", "time", "base", "linked", "own", "offers"):
            np.testing.assert_array_equal(a[key][ix], short[key][j])
        for label, model in models.items():
            single = predict(short, model, j)
            for k, v in single.items():
                np.testing.assert_allclose(v, p[label][k][ix], atol=1e-12, rtol=0)
        checked += int(j.sum())
    require(checked == len(a["base"]), "incomplete prefix test")
    return checked


def score(a, p, use, y, late):
    ok = use & np.isfinite(y)
    frame = dict(event=a["game"][ok], cut=a["time"][ok])
    _, idx, n = np.unique(frame["event"], return_inverse=True, return_counts=True)
    loss = {k: ((v[ok] - y[ok]) * 100) ** 2 for k, v in p.items()}
    means = {k: v.mean() for k, v in loss.items()}
    by_game = {k: (np.bincount(idx, weights=v) / n).mean() for k, v in loss.items()}
    tests = paired(frame, loss, PAIRS)
    if late:
        for test in tests.values():
            test.pop("week")
    return dict(
        n=int(ok.sum()),
        issued=int(use.sum()),
        games=len(n),
        mse=means,
        game_mean=by_game,
        tests=tests,
    )


def evaluate(d, a, p, late):
    use = np.isfinite(p["carry"])
    require(all(np.array_equal(np.isfinite(v), use) for v in p.values()), "unpaired forecasts")
    results = {}
    for key, mask in (("all", use), ("tight", use & a["tight"]), ("exact", use & a["exact"])):
        results[key] = score(a, p, mask, a["future"][:, 0], late)
    results["settlement"] = score(a, p, use, a["paid"], late)
    results["execution"] = {}
    raw = dict(bars=d["bars"].reshape(-1, 1, 1, len(OFFSETS), 5), paid=d["paid"].reshape(-1, 1, 1))
    for k in ARMS:
        orders, best = signals(a, 0, p[k])
        results["execution"][k] = dict(
            best=best,
            scenarios={
                f"lag{lag}_volume{int(v)}": simulate(raw, a, 0, orders, lag, v)
                for lag in (1, 3)
                for v in (False, True)
            },
        )
    return results


def gate(results, late):
    groups = ("game",) if late else ("game", "week")
    return {
        tag: {
            k: all(
                row["all"]["tests"][key + "_vs_" + ref][group]["interval"][1] < 0
                for name, row in results.items()
                if name.endswith("_" + tag)
                for key, ref in PAIRS
                if key == k
                for group in groups
            )
            for k in ARMS
        }
        for tag in ("full", "limited")
    }


def run():
    pin = json.loads((HERE / "freeze.json").read_text())
    path = ROOT / "coefficients.json"
    require(
        checksum(path) == pin["coefficients"]
        and pin["plan"] == PLAN
        and all(checksum(HERE.parents[1] / name) == v for name, v in pin["code"].items()),
        "model drift",
    )
    models = json.loads(path.read_text())
    early, late = history(), later()
    earlier, later_results, checks = {}, {}, {}
    for delay in (0, 1):
        train = panels(early, delay)
        for s, d in late.items():
            a = features(d, delay)
            issued = {}
            frozen = {}
            for tag, bucket in (("full", None), ("limited", 0)):
                key = f"{delay}_{s}_{tag}"
                file = ROOT / (key + ".npz")
                require(checksum(file) == pin["controls"][key]["predictions"], "train predictions")
                with np.load(file) as f:
                    earlier[key] = evaluate(early[s], train[s], dict(f), False)
                require(models[key]["domain"] == s, "wrong domain")
                emit = predict(a, models[key], slice(None))
                # Single direct refit on all released rows vs incremental export.
                fit = Fit(train, s, bucket)
                fit.advance(train, FREEZE)
                direct = predict(a, fit.export(), slice(None))
                for k, v in emit.items():
                    np.testing.assert_allclose(v, direct[k], rtol=0, atol=1e-11)
                later_results[key] = evaluate(d, a, emit, True)
                issued[tag] = emit
                frozen[tag] = models[key]
                print(key, earlier[key]["all"]["n"], later_results[key]["all"]["n"], flush=True)
            checks[f"{s}_{delay}"] = prefix(d, a, delay, frozen, issued)
    result = dict(
        archive=checksum(HERE / "archive.json"),
        checks=checks,
        earlier=earlier,
        later=later_results,
        earlier_gate=gate(earlier, False),
        later_gate=gate(later_results, True),
    )
    write(ROOT / "evaluate.json", result)
    print(result["earlier_gate"], result["later_gate"], flush=True)


if __name__ == "__main__":
    run()
