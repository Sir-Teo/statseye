"""W113–114. Conditional contributions beyond known controls."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.fixtures.tennis import blocks, describe
from research.flow.features import mid
from research.linked.data import subset
from research.linked.replication import select
from research.trust.transfer import load as raw
from statseye.residual import residual_replay

from .archive import HERE, ROOT
from .challenge import fill, soccer
from .cross import apply, lean
from .payout import paired
from .reference import provider
from .replay import score
from .transfer import design, load


def predict(x, t, r, p, y, bounds=None):
    out = np.full(len(t), np.nan)
    for b in residual_replay(x, t, r, p, y, max_change=0.08, bounds=bounds):
        out[b.indices] = b.forecast
    require(np.isfinite(out).all(), "incomplete forecast")
    return out


def league():
    d = raw()
    d["provider"] = provider(d)
    full = soccer(d)
    v = subset(full, full["year"] >= 2024)
    p = v["provider"]
    x = (lean(v["rating"]) - lean(v["market"]))[:, None]
    t = v["cut"]

    def forecast(days):
        pred = predict(x, t, t + days * 86400, lean(p), lean(v["close"]))
        return apply(p, pred - lean(p))

    q = forecast(7)
    delay = forecast(28)
    out = {}
    for year in range(2024, 2028):
        mask = v["year"] == year
        g, w = blocks(t[mask])
        summary = {}
        for key in ("close", "target"):
            y = v[key][mask]
            loss = {
                k: 0.5 * ((m[mask] - y) ** 2).sum(1)
                for k, m in dict(base=p, sports=q, delay=delay).items()
            }
            summary[key] = dict(
                base=float(loss["base"].mean()),
                delta=describe(loss["sports"] - loss["base"], g, w, 8),
                delayed_delta=float((loss["delay"] - loss["base"]).mean()),
            )
        summary["simulation"] = {
            str(s): describe(fill(q[mask], v["B365"][mask], v["y"][mask], 0.02 * s), g, w, 8)
            for s in (0, 1)
        }
        out[str(year)] = summary
        print(year, summary["close"], flush=True)
    return out


def novel(d):
    labels = list(zip(d["event"], d["pid"], strict=True))
    old = {label for label, exclude in zip(labels, d["outside"], strict=True) if not exclude}
    return np.array([key not in old for key in labels])


def basketball(d, x):
    y = mid(d["future"][:, 4])
    t = d["cut"]
    p = d["midpoint"]
    dates = sorted(set(d["date"]))
    recent = d["date"] > dates[len(dates) // 2]
    pivot = t[~recent].max() + 360
    require(pivot < t[recent].min(), "overlapping dates")
    one = np.zeros(len(t), bool)
    one[select(d)] = True
    out = {}
    for k, m, ready in (
        ("rolling", np.ones(len(t), bool), np.isfinite(y)),
        ("frozen", recent, np.isfinite(y) & ~recent),
    ):
        preds = dict(carry=p)
        for name in ("price", "sports"):
            preds[name] = predict(x[name], t, np.where(ready, t + 360, np.inf), p, y, (0, 1))
        loss = {a: (v[m] - y[m]) ** 2 for a, v in preds.items()}
        stats = paired(d["date"][m], loss, [("sports", "price"), ("sports", "carry")], 4)
        out[k] = dict(
            n=int(m.sum()),
            games=len(set(d["event"][m])),
            start=str(min(d["date"][m])),
            scores=stats,
            exact=score(preds, y, m),
            central=score(preds, y, m & one),
        )
    return out


def run():
    d = load()
    x = design(d)
    use = novel(d)
    nba = basketball(subset(d, use), subset(x, use))
    print(nba, flush=True)
    write(
        ROOT / "increment.json",
        dict(
            source=checksum(HERE / "reference.json"),
            panel=checksum(HERE / "transfer.json"),
            plan=checksum(HERE / "increment.md"),
            novel=nba,
            all=basketball(d, x),
            soccer=league(),
        ),
    )


if __name__ == "__main__":
    run()
