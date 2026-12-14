"""W414–416. Price discovery, payout accuracy and attribution."""

import sys

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission.market import losses
from research.linked.data import interval, resample
from research.realtime.grade import revise
from statseye.discovery import revision

from .model import read
from .panel import DELAYS, HERE, OUTCOMES, ROOT, groups, load, target

PAIRS = [("own", "zero"), ("ladder", "own"), ("role", "zero"), ("role", "ladder"), ("role", "half")]
VALUATION = [("role", "zero"), ("role", "quarter"), ("role", "ladder"), ("quarter", "zero")]


def compare(d, use, values, pairs, family):
    costs = values["normal"]
    cols = dict(event=d["event"][use], cut=d["cut"][use])
    first = d["first"][use]
    _, ix = np.unique(cols["event"], return_inverse=True)
    denom = len(ix) - np.bincount(ix)
    require((denom > 0).all() and first.any() and not first.all(), "insufficient events")
    results = {}
    keys = []
    for k, ref in pairs:
        key = k + "_vs_" + ref
        keys.append(key)
        delta = cols[key] = (costs[k] - costs[ref])[use]
        leave = (delta.sum() - np.bincount(ix, weights=delta)) / denom
        results[key] = dict(
            delta=delta.mean(),
            first=delta[first].mean(),
            last=delta[~first].mean(),
            without_best=leave.max(),
            games_better=int((np.bincount(ix, weights=delta) < 0).sum()),
            **{mode: (v[k] - v[ref])[use].mean() for mode, v in values.items() if mode != "normal"},
        )

    def metrics(tab):
        yield np.ones(len(tab["event"]))
        for key in keys:
            yield tab[key]

    for name, draws, n in resample(cols, metrics):
        for i, key in enumerate(keys, 1):
            results[key][name] = dict(n=n, interval=interval(draws[:, i] / draws[:, 0], family))
    for r in results.values():
        r["passed"] = bool(
            max(r[k] for k in ("first", "last", "without_best", "delay", "cold")) < 0
            and max(r[g]["interval"][1] for g in ("game", "week")) < 0
        )
    return results


def summary(y, estimates, use):
    n = int(use.sum())
    if not n:
        return dict(n=0)
    truth = y[use]
    out = dict(n=n, moved=int((truth != 0).sum()), mse={}, direction={})
    for name, v in estimates.items():
        p = v[use]
        out["mse"][name] = ((truth - p) ** 2).mean()
        if name in ("ladder", "role"):
            signed = truth * np.sign(p)
            out["direction"][name] = dict(
                correct=int((signed > 0).sum()),
                wrong=int((signed < 0).sum()),
                abstained=int(((signed == 0) & (truth != 0)).sum()),
                mean_cents=100 * signed.mean(),
            )
    return out


def movement(d, masks):
    output = {}
    for h in DELAYS:
        forecast = read(d, h)
        truth = target(d, h)
        out = output[str(h)] = {}
        for j, k in enumerate(OUTCOMES):
            y = truth[k]
            raw = {
                mode: {m: p[:, j] for m, p in z.items()} | dict(zero=np.zeros(len(y)))
                for mode, z in forecast.items()
            }
            values = {mode: {m: (p - y) ** 2 for m, p in z.items()} for mode, z in raw.items()}
            for group in ("book", "tight"):
                keep = masks[group]
                v = out.setdefault(group, {})[k] = summary(y, raw["normal"], keep)
                v["tests"] = compare(d, keep, values, PAIRS, len(PAIRS) * len(DELAYS))
                v["subsets"] = {
                    label: summary(y, raw["normal"], keep & truth[label])
                    for label in ("observed", "active", "tight")
                }
                if group == "tight":
                    v["subsets"].update(
                        {
                            label: summary(y, raw["normal"], masks[label])
                            for label in ("central", "comparable", "traded", "quiet", "player")
                        }
                    )
                print(
                    h,
                    group,
                    k,
                    [
                        round(v["mse"][m] * 1e6, 3)
                        for m in ("zero", "own", "ladder", "half", "role")
                    ],
                    [t["passed"] for t in v["tests"].values()],
                    flush=True,
                )
    return output


def valuation(d, masks):
    q = d["market"]
    paid = d["paid"]
    quarter = revise(d["role"], q, 0.25)
    prices = read(d, 5)
    predictions = {
        mode: {k: q + v[:, 0] for k, v in z.items()} | dict(zero=q, quarter=quarter)
        for mode, z in prices.items()
    }
    values = {
        mode: {k: losses(paid, v) for k, v in pred.items()} for mode, pred in predictions.items()
    }
    output = {}
    later = q + target(d, 5)["midpoint"]
    for group, keep in masks.items():
        v = output[group] = dict(n=int(keep.sum()), games=len(set(d["event"][keep])))
        if not keep.any():
            continue
        for m in ("brier", "log"):
            costs = {mode: {k: rec[m] for k, rec in z.items()} for mode, z in values.items()}
            row = v[m] = dict(means={k: c[keep].mean() for k, c in costs["normal"].items()})
            if group in ("tight", "book"):
                row["tests"] = compare(d, keep, costs, VALUATION, len(VALUATION))
        terms = {}
        for k in ("quarter", "role", "ladder"):
            r = revision(q, predictions["normal"][k], later, paid)
            np.testing.assert_allclose(
                r.gain,
                values["normal"]["zero"]["brier"] - values["normal"][k]["brier"],
                rtol=0,
                atol=1e-13,
            )
            terms[k] = {
                key: getattr(r, key)[keep].mean()
                for key in ("movement", "remaining", "penalty", "gain")
            }
        v["terms"] = terms
    return output


def run(name):
    require(name in ("earlier", "recent"), "calendar")
    d = load()
    masks = {k: v & (d["recent"] == (name == "recent")) for k, v in groups(d).items()}
    report = dict(
        source=checksum(HERE / "model.json"),
        movement=movement(d, masks),
        payout=valuation(d, masks),
    )
    write(ROOT / (name + ".json"), report)


if __name__ == "__main__":
    run(sys.argv[1])
