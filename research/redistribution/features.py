"""Replay released NBA team boxes into pregame role and pair features."""

import json
from collections import defaultdict, deque
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import epoch, read_db
from research.frontier.counts import get
from research.participation.data import HERE as W9
from research.participation.data import LEADS
from research.participation.data import ROOT as P9
from research.participation.fit import naive, panel
from research.rotation.forecast import HERE as W4
from research.rotation.forecast import ROOT as P4
from statseye.learn import STATS

HERE = Path(__file__).parent
ROOT = Path(".data/redistribution")
TARGETS = (*STATS, "fga", "opportunities", "share")
RATES = np.array([0.37, 0.44])


def save(name, result):
    (ROOT / (name + ".json")).write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def observations(value):
    result = {k: {} for k in value["teams"]}
    for p, v in value["players"].items():
        if v["min"] <= 0:
            continue
        a, b, c = v["pts"], v["reb"], v["ast"]
        shots = v["fga"]
        usage = shots + 0.44 * v["fta"] + v["tov"]
        result[v["team_id"]][p] = [v["min"], a, b, c, v["fg3m"], a + b + c, shots, usage, 0.0]
    for team, players in result.items():
        total = sum(v[7] for v in players.values())
        require(
            total > 0 and sum(v[6] for v in players.values()) == value["teams"][team]["fga"],
            "box attempts",
        )
        for v in players.values():
            v[8] = v[7] / total
    return result


def boxes(d):
    events = {e: i for i, e in enumerate(d["event"])}
    out = {}
    with closing(read_db(".data/dec13.sqlite")) as db:
        for event, ts, body in db.execute("""SELECT event,available,body FROM facts WHERE
           kind='result' AND source='nba-archive-v1' AND event LIKE '0022%' ORDER BY available,event"""):
            if event not in events:
                continue
            j = events[event]
            r = json.loads(body)
            require(
                not r["withdrawn"]
                and j not in out
                and epoch(ts) == d["ready"][j] == d["cut"][j] + 45000,
                "box clock",
            )
            out[j] = observations(r["value"])
            require(set(out[j]) == {d["home"][j], d["away"][j]}, "box teams")
    require(len(out) == np.isfinite(d["ready"]).sum(), "result drift")
    return out


def anchor(base, past, denom):
    rates = (past[:, :, 6:8].sum(axis=0) + 75 * RATES) / (past[:, :, :1].sum(axis=0) + 75)
    volume = base[:, :1] * rates
    return np.column_stack((base, volume, volume[:, 1] / denom))


def individual(x, past, base):
    active = past[:, :, 0] > 0
    mean = past.sum(axis=0) / np.maximum(active.sum(axis=0)[:, None], 1)
    current = past[-3:].sum(axis=0) / np.maximum(active[-3:].sum(axis=0)[:, None], 1)
    return np.column_stack(
        (
            base,
            mean - base,
            current - mean,
            past[-1] - mean,
            active.mean(axis=0),
            active[-5:].mean(axis=0),
            *[
                get(x, k)
                for k in (
                    "role_min",
                    "role_sd",
                    "fraction",
                    "gap",
                    "previous_min",
                    "min_3",
                    "min_10",
                    "rest",
                    "home",
                    "questionable",
                    "probable",
                    "available",
                    "career_window",
                    "opponent_allowed",
                    "fg3a_30",
                    "fta_30",
                    "fga_30",
                    "pts_rate",
                    "ast_rate",
                    "reb_rate",
                )
            ],
        )
    )


def team_features(past, base, p):
    def others(v):
        return v.sum(axis=0) - v

    rates = base[:, [6, 2, 3, 7]] / np.maximum(base[:, :1], 5.0)
    delta = (rates[:, None, :3] - rates[None, :, :3]) / np.array([0.14, 0.10, 0.07])
    similarity = np.exp(-0.5 * (delta**2).sum(axis=2))
    np.fill_diagonal(similarity, 0.0)
    recent = past[-10:].mean(axis=0)
    expected = base * p[:, None]
    lost = recent - expected
    slack = 240 - others(expected[:, 0]) - base[:, 0]
    unclaimed = others(lost)
    own = base[:, 0]
    return np.column_stack(
        (
            slack,
            slack * own,
            np.maximum(0.0, slack),
            others(p),
            others(p * (1 - p) * own**2),
            others(p * (own >= 24)),
            others(p * (own >= 12)),
            others(expected[:, 0] * (own >= 24)),
            others(expected[:, 7] * (rates[:, 3] > 0.50)),
            unclaimed,
            others(np.maximum(lost, 0.0)),
            others(np.maximum(-lost, 0.0)),
            similarity @ lost,
            similarity @ expected[:, 0],
            similarity @ p,
            unclaimed[:, 0:1] * rates,
            unclaimed[:, 7:8] * rates,
            unclaimed[:, 0] * own,
            unclaimed[:, 7] * own,
            slack[:, None] * rates,
        )
    )


def responses(past, base, p, *, control=None):
    """Within-player slopes from earlier team games, conditional on playing."""
    minutes = past[:, :, 0]
    active = (minutes > 0).astype(float)
    n = np.maximum(1.0, active.sum(axis=0))
    means = past.sum(axis=0) / n[:, None]
    centered = past - active[:, :, None] * means[None, :, :]
    # Isolate per-minute production after removing the subject's own exposure.
    rates = means[:, 1:] / np.maximum(means[:, :1], 1.0)
    residual = centered[:, :, 1:] - centered[:, :, :1] * rates[None, :, :]
    outcomes = np.concatenate((centered, residual), axis=2)

    def response(values, pred, penalty):
        past_mean = (active.T @ values) / n[:, None]
        var = active.T @ (values**2) - n[:, None] * past_mean**2
        shift = pred[None, :] - past_mean
        if control is not None:
            recent = values[-10:].mean(axis=0)
            shift = recent[None, :] - past_mean
            if isinstance(control, np.ndarray):
                shift += (pred - recent)[control]
            else:
                require(control == "history", "unknown control")
        influence = shift / (np.maximum(var, 0) + penalty)
        np.fill_diagonal(influence, 0.0)
        # Centered outcomes sum to zero over the subject's appearances.
        weights = values @ influence.T
        return np.einsum("ti,tik->ik", weights, outcomes)

    return np.column_stack(
        (response(active, p, 2.5), response(minutes / 30.0, base[:, 0] * p / 30.0, 10.0))
    )


def context(ids, games):
    prior = np.zeros((len(games), len(ids), len(TARGETS)))
    total = []
    for j, team in enumerate(games):
        for i, pid in enumerate(ids):
            if pid in team:
                prior[j, i] = team[pid]
        total.append(sum(v[7] for v in team.values()))
    return prior, np.mean(total[-10:])


def groups(d):
    g = d["pg"]
    x = d["px"]
    delta = d["paths"][LEADS.index(30), :, 6] - d["paths"][LEADS.index(90), :, 6]
    unchanged = (d["paths"][LEADS.index(30), :, 1:6] == d["paths"][LEADS.index(90), :, 1:6]).all(
        axis=1
    )
    return dict(
        large=get(x, "other_minutes") >= 25,
        lost=unchanged & (delta >= 10),
        returned=unchanged & (delta <= -10),
        changed=unchanged & (np.abs(delta) >= 10),
        year=d["year"][g],
        event=d["event"][g],
        cut=d["cut"][g],
        ready=d["ready"][g],
        pid=d["pids"],
    )


def teams(d, raw):
    g = d["pg"]
    require(np.all(np.diff(g) >= 0) and np.all(np.diff(d["cut"]) >= 0), "unordered panel")
    idx = np.searchsorted(g, np.arange(len(d["cut"]) + 1))
    home = get(d["px"], "home") > 0
    queue = iter(sorted(raw, key=lambda j: (d["ready"][j], d["event"][j])))
    next_game = next(queue, None)
    histories = defaultdict(lambda: deque(maxlen=30))
    for j, t in enumerate(d["cut"]):
        while next_game is not None and d["ready"][next_game] <= t:
            for club, roster in raw[next_game].items():
                histories[d["year"][next_game], club].append(roster)
            next_game = next(queue, None)
        if j not in raw or d["year"][j] < 2023:
            continue
        for side, team in ((True, d["home"][j]), (False, d["away"][j])):
            ix = np.arange(idx[j], idx[j + 1])
            ix = ix[home[ix] == side]
            if not len(ix):
                continue
            ids = d["pids"][ix]
            x = d["px"][ix]
            past, total = context(ids, histories[d["year"][j], team])
            require(
                len(past) > 0
                and np.allclose(
                    past[-10:, :, 0].mean(axis=0), get(x, "role_min"), rtol=0, atol=1e-9
                ),
                "history drift",
            )
            yield j, team, ix, ids, x, past, total


def build(d, raw, w4, play):
    g = d["pg"]
    rule = naive(d["px"])
    out = {}

    def add(key, ix, m):
        if key not in out:
            out[key] = np.full((len(g), m.shape[1]), np.nan)
        out[key][ix] = m

    for j, team, ix, ids, x, past, total in teams(d, raw):
        base = anchor(w4[ix], past, total)
        add("base", ix, base)
        add("individual", ix, individual(x, past, base))
        for prefix, p in (("", play[ix]), ("rule_", rule[ix])):
            add(prefix + "team", ix, team_features(past, base, p))
            add(prefix + "pairs", ix, responses(past, base, p))
        target = np.array([raw[j][team].get(pid, [0.0] * len(TARGETS)) for pid in ids])
        require(np.allclose(target[:, :6], d["py"][ix], rtol=0, atol=1e-9), "outcome drift")
        add("y", ix, target)
    metadata = groups(d)
    valid = np.isfinite(metadata["ready"]) & (metadata["year"] >= 2023)
    require(
        all(np.isfinite(a[valid]).all() for a in out.values()) and np.isfinite(play[valid]).all(),
        "unfilled rows",
    )
    return dict(
        index=np.flatnonzero(valid),
        **{k: v[valid] for k, v in dict(**metadata, **out, play=play).items()},
    )


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    d = panel()
    pin = json.loads((W9 / "fit.json").read_text())["file"]
    w4 = json.loads((W4 / "fit.json").read_text())["means"]
    require(
        checksum(P4 / "means.npz") == w4 and checksum(P9 / "forecasts.npz") == pin,
        "frozen model drift",
    )
    with np.load(P4 / "means.npz") as f:
        base = f["stack"][-len(d["pg"]) :]
    with np.load(P9 / "forecasts.npz") as f:
        p = f["30_full"]
    raw = boxes(d)
    arrays = build(d, raw, base, p)
    np.savez(ROOT / "panel.npz", **arrays)
    info = dict(
        plan=checksum(HERE / "plan.md"),
        design=checksum(HERE / "design.md"),
        W4=w4,
        W9=pin,
        boxes=len(raw),
        rows=len(arrays["y"]),
        file=checksum(ROOT / "panel.npz"),
    )
    save("features", info)
    print(info)


if __name__ == "__main__":
    run()
