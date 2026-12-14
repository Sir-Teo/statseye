"""W109–110. Other divisions and season-by-season replication."""

import json
from datetime import UTC, datetime, timedelta
from statistics import NormalDist

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.fixtures.tennis import blocks, describe, returns
from research.trust.games import prepare
from research.trust.transfer import load, price
from research.universal.adaptive import NAMES, Mixture
from research.universal.data import RULES, Game
from research.universal.tennis import play
from research.universal.tour import TOURS, read
from statseye import Scope
from statseye.online import Key, Question, evaluate

from .archive import HERE, ROOT
from .cross import forecasts


def football(d, league, delay_hours=0):
    rules = RULES["E0"]
    rows = []
    require(np.isfinite(d["close"]).all(), "missing close, cannot infer rating feedback")
    for i, t in enumerate(d["tip"]):
        q = d["close"][i]
        mean = rules.scale * NormalDist().inv_cdf(q[2] + q[1] / 2)
        key = Key(Scope("soccer", league, str(d["year"][i])), str(i), "winner-30m")
        # All games have closing probabilities. Only the outcome class
        # and the price-implied margin are used for rating feedback.
        rows.append(
            Game(
                key,
                datetime.fromtimestamp(int(t), UTC),
                str(d["home"][i]),
                str(d["away"][i]),
                False,
                int(d["y"][i]) - 1,
                mean,
                tuple(q),
                True,
            )
        )
    stream = []
    for game in rows:
        stream.append(
            Question(
                game.key,
                game.tip - timedelta(minutes=30),
                rules.classes,
                dict(participants=[game.home, game.away], neutral=False),
                ordered=True,
            )
        )
        stream.append(game.result(delay=delay_hours))
    run = evaluate(
        sorted(stream, key=lambda v: v.at),
        lambda: Mixture(league, {}, rules),
        models=NAMES,
        version="w109",
    )
    return np.array([run.forecasts[g.key].probabilities["price"] for g in rows])


def soccer(raw=None):
    if raw is None:
        raw = load()
    d = {k: v[~raw["source"]] for k, v in raw.items()}
    d.update(
        cut=d["tip"] - 1800,
        ready=d["tip"] + 43200,
        market=price(d["Avg"]),
        close=price(d["AvgC"]),
        target=np.eye(3)[d["y"]],
        keys=np.column_stack((d["home"], d["away"])),
    )
    parts = []
    for league in sorted(set(d["league"])):
        q = {k: v[d["league"] == league] for k, v in d.items()}
        q["sports"] = q["rating"] = football(q, str(league))
        p = forecasts(q, 7)
        parts.append({**q, **p})
    require(len(parts) == 17, "unexpected divisions")
    return {k: np.concatenate([v[k] for v in parts]) for k in parts[0]}


def fill(p, odds, y, haircut):
    valid = np.isfinite(odds).all(1) & (odds > 1).all(1)
    gross = p * odds
    best = gross.max(1)
    side = gross.argmax(1)
    use = valid & (best > 1.03) & ((gross == best[:, None]).sum(1) == 1)
    payoff = (odds[np.arange(len(p)), side] - 1) * 0.98 * (1 - haircut)
    return np.where(use, np.where(side == y, payoff, -1), np.nan)


def analyze(d, mask, soccer):
    g, w = blocks(d["cut"][mask])
    league = d["league"][mask]
    p, q, c, y = (d[k][mask] for k in ("sports", "market", "close", "target"))
    out = dict(n=len(p))
    for key, actual in (("close", c), ("target", y)):
        loss = {k: 0.5 * ((d[k][mask] - actual) ** 2).sum(1) for k in ("sports", "market", "price")}
        scores = {}
        for k, r in (("sports", "market"), ("price", "market"), ("sports", "price")):
            change = loss[k] - loss[r]
            scores[k + "_vs_" + r] = dict(
                **describe(change, g, w, 24),
                better=sum(int(change[league == s].mean() < 0) for s in set(league)),
            )
        out[key] = dict(scores=scores, base=float(loss["market"].mean()))
    fx = {}
    for stress in (0, 1):
        ret = (
            fill(p, d["B365"][mask], d["y"][mask], 0.02 * stress)
            if soccer
            else returns(
                p[:, 1], q[:, 1], c[:, 1], y[:, 1], fee=0.02, cost=0.005, delay=0.5 * stress
            )
        )
        fx[str(stress)] = describe(ret, g, w, 8)
    out["simulation"] = fx
    return out


def run():
    result = {}
    for k in TOURS:
        rows = read(k)
        d, _ = prepare(k, [r[:4] for r in rows], play(rows))
        d["league"] = np.repeat(k, len(d["cut"]))
        d.update(forecasts(d, 7))
        valid = np.isfinite(d["target"]).all(1) & np.isfinite(d["close"]).all(1)
        for year in (2025, 2026):
            result[k + str(year)] = analyze(d, valid & (d["year"] == year), False)
        prev = json.loads((HERE / "cross.json").read_text())["results"][k]
        for key in ("target", "close"):
            require(
                abs(
                    result[k + "2026"][key]["scores"]["sports_vs_market"]["mean"]
                    - prev[key]["scores"]["sports_vs_market"]["delta"]
                )
                < 1e-12,
                "W108 drift",
            )
        print(k, flush=True)
    d = soccer()
    for year in range(2024, 2028):
        result[str(year)] = analyze(d, d["year"] == year, True)
    write(
        ROOT / "challenge.json",
        dict(
            plan=checksum(HERE / "challenge.md"),
            source=checksum(HERE / "cross.json"),
            fixtures=checksum(HERE.parent / "trust/fixtures.json"),
            results=result,
        ),
    )
    for k, v in result.items():
        print(k, v["n"], *[v[key]["scores"]["sports_vs_market"] for key in ("close", "target")])


if __name__ == "__main__":
    run()
