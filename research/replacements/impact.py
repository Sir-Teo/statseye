"""W282 and W283. Price and beneficiary tests on predeclared populations."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import decision, execution_data
from research.lateprops.quotes import inputs as books
from research.ripple.market import SCALE, shift
from statseye.nba_features import STATS

from .data import HERE, PLAN, ROOT
from .players import MODELS, inputs, missing


def market(d, mu):
    tab, book, bars = books()
    frame, _ = decision(book, tab, bars, 14)
    f = {k: v[frame["known"]] for k, v in frame.items()}
    ix = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(ix) == len(d["event"]), "ambiguous player")
    i = np.array([ix[k] for k in zip(f["event"], f["pid"], strict=True)])
    np.testing.assert_array_equal(d["cut"][i] + 960, f["cut"])
    j = np.array([STATS.index(k) for k in f["stat"]])
    scales = np.array([SCALE[k] for k in f["stat"]])
    q = f["midpoint"]
    delta = {k: mu[k][i, j] - mu["context"][i, j] for k in ("directed", "symmetric")}
    delta["blend"] = 0.5 * (mu["directed"][i, j] - mu["W212"][i, j])
    p = {k: shift(q, v, scales) for k, v in delta.items()}
    loss = {k: (v - f["paid"]) ** 2 for k, v in dict(midpoint=q, **p).items()}
    tests = paired(f, loss, [(k, "midpoint") for k in p])
    sim = simulate(f, execution_data(f, bars, 14), p, tests)
    return dict(
        eligible=len(q),
        games=len(set(f["event"])),
        mse={k: v.mean() for k, v in loss.items()},
        tests=tests,
        execution=sim,
    )


def select(group, eligible, predicted):
    # Rows tie by original candidate order, including players who sat.
    ix = np.flatnonzero(eligible)
    order = np.lexsort((-predicted[ix], group[ix]))
    chosen = ix[order]
    return chosen[np.r_[True, np.diff(group[chosen]) != 0]] if len(ix) else ix


def rankings(d, mu):
    role = mu["role"]
    eligible = missing(d, role) & ~((role[:, 0] >= 25) & (d["15"] < 0.1))
    results = {}
    for col, stat, ix in [(0, "minutes", 0), (6, "attempts", 1)]:
        gain = d["y"][:, col] - role[:, ix]
        chosen = {
            k: select(d["club"], eligible, d["15"] * mu[k][:, col] - role[:, ix]) for k in MODELS
        }
        ref = chosen["context"]
        for v in chosen.values():
            np.testing.assert_array_equal(d["club"][ref], d["club"][v])
        for name, years in (("main", [2025, 2026]), ("recent", [2027])):
            use = np.isin(d["year"][ref], years)
            f = dict(event=d["event"][ref][use], cut=d["cut"][ref][use] + 900)
            vals = {k: gain[v[use]] for k, v in chosen.items()}
            tests = paired(
                f, vals, [(a, b) for a in ("directed", "symmetric") for b in ("context", "W212")]
            )
            results[stat + "_" + name] = dict(
                n=int(use.sum()),
                games=len(set(f["event"])),
                changed={k: int((v[use] != ref[use]).sum()) for k, v in chosen.items()},
                realized={k: v.mean() for k, v in vals.items()},
                tests=tests,
            )
    return results


def run():
    d, _, mu = inputs("players")
    r = rankings(d, mu)
    m = market(d, mu)
    write(
        ROOT / "impact.json",
        dict(
            plan=PLAN,
            players=checksum(HERE / "players.json"),
            rankings=r,
            prices=checksum(HERE.parent / "lateprops/archive.json"),
            settlements=checksum(HERE.parent / "lateprops/sports.json"),
            market=m,
        ),
    )
    print(m["mse"], m["execution"]["passed"])


if __name__ == "__main__":
    run()
