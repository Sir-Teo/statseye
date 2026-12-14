"""W147–148. Separate missing activity from movement at the same posted limit."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid, quotes
from research.liquidity.availability import groupings, stream
from research.liquidity.books import classify
from research.liquidity.source import HERE as W129
from research.liquidity.source import panel
from research.signals.payout import paired

from .archive import carry
from .books import HERE, LEADS, ROOT

LEVELS = ("global", "static", "recent")


def later(d):
    bars = np.full((len(d["ask"]), 5, 5), np.nan)
    bars[:, :, :2] = d["future"]
    bars[:, :, 4] = d["seen"]
    require(np.all(~np.isfinite(d["future"][~d["seen"]])), "price without observation")
    return bars


def inputs():
    path = ROOT / "panel.npz"
    pin = json.loads((HERE / "archive.json").read_text())
    require(
        pin["file"] == checksum(path) and pin["source"] == checksum(HERE / "local.json"),
        "W146 drift",
    )
    with np.load(path) as file:
        r = dict(file)
    price, age = quotes(r["bars"][:, None, :5])
    q = price[:, 0, 4]
    ok = (abs(q - r["ask"]) < 1e-8).all(1)
    s = {k: v[ok] for k, v in r.items()}
    s.update(age=age[ok, 0, 4], midpoint=mid(q[ok]), sports=mid(q[ok]))
    return r, s


def predict(d, s):
    early = groupings(d)
    late = groupings(s, bars=s["bars"][:, :5])
    old = len(d["cut"])
    cut = np.r_[d["cut"], s["cut"]]
    boundary = min(s["cut"])
    require(max(d["cut"]) + 360 < boundary, "overlapping samples")
    prev = json.loads((W129 / "availability.json").read_text())["current"]
    history = {}
    estimates = []
    for side, name in enumerate(("yes", "no")):
        paths = [v[:2] for v in early[side] + late[side]]
        methods = {}
        metrics = {}
        for k, book in (("exact", d["future"][:, 4]), ("carry", carry(d["ask"], later(d)))):
            y = classify(d["ask"], book)[:, side]
            p = stream(cut, paths, np.r_[y, np.zeros(len(cut) - old, int)], 5, freeze=boundary)
            match = p[:, :, 1:3].sum(2)
            target = np.isin(y, (1, 2))
            losses = {key: (v - target) ** 2 for key, v in zip(LEVELS, match[:old].T, strict=True)}
            brier = {key: float(v.mean()) for key, v in losses.items()}
            metrics[k] = dict(brier=brier, match=float(target.mean()), missing=int((y == 0).sum()))
            if k == "exact":
                for a, v in brier.items():
                    require(abs(v - prev[name + "/5"]["match"][a]) < 1e-12, "W129 drift")
                methods["conditional"] = match[old:, 2] / (1 - p[old:, 2, 0])
            else:
                metrics[k]["tests"] = paired(
                    d["date"],
                    losses,
                    (("static", "global"), ("recent", "global"), ("recent", "static")),
                    6,
                )
            for j, m in enumerate(LEVELS):
                methods[k + "_" + m] = match[old:, j]
        methods["unchanged"] = np.ones(len(s["cut"]))
        estimates.append(methods)
        history[name] = metrics
    return history, {k: np.column_stack([e[k] for e in estimates]) for k in estimates[0]}


def evaluate(d, p):
    y = d["target"] <= d["ask"] + 1e-9
    active = np.isin(d["status"], ["observed", "absent_ticker"])
    report = {}
    for lead in (0, *LEADS):
        m = (d["lead"] == lead) if lead else np.ones(len(y), bool)
        for name, use in (("all", m), ("series", m & active)):
            key = f"{lead}/{name}"
            row = dict(n=int(use.sum()), games=len(set(d["event"][use])))
            if use.any():
                row["actual"] = float(y[use].mean())
                row["brier"] = {k: float(((v[use] - y[use]) ** 2).mean()) for k, v in p.items()}
                row["estimated"] = {k: float(v[use].mean()) for k, v in p.items()}
            report[key] = row
    return report


def run():
    d = panel()
    raw, s = inputs()
    history, p = predict(d, s)
    results = evaluate(s, p)
    baseline = evaluate(raw, dict(unchanged=np.ones_like(raw["ask"])))
    write(
        ROOT / "transport.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            source=checksum(HERE / "archive.json"),
            model=checksum(W129 / "availability.json"),
            history=history,
            full=baseline,
            aligned=results,
        ),
    )
    for k in ("0/all", "0/series", "30/series"):
        print(k, results[k])


if __name__ == "__main__":
    run()
