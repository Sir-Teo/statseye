"""L1. A sensitivity analysis with perfect knowledge of final starters."""

import json
from datetime import datetime
from pathlib import Path

import numpy as np

from statseye.core import canonical, digest
from statseye.learn import ROLE
from statseye.nba_feeds import ET
from statseye.rotation_trial import VERSION, adjusted, features, five

from .arena.data import checksum, require
from .arena.metrics import intervals

HERE = Path(__file__).parent
ROOT = Path(".data")
CACHE = ROOT / "arena"
SLATES = ROOT / "lineups"


def read():
    decisions = CACHE / "nba.npz"
    baseline = CACHE / "b1-players-nba-partial.npz"
    results = json.loads((HERE / "arena/results.json").read_text())
    require(
        checksum(decisions) == results["games-nba"]["input"]
        and checksum(baseline) == results["b1-nba"]["players"]["partial"]["evidence"],
        "changed replay",
    )
    with np.load(baseline) as s, np.load(decisions) as d:
        ix = d["pg"]
        valid = (d["year"][ix] == 2027) & np.isfinite(d["margin"][ix])
        idx = ix[valid]
        require(
            np.array_equal(d["event"][idx], s["event"])
            and np.array_equal(d["pids"][valid], s["player"]),
            "alignment",
        )
        teams = np.where(d["px"][valid, ROLE.index("home")] == 1, d["home"][idx], d["away"][idx])
        r = {
            k: s[k]
            for k in s.files
            if k
            in ("event", "player", "cut", "minutes", "year", "min_linear_gate", "play_linear_gate")
        }
        r["ready"] = d["ready"][idx]
    assignments = {}
    files = {}
    for path in sorted(SLATES.glob("????????.json")):
        files[path.name] = checksum(path)
        for game in json.loads(path.read_text())["games"]:
            if game["gameStatus"] != 3 or not game["gameId"].startswith("002"):
                continue
            for side in ("homeTeam", "awayTeam"):
                t = game[side]
                key = (game["gameId"], str(t["teamId"]))
                require(key not in assignments, "duplicate team")
                assignments[key] = five({str(p["personId"]): p for p in t["players"]})
    starts = [assignments.get((g, t), set()) for g, t in zip(r["event"], teams, strict=True)]
    r["covered"] = np.array([bool(v) for v in starts])
    r["starter"] = np.array([p in v for p, v in zip(r["player"], starts, strict=True)])
    r["dates"] = np.array(
        [
            datetime.fromtimestamp(t + 1800, ET).day
            + 100 * datetime.fromtimestamp(t + 1800, ET).month
            for t in r["cut"]
        ]
    )
    require(len(files) == 49 and len(assignments) == 710, "incomplete archive")
    return r, files


def main():
    r, files = read()
    x = np.array(
        [
            features(*row)
            for row in zip(r["min_linear_gate"], r["play_linear_gate"], r["starter"], strict=True)
        ]
    )
    base, actual = r["min_linear_gate"], r["minutes"]

    def fit(mask):
        include = mask & r["covered"]
        z = x[include]
        return np.linalg.solve(z.T @ z + np.eye(z.shape[1]) * 25, z.T @ (actual - base)[include])

    train = r["dates"] <= 1119
    test = r["dates"] >= 1121
    require(r["ready"][train].max() < r["cut"][test].min(), "unreleased labels")
    w = fit(train)
    pred = np.array(
        [
            adjusted(w, m, p, s)
            for m, p, s in zip(base, r["play_linear_gate"], r["starter"], strict=True)
        ]
    )
    pred[~r["covered"]] = base[~r["covered"]]

    def stats(mask):
        u = mask & test
        a = abs(actual[u] - base[u])
        b = abs(actual[u] - pred[u])
        return dict(
            rows=int(u.sum()),
            games=len(set(r["event"][u])),
            baseline=float(a.mean()),
            conditional=float(b.mean()),
            paired=intervals(r["year"][u], r["cut"][u], a, {"trial": b}),
        )

    output = dict(
        training_rows=int(train.sum()),
        train_eligible=int((train & r["covered"]).sum()),
        heldout=stats(test),
        covered=stats(r["covered"]),
        starters=stats(r["starter"]),
        bench=stats(r["covered"] & ~r["starter"]),
        under_20=stats(base < 20),
        at_least_20=stats(base >= 20),
        trained_weights=w.tolist(),
        inputs=files,
        plan=checksum(HERE / "lineup-plan.md"),
        source=checksum(Path(__file__)),
    )
    h = output["heldout"]
    if h["baseline"] - h["conditional"] > 0.1:
        shadow = json.loads((CACHE / "minutes-2027.json").read_text())
        body = dict(
            version=VERSION,
            weights=fit(np.ones(len(base), bool)).tolist(),
            shadow=shadow["id"],
            through="2026-12-13T05:00:00Z",
            archive=digest(canonical(files)),
        )
        export = {**body, "id": digest(canonical(body))}
        (CACHE / "starter-2027.json").write_text(canonical(export))
        output["export"] = export
    (SLATES / "scores.json").write_text(json.dumps(output, sort_keys=True, indent=2) + "\n")
    for name, v in output.items():
        if isinstance(v, dict) and "paired" in v:
            print(
                name,
                v["rows"],
                v["games"],
                v["baseline"],
                v["conditional"],
                v["paired"]["weeks"],
                v["paired"]["pairs"]["trial"]["interval95"],
            )


if __name__ == "__main__":
    main()
