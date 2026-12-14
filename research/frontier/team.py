"""Forward-only score and total features, shared by basketball and football."""

import csv
import json
import time
from collections import defaultdict, deque
from pathlib import Path

import duckdb
import numpy as np

from research.arena.data import HERE, checksum, files, load, require
from research.arena.metrics import fold_indices, intervals, ordered_inputs
from statseye.learn import _fit, scores
from statseye.nba_features import CONSENSUS

from .archive import PLAN, ROOT, check


def inputs(d, tag):
    games = {}
    prices = {}
    root = Path(".data")
    pins = files(HERE / ("early.sha256" if tag == "older" else "../trials.sha256"))
    if tag == "nfl":
        require(checksum(root / "nfl.csv") == pins["nfl.csv"], "NFL changed")
        with (root / "nfl.csv").open() as stream:
            for r in csv.DictReader(stream):
                if r["game_type"] == "REG" and 2019 <= int(r["season"]) <= 2025:
                    games[r["game_id"]] = int(r["home_score"]), int(r["away_score"])
                    prices[r["game_id"]] = float(r["spread_line"]), float(r["total_line"])
    else:
        directory = root / ("arena/earlier" if tag == "older" else "nba")
        providers = [CONSENSUS, "sbr" if tag == "older" else "100"]
        with duckdb.connect(config={"threads": 1}) as db:
            for year in np.unique(d["year"]):
                team = directory / f"team_game_logs-{year}.parquet"
                book = directory / f"betting_lines-{year}.parquet"
                for f in (team, book):
                    require(checksum(f) == pins[f.name], f"changed {f.name}")
                for g, team_id, points in db.execute(
                    """SELECT game_id,team_id,pts
                        FROM read_parquet(?) WHERE game_id LIKE '002%'""",
                    [str(team)],
                ).fetchall():
                    sides = games.setdefault(g, {})
                    require(team_id not in sides, "duplicate team")
                    sides[team_id] = points
                for g, line, total in db.execute(
                    """SELECT game_id,-close_spread,close_total
                    FROM read_parquet(?) WHERE provider_id IN (?,?) AND close_spread IS NOT NULL
                    QUALIFY row_number() OVER(PARTITION BY game_id ORDER BY provider_id=? DESC)=1""",
                    [str(book), *providers, CONSENSUS],
                ).fetchall():
                    prices[g] = (line, total)
    totals = np.full(len(d["cut"]), np.nan)
    market = totals.copy()
    for i, g in enumerate(d["event"]):
        if np.isfinite(d["margin"][i]):
            h, a = games[g] if tag == "nfl" else (games[g][d[k][i]] for k in ("home", "away"))
            require(h - a == d["margin"][i], "score mismatch")
            totals[i] = h + a
        if np.isfinite(d["spread"][i]):
            margin, line = prices[g]
            require(margin == d["spread"][i], "archive spread mismatch")
            market[i] = line
    return totals, market


def history(d, totals, market, nfl=False):
    """Construct features from dated releases. Offense and defense are points
    above average scored and conceded, respectively. Never read the current score."""
    ordered_inputs(d)
    avg, window, step = (45.0, 6, 0.105) if nfl else (220.0, 15, 0.05)
    smooth = 1 / (window * 10)
    teams = defaultdict(lambda: np.zeros(3))
    games = defaultdict(lambda: deque(maxlen=window))
    year = None
    order = np.argsort(d["ready"], kind="stable")
    pos = 0
    rows = []
    for i, cut in enumerate(d["cut"]):
        while pos < len(order) and d["ready"][order[pos]] <= cut:
            j = order[pos]
            pos += 1
            home, away = d["home"][j], d["away"][j]
            h, a = teams[home], teams[away]
            total = totals[j]
            require(np.isfinite(total), "missing released score")
            margin = d["margin"][j] - d["bonus"][j]
            hd = (total + margin - avg) * 0.5
            ad = (total - margin - avg) * 0.5
            games[home].append([hd, ad])
            games[away].append([ad, hd])
            dh = hd - h[0] - a[1]
            da = ad - a[0] - h[1]
            h[:2] += step * np.array([dh, da])
            a[:2] += step * np.array([da, dh])
            h[:2] *= 1 - step * 0.1
            a[:2] *= 1 - step * 0.1
            if d["released"][j] <= cut and np.isfinite(market[j]):
                diff = market[j] - avg - h[2] - a[2]
                h[2] += step * 2 * diff
                a[2] += step * 2 * diff
            avg += smooth * (total - avg)
        if year != d["year"][i]:
            year = d["year"][i]
            games.clear()
            for team in teams.values():
                team *= 0.5
        home, away = d["home"][i], d["away"][i]
        h, a = teams[home], teams[away]

        def recent(team):
            v = games[team]
            return np.sum(v, axis=0) / (len(v) + 3) if v else np.zeros(2)

        rh, ra = recent(home), recent(away)
        rows.append(
            [
                avg,
                rh.sum() + ra.sum(),
                rh[0] + ra[1] - rh[1] - ra[0],
                h[0] + a[1] + a[0] + h[1],
                h[0] + a[1] - a[0] - h[1],
                h[2] + a[2],
            ]
        )
    return np.array(rows)


def predictions(d, features, target, years, total):
    out = {k: np.full(len(target), np.nan) for k in ("control", "rolling", "adjusted", "lagged")}
    avg = features[:, 0] if total else np.zeros(len(target))
    x = d["gx"]
    for year in years:
        train, test = fold_indices(d, year)
        for k, s in zip(out, [1, 3, 5, 6], strict=True):
            if total and k == "control":
                out[k][test] = avg[test]
                continue
            design = np.column_stack((x, features[:, 1:s]))
            names = range(design.shape[1])
            model = _fit(design[train], (target - avg)[train, None], names, 50)[0]
            out[k][test] = avg[test] + scores(model, design[test], names)
    return out


def summarize(d, pred, target, market, selected, boot):
    mask = selected & np.isfinite(pred["control"])
    err = {k: v[mask] - target[mask] for k, v in pred.items()}
    paired = mask & np.isfinite(market)
    out = dict(
        n=int(mask.sum()),
        mae={k: float(np.abs(v).mean()) for k, v in err.items()},
        rmse={k: float(np.sqrt(np.mean(v**2))) for k, v in err.items()},
        priced=int(paired.sum()),
        matched_mae={
            k: float(np.abs(v[paired] - target[paired]).mean())
            for k, v in {**pred, "archive": market}.items()
        },
    )
    if boot:
        out["paired"] = intervals(
            d["year"][mask],
            d["cut"][mask],
            np.abs(err.pop("control")),
            {k: np.abs(v) for k, v in err.items()},
        )
    return out


def run(tag, years):
    start = time.monotonic()
    d = load(Path(".data/arena"), tag)
    totals, lines = inputs(d, tag)
    x = history(d, totals, lines, tag == "nfl")
    saved = dict(event=d["event"], cut=d["cut"], features=x, totals=totals, lines=lines)
    result = {}
    for name, target, market in [("total", totals, lines), ("margin", d["margin"], d["spread"])]:
        p = predictions(d, x, target, years, name == "total")
        saved.update({name + "_" + k: v for k, v in p.items()})
        result[name] = dict(
            full=summarize(d, p, target, market, d["year"] < 2027, True),
            seasons={
                year: summarize(d, p, target, market, d["year"] == year, False) for year in years
            },
        )
        print(tag, name, result[name]["full"]["matched_mae"])
    np.savez(ROOT / f"team-{tag}.npz", **saved)
    result["seconds"] = time.monotonic() - start
    return result


if __name__ == "__main__":
    check()
    report = dict(
        plan=PLAN,
        nba=run("nba", [2025, 2026, 2027]),
        older=run("older", [2020, 2021]),
        nfl=run("nfl", [2022, 2023, 2024, 2025]),
    )
    (ROOT / "team.json").write_text(json.dumps(report, indent=2, allow_nan=False))
