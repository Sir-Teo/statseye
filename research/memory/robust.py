"""W216. Keep evaluation complete while delaying or dropping historical box updates."""

import hashlib
import json

import numpy as np

from research.allocation.minutes import subsets
from research.arena.data import checksum, require
from research.combinations.source import write
from research.redistribution.score import distributions

from .data import DAY, HERE, ROOT, boxes, features, load
from .fit import SPECS, adjust
from .personal import innovations, saved
from .score import compare


def missing(events):
    ids, k = np.unique(events, return_inverse=True)
    return np.array([hashlib.sha256(str(e).encode()).digest()[0] < 64 for e in ids])[k]


def project(d, base, v, hide, lag):
    panel = dict(d, ready=np.where(hide, np.inf, d["ready"]))
    fields = features(panel, base, v, lag)
    rates = innovations(panel, base, panel["pid"], lag)
    x = np.column_stack([*(fields[k] for k in SPECS["full"]), rates])
    pred, logs = adjust(panel, base, x, lag)
    return pred, logs[-1]["train"]


def run():
    d, w4, b = load()
    base = b["W166"]
    v, _ = boxes(d)
    mask = missing(d["event"])
    full = np.zeros(len(mask), bool)
    models = dict(W166=base)
    train = {}
    for name, hide, lag in (
        ("personal", full, 0),
        ("late", full, 2 * DAY),
        ("missing", mask, 0),
        ("both", mask, 2 * DAY),
    ):
        models[name], train[name] = project(d, base, v, hide, lag)
        print(name, train[name], flush=True)
    np.testing.assert_array_equal(models["personal"], saved(d)["personal"])
    pivot = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
    withheld = mask | (d["ready"] + 2 * DAY > pivot)
    early = d["cut"] + 900 <= pivot
    fake = dict(d, y=np.where(withheld[:, None], 0, d["y"]))
    altered, _ = project(fake, base, np.where(withheld[:, None], 0, v), mask, 2 * DAY)
    np.testing.assert_array_equal(models["both"][early], altered[early])
    changed = int((models["both"] != altered).any(1).sum())
    require(changed > 0, "inert intervention")
    late_mask = mask | (d["ready"] + 2 * DAY > pivot)
    truncated, _ = project(d, base, v, late_mask, 2 * DAY)
    np.testing.assert_array_equal(models["both"][early], truncated[early])
    scores = distributions(d, dict(W4=w4, **models))
    prior = json.loads((HERE / "personal.json").read_text())["results"]
    groups = subsets(d)
    report = {}
    for k in ("primary", "2025", "2026", "2027", "mate15", "own15"):
        use = groups[k] & (d["y"][:, 0] > 0)
        np.testing.assert_array_equal(
            scores["personal"][use].mean(0), prior[k]["models"]["personal"]["rps"]
        )
        report[k] = compare(d, scores, use, tuple(models))
        print(k, {j: round(v["delta"] * 100, 4) for j, v in report[k]["pairs"].items()}, flush=True)
    audit = dict(
        early=int(early.sum()),
        changed=changed,
        hidden_games=len(np.unique(d["event"][mask])),
        all_games=len(np.unique(d["event"])),
        hidden_rows=int(mask.sum()),
        train=train,
    )
    write(
        ROOT / "robust.json",
        dict(
            plan=checksum(HERE / "validation.md"),
            personal=checksum(HERE / "personal.json"),
            audit=audit,
            results=report,
        ),
    )


if __name__ == "__main__":
    run()
