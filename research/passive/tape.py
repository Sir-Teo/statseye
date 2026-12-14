"""Validate the exchange tape and match it to the W7 one-minute series."""

import json
from datetime import datetime
from decimal import Decimal

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import HERE as W7
from research.flow.archive import OFFSETS, SEEN, VOL
from research.flow.archive import ROOT as P7
from research.impact.latency import predict
from research.impact.movement import panel
from research.tight.analysis import fresh_cent

from .archive import HERE, ROOT, Cache, save, trades

SECOND = 1_000_000
DOLLAR = 10_000
CONTRACT = 100


def fixed(value, unit):
    x = Decimal(value) * unit
    require(x.is_finite() and x == int(x), "invalid fixed point")
    return int(x)


def decode(rows, ticker, cut):
    """Integer microseconds, ten-thousandths of a dollar, hundredths of a contract."""
    records = []
    ids = set()
    blocks = 0
    for row in rows:
        require(
            row["ticker"] == ticker and row["trade_id"] and row["trade_id"] not in ids,
            "trade identity",
        )
        ids.add(row["trade_id"])
        t = datetime.fromisoformat(row["created_time"])
        require(t.utcoffset() is not None, "unqualified trade time")
        dt = round(t.timestamp() * SECOND) - cut * SECOND
        require(0 <= dt <= 1500 * SECOND, "trade outside request")
        if row["is_block_trade"]:
            blocks += 1
            continue
        if dt == 1500 * SECOND:
            continue
        side = row["taker_outcome_side"]
        require(
            side in ("yes", "no")
            and row.get("taker_side", side) == side
            and row["taker_book_side"] == ("bid" if side == "yes" else "ask"),
            "aggressor",
        )
        price = fixed(row["yes_price_dollars"], DOLLAR)
        q = fixed(row["count_fp"], CONTRACT)
        require(
            q > 0
            and 0 < price < DOLLAR
            and fixed(row["no_price_dollars"], DOLLAR) + price == DOLLAR,
            "trade terms",
        )
        records.append((dt, price, q, int(side == "no")))
    a = np.array(sorted(records), dtype=np.int64).reshape(-1, 4)
    return a, blocks


def reconcile(a, bar):
    volume = np.zeros(25, dtype=np.int64)
    np.add.at(volume, a[:, 0] // (60 * SECOND), a[:, 2])
    seen = (bar[:, SEEN] == 1) & np.isfinite(bar[:, VOL])
    residual = volume - np.rint(np.where(seen, bar[:, VOL], 0) * CONTRACT).astype(np.int64)
    return seen, residual


def frozen():
    d, use, news, full, change, *_ = panel()
    valid, p, _ = predict(d, 0, full, change, news)
    tight = use & fresh_cent(*d["lead"][:, 2, 1:].T)
    require(
        (valid[tight]).all() and tight.sum() == 1393 and (news & tight).sum() == 420, "eligibility"
    )
    q = d["lead"][:, 2, 0]
    pred = p["full"]
    require((np.abs(pred[tight] - q[tight]) > 1e-9).all(), "no direction")
    pin = json.loads((HERE.parent / "impact/movement.json").read_text())
    for name, m in (("tight", tight), ("news", tight & news)):
        later = d["lead"][m, 3, 0]
        expected = pin["reports"][name]["scores"]["full"]
        require(
            np.isfinite(later).all()
            and abs(np.mean((later - pred[m]) ** 2) - expected["mse"]) < 1e-14,
            "movement replay",
        )
    return dict(
        **{k: v[tight] for k, v in d.items()},
        news=news[tight],
        forecast=pred[tight],
        side=(pred < q)[tight].astype(int),
    )


def bars(d):
    pin = json.loads((W7 / "archive.json").read_text())["panel"]
    require(checksum(P7 / "pair.npz") == pin, "bar drift")
    with np.load(P7 / "pair.npz") as f:
        lookup = {event: i for i, event in enumerate(f["event"])}
        ix = np.array([lookup[k] for k in d["event"]])
        require(
            all(np.array_equal(d[k], f[k][ix]) for k in ("cut", "ticker", "event", "year")),
            "wrong bar",
        )
        b = f["bars"][ix, 0][:, OFFSETS > 0]
    require(
        b.shape[1] == 25
        and np.allclose(b[:, :5, :2], d["prices"], equal_nan=True, atol=1e-12, rtol=0),
        "execution clock",
    )
    return b, pin


def build():
    archive = json.loads((ROOT / "archive.json").read_text())
    require(
        checksum(HERE / "plan.md") == archive["plan"]
        and checksum(ROOT / "sources.json") == archive["sources"],
        "trade drift",
    )
    cache = Cache()
    boundary = datetime.fromisoformat(
        cache.get("historical/cutoff")["trades_created_ts"]
    ).timestamp()
    require(boundary == archive["boundary"], "API vintage")
    d = frozen()
    b, pin = bars(d)
    tape = []
    blocks = 0
    seen = []
    diff = []
    for k, t, bar in zip(d["ticker"], d["cut"], b, strict=True):
        a, count = decode(trades(cache, str(k), int(t), boundary), k, int(t))
        blocks += count
        tape.append(a)
        observed, residual = reconcile(a, bar)
        seen.append(observed)
        diff.append(residual)
    require(cache.hashes == json.loads((ROOT / "sources.json").read_text()), "page hash mismatch")
    lengths = np.array([len(a) for a in tape])
    offsets = np.r_[0, np.cumsum(lengths)]
    seen = np.stack(seen)
    diff = np.stack(diff)
    file = ROOT / "tape.npz"
    trades_all = np.concatenate(tape)
    np.savez(file, **d, offsets=offsets, tape=trades_all, observed=seen, residual=diff, bars=b)
    by_year = {}
    for year in np.unique(d["year"]):
        m = d["year"] == year
        by_year[str(year)] = dict(
            games=int(m.sum()),
            trades=int(lengths[m].sum()),
            empty=int((lengths[m] == 0).sum()),
            absent_bars=int((~seen[m]).sum()),
            minutes=int(seen[m].size),
            discrepancies=int((diff[m] != 0).sum()),
            discrepant_games=int(np.any(diff[m] != 0, axis=1).sum()),
            absolute_contracts=float(np.abs(diff[m]).sum() / CONTRACT),
        )
    result = dict(
        file=checksum(file),
        archive=checksum(ROOT / "archive.json"),
        bars=pin,
        years=by_year,
        blocks=blocks,
        trades=len(trades_all),
        contracts=float(trades_all[:, 2].sum() / CONTRACT),
    )
    save("tape", result)
    print(result, flush=True)


if __name__ == "__main__":
    build()
