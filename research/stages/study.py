"""W431–437. Forecast exact quote availability, movement and sign separately."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.crossclock import totals
from research.discovery import panel
from research.discovery.model import STATS, peers
from research.flow.archive import VOL
from research.walkforward.clock import monday
from statseye.discovery import quote_change
from statseye_lab.stages import StageForecast, categorical_replay, stage_replay

from .paired import compare

HERE = Path(__file__).parent
ROOT = Path(".data/stages")
PLAN = "f887779f4709f9cc88c07fd6a609f4bcd5d826ce148b96324d35f62ca76c7304"


def prepare(now, later, change, related, volume, **cols):
    diff = quote_change(now, later)
    paired = diff.observed & (later.sum(axis=1) <= 1.010000001)
    y = np.select([~paired, diff.midpoint == 0, diff.midpoint < 0], [0, 1, 2], default=3)
    return dict(
        y=y,
        market=(1 + now[:, 0] - now[:, 1]) / 2,
        own=np.nan_to_num(change),
        related=related,
        volume=volume,
        net=diff.net,
        **cols,
    )


def props():
    d = panel.load()
    keep = panel.groups(d)["tight"]
    bars = d["bars"]
    end = bars[keep, 8, :2].copy()
    end[(d["cut"] + 300 >= d["after"])[keep]] = np.nan
    move = d["market"] - (1 + bars[:, 2, 0] - bars[:, 2, 1]) / 2
    keys = d["participant"] * len(STATS) + np.array([STATS.index(s) for s in d["stat"]])
    related, _ = peers(move, keys, np.isfinite(move))
    a = prepare(
        bars[keep, 3, :2],
        end,
        move[keep],
        related[keep],
        bars[keep, 3, 4],
        role=(d["role"] - d["market"])[keep],
        contract=d["ticker"][keep],
        event=d["event"][keep],
        cut=d["cut"][keep],
        test=d["recent"][keep],
    )
    require(
        int(a["test"].sum()) == 13697 and int(((a["y"] >= 2) & a["test"]).sum()) == 1929,
        "W420 mismatch",
    )
    return a


def games():
    raw = totals.data()
    path = totals.ROOT / "hockey.npz"
    require(
        checksum(path) == json.loads((totals.HERE / "hockey.json").read_text())["panel"],
        "NHL drift",
    )
    with np.load(path) as f:
        raw["nhl"] = dict(f)
    first = max(d["cut"].min() + 1800 for d in raw.values())
    for k, d in raw.items():
        a = totals.features(d, 0)
        keep = a["tight"] & (a["own"][:, 3] == 0)
        g, t = a["game"], a["time"]
        _, groups = np.unique(np.column_stack((g, t)), axis=0, return_inverse=True)
        moves = a["own"][:, 4]
        related, _ = peers(moves, groups, a["own"][:, 7] == 0)
        game, level = np.divmod(a["i"][keep], d["level"].shape[1])
        np.testing.assert_array_equal(game, g[keep])
        grid = a["grid"][keep]
        bars = d["bars"]
        now = bars[game, level, grid, :2]
        np.testing.assert_array_equal(now, a["offers"][keep, 0, 0])
        later = bars[game, level, grid + 5, :2].copy()
        later[~a["exact"][keep]] = np.nan
        yield (
            k,
            prepare(
                now,
                later,
                moves[keep],
                related[keep],
                bars[game, level, grid, VOL],
                contract=a["i"][keep],
                event=game,
                cut=t[keep],
                test=monday(t[keep]) >= first + 14 * 86400,
            ),
        )


def contexts(a):
    p = a["market"]
    common = [(p >= 0.25 - 1e-9) & (p <= 0.75 + 1e-9), a["volume"] >= 1]
    cols = [*common]
    for k in ("own", "related", "role"):
        if k not in a:
            break
        z = a[k]
        threshold = (0.025 if k == "role" else 0.005) - 1e-9
        cols.append(np.where(abs(z) >= threshold, np.sign(z), 0).astype(int))
    return np.column_stack(cols).astype(int)


def predict(a, x, y, lag):
    ready = a["cut"] + 360 + lag
    out = {}
    for name, depth in [("global", 0), ("own", 3), ("linked", 4), ("role", 5)]:
        if depth > x.shape[1]:
            continue
        signed = x[:, :depth]
        unsigned = abs(signed)
        out[name] = stage_replay((unsigned, unsigned, signed), a["cut"], ready, y)
    flat = categorical_replay(x[:, :4], a["cut"], ready, y, classes=4)[:, -1]
    reach = flat[:, ::-1].cumsum(axis=1)[:, ::-1]
    out["flat"] = StageForecast(reach[:, 1:] / reach[:, :-1])
    np.testing.assert_allclose(out["flat"].probabilities, flat, rtol=0, atol=1e-14)
    return out


def summary(a, forecasts, keep):
    y = a["y"][keep]
    counts = np.bincount(y, minlength=4)
    reach = (y[:, None] >= np.arange(3)).sum(axis=0)
    scores = {}
    for k, pred in forecasts.items():
        prob = pred.probabilities[keep]
        loss = pred.losses(a["y"])[keep]
        np.testing.assert_allclose(
            loss.sum(1), -np.log(prob[np.arange(len(y)), y]), rtol=0, atol=1e-11
        )
        scores[k] = dict(
            log=loss.sum(1).mean(),
            factor=loss.mean(0).tolist(),
            conditional=(loss.sum(0) / reach).tolist(),
            brier=0.5 * ((prob - np.eye(4)[y]) ** 2).sum(1).mean(),
        )
    net = a["net"][keep]
    return dict(
        n=len(y),
        games=len(set(a["event"][keep])),
        counts=counts.tolist(),
        models=scores,
        net_moves=int((net != 0).sum()),
        tight_net_moves=int(((net != 0) & (y >= 2)).sum()),
    )


def analyze(a):
    y, t, test = a["y"], a["cut"], a["test"]
    x = contexts(a)
    normal = predict(a, x, y, 0)
    delay = predict(a, x, y, 172800)
    pivot = np.median(t[test])
    altered = predict(a, x, np.where(t + 360 > pivot, (y + 1) % 4, y), 0)
    for k, v in normal.items():
        left, right = v.probabilities, altered[k].probabilities
        np.testing.assert_array_equal(left[t <= pivot], right[t <= pivot])
        require(np.any(left[t > pivot] != right[t > pivot]), "ineffective intervention")
    pairs = [("own", "global"), ("linked", "own"), ("linked", "flat")]
    if "role" in normal:
        pairs.append(("role", "linked"))
    loss = {
        name: {k: v.losses(y).sum(1) for k, v in arm.items()}
        for name, arm in (("normal", normal), ("delay", delay))
    }
    checks = compare(dict(a, first=t <= pivot), test, loss, pairs, 13)
    order = np.argsort(t, kind="stable")
    order = order[test[order]]
    _, ix = np.unique(a["contract"][order], return_index=True)
    first = np.zeros(len(t), bool)
    first[order[ix]] = True
    return dict(
        all=summary(a, normal, test),
        first=summary(a, normal, first),
        tests=checks,
        audit=dict(
            unchanged=int((t <= pivot).sum()), pending=int(((t <= pivot) & (t + 360 > pivot)).sum())
        ),
    )


def run():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")
    ROOT.mkdir(exist_ok=True, parents=True)
    out = {}

    def visit(name, features):
        r = out[name] = analyze(features)
        print(
            name,
            r["all"]["counts"],
            {k: round(v["log"], 6) for k, v in r["all"]["models"].items()},
            [k for k, v in r["tests"].items() if v["passed"]],
            flush=True,
        )

    visit("props", props())
    for name, features in games():
        visit(name, features)
    write(
        ROOT / "study.json",
        dict(
            plan=PLAN,
            discovery=checksum(panel.HERE / "panel.json"),
            cross=checksum(totals.HERE / "replication.json"),
            results=out,
        ),
    )


if __name__ == "__main__":
    run()
