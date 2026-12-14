"""W225–226. Evaluate player predictions constrained by observed game markets."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.execution import simulate
from research.lateprops.quotes import LEADS, execution_data, inputs
from research.possessions.market import tail
from research.teamplay.data import load
from research.teamplay.games import rosters

from .gamebook import ARMS, BOOK
from .market import metrics, settlement
from .peers import lookup, selected
from .roles import HERE, ROOT
from .scores import calibrated, constrain, evaluate, retrieve


def forecast():
    g, full, _ = load()
    use = full["year"] == 2027
    prior = calibrated(full)[0]["lineup"][use]
    del full
    d, reserve, target, models = retrieve()
    pin = json.loads((HERE / "gamebook.json").read_text())
    path = ROOT / "gamebook.npz"
    require(
        pin["file"] == checksum(path)
        and pin["source"] == checksum(BOOK / "gamebook.json")
        and pin["scores"] == checksum(HERE / "scores.json")
        and pin["plan"] == checksum(HERE / "gamebook.md"),
        "gamebook drift",
    )
    ixs = rosters(d)
    checks = {}
    with np.load(path) as f:
        for key in ("event", "cut"):
            np.testing.assert_array_equal(f[key], g[key][g["year"] == 2027])
            np.testing.assert_array_equal(np.repeat(f[key], 2), d[key][[ix[0] for ix in ixs]])
        np.testing.assert_array_equal(target, f["W70"].reshape(target.shape))
        for k in (*ARMS, "lineup_all"):
            matrix = prior if k == "lineup_all" else models["personal"][0]
            q = f["all" if k == "lineup_all" else k].reshape(target.shape)
            models[k], checks[k] = constrain(ixs, d, dict(prior=reserve), matrix, q)
    del models["personal"], models["lineup_team"]
    pairs = [(k, b) for k in (*ARMS, "lineup_all") for b in ("combined", "W202")]
    pairs.extend([("all", "balanced"), ("lineup_all", "all")])
    test = evaluate(d, models, pairs, np.ones(len(d["cut"]), bool))
    passed = {
        k: all(
            test[m]["tests"][k + "_vs_combined"][group]["interval"][1] < 0
            for m in ("conditional_rps", "rps")
            for group in ("game", "week")
        )
        for k in (*ARMS, "lineup_all")
    }
    print(test["rps"]["means"], test["conditional_rps"]["means"], passed, flush=True)
    return d, models, dict(checks=checks, results=test, passed=passed)


def run():
    d, models, players = forecast()
    tab, a, bars = inputs()
    pos = lookup(d, tab)
    ref = json.loads((HERE / "market.json").read_text())["results"]
    results = {}
    for h in LEADS:
        frame, ix = selected(tab, a, bars, h, pos)
        raw = {k: tail(v[0][ix], frame["strike"]) for k, v in models.items()}
        cond = metrics(frame, raw, frame["actual"])
        pred, audit = settlement(frame, raw, revision="all")
        payout = metrics(frame, pred, frame["paid"])
        for key, obj in (("conditional", cond), ("payout", payout)):
            for k in ("midpoint", "combined", "W202"):
                require(obj["mse"][k] == ref[str(h)][key]["mse"][k], "price baseline drift")
        execution = simulate(
            frame, execution_data(frame, bars, h), pred, payout["tests"], audit=h == 14
        )
        results[str(h)] = dict(conditional=cond, payout=payout, execution=execution, audit=audit)
        print(h, cond["mse"], payout["mse"], flush=True)
    passed = {k: all(r["execution"]["passed"][k] for r in results.values()) for k in pred}
    write(
        ROOT / "aggregate.json",
        dict(
            gamebook=checksum(HERE / "gamebook.json"),
            market=checksum(HERE / "market.json"),
            players=players,
            prices=results,
            passed=passed,
        ),
    )


if __name__ == "__main__":
    run()
