"""W162. Measure the increment after the exchange has had time to reprice."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.combinations.source import write
from research.edge.execution import intents, report
from research.flow import archive
from research.flow.features import mid, width
from research.winners.evaluate import expanding

from .data import HERE, ROOT, load


def panel():
    src = archive.ROOT / "pair.npz"
    require(
        checksum(src) == json.loads((archive.HERE / "archive.json").read_text())["panel"],
        "price drift",
    )
    pin = json.loads((HERE / "games.json").read_text())
    require(
        checksum(ROOT / "games.npz") == pin["file"]
        and checksum(HERE / "minutes.json") == pin["minutes"],
        "game drift",
    )
    d, _ = load()
    with np.load(src) as quotes, np.load(ROOT / "games.npz") as f:
        index = {e: i for i, e in enumerate(f["event"])}
        ix = np.array([index[e] for e in quotes["event"]])
        np.testing.assert_array_equal(f["cut"][ix], quotes["cut"])
        changed = (d["status30"] != d["status15"]).any(1)
        require(np.isin(quotes["paid"], [0, 1]).all(), "missing settlement")
        return dict(
            event=quotes["event"],
            year=quotes["year"],
            cut=quotes["cut"],
            pay=quotes["paid"],
            raw=ndtr(f["raw"][ix] / 13),
            new=ndtr(f["update15"][ix] / 13),
            changed=np.isin(quotes["event"], d["event"][changed]),
            bars=quotes["bars"][:, 0, :, :2],
        )


def decision(d, j):
    asks = d["bars"][:, j]
    ok = np.isfinite(asks).all(1)
    q = mid(asks)
    change = d["new"] - d["raw"]
    x = np.column_stack((d["new"] - q, change))
    reg = np.full(len(q), np.nan)
    t = d["cut"]
    reg[ok] = expanding(t[ok] + 60 * archive.OFFSETS[j], t[ok] + 45000, d["pay"][ok], q[ok], x[ok])
    pred = dict(
        mid=q,
        model=d["new"],
        frozen=q + 0.1 * (d["raw"] - q),
        blend=q + 0.1 * (d["new"] - q),
        revision=np.clip(q + change, 0.01, 0.99),
        regression=reg,
    )
    return pred, ok & np.isfinite(reg)


def score(d, j, p, m):
    year = d["year"][m]
    t = d["cut"][m]
    y = d["pay"][m]
    q = p["mid"][m]
    tests = intervals(
        year, t, (q - y) ** 2, {k: (p[k][m] - y) ** 2 for k in ("blend", "revision", "regression")}
    )
    scores = {k: binary(a[m], y) for k, a in p.items()}
    orders = {}
    later = mid(d["bars"][:, -1])
    asks = d["bars"][:, j]
    for k, v in p.items():
        if k == "mid":
            continue
        take, side, _ = intents(v, asks, m)
        orders[k] = {
            str(h): report(
                take, side, d["event"], d["cut"], asks, d["bars"][:, j + h], d["pay"], later
            )
            for h in (1, 3, 5)
        }
    return dict(n=len(t), tests=tests, scores=scores, orders=orders)


def run():
    d = panel()
    results = {}
    for lead in (14, 12, 10):
        j = int(np.flatnonzero(archive.OFFSETS == 30 - lead)[0])
        p, m = decision(d, j)
        after = d["bars"].copy()
        after[:, j + 1 :] = np.nan
        fake, valid = decision(dict(d, bars=after), j)
        np.testing.assert_array_equal(valid, m)
        for k, v in p.items():
            np.testing.assert_array_equal(v, fake[k])
        asks = d["bars"][:, j]
        masks = dict(
            primary=m,
            tight=m & (width(asks) <= 0.010000001),
            news=m & d["changed"],
            prior=m & (d["year"] == 2026),
            partial=m & (d["year"] == 2027),
        )
        r = results[str(lead)] = {k: score(d, j, p, a) for k, a in masks.items()}
        r["bars"] = int(np.isfinite(asks).all(1).sum())
        print(lead, r["primary"]["n"], r["primary"]["tests"])
    write(
        ROOT / "market.json",
        dict(
            plan=checksum(HERE / "followup.md"),
            games=checksum(HERE / "games.json"),
            panel=checksum(archive.ROOT / "pair.npz"),
            n=len(d["pay"]),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
