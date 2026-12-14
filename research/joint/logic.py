"""W75. Remove outcomes precluded by the scoring rules of a sport."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import inputs
from research.margins.model import compare
from research.walkforward.clock import monday
from statseye.copula import BinaryJoint

from .data import HERE, ROOT
from .quoted import compute, quotes, summarize, surfaces


def policies(d, q):
    legal = d["structural"]
    overlap = np.char.endswith(d["pair"], "_pra") | (d["pair"] == "pts_fg3m")
    methods = {"independent": [d["independent"], d["base"]], "rank": [d["exact"], d["brier"]]}
    changes = []
    for k, mask in (("logic", np.zeros(len(legal), bool)), ("shared", overlap)):
        methods[k] = [
            np.where(mask, d["exact"], d["independent"]),
            np.where(mask, d["brier"], d["base"]),
        ]
    for j in np.flatnonzero(legal):
        left, right = d["first_index"][j], d["second_index"][j]
        if d["pair"][j] == "pts_fg3m":
            left, right = right, left
        p, b = map(float, q["midpoint"][[left, right]])
        joint = BinaryJoint.implication(p, b, repair=True)
        a, c = q["y"][[left, right]] == 1
        prob = joint.probability(a, c)
        shifts = np.abs(np.array(joint.marginals) - [p, b])
        for k in ("logic", "shared"):
            methods[k][0][j] = -np.log(prob) if prob else np.inf
            methods[k][1][j] = (joint.both - int(a and c)) ** 2
        changes.append(
            dict(
                implies=[str(v) for v in q["ticker"][[left, right]]],
                p=[p, b],
                adjusted=list(joint.marginals),
                conflict=p > b,
                shift=float(max(shifts)),
                both=joint.both,
                impossible_before=float(d["impossible"][j]),
                impossible_after=joint.left_only,
                observed_probability=prob,
            )
        )
    return methods, changes, overlap


def grade(d, methods, mask):
    _, first, ix = np.unique(d["event"][mask], return_index=True, return_inverse=True)
    weeks = monday(d["cut"][mask][first])
    n = np.bincount(ix)
    out = {}
    for k in ("logic", "shared"):
        for ref in ("independent", "rank"):
            for j, name in enumerate(("exact", "brier")):
                a, b = (np.bincount(ix, weights=methods[m][j][mask]) / n for m in (ref, k))
                bad = int((~np.isfinite(b)).sum())
                out[k + "_vs_" + ref + "_" + name] = (
                    dict(infinite_loss_games=bad) if bad else compare(weeks, a, b, 8)
                )
    return out


def main():
    os.environ["STATSEYE_OFFLINE"] = "1"
    data, pin = inputs()
    q = quotes(data, pin)
    d = compute(q, surfaces(data, pin), True)
    full = np.ones(len(d["event"]), bool)
    old = json.loads((HERE / "quoted.json").read_text())
    require(summarize(d, full) == old["player"]["combined"], "W73 mismatch")
    methods, changes, overlap = policies(d, q)
    result = {
        k: grade(d, methods, mask)
        for k, mask in dict(
            combined=full, prior=~d["archive"], recent=d["archive"], overlap=overlap
        ).items()
    }
    out = dict(
        result,
        plan=checksum(HERE / "logic.md"),
        source=checksum(HERE / "quoted.json"),
        changes=changes,
        conflicts=sum(v["conflict"] for v in changes),
        max_adjustment=max([0] + [v["shift"] for v in changes]),
    )
    (ROOT / "logic.json").write_text(
        json.dumps(out, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(out["conflicts"], out["max_adjustment"], out["combined"])


if __name__ == "__main__":
    main()
