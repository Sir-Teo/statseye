"""Freeze the paired winner coefficient and later grade synchronized public books."""

import argparse
import json
import time
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.execution.live import read
from statseye.core import canonical, digest, instant

from .archive import HERE, ROOT, inverse
from .depth import mark
from .features import LEADS, sample
from .live import FOLDER, UNTIL

BOUNDARY = instant("2026-12-14T00:00:00Z").timestamp()


def freeze():
    d = sample()
    x = d["gap"]
    y = d["future"][:, 0] - d["future"][:, 1]
    valid = np.isfinite(y) & (d["release"] <= BOUNDARY)
    require((x[valid] @ x[valid]) > 0, "unidentifiable persistence")
    rho = float(np.clip((x[valid] @ y[valid]) / (x[valid] @ x[valid]), 0, 1))
    return dict(
        rho=rho,
        n=int(valid.sum()),
        games=len(np.unique(d["game"][valid])),
        plan=checksum(HERE / "paired.md"),
        tape_plan=checksum(HERE / "forward.md"),
        archive=checksum(ROOT / "pair.npz"),
        code=checksum(HERE / "holdout.py"),
    )


def pick(series, when, tip):
    first = next((r for r in series if when <= r["target"] <= when + 45), None)
    if not first or first["tip"] != tip or first["pair"] is None:
        return None
    if not when <= first["source"] <= first["receipt"] <= when + 45 or first["receipt"] >= tip:
        return None
    return first


def read_pairs(folder):
    series = defaultdict(list)
    for path in sorted(folder.glob("*.attempt")):
        spec = json.loads(path.read_text())
        require(
            digest(canonical(spec)) == path.stem and spec["plan"] == checksum(HERE / "forward.md"),
            "invalid attempt",
        )
        if not spec["keys"][0].startswith("KXNBAGAME-"):
            continue
        home, away = spec["keys"][:2]
        require(inverse(home) == away, "contract mismatch")
        r = dict(tip=spec["tip"], target=spec["target"], pair=None)
        state, books, _ = read(spec, folder)
        if state == "observed":
            body = json.loads(path.with_suffix(".json").read_text())
            a, b = books.get(home), books.get(away)
            if mark(a) is not None and mark(b) is not None:
                widths = [m[0][0][0] + m[1][0][0] - 1 for m in (a, b)]
                r.update(
                    receipt=body["received"],
                    source=body["source"],
                    pair=np.array([mark(a), 1 - mark(b)]),
                    tight=max(widths) <= 0.01 + 1e-9,
                )
        series[spec["event"]].append(r)
    for rows in series.values():
        rows.sort(key=lambda r: r["target"])
        require(len({v["target"] for v in rows}) == len(rows), "duplicate slot")
    return series


def grade(series, rho):
    groups = defaultdict(list)
    missing = defaultdict(int)
    for event, tape in series.items():
        if len({v["tip"] for v in tape}) != 1:
            missing["rescheduled"] += len(LEADS)
            continue
        tip = tape[0]["tip"]
        for lead in LEADS:
            start = pick(tape, tip - 60 * lead, tip)
            if not start:
                missing["start"] += 1
                continue
            target = pick(tape, start["receipt"] + 300, tip)
            if not target:
                missing["later"] += 1
                continue
            pair = start["pair"]
            pred = rho * pair + (1 - rho) * pair.mean()
            errors = [float(np.mean((v - target["pair"]) ** 2) * 1e4) for v in (pair, pred)]
            groups["all"].append(errors)
            groups["game/" + event].append(errors)
            if start["tight"]:
                groups["tight"].append(errors)
    scores = {}
    for k, values in groups.items():
        carry, model = np.mean(values, axis=0)
        scores[k] = dict(n=len(values), carry=carry, model=model, delta=model - carry)
    require(
        sum(missing.values()) + len(groups["all"]) == len(LEADS) * len(series),
        "missing opportunities",
    )
    return dict(games=len(series), missed=dict(missing), scores=scores)


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--grade", action="store_true")
    args = parser.parse_args()
    pin = freeze()
    if not args.grade:
        path = ROOT / "freeze.json"
        result = pin
    else:
        require(
            time.time() >= UNTIL.timestamp() and (ROOT / "forward.json").is_file(),
            "wait for end of collection",
        )
        require(json.loads((HERE / "freeze.json").read_text()) == pin, "parameter drift")
        result = dict(frozen=pin, results=grade(read_pairs(FOLDER), pin["rho"]))
        path = ROOT / "paired.json"
    path.write_text(json.dumps(result, sort_keys=True, allow_nan=False, indent=2) + "\n")
    print(result)


if __name__ == "__main__":
    run()
