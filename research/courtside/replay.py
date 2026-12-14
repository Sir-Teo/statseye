"""W233–235. Validate the continuously available models on a historical paired panel."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.frontier.robustness import predict
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, execution_data, inputs
from research.possessions.market import tail
from research.race.models import BUNDLE, team_fit, training, verify_bundle
from research.teammates.gamebook import records, revise
from research.teammates.market import metrics
from research.teammates.peers import lookup, selected
from research.teammates.scores import evaluate
from research.teamplay.data import load
from research.teamplay.games import grade, team

from .model import GRID, HERE, ROOT, allocate, models, padded


def panel():
    source = training()
    spec, held = team_fit(source, "independent")
    require(
        spec == json.loads((BUNDLE / "settings.json").read_text())["teams"]["independent"],
        "E1 parameter drift",
    )
    g, d, t = load()
    before = np.flatnonzero(g["year"] == 2026)
    last = before[np.argmax(g["cut"][before])]
    keep = g["year"] == 2027
    require(g["ready"][before].max() < g["cut"][keep].min(), "overlapping parameter window")
    settings = dict(
        engine=verify_bundle(),
        params=g["params"][last].tolist(),
        reserve=t["prior"][2 * last].tolist(),
        asof=int(g["cut"][last]),
    )
    g = {k: v[keep] for k, v in g.items()}
    d = {k: v[d["year"] == 2027] for k, v in d.items()}
    events = {k: i for i, k in enumerate(held["event"])}
    ix = np.array([events[k] for k in g["event"]])
    position = {k: i for i, k in enumerate(source["event"])}
    for k in ("cut", "margin", "home", "away", "ready"):
        np.testing.assert_array_equal(g[k], source[k][[position[e] for e in g["event"]]])
    mapping = {
        (source["event"][j], source["pids"][i]): i
        for i, j in enumerate(source["pg"])
        if source["year"][j] == 2027
    }
    player = np.array([mapping[k] for k in zip(d["event"], d["pid"], strict=True)])
    require(len(np.unique(player)) == len(player), "duplicate player")
    np.testing.assert_array_equal(source["py"][player, :6], d["y"])
    with np.load(BUNDLE / "opportunity-2027.npz") as f:
        d1 = padded(predict(dict(f), source["px"][player])["pts"])
    return settings, g, d, d1, held["margin"][ix], held["total"][ix]


def replay():
    settings, g, d, d1, margin, total = panel()
    book = records(g)
    game = defaultdict(lambda: defaultdict(list))
    players = defaultdict(dict)
    for i, event in enumerate(g["event"]):
        q = book[event]
        (raw,) = [v[3] for v in q if v[0] == "winner"]
        forecast = models(settings["params"], margin[i], total[i], q)
        forecast["W224"] = revise(team(GRID, g, i), q, "all")[0]
        y = int((g["total"][i] + g["margin"][i]) / 2), int((g["total"][i] - g["margin"][i]) / 2)
        game["winner"]["raw"].append(-np.log(raw if y[0] > y[1] else 1 - raw))
        for k, m in forecast.items():
            for name, val in grade(m, y)[1].items():
                game[name][k].append(val)
        ix = np.flatnonzero(d["event"] == event)
        side = (d["team"][ix] == g["away"][i]).astype(int)
        require(set(d["team"][ix]) == {g["home"][i], g["away"][i]}, "team mapping")
        for name, prior in (("D1", d1), ("W24", d["points"])):
            laws = allocate(prior[ix], d["15"][ix], settings["reserve"], side, forecast)
            for k, (p, a) in laws.items():
                if k not in players[name]:
                    players[name][k] = (np.full_like(prior, np.nan), np.full_like(d["15"], np.nan))
                players[name][k][0][ix] = p
                players[name][k][1][ix] = a
    prev = HERE.parent / "teammates"
    ref = json.loads((prev / "gamebook.json").read_text())["results"]
    game_results = {}
    for k, rows in game.items():
        v = {key: np.asarray(values) for key, values in rows.items()}
        means = {key: values.mean() for key, values in v.items()}
        np.testing.assert_allclose(means["W224"], ref[k]["means"]["all"], rtol=0, atol=1e-12)
        pairs = [("all", key) for key in v if key != "all"] + [("market_fit", "simple")]
        game_results[k] = dict(means=means, tests=paired(g, v, pairs))
        print(k, means, flush=True)
    scores = {}
    for name, tab in players.items():
        pairs = [("all", key) for key in tab if key != "all"] + [("base", "raw")]
        scores[name] = evaluate(d, tab, pairs, np.ones(len(d["cut"]), bool))
        print(name, scores[name]["rps"]["means"], flush=True)
    tab, a, bars = inputs()
    pos = lookup(d, tab)
    tests = {}
    for h in LEADS:
        frame, ix = selected(tab, a, bars, h, pos)
        raw = {k: tail(p[ix], frame["strike"]) for k, (p, _) in players["D1"].items()}
        p = dict(
            revision=np.clip(
                frame["midpoint"] + np.clip(raw["all"] - raw["base"], -0.08, 0.08), 0, 1
            )
        )
        loss = metrics(frame, p, frame["paid"])
        execution = simulate(frame, execution_data(frame, bars, h), p, loss["tests"])
        tests[str(h)] = dict(
            conditional=metrics(frame, raw, frame["actual"]), settlement=loss, execution=execution
        )
        print(h, execution["passed"], flush=True)
    write(
        ROOT / "replay.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            gamebook=checksum(prev / "gamebook.json"),
            source=checksum(HERE.parent / "teamplay/data.json"),
            settings=settings,
            n=len(margin),
            rows=len(d1),
            games=game_results,
            points=scores,
            prices=tests,
        ),
    )


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    replay()
