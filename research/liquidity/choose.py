"""W131. Compare preselected signals on common games, retaining zeroes for misses."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents, one_per_game
from research.linked.data import interval

from .availability import LEVELS
from .source import HERE, ROOT, panel


def choose(d, yes, no):
    eligible, side, edge = intents(d["payout_W24"], d["ask"], np.ones(len(yes), bool))
    probability = np.where(side, no, yes)
    require(
        np.isfinite(probability).all() and ((0 <= probability) & (probability <= 1)).all(),
        "unknown chance",
    )
    policies = dict(
        surplus=one_per_game(eligible, edge, d["event"]),
        available=one_per_game(eligible, probability, d["event"]),
    )
    for selected in policies.values():
        require(
            set(d["event"][selected]) == set(d["event"][eligible])
            and selected.sum() == len(set(d["event"][eligible])),
            "inconsistent game selection",
        )
    return side, policies


def value(d, selected, side, lag, rule):
    ix = np.arange(len(side))
    limit = d["ask"][ix, side]
    quotes = d["worst" if rule == "worst" else "future"][:, lag - 1]
    paid = np.where(side, 1 - d["paid"], d["paid"])
    price = quotes[ix, side]
    ok = selected & np.isfinite(quotes).all(1) & (price <= limit + 1e-9)
    if rule == "volume":
        ok &= d["volume"][:, lag - 1] >= 1
    net = np.where(ok, paid - price - fee(price), 0.0)
    return dict(matched=ok.astype(float), net=net)


def run():
    d = panel()
    file = ROOT / "availability.npz"
    ref = json.loads((HERE / "availability.json").read_text())
    require(
        checksum(file) == ref["file"] and checksum(HERE / "availability.md") == ref["plan"],
        "availability drift",
    )
    with np.load(file) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        p = {k: f[k][:, LEVELS.index("recent"), 1:3].sum(1) for k in f if k != "ticker"}
    out = {}
    for lag in (1, 3, 5):
        side, policies = choose(d, p["yes" + str(lag)], p["no" + str(lag)])
        dates = np.unique(d["date"][policies["surplus"]])
        n = len(dates)
        draws = np.random.default_rng(20261214).multinomial(n, np.full(n, 1 / n), size=20000)
        result = dict(
            games=int(policies["surplus"].sum()),
            dates=n,
            different=int((policies["available"] & ~policies["surplus"]).sum()),
        )
        for rule in ("exact", "volume", "worst"):
            values = {k: value(d, v, side, lag, rule) for k, v in policies.items()}
            summary = {k: {s: float(a.sum()) for s, a in v.items()} for k, v in values.items()}
            if rule == "exact":
                for key in ("matched", "net"):
                    gain = values["available"][key] - values["surplus"][key]
                    selected = policies["available"] | policies["surplus"]
                    by_date = np.bincount(
                        np.searchsorted(dates, d["date"][selected]),
                        weights=gain[selected],
                        minlength=n,
                    )
                    summary[key] = dict(
                        change=float(gain.sum()), interval=interval(draws @ by_date, 6)
                    )
            result[rule] = summary
        print(lag, result["games"], result["different"], result["exact"])
        out[str(lag)] = result
    write(
        ROOT / "choose.json",
        dict(
            source=checksum(HERE / "availability.json"),
            plan=checksum(HERE / "availability.md"),
            results=out,
        ),
    )


if __name__ == "__main__":
    run()
