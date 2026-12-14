"""W125–127. Challenge sports forecasts with unconditional trend and activity controls."""

import numpy as np

from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.combinations.source import write
from research.flow.features import activity, mid
from research.linked.data import subset
from research.linked.ladder import features
from research.linked.movement import interact
from research.signals.increment import novel, predict
from research.signals.payout import paired
from research.signals.replay import score
from research.signals.transfer import design

from .hurdle import forecasts
from .source import HERE, ROOT, panel

TREND = (("sports", "mean"), ("offset", "price"), ("augmented", "sports"), ("augmented", "offset"))
ACTIVITY = (("activity", "curve"), ("full", "activity"), ("full", "augmented"))
FINAL = (("full", "carry"), ("full", "activity"), ("full", "sports"))


def trades(bars):
    require(bars.ndim == 3 and bars.shape[1:] == (5, 5), "expected five minutes")
    _, size, signed = np.moveaxis(activity(bars), -1, 0)
    turnover = 0.5 * signed.sum(1) / np.maximum(1e-12, size.sum(1))
    vol = np.log1p(np.nansum(bars[:, :, 3], axis=1)) / 5
    seen = bars[:, :, 4].mean(1)
    change = abs(np.diff(mid(bars), axis=1))
    wiggle = 10 * np.nansum(change, axis=1) / np.maximum(1, np.isfinite(change).sum(1))
    return np.column_stack((turnover, vol, seen, wiggle))


def models(d):
    x = design(d)
    a = build(True)
    q, _, i, j = features(a, 10, a["cut"])
    np.testing.assert_array_equal(q["midpoint"], d["midpoint"])
    s = d["stat"]
    bias = interact(s, np.ones(len(s)))
    extra = interact(s, d["sports"] - d["midpoint"])
    flow = trades(a["bars"][i, j, 6:11])
    activity = interact(s, *flow.T, *(flow * (0.5 - d["midpoint"])[:, None]).T)
    curve = np.column_stack((bias, x["ladder"]))
    return dict(
        price=x["price"],
        sports=x["sports"],
        offset=np.column_stack((bias, x["price"])),
        augmented=np.column_stack((bias, x["sports"])),
        curve=curve,
        activity=np.column_stack((curve, activity)),
        full=np.column_stack((curve, activity, extra)),
    )


def fit(d, x, y, ready):
    q = d["midpoint"]
    ref = dict(
        carry=q, mean=predict(np.ones((len(q), 1)) / np.sqrt(10), d["cut"], ready, q, y, (0, 1))
    )
    return dict(ref, **{k: predict(a, d["cut"], ready, q, y, (0, 1)) for k, a in x.items()})


def evaluate(d, y, p, use, pairs, family):
    ix = use & np.isfinite(y)
    _, event = np.unique(d["event"][ix], return_inverse=True)
    loss = {k: (v[ix] - y[ix]) ** 2 for k, v in p.items()}
    return dict(
        exact=score(p, y, use),
        scores=paired(d["date"][ix], loss, pairs, family),
        equal_game={
            k: float((np.bincount(event, weights=v) / np.bincount(event)).mean())
            for k, v in loss.items()
        },
        stats={k: score(p, y, use & (d["stat"] == k)) for k in sorted(set(d["stat"]))},
        flat=score(p, np.where(np.isfinite(y), y, d["midpoint"]), use),
    )


def run():
    d = panel()
    y = mid(d["future"][:, 4])
    x = models(d)
    ready = np.where(np.isfinite(y), d["cut"] + 360, np.inf)
    p = fit(d, x, y, ready)
    for k, v in forecasts(d).items():
        if k in p:
            np.testing.assert_allclose(v, p[k], atol=1e-12, rtol=0)
    delay = fit(d, x, y, ready + 48 * 3600)
    days = sorted(set(d["date"]))
    recent = d["date"] > days[len(days) // 2]
    frozen = fit(d, x, y, np.where(recent, np.inf, ready))
    stress = fit(d, x, np.where(recent, 1 - y, y), ready)
    require(
        all(
            np.array_equal(v[~recent], stress[k][~recent]) and (v != stress[k]).any()
            for k, v in p.items()
            if k != "carry"
        ),
        "corrupt label mutation",
    )
    fresh = novel(d)
    outside = fit(subset(d, fresh), subset(x, fresh), y[fresh], ready[fresh])
    result = {}
    for label, m in (("all", np.ones(len(y), bool)), ("outside", d["outside"])):
        result[label] = dict(
            trend=evaluate(d, y, p, m, TREND, 8),
            activity=evaluate(d, y, p, m, ACTIVITY, 6),
            payout=evaluate(d, d["paid"], p, m, FINAL, 6),
            frozen=evaluate(d, y, frozen, m & recent, FINAL, 6),
            delayed=score(delay, y, m),
        )
        print(
            label,
            result[label]["trend"]["exact"],
            result[label]["trend"]["scores"],
            result[label]["activity"]["scores"],
            flush=True,
        )
    result["novel"] = score(outside, y[fresh], np.ones(int(fresh.sum()), bool))
    file = ROOT / "drift.npz"
    np.savez_compressed(file, ticker=d["ticker"], **p)
    write(
        ROOT / "drift.json",
        dict(
            plan=checksum(HERE / "drift.md"),
            hurdle=checksum(HERE / "hurdle.json"),
            file=checksum(file),
            results=result,
        ),
    )


if __name__ == "__main__":
    run()
