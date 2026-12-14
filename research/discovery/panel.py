"""W410–412. Aligned simultaneous observations and pre-decision features."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import market
from research.replication import market as previous
from research.workload.calendar import sample
from statseye.discovery import quote_change

HERE = Path(__file__).parent
ROOT = Path(".data/discovery")
PLAN = "adf298e99083f2f25e90bc54a08c05ee111910b939ae534c44ab92a9b7b962c6"
DELAYS = (1, 3, 5)
STATS = ("pts", "reb", "ast", "fg3m", "pra")
OUTCOMES = ("midpoint", "spread", "net")
MODELS = ("own", "ladder", "half", "role")


def panel(key):
    recent = key == "recent"
    d, bars = market.attach() if recent else previous.historical()
    players, _ = sample(key)
    keep = market.pools(d)["book"]
    comparable = np.ones(len(keep), bool)
    if recent:
        other, _ = previous.development()
        comparable = np.isin(d["ticker"], other["ticker"])
        require(int((market.pools(d)["tight"] & comparable).sum()) == 3978, "W357 universe")
    columns = (
        "event",
        "ticker",
        "cut",
        "first",
        "after",
        "stat",
        "participant",
        "pid",
        "strike",
        "paid",
        "actual",
        "role",
        "half",
        "market",
        "width",
    )
    q = {k: d[k][keep] for k in columns}
    ids = q["participant"]
    for k in ("event", "pid"):
        np.testing.assert_array_equal(q[k], players[k][ids])
    q["seen"] = np.array([players[k][j] for k, j in zip(q["stat"], ids, strict=True)])
    q.update(recent=np.full(len(ids), recent), comparable=comparable[keep], bars=bars[keep])
    return q


def target(d, h):
    end = d["bars"][:, 3 + h, :2].copy()
    end[d["cut"] + 60 * h >= d["after"]] = np.nan
    move = quote_change(d["bars"][:, 3, :2], end)
    q = d["market"]
    where = move.observed
    np.testing.assert_allclose(
        (1 + end[where, 0] - end[where, 1]) / 2, q[where] + move.midpoint[where], atol=1e-12, rtol=0
    )
    require(
        (
            (abs(move.net) <= abs(move.spread) + 1e-9)
            & (abs(move.spread) <= abs(move.midpoint) + 1e-9)
        ).all(),
        "invalid movement",
    )
    return dict(
        **{k: getattr(move, k) for k in OUTCOMES},
        observed=where,
        tight=where & (end.sum(1) <= 1.010000001),
        active=where & (d["bars"][:, 3 + h, 4] >= 1),
    )


def groups(d):
    p = d["market"]
    tight = d["width"] <= 0.010000001
    return dict(
        book=np.ones(len(p), bool),
        tight=tight,
        central=tight & (d["strike"] > d["seen"]) & (p >= 0.25 - 1e-9) & (p <= 0.75 + 1e-9),
        comparable=tight & d["comparable"],
        traded=tight & (d["bars"][:, 3, 4] >= 1),
        quiet=tight & (d["bars"][:, 3, 4] < 1),
        player=market.choose(d, tight, abs(p - 0.5), player=True),
    )


def build():
    require(checksum(HERE / "plan.md") == PLAN, "plan changed")
    ROOT.mkdir(parents=True, exist_ok=True)
    both = [panel(k) for k in ("earlier", "recent")]
    # Player IDs are local to each panel. Re-index the immutable game-player keys.
    d = {k: np.concatenate([v[k] for v in both]) for k in both[0]}
    _, d["participant"] = np.unique(
        np.column_stack((d["event"], d["pid"])), axis=0, return_inverse=True
    )
    require(
        len(set(d["ticker"])) == len(d["cut"])
        and d["cut"][~d["recent"]].max() + 172800 < d["cut"][d["recent"]].min(),
        "key drift",
    )
    report = {}
    for key, mask in (("earlier", ~d["recent"]), ("recent", d["recent"])):
        out = {}
        for name, g in groups(d).items():
            keep = mask & g
            row = dict(
                n=int(keep.sum()),
                games=len(set(d["event"][keep])),
                people=len(set(d["participant"][keep])),
            )
            for h in DELAYS:
                r = target(d, h)
                row[str(h)] = {k: int(np.count_nonzero(v[keep])) for k, v in r.items()}
            out[name] = row
        report[key] = out
        print(key, out["tight"], flush=True)
    path = ROOT / "panel.npz"
    np.savez_compressed(path, **d)
    write(ROOT / "panel.json", dict(plan=PLAN, file=checksum(path), sources=pins(), panels=report))


def pins():
    return [
        checksum(x)
        for x in (
            previous.HERE / "historical.json",
            previous.HERE / "development.json",
            market.HERE / "market.json",
            market.HERE / "plays.json",
        )
    ]


def load():
    ref = json.loads((HERE / "panel.json").read_text())
    path = ROOT / "panel.npz"
    require(
        ref["sources"] == pins()
        and ref["plan"] == checksum(HERE / "plan.md") == PLAN
        and checksum(path) == ref["file"],
        "source changed",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    build()
