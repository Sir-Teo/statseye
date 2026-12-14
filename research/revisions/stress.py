"""Game and week resampling with joint adjustment over the timing search."""

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import DELAYS, UNITS
from research.edge.execution import fee, intents
from research.walkforward.clock import monday

from .models import eligible, first, fixed, load, pos
from .select import HERE, save


def earliest(d, ix, active, edge):
    chosen = np.zeros(len(ix), bool)
    seen = set()
    for j in sorted(
        np.flatnonzero(active), key=lambda j: (d["ts"][ix[j]], -edge[j], d["ticker"][ix[j]])
    ):
        event = d["event"][ix[j]]
        if event not in seen:
            chosen[j] = True
            seen.add(event)
    return chosen


def summarize(net, groups):
    total = np.bincount(groups, weights=net)
    return dict(net=float(net.sum()), without_best=float(net.sum() - total.max()))


def compute(d, mask):
    _, start, group = np.unique(d["event"][mask], return_index=True, return_inverse=True)
    year = d["year"][mask][start]
    week = monday(d["ready"][mask][start] - 43200)
    require(np.array_equal(week[group], monday(d["ready"][mask] - 43200)), "game split")
    keys = []
    matrix = []
    extras = {}
    for delay in range(6):
        use = first(d["ticker"], d["ts"], mask & eligible(d, delay))
        ix = np.flatnonzero(use)
        g = group[use[mask]]
        q = d["mid"][:, pos(delay)]
        asks = d["asks"][ix, pos(delay)]
        target = np.where(eligible(d, 10)[ix], d["mid"][ix, pos(10)], np.nan)
        for model, p in fixed(d, q).items():
            if model == "midpoint":
                continue
            for unit in UNITS:
                active, side, edge = intents(p[ix], asks, np.ones(len(ix), bool), unit=unit)
                limit = asks[np.arange(len(ix)), side]
                payout = np.where(side, 1 - d["paid"][ix], d["paid"][ix])
                at_limit = payout - limit - fee(limit, unit=unit)
                one = earliest(d, ix, active, edge)
                common = active.copy()
                key = f"{delay}/{model}/{unit}"
                for minute in DELAYS:
                    tag = f"{key}/{minute}"
                    j = pos(delay + minute)
                    px = d["bars"][ix, j, side]
                    ok = active & np.isfinite(px) & (px <= limit + 1e-9)
                    common &= ok
                    cost = px + fee(px, unit=unit)
                    net = np.where(ok, payout - cost, 0)
                    matrix.append(np.bincount(g, weights=net, minlength=len(year)))
                    keys.append(tag)
                    if delay == 2 and model == "full":
                        alt = d["asks"][ix, j, side]
                        carried = active & np.isfinite(alt) & (alt <= limit + 1e-9)
                        carry_net = np.where(carried, payout - alt - fee(alt, unit=unit), 0)
                        tight = ok & eligible(d, 2, 0.01)[ix]
                        mark = np.where(ok, np.where(side, 1 - target, target) - cost, 0)
                        extras[tag] = dict(
                            signals=int(active.sum()),
                            matched=int(ok.sum()),
                            limit=summarize(np.where(ok, at_limit, 0), g),
                            carry=summarize(carry_net, g),
                            carry_n=int(carried.sum()),
                            one=summarize(np.where(one, net, 0), g),
                            one_n=int((one & ok).sum()),
                            tight=summarize(np.where(tight, net, 0), g),
                            tight_n=int(tight.sum()),
                            mark=float(np.nansum(mark)),
                            marks=int((ok & np.isfinite(mark)).sum()),
                        )
                if delay == 2 and model == "full":
                    extras[key + "/intersection"] = dict(
                        n=int(common.sum()), **summarize(np.where(common, at_limit, 0), g)
                    )
    return keys, np.column_stack(matrix), year, week, extras


def bootstrap(values, year, labels, draws=10000):
    rng = np.random.default_rng(20261213)
    point = values.mean(axis=0)
    sample = np.zeros((draws, values.shape[1]))
    counts = np.zeros(draws)
    for s in np.unique(year):
        rows = year == s
        _, group = np.unique(labels[rows], return_inverse=True)
        n = np.bincount(group)
        total = np.zeros((len(n), values.shape[1]))
        np.add.at(total, group, values[rows])
        w = rng.multinomial(len(n), np.full(len(n), 1 / len(n)), size=draws)
        sample += w @ total
        counts += w @ n
    sample /= counts[:, None]
    sd = sample.std(axis=0)
    variable = sd > 1e-12
    interval = np.quantile(sample, [0.025, 0.975], axis=0).T
    z = np.abs((sample[:, variable] - point[variable]) / sd[variable])
    crit = float(np.quantile(z.max(axis=1), 0.95)) if variable.any() else 0.0
    return [
        dict(
            mean=float(v),
            interval=interval[i].tolist(),
            simultaneous=[float(v - crit * sd[i]), float(v + crit * sd[i])],
        )
        if variable[i]
        else None
        for i, v in enumerate(point)
    ]


def run():
    d = load()
    keys, matrix, year, week, extra = compute(d, d["common"])
    require(len(keys) == 108 and np.isfinite(matrix).all(), "incomplete timing grid")
    game = bootstrap(matrix, year, np.arange(len(year)))
    block = bootstrap(matrix, year, week)
    rows = {}
    for j, k in enumerate(keys):
        value = matrix[:, j]
        rows[k] = dict(
            net=float(value.sum()),
            prior=float(value[year == 2026].sum()),
            recent=float(value[year == 2027].sum()),
            without_best=float(value.sum() - value.max()),
            games=game[j],
            weeks=block[j],
        )
    save(
        "stress_results",
        dict(
            plan=checksum(HERE / "stress.md"),
            games=len(year),
            weeks=len(np.unique(week)),
            grid=rows,
            checks=extra,
        ),
    )
    print(
        "positive lower bounds",
        {
            kind: sum(1 for v in rows.values() if v[kind] and v[kind]["simultaneous"][0] > 0)
            for kind in ("games", "weeks")
        },
    )


if __name__ == "__main__":
    run()
