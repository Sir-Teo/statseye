"""W137–138. Concurrent issue times, heterogeneous outcomes, paired score monitoring."""

import json
from dataclasses import asdict
from heapq import heappop, heappush

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.signals.cross import forecasts as game_forecasts
from research.trust.games import panels, prepare
from research.universal.data import SOCCER
from statseye_lab.sequence import ConcurrentScores

from .hurdle import forecasts
from .sequence import clock
from .source import HERE, ROOT, SIGNALS, panel


def binary(p):
    return np.column_stack((1 - p, p))


def evaluate(cut, ready, reference, candidate, target, rho, family):
    require((cut < ready).all() and len(cut) > 0, "release chronology")
    monitor = ConcurrentScores(rho=rho, alpha=0.05 / family)
    pending = []
    direct = []
    final = None

    def release():
        t, ticket, ix = heappop(pending)
        values = {str(i): target[i].tolist() if np.isfinite(target[i]).all() else None for i in ix}
        return monitor.resolve(clock(t), ticket, values)

    order = np.argsort(cut, kind="stable")
    starts = np.flatnonzero(np.diff(cut[order])) + 1
    for ix in np.split(order, starts):
        t = cut[ix[0]]
        while pending and pending[0][0] <= t:
            final = release()
        a, b = ({str(i): p[i].tolist() for i in ix} for p in (reference, candidate))
        ticket = monitor.issue(clock(t), a, b)
        heappush(pending, (max(ready[ix]), ticket, ix))
    while pending:
        final = release()
    for v in (reference, candidate):
        losses = 0.5 * ((v - target) ** 2).sum(1)
        direct.append(np.mean([np.nansum(losses[ix]) / len(ix) for ix in np.split(order, starts)]))
    require(
        final.resolved_rows == len(cut)
        and final.pending_blocks == 0
        and final.blocks == len(starts) + 1
        and abs(direct[0] - direct[1] - final.mean_gain) < 1e-12,
        "direct score mismatch",
    )
    return asdict(final)


def main():
    d = panel()
    p = forecasts(d)
    props = {}
    for name, mask in (("all", np.ones(len(d["cut"]), bool)), ("outside", d["outside"])):
        for k, x in (("carry", d["midpoint"]), ("price", p["price"])):
            props[name + "/" + k] = evaluate(
                d["cut"][mask],
                d["ready"][mask],
                binary(x[mask]),
                binary(p["sports"][mask]),
                binary(d["paid"][mask]),
                1e-5,
                4,
            )
    games = {}
    src = SIGNALS / "cross.json"
    previous = json.loads(src.read_text())["results"]
    parts = {}
    for league, rows, model in panels():
        data, _ = prepare(league, rows, model)
        data["league"] = [league] * len(data["cut"])
        data["candidate"] = game_forecasts(data, 7)["sports"]
        parts[league] = {
            k: data[k][data["test"]]
            for k in ("cut", "ready", "market", "candidate", "target", "close")
        }
        print(league, len(parts[league]["cut"]), flush=True)
    for name in ("nba", "atp", "wta", "soccer"):
        group = SOCCER if name == "soccer" else (name,)
        data = {k: np.concatenate([parts[league][k] for league in group]) for k in parts[group[0]]}
        for k in ("close", "target"):
            y = data[k].copy()
            y[~np.isfinite(data["target"]).all(1)] = np.nan
            valid = np.isfinite(y).all(1)
            ref = previous[name][k]
            loss = 0.5 * ((data["candidate"][valid] - y[valid]) ** 2).sum(1)
            require(
                valid.sum() == ref["n"] and abs(loss.mean() - ref["loss"]["sports"]) < 1e-12,
                "W108 drift",
            )
            release = data["ready"]
            if k == "close":
                release = np.maximum(release, data["cut"] + 7 * 86400)
            games[name + "/" + k] = evaluate(
                data["cut"], release, data["market"], data["candidate"], y, 0.01, 8
            )
    write(
        ROOT / "overlap.json",
        dict(
            plan=checksum(HERE / "overlap.md"),
            props=props,
            games=games,
            source=checksum(HERE / "hurdle.json"),
            cross=checksum(src),
        ),
    )


if __name__ == "__main__":
    main()
