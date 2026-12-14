"""W420–425. Do narrow prices incorporate the model discrepancy?"""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.walkforward.clock import monday
from statseye.residual import residual_replay

from .model import neighbors, read
from .panel import HERE, OUTCOMES, ROOT, groups, load, market, previous, target
from .score import compare

PLAN = "5edcbde99d9d7dd058b812acdbe8ca76ddea73adc1cf243e554f5b7536408a3f"
PAIRS = [("role", k) for k in ("zero", "quotes", "half", "prior")] + [
    ("solo", "zero"),
    ("quotes", "zero"),
]
TARGETS = dict(retained=5, volume=5, one=1, three=3, midpoint=5, spread=5, net=5)


def context(d):
    bars = d["bars"]
    p = d["market"]

    def move(j):
        prev = (1 + bars[:, j, 0] - bars[:, j, 1]) / 2
        return np.nan_to_num(p - prev), np.isfinite(prev)

    short, valid = move(2)
    lag, _ = move(0)
    z = neighbors(d, short, valid, np.zeros(len(p)))
    # Interpolation and mean movement on other thresholds of this statistic.
    a = np.column_stack((short, lag, z[:, 4], z[:, 7])).clip(-0.05, 0.05)
    return np.column_stack((p - 0.5, (p - 0.5) ** 3, a))


def features(d, quote):
    def gap(name):
        return (d[name] - d["market"]).clip(-0.1, 0.1)

    result = dict(quotes=quote, solo=gap("role")[:, None])
    for k in ("role", "prior", "half"):
        result[k] = np.column_stack((quote, gap(k)))
    return result


def labels(d):
    later = target(d, 5)
    y = {k: later[k] for k in OUTCOMES}
    for name, h in TARGETS.items():
        if name not in y:
            t = target(d, h)
            keep = t["tight"]
            if name == "volume":
                keep = keep & t["active"]
            y[name] = np.where(keep, t["midpoint"], 0)
    return y


def forecast(x, t, ready, y, p):
    out = np.zeros(len(t))
    for b in residual_replay(
        x, t, ready, np.zeros(len(t)), y.clip(-0.05, 0.05), penalty=1, max_change=0.01
    ):
        out[b.indices] = b.forecast
    return np.clip(out, -p, 1 - p)


def evaluate(d, inputs, y, h):
    t = d["cut"]
    p = d["market"]
    ready = t + 60 * (h + 1)
    recent = d["recent"]
    pivot = int(np.median(t[recent]))
    early = t <= pivot
    shock = np.where(ready > pivot, np.where(y <= 0, 0.05, -0.05), y)
    out = {mode: dict(zero=np.zeros(len(t))) for mode in ("normal", "cold", "delay")}
    for k, x in inputs.items():
        a = forecast(x, t, ready, y, p)
        alt = forecast(x, t, ready, shock, p)
        np.testing.assert_array_equal(alt[early], a[early])
        require((a[~early] != alt[~early]).any(), "inactive perturbation")
        cold = a.copy()
        cold[recent] = forecast(x[recent], t[recent], ready[recent], y[recent], p[recent])
        out["normal"][k] = a
        out["delay"][k] = forecast(x, t, ready + 172800, y, p)
        out["cold"][k] = cold
    return out


def decomposition(d):
    y = target(d, 5)["midpoint"]
    pred = read(d, 5)["normal"]
    later = d["bars"][:, 8]
    width = later[:, :2].sum(1) - 1
    masks = groups(d)
    seen = target(d, 5)["observed"]
    gains = {k: y**2 - (y - v[:, 0]) ** 2 for k, v in pred.items()}

    def report(ix):
        n = ix.sum()
        if not n:
            return dict(n=0)
        return dict(
            n=int(n),
            base=(y[ix] ** 2).mean(),
            moved=int((y[ix] != 0).sum()),
            gains={k: v[ix].sum() for k, v in gains.items()},
            width=np.mean(width[ix & seen]) if (ix & seen).any() else None,
        )

    tests = dict(
        tight=seen & (width <= 0.010000001),
        moderate=seen & (width > 0.010000001) & (width <= 0.050000001),
        wide=seen & (width > 0.050000001),
        missing=~seen,
    )
    np.testing.assert_array_equal(sum(x.astype(int) for x in tests.values()), np.ones(len(y)))
    week = monday(d["cut"])
    out = {}
    for key, use in (("recent", d["recent"]), ("earlier", ~d["recent"])):
        select = use & masks["tight"]
        years = np.unique(week[select])
        out[key] = dict(
            all=report(select),
            leave_third=report(select & (week != years[2])),
            weeks=[report(select & (week == t)) for t in years],
            stats={s: report(select & (d["stat"] == s)) for s in np.unique(d["stat"][select])},
            endpoints={
                k: report(select & v)
                | dict(
                    active=report(select & v & (later[:, 4] >= 1)),
                    inactive=report(select & v & (later[:, 4] < 1)),
                )
                for k, v in tests.items()
            },
        )
    return out


def details(d, mask, truth, preds):
    n = int(mask.sum())
    if not n:
        return dict(n=0)
    delta = preds["role"]
    side = (delta < 0).astype(int)
    held = np.where(side, 1 - d["paid"], d["paid"])
    price = d["bars"][np.arange(len(delta)), 3, side]
    charged = price + fee(price)
    net = held - charged
    consider = mask & (delta != 0)
    signed = np.sign(delta[mask]) * truth[mask]
    picked, _, _ = intents(delta + d["market"], d["bars"][:, 3, :2], mask)
    return dict(
        n=n,
        participant_games=len(set(d["participant"][mask])),
        games=len(set(d["event"][mask])),
        correct=int((signed > 0).sum()),
        wrong=int((signed < 0).sum()),
        moved=int(np.count_nonzero(truth[mask])),
        signed_move_cents=100 * signed.mean(),
        mean_size_cents=100 * abs(delta[mask]).mean(),
        max_size_cents=100 * abs(delta[mask]).max(),
        signals=int(picked.sum()),
        direction_count=int(consider.sum()),
        signed_payout_cents=100 * ((d["paid"] - d["market"]) * np.sign(delta))[mask].mean(),
        immediate_net_cents=100 * net[consider].mean() if consider.any() else None,
        payout_brier=(
            ((d["paid"] - d["market"] - delta) ** 2 - (d["paid"] - d["market"]) ** 2)[mask]
        ).mean(),
        mse={k: ((truth[mask] - v[mask]) ** 2).mean() for k, v in preds.items()},
    )


def assess(d, masks, y, est, h):
    values = {mode: {k: (y - p) ** 2 for k, p in pred.items()} for mode, pred in est.items()}
    recent = d["recent"]
    weeks = monday(d["cut"])
    tests = compare(d, recent, values, PAIRS, len(PAIRS))
    all_checks = compare(d, recent, values, PAIRS, len(PAIRS) * len(TARGETS))
    keep = recent & (weeks != np.unique(weeks[recent])[2])
    for a, b in PAIRS:
        k = a + "_vs_" + b
        r = tests[k]
        delta = (values["normal"][a] - values["normal"][b])[keep]
        r["leave_third"] = delta.mean()
        r["passed"] = bool(r["passed"] and delta.mean() < 0)
        r["strict"] = {g: all_checks[k][g] for g in ("game", "week")}
        r["strict"]["passed"] = bool(all_checks[k]["passed"] and delta.mean() < 0)
    out = {"tests": tests}
    for key, m in (("earlier", ~recent), ("recent", recent)):
        out[key] = {
            label: details(d, m & ix, y, est["normal"])
            for label, ix in (masks | dict(retains=target(d, h)["tight"])).items()
            if label != "book"
        }
    return out


def run():
    require(checksum(HERE / "retained.md") == PLAN, "design changed")
    raw = load()
    dec = decomposition(raw)
    base = groups(raw)
    use = base["tight"]
    quote = context(raw)[use]
    bars = raw["bars"].copy()
    bars[:, 4:] = np.nan
    np.testing.assert_array_equal(quote, context(dict(raw, bars=bars))[use])
    masks = {k: v[use] for k, v in base.items()}
    d = {k: v[use] for k, v in raw.items()}
    prior = []
    for read_panel, recent in ((previous.historical, False), (market.attach, True)):
        source, _ = read_panel()
        ix = market.pools(source)["tight"]
        np.testing.assert_array_equal(d["ticker"][d["recent"] == recent], source["ticker"][ix])
        prior.append(source["prior"][ix])
    d["prior"] = np.concatenate(prior)
    inputs = features(d, quote)
    truth = labels(d)
    results = {}
    cache = {}
    for name, h in TARGETS.items():
        y = truth[name]
        z = evaluate(d, inputs, y, h)
        cache[name] = z["normal"]["role"]
        r = results[name] = assess(d, masks, y, z, h)
        print(
            name,
            {k: round(float(v) * 1e6, 4) for k, v in r["recent"]["tight"]["mse"].items()},
            [k for k, t in r["tests"].items() if t["passed"]],
            flush=True,
        )
    path = ROOT / "retained.npz"
    np.savez_compressed(path, ticker=d["ticker"], **cache)
    write(
        ROOT / "retained.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "model.json"),
            file=checksum(path),
            decomposition=dec,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
