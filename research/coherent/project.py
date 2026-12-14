"""Cutoff-time inference and scoring of immutable player forecasts."""

from collections import defaultdict

import numpy as np

from research.arena.data import require
from research.calibration.props import STATS
from research.conditional.aggregate import collapse
from research.joint.pilot import setup as matrices
from research.price_trial.export import smooth
from research.price_trial.project import load
from research.retention.books import histories, valid
from statseye.conditioning import adjust_mass, location_scale, stabilize
from statseye.counts import balanced_subset
from statseye.exchange import SERIES

from .replay import components, cubes, threes, triples


def parameters():
    export, raw, _ = matrices()
    require(tuple(export["stats"]) == STATS, "stat order")
    tables = np.zeros((5, 5, 6, 6))
    for i, x in enumerate(STATS):
        for j in range(i + 1, len(STATS)):
            tables[i, j] = raw[x + "_" + STATS[j]]
            tables[j, i] = tables[i, j].T
    z = np.arange(6) - 2.5
    corr = stabilize(z @ tables @ z / (6 * (z @ z)) + np.eye(5))[0]
    return dict(weights=load()["weights"], corr=corr, rank=cubes(tables), density=tables[0, 3])


def offers(db, event, deadline, watermark):
    books = histories(db, event, deadline, watermark)
    lines = []
    sources = {}
    for series, history in sorted(books.items()):
        h, f = history[0]
        sources[series] = dict(hash=h, valid=valid(f, deadline))
        if not valid(f, deadline):
            continue
        age = (deadline - f.published_at).total_seconds() / 60
        for key, (pid, line, yes, no) in sorted(f.data["quotes"].items()):
            width = yes + no - 1
            require(
                key.startswith(series + "-")
                and line >= 0.5
                and line % 1 == 0.5
                and 0 < yes < 1
                and 0 < no < 1
                and width >= -1e-9
                and 0 <= age <= 2,
                "invalid quote",
            )
            if width <= 0.050000001:
                lines.append(
                    dict(
                        player=pid,
                        key=key,
                        stat=SERIES[series],
                        strike=int(line + 0.5),
                        mid=(1 + yes - no) / 2,
                        width=max(0.0, width),
                        age=age,
                    )
                )
    return sources, lines


def player(params, raw, context):
    prior = {k: smooth(np.asarray(raw[k], float)[None], params["weights"][k])[0] for k in STATS}
    stat = []
    inputs = []
    q = []
    noise = []
    for v in context:
        k = v["stat"]
        require(k != "pra" and 0 < v["strike"] < len(prior[k]), "invalid component threshold")
        stat.append(STATS.index(k))
        inputs.append(prior[k][v["strike"] :].sum())
        q.append(v["mid"])
        noise.append(0.01 * max(1.0, v["width"] * 100) ** 2 * (1 + v["age"]))
    shift = location_scale(inputs, stat, q, noise, params["corr"])
    parts = components(prior, shift)
    a, b, c, _ = parts
    n = len(prior["pra"])
    total = dict(
        W24=prior["pra"],
        cross=adjust_mass(prior["pra"], *shift[4]),
        independent=collapse(np.convolve(a, np.convolve(b, c)), n),
    )
    for name, model in triples(parts, params["rank"]).items():
        total[name] = collapse(model.sum_mass(), n)
    require(
        all((v > 0).all() and abs(v.sum() - 1) < 1e-9 for v in total.values()), "bad player mass"
    )
    return dict(
        parts=[v.tolist() for v in parts],
        total={k: v.tolist() for k, v in total.items()},
        context=len(q),
    )


def project(params, roster, lines):
    grouped = defaultdict(list)
    for v in lines:
        if v["stat"] != "pra":
            grouped[v["player"]].append(v)
    return {
        pid: dict(team=p["team"], **player(params, p["mass"], grouped[pid]))
        for pid, p in sorted(roster.items())
    }


def vector(params, parts, y):
    a, b, c, f = parts
    p, r, s, m = y
    require(
        p >= 3 * m
        and all(type(x) is int and 0 <= x < len(v) for x, v in zip(y, parts, strict=True)),
        "impossible player outcome",
    )
    three = dict(independent=a[p] * b[r] * c[s])
    three.update({k: v.probability(p, r, s) for k, v in triples(parts, params["rank"]).items()})
    joint = threes(a, f, params["density"])
    weighted = balanced_subset(a, f, units=3, weighted=True)
    four = dict(
        independent=three["independent"] * f[m],
        legal=b[r] * c[s] * joint["legal"][p, m],
        tree=three["tree"] * joint["constrained"][p, m] / a[p],
        fitted=three["fitted"] * joint["constrained"][p, m] / a[p],
        weighted=three["fitted"] * weighted[p, m] / a[p],
    )
    require(min(*three.values(), *four.values()) > 0, "zero probability")
    return {
        k: {name: float(-np.log(v)) for name, v in values.items()}
        for k, values in [("three", three), ("four", four)]
    }


def score(row, params, box):
    require(
        {p["team_id"] for p in box.values() if p["min"] > 0} == set(row["teams"]), "incomplete box"
    )
    questions = defaultdict(list)
    for v in row["lines"]:
        if v["stat"] == "pra":
            questions[v["player"]].append(v)
    players = {}
    for pid, v in row["players"].items():
        y = box.get(pid)
        if not y or y["min"] == 0:
            continue
        require(y["min"] > 0 and y["team_id"] == v["team"], "bad participation")
        actual = [y[k] for k in STATS[:4]]
        require(all(float(x).is_integer() for x in actual), "non-integral counts")
        counts = [int(x) for x in actual]
        total = sum(counts[:3])
        result = vector(params, [np.array(p) for p in v["parts"]], counts)
        group = "no_context" if not v["context"] else ("quoted" if questions[pid] else "missing")
        masses = {k: np.array(p) for k, p in v["total"].items()}
        n = len(masses["W24"])
        result.update(
            group=group,
            rps={
                k: float(((p.cumsum()[:-1] - (np.arange(n - 1) >= total)) ** 2).sum())
                for k, p in masses.items()
            },
            exact={k: float(-np.log(p[min(total, n - 1)])) for k, p in masses.items()},
            brier=[],
        )
        if v["context"]:
            for quote in questions[pid]:
                if abs(quote["width"] - 0.01) > 1e-9:
                    continue
                t = quote["strike"]
                require(t < n, "strike above overflow threshold")
                values = dict(midpoint=quote["mid"], **{k: p[t:].sum() for k, p in masses.items()})
                result["brier"].append(
                    {k: float((p - (total >= t)) ** 2) for k, p in values.items()}
                )
        players[pid] = result
    require(players, "no covered appearances")
    return dict(graded=players, withdrawn=len(row["players"]) - len(players))


def summarize(grades):
    players = [p for game in grades for p in game["graded"].values()]

    def means(rows):
        return {k: float(np.mean([row[k] for row in rows])) for k in rows[0]} if rows else {}

    reports = {}
    for group in ("all", "context", "missing", "quoted", "no_context"):
        selected = [
            p
            for p in players
            if group in ("all", p["group"]) or (group == "context" and p["group"] != "no_context")
        ]
        reports[group] = dict(
            n=len(selected),
            **{k: means([p[k] for p in selected]) for k in ("three", "four", "rps", "exact")},
        )
    tight = [v for p in players for v in p["brier"]]
    return dict(
        appearances=len(players),
        withdrawn=sum(g["withdrawn"] for g in grades),
        tight=len(tight),
        brier=means(tight),
        scores=reports,
    )
