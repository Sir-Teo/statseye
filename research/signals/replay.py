"""W99–100. Paired release-aware price and payout predictions."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.flow.features import mid
from research.linked.corrections import adjust

from .archive import HERE, ROOT
from .panel import features, load
from .payout import paired

PAIRS = (
    ("control", "midpoint"),
    ("flow", "midpoint"),
    ("linked", "midpoint"),
    ("flow", "control"),
    ("linked", "flow"),
)


def score(pred, y, mask):
    use = mask & np.isfinite(y)
    return dict(
        n=int(use.sum()),
        missing=int((mask & ~use).sum()),
        mse={k: float(np.mean((y[use] - v[use]) ** 2)) for k, v in pred.items()}
        if use.any()
        else {},
    )


def issue(q, x, payout):
    p = q["midpoint"]
    y = q["paid"] if payout else mid(q["future"][:, 4])
    t = q["cut"]
    ready = q["ready"] if payout else np.where(np.isfinite(y), t + 360, np.inf)
    pivot = np.median(t)
    early = t <= pivot
    corrupted = np.where(ready > pivot, 1 - y, y)
    pred = dict(midpoint=p)
    delay = {}
    audit = {}
    for name, v in x.items():
        pred[name] = adjust(v, t, ready, p, y, floor=0)
        delay[name] = adjust(v, t, ready + 48 * 3600, p, y, floor=0)
        alt = adjust(v, t, ready, p, corrupted, floor=0)
        require(
            np.array_equal(pred[name][early], alt[early]) and (pred[name] != alt).any(),
            "release mutation",
        )
        audit[name] = int((pred[name] != alt).sum())
    main = q["tight"] & ~q["later"]
    loss = {k: (v[main] - y[main]) ** 2 for k, v in pred.items()}
    checks = paired(q["date"][main], loss, PAIRS, 10)
    report = dict(
        scores=checks,
        main=score(pred, y, main),
        all_widths=score(pred, y, ~q["later"]),
        later=score(pred, y, q["tight"] & q["later"]),
        delayed=score(delay, y, main),
        complete_combo=score(pred, y, main & (q["scored"] > 0)),
        audit=dict(
            unchanged=int(early.sum()),
            pending=int((early & (ready > pivot) & np.isfinite(y)).sum()),
            changed=audit,
        ),
    )
    if not payout:
        report["flat_missing"] = score(pred, np.where(np.isfinite(y), y, p), main)
    return pred, report


def run():
    d = load()
    stats = {}
    arrays = {}
    for lag in (0, 1):
        q, x = features(d, lag)
        payout, settle = issue(q, x, True)
        movement, move = issue(q, x, False)
        stats[str(lag)] = dict(n=len(q["cut"]), payout=settle, movement=move)
        for k in ("ticker", "cut", "midpoint"):
            arrays[f"{lag}_{k}"] = q[k]
        for task, values in (("move", movement), ("settle", payout)):
            for k in x:
                arrays[f"{lag}_{task}_{k}"] = values[k]
        print(lag, settle["main"], move["main"], flush=True)
    path = ROOT / "replay.npz"
    np.savez_compressed(path, **arrays)
    write(
        ROOT / "replay.json",
        dict(
            stats=stats,
            file=checksum(path),
            panel=checksum(HERE / "panel.json"),
            plan=checksum(HERE / "plan.md"),
        ),
    )


if __name__ == "__main__":
    run()
