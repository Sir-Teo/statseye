"""Prospective scoring, using only the first eligible results and book refreshes."""

from collections import Counter, defaultdict

import numpy as np

from research.arena.data import require
from research.retention.books import SEC, observe
from research.teamplay.games import grade
from research.teamplay.players import losses
from statseye.core import instant

from .project import game, hashes, summarize


def box_score(teams, box):
    require(set(teams) == set(box["teams"]) and len(set(teams)) == 2, "changed participants")
    y = tuple(box["teams"][k]["pts"] for k in teams)
    require(all(type(x) is int and x >= 0 for x in y) and y[0] != y[1], "invalid final")
    return y


def score_games(settings, row, y):
    laws = game(settings, row["estimates"], row["quotes"])
    require(summarize(laws) == row["laws"], "changed game prediction")
    scores = {}
    for k, m in laws.items():
        _, values = grade(m, y)
        scores[k] = {name: float(v) for name, v in values.items()}
        scores[k]["brier"] = (row["laws"][k]["winner"] - int(y[0] > y[1])) ** 2
    for kind, _, _, p, _ in row["quotes"]:
        if kind == "winner":
            scores["midpoint"] = dict(
                winner=float(-np.log(p if y[0] > y[1] else 1 - p)),
                brier=(p - int(y[0] > y[1])) ** 2,
            )
    require(all(np.isfinite(x) for v in scores.values() for x in v.values()), "unscorable score")
    return scores


def labels(panel, box):
    y = []
    observed = box["players"]
    require(
        {v["team_id"] for v in observed.values() if v["min"] > 0} == set(panel["teams"]),
        "partial player box",
    )
    for pid, team in zip(panel["ids"], panel["teams"], strict=True):
        r = observed.get(pid)
        if r is None or r["team_id"] != team or r["min"] <= 0:
            y.append([0, 0])
            continue
        require(type(r["pts"]) is int and 0 <= r["pts"] < 128, "invalid player points")
        y.append([1, r["pts"]])
    return np.array(y)


def score_players(panel, box, questions):
    y = labels(panel, box)
    points = {}
    for name, d in panel["forecasts"].items():
        models = {k: (np.array(m), np.array(p)) for k, (m, p) in d.items()}
        for metric, v in losses(dict(y=y), models).items():
            points[name + "/" + metric] = {k: float(np.nansum(x)) for k, x in v.items()}
    pos = {k: i for i, k in enumerate(panel["ids"])}
    brier = defaultdict(float)
    n = 0
    for line in questions["lines"]:
        i = pos[line["player"]]
        if not y[i, 0]:
            continue
        n += 1
        outcome = int(y[i, 1] >= line["strike"])
        brier["midpoint"] += (line["mid"] - outcome) ** 2
        for name, values in line["probs"].items():
            for k, p in values.items():
                brier[name + "/" + k] += (p - outcome) ** 2
    return dict(
        candidates=len(y),
        played=int(y[:, 0].sum()),
        lines=n,
        point_sums=points,
        brier_sums=dict(brier),
    )


def delays(db, row, at, watermark):
    out = {}
    signals = row["questions"]["signals"]
    lines = {r["key"]: r for r in row["questions"]["lines"]}
    for lag in (1, 3, 5):
        target = instant(row["deadline"]) + lag * 60 * SEC
        # W152 uses a fixed five-minute offset. Align its target, retaining
        # its 90-second response window, book identity and watermark checks.
        records = observe(db, row["event"], target - 300 * SEC, list(lines.values()), at, watermark)
        by_key = {r["key"]: r for r in records["outcomes"]}
        for name, order in signals.items():
            r = by_key[order["key"]]
            ask = r["ask"]
            side = order["side"]
            out[f"{name}/{lag}"] = dict(
                books=hashes(records["books"]),
                status=r["status"],
                possible=bool(ask and ask[side] <= order["limit"] + 1e-9),
                movement=None
                if not ask
                else (1 - 2 * side) * (r["target"] - lines[r["key"]]["mid"]),
            )
    return out


def report(grades):
    games = defaultdict(list)
    points = Counter()
    counts = Counter()
    prices = defaultdict(list)
    for r in grades:
        if r["void"]:
            counts["void"] += 1
            continue
        lead = r["lead"]
        table = r["game"]
        for name, metrics in table.items():
            for metric, v in metrics.items():
                games[f"{lead}/{name}/{metric}"].append(v)
                if name != "all":
                    games[f"{lead}/all_vs_{name}/{metric}"].append(table["all"][metric] - v)
        if "points" not in r:
            continue
        x = r["points"]
        for k in ("candidates", "played", "lines"):
            counts[k] += x[k]
        for key, vals in x["point_sums"].items():
            size = x["played" if "/conditional_" in key else "candidates"]
            for name, v in vals.items():
                points[key + "/" + name] += v
                counts[key + "/" + name] += size
                if name != "all":
                    points[key + "/all_vs_" + name] += vals["all"] - v
                    counts[key + "/all_vs_" + name] += size
        for key, v in x["brier_sums"].items():
            points["brier/" + key] += v
            counts["brier/" + key] += x["lines"]
            if key != "midpoint":
                points["brier/" + key + "_vs_midpoint"] += v - x["brier_sums"]["midpoint"]
                counts["brier/" + key + "_vs_midpoint"] += x["lines"]
        for key, item in r["prices"].items():
            prices[key].append(item)
    return dict(
        games={k: dict(n=len(v), mean=sum(v) / len(v)) for k, v in games.items()},
        points={k: dict(n=counts[k], mean=v / counts[k]) for k, v in points.items() if counts[k]},
        volume={k: counts[k] for k in ("void", "candidates", "played", "lines")},
        delayed={
            k: dict(
                signals=len(v),
                seen=sum(x["movement"] is not None for x in v),
                at_limit=sum(x["possible"] for x in v),
                mean_move=float(np.mean([x["movement"] for x in v if x["movement"] is not None]))
                if any(x["movement"] is not None for x in v)
                else None,
            )
            for k, v in prices.items()
        },
    )
