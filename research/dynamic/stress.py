"""Matched-order stresses on the prespecified nested economic selector."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee, intents, one_per_game
from research.edge.selection import build

from .market import DELAYS, UNITS
from .state import HERE, ROOT


def scenarios(events, probs, hurdle, asks, future, paid):
    games, ids = np.unique(events, return_inverse=True)
    require(len(games) > 1, "too few games")
    rng = np.random.default_rng(20261213)
    draws = rng.multinomial(len(games), np.full(len(games), 1 / len(games)), size=20000)
    out = {}
    for unit in UNITS:
        active, side, edge = intents(
            probs, asks, np.ones(len(events), bool), unit=unit, extra=hurdle[:, None]
        )
        single = one_per_game(active, edge, events)
        idx = np.arange(len(events))
        limit = asks[idx, side]
        payout = np.where(side, 1 - paid, paid)
        for j, minute in enumerate(DELAYS):
            price = future[idx, j, side]
            ok = active & np.isfinite(price) & (price > 0) & (price < 1) & (price <= limit + 1e-9)
            delta = payout[ok] - price[ok] - fee(price[ok], unit=unit)
            worst = payout[ok] - limit[ok] - fee(limit[ok], unit=unit)
            totals = np.bincount(ids[ok], weights=delta, minlength=len(games))
            means = draws @ totals / len(games)
            q = 0.025 / (len(UNITS) * len(DELAYS))
            out[f"{unit}/{minute}"] = dict(
                n=int(ok.sum()),
                games=len(games),
                net=float(delta.sum()),
                net_per_scheduled_game=float(totals.mean()),
                simultaneous_per_game=np.quantile(means, [q, 1 - q]).tolist(),
                extra_cent=float(delta.sum() - 0.01 * len(delta)),
                at_limit=float(worst.sum()),
                without_best_five=float(np.sort(totals)[:-5].sum()),
                remove_best_tenth=float(np.sort(delta)[: int(0.9 * len(delta))].sum()),
                one_per_game=float(delta[single[ok]].sum()),
                one_per_game_n=int(single[ok].sum()),
            )
    return out


def run():
    rows, future, _, paid, _ = build()
    ref = json.loads((ROOT / "market.json").read_text())
    require(checksum(ROOT / "market.npz") == ref["forecasts"], "different selected models")
    with np.load(ROOT / "market.npz") as f:
        lookup = {k: i for i, k in enumerate(f["ticker"])}
        ix = np.array([lookup[r[4]] for r in rows])
        p, extra = f["nested_cost"][ix], f["extra"][ix]
    asks = np.array([[r[9] + r[7] / 2, 1 - r[9] + r[7] / 2] for r in rows])
    tests = scenarios(np.array([r[0] for r in rows]), p, extra, asks, future, paid)
    for k, m in tests.items():
        base = ref["execution"]["nested_cost"][k]
        require(
            base["matched"] == m["n"] and abs(base["net"] - m["net"]) < 1e-8, "strategy mismatch"
        )
        print(
            k,
            {
                a: round(m[a], 2)
                for a in [
                    "extra_cent",
                    "at_limit",
                    "without_best_five",
                    "remove_best_tenth",
                    "one_per_game",
                ]
            },
        )
    result = dict(protocol=checksum(HERE / "followup.md"), tests=tests)
    (ROOT / "stress.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
