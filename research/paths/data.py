"""W289. Build pregame-only numerical inputs. Save labels separately."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.model import configuration
from research.replacements.balance import sources
from research.replacements.export import histories, score, state, train
from research.replacements.opening import sample
from research.replacements.players import inputs
from research.teammates.scores import constrain, retrieve
from research.teamplay.data import load
from research.teamplay.games import rosters, saved, team
from research.teamplay.players import rates, scale

HERE = Path(__file__).parent
ROOT = Path(".data/paths")
PLAN = "54b406fab1045265d6686a2f642754a0c634841a01c17ae7271d85a0ee61e3d6"
MAX = 20
SLOTS = MAX + 5


def rotations(g, d):
    history, b, late, records, first = sources()
    aligned, _, players = inputs("players")
    for k in ("event", "pid", "team", "cut"):
        np.testing.assert_array_equal(history[k], aligned[k])
    ix = np.flatnonzero(history["year"] >= 2026)[d["position"]]
    for k in ("event", "pid", "team", "cut", "15"):
        np.testing.assert_array_equal(history[k][ix], d[k])
    np.testing.assert_array_equal(b[ix], players["W212"][ix])
    sample_rows = sample(history, b, late, records, first, 0)
    years = (2026, 2027)
    models = {
        y: train(sample_rows, sample_rows["cut"][sample_rows["year"] == y].min() - 1) for y in years
    }
    ref = json.loads((HERE.parent / "replacements/opening.json").read_text())["results"]["0"][
        "fits"
    ]
    for y, m in models.items():
        require(m["teams"] == ref[str(y)]["train"], "annual sample drift")
        np.testing.assert_allclose(m["slopes"][2], ref[str(y)]["slopes"], atol=1e-12, rtol=0)
    prior = {y: histories(records, first, y) for y in years}
    print("Season fits", [(y, models[y]["teams"]) for y in years], flush=True)
    n = len(g["cut"])
    features = np.zeros((2, n * 2, MAX, 8))
    links = np.zeros((2, n * 2, MAX + 1, MAX + 1))
    counts = np.zeros(2 * n, int)
    slot = np.empty(len(ix), int)
    latest = np.zeros(2 * n)
    for j, rows in enumerate(rosters(d)):
        i = ix[rows]
        k = rows[0]
        y = d["year"][k]
        club = d["team"][k]
        at = d["cut"][k] + 900
        h = state(prior[y][club], at)
        model = dict(models[y], clubs={club: h})
        latest[j] = max(model["latest"], h["latest"] or 0)
        require(latest[j] < at and len(i) <= MAX, "bad clock or roster size")
        q = score(
            model,
            at=at,
            team=club,
            ids=d["pid"][rows],
            play=d["15"][rows],
            start_if_playing=late[i],
            minutes=b[i, 0],
            attempts=b[i, 6],
        )
        counts[j] = len(i)
        slot[rows] = np.arange(len(i))
        for a, key in enumerate(("history", "balanced")):
            links[a, j, : len(i) + 1, : len(i) + 1] = q[key]
            v = players[("W212", "directed")[a]][i]
            features[a, j, : len(i)] = np.column_stack(
                (d["15"][rows], late[i], v[:, [0, 1, 2, 3, 4, 6]])
            )
    require(np.isfinite(features).all() and np.all(features >= 0), "invalid inputs")
    return features, links, counts, slot, latest


def run():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")
    ROOT.mkdir(parents=True, exist_ok=True)
    g, d, t = load()
    x, q, counts, slot, latest = rotations(g, d)
    reg = g["mu"] + g["params"][:, 0]
    margin = g["p"] @ np.arange(-100, 101)
    game = np.column_stack((reg, margin))
    table = dict(event=g["event"], game=game, counts=counts, x=x, q=q)
    np.savez_compressed(ROOT / "pregame.npz", **table)
    print("Pregame only", len(game), len(slot), flush=True)
    grid = configuration("nba")[0]
    total = np.stack([team(grid, g, i).pmf("total") for i in range(len(game))])
    law = scale(d["points"], rates(d["m30"], d["m15"]))
    (pmf, p), err = constrain(rosters(d), d, t, law, saved(g)["team"])
    check, _, _, other = retrieve(False)
    for k in ("event", "pid", "cut"):
        np.testing.assert_array_equal(check[k], d[k])
    mu, pr = other["combined"]
    labels = {k: g[k] for k in ("event", "year", "cut", "ready", "margin", "total", "p")}
    labels.update(
        total_law=total,
        club=d["club"],
        slot=slot,
        pid=d["pid"],
        y=d["y"],
        W202=pmf,
        play=p,
        W219=mu,
        other_play=pr,
        latest=latest,
    )
    np.savez_compressed(ROOT / "evaluation.npz", **labels)
    lag = (np.repeat(g["cut"] + 900, 2) - latest) / 3600
    write(
        ROOT / "data.json",
        dict(
            plan=PLAN,
            inputs={
                k: checksum(HERE.parent / k)
                for k in (
                    "replacements/players.json",
                    "replacements/opening.json",
                    "teamplay/data.json",
                    "teamplay/players.json",
                    "teammates/scores.json",
                    "teammates/roles.json",
                )
            },
            files={k: checksum(ROOT / (k + ".npz")) for k in ("pregame", "evaluation")},
            games=len(game),
            players=len(slot),
            min_history_lag_hours=lag.min(),
            max_team_error=err,
        ),
    )


def read(k):
    pin = json.loads((HERE / "data.json").read_text())
    path = ROOT / (k + ".npz")
    require(
        checksum(path) == pin["files"][k] and checksum(HERE / "plan.md") == PLAN == pin["plan"],
        "data drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
