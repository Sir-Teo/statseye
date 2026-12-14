"""Offline NBA / NFL CPU comparison. See decisions.md. No credentials or live calls to models."""

import os

os.environ.update(OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",VECLIB_MAXIMUM_THREADS="1")

import argparse
import hashlib
import resource
import sys
import time
from collections import defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import duckdb
import numpy as np
from player_trials import run_players
from scipy.sparse import csr_matrix
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from threadpoolctl import threadpool_limits

URLS = {
    "nfl.csv": "https://raw.githubusercontent.com/nflverse/nfldata/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv",
    "props.csv": "https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl/resolve/4e6303ff614d49656ee110f8e73271aa5d52a799/pinnacle_player_props_nba_nhl_2026_10.csv",
}


def inputs(root, db):
    groups = defaultdict(list)
    for line in Path(__file__).with_name("trials.sha256").read_text().splitlines():
        expected, name = line.split()
        dest = root / name
        if name in URLS:
            url = URLS[name]
        else:
            table, year = name[:-8].split("-")
            source = "espn" if table == "betting_lines" else "stats"
            url = f"https://basketball-data.billmill.org/nba/{source}/{table}/season={year}/data.parquet"
            groups[table].append(str(dest))
        if not dest.exists():
            with urlopen(url, timeout=60) as r:
                payload = r.read()
            dest.write_bytes(payload)
        if hashlib.sha256(dest.read_bytes()).hexdigest() != expected:
            print("Changed source bytes:", name, "(live archive, historical cutoffs kept)")
    for name, paths in groups.items():
        db.read_parquet(paths, union_by_name=True).create_view(name)
    db.read_csv(str(root / "nfl.csv")).create_view("nfl")
    db.read_csv(str(root / "props.csv")).create_view("quotes")
    db.execute(
        """
    CREATE VIEW sched AS SELECT * FROM schedule WHERE game_id LIKE '002%'
      AND game_date <= DATE '2026-12-12';
    CREATE VIEW report AS
      SELECT i.game_id,i.team_id,i.player_id,i.status,report_time,start_time
      FROM injury_report i JOIN sched USING(game_id,season)
      WHERE report_time<=start_time-INTERVAL '30 minutes'
      QUALIFY report_time=max(report_time) OVER (PARTITION BY i.game_id);
    CREATE VIEW games AS
      SELECT s.season, s.game_date, s.game_id, s.home_team_id, s.away_team_id,
        coalesce(s.neutral_site,false) neutral, t.plus_minus margin, -b.close_spread line,
        b.close_home_moneyline mlh,b.close_away_moneyline mla
      FROM sched s JOIN team_game_logs t USING(season,game_id)
      LEFT JOIN betting_lines b ON b.game_id=s.game_id AND
        b.provider_id=if(s.season=2027,'100','odds_api_consensus')
      WHERE s.home_team_id=t.team_id;
    """
    )
    assert db.sql("select count(*),count(distinct game_id) from games").fetchone() == (6510, 6510)
    assert (
        db.sql(
            "select count(*) from report where report_time>start_time-interval '30 minutes'"
        ).fetchone()[0]
        == 0
    )


def nba_inputs(db):
    game_rows = db.sql("from games order by game_date,game_id").fetchall()
    roster = defaultdict(dict)
    for g, t, p, m, pts in db.sql(
        """select game_id,team_id,player_id,min,pts from player_game_logs
       where game_id like '002%' and game_date<=date '2026-12-12' order by player_id"""
    ).fetchall():
        roster[g, t][p] = (m, pts)
    reports = defaultdict(dict)
    for g, t, p, status in db.sql("select game_id,team_id,player_id,status from report").fetchall():
        reports[g, t][p] = status
    return game_rows, roster, reports


def nfl_inputs(db):
    return db.sql(
        """select season,gameday,game_id,home_team,away_team,location='Neutral',
       result,spread_line,home_moneyline,away_moneyline from nfl where game_type='REG'
       and season between 2012 and 2025 order by gameday,game_id"""
    ).fetchall()


def injury_effect(previous, states):
    # Model lost role using only the prior ten team games, including nonappearances.
    absence = {"Out": 1, "Doubtful": 0.85, "Questionable": 0.5, "Probable": 0.1}
    missing = []
    for player, state in sorted(states.items()):
        stats = [box.get(player, (0, 0)) for box in previous]
        if stats:
            m, pts = map(sum, zip(*stats, strict=False))
            weight = absence.get(state, 0) / len(stats)
            missing.append((m * weight, pts * weight))
    return [
        sum(x[0] for x in missing),
        sum(x[1] for x in missing),
        max((x[1] for x in missing), default=0),
    ]


def game_features(rows, sport, roster=None, reports=None):
    # The two online strength measures update ONLY after the pregame row is saved.
    previous_season = None
    strength = defaultdict(float)
    priced = defaultdict(float)
    result = []
    for season, date, g, h, v, neutral, margin, line, _mh, _ma in rows:
        if season != previous_season:
            for table in (strength, priced):
                for t in table:
                    table[t] *= 0.5
            previous_season = season
            recent = defaultdict(lambda: deque(maxlen=10))
            minutes = defaultdict(lambda: deque(maxlen=10))
            last = {}

        def team(t, date=date, last=last, recent=recent):
            days = (date - last[t]).days if t in last else 10
            assert days > 0
            form = list(recent[t])
            return np.array(
                [
                    sum(form) / max(1, len(form)),
                    sum(form[-3:]) / max(1, len(form[-3:])),
                    min(days, 10),
                    int(days <= 1),
                    int(days <= 5),
                ]
            )

        bonus = 0 if neutral else 2
        rating = strength[h] - strength[v] + bonus
        lagged = priced[h] - priced[v] + bonus
        diff = team(h) - team(v)
        missing = np.zeros(3)
        if sport == "NBA":
            missing = np.subtract(
                injury_effect(minutes[h], reports.get((g, h), {})),
                injury_effect(minutes[v], reports.get((g, v), {})),
            )
        if line is not None and margin != 0:
            result.append(
                [
                    season,
                    date.toordinal(),
                    int(margin > 0),
                    line,
                    rating,
                    *diff,
                    *missing,
                    lagged,
                    margin,
                ]
            )
        for t, sign in ((h, 1), (v, -1)):
            recent[t].append(sign * margin)
            last[t] = date
            if sport == "NBA":
                minutes[t].append(roster[g, t])
            strength[t] += sign * 0.06 * (margin - rating)
            if line is not None:
                priced[t] += sign * 0.20 * (line - lagged)
    return np.array(result, dtype=float)


def paired(dates, delta):
    _, idx = np.unique((dates - 1) // 7, return_inverse=True)
    sums, counts = np.bincount(idx, weights=delta), np.bincount(idx)
    draw = np.random.default_rng(474).integers(len(sums), size=(4000, len(sums)))
    low, high = np.quantile(sums[draw].sum(1) / counts[draw].sum(1), [0.025, 0.975])
    return f"{delta.mean():+.6f} [{low:+.6f},{high:+.6f}]"


def losses(y, p):
    p = np.clip(p, 1e-8, 1 - 1e-8)
    return -np.log(np.where(y, p, 1 - p))


def game_test(rows, sport):
    # Columns: season, day, win, line, rating, form10, form3, rest, B2B, short rest,
    # missing minutes, missing points, max missing scorer, prior market rating, actual margin.
    basic = list(range(4, 10))
    full = basic + ([10, 11, 12] if sport == "NBA" else [])
    specs = {
        "rating": [4],
        "form": basic,
        "context": full,
        "boost": full,
        "prior_prices": full + [13],
        "spread": [3],
        "hybrid": [3] + full + [13],
    }
    if sport == "NFL":
        del specs["context"]
    start = 2025 if sport == "NBA" else 2021
    target = rows[rows[:, 0] >= start]
    preds = defaultdict(list)
    timing = defaultdict(lambda: np.zeros(2))
    for end in np.unique(target[:, 0]):
        train = rows[rows[:, 0] < end]
        test = target[target[:, 0] == end]
        assert train[:, 1].max() < test[:, 1].min()
        for name, cols in specs.items():
            X, Z = train[:, cols], test[:, cols]
            model = (
                HistGradientBoostingClassifier(
                    max_iter=75,
                    max_leaf_nodes=9,
                    learning_rate=0.055,
                    l2_regularization=8,
                    min_samples_leaf=65,
                    early_stopping=False,
                    random_state=7,
                )
                if name == "boost"
                else make_pipeline(
                    StandardScaler(),
                    FunctionTransformer(csr_matrix),
                    LogisticRegression(C=0.1, max_iter=500),
                )
            )
            t = time.perf_counter()
            model.fit(X, train[:, 2])
            u = time.perf_counter()
            p = model.predict_proba(Z)[:, 1]
            timing[name] += [u - t, time.perf_counter() - u]
            assert np.isfinite(p).all()
            preds[name].extend(p)
            if name == "context":
                outage = Z.copy()
                outage[:, -3:] = 0
                preds["feed_hidden"].extend(model.predict_proba(outage)[:, 1])
        # Exploratory secondary target. Regress historical spreads on features from
        # before each game. Use the spread-only calibration fit on past years.
        t = time.perf_counter()
        cols = full + [13]
        teacher = make_pipeline(
            StandardScaler(),
            FunctionTransformer(csr_matrix),
            Ridge(alpha=50, solver="lsqr", tol=1e-8),
        )
        teacher.fit(train[:, cols], train[:, 3])
        calibration = make_pipeline(
            StandardScaler(), FunctionTransformer(csr_matrix), LogisticRegression(C=0.1, max_iter=500)
        )
        calibration.fit(train[:, [3]], train[:, 2])
        u = time.perf_counter()
        estimated = teacher.predict(test[:, cols])
        preds["learn_spread"].extend(calibration.predict_proba(estimated[:, None])[:, 1])
        timing["learn_spread"] += [u - t, time.perf_counter() - u]
        if sport == "NBA":
            blank = test[:, cols].copy()
            blank[:, 6:9] = 0.0
            preds["learn_hidden"].extend(
                calibration.predict_proba(teacher.predict(blank)[:, None])[:, 1]
            )
    preds = {k: np.array(v) for k, v in preds.items()}
    print(
        sport,
        "train+predict milliseconds across folds",
        ", ".join(f"{k} {v[0]*1000:.1f}+{v[1]*1000:.1f}" for k, v in timing.items()),
    )
    for label, mask in [("all completed test seasons", target[:, 0] < 2027)] + [
        (str(int(e)), target[:, 0] == e) for e in np.unique(target[:, 0])
    ]:
        d, y = target[mask, 1], target[mask, 2]
        print(sport, label, len(y), "log loss, Brier, accuracy (ties count half)")
        errors = {}
        for name, probs in preds.items():
            p = probs[mask]
            errors[name] = losses(y, p)
            acc = np.mean(np.where(p == 0.5, 0.5, (p > 0.5) == y))
            print(f"  {name:14s} {errors[name].mean():.6f} {np.mean((y-p)**2):.6f} {acc:.3%}")
        if label in ("all completed test seasons", "2027"):
            best = "context" if sport == "NBA" else "form"
            pairs = [
                ("boost", best),
                ("prior_prices", best),
                ("spread", "prior_prices"),
                ("hybrid", "spread"),
                ("learn_spread", "prior_prices"),
                ("learn_spread", "spread"),
            ]
            if sport == "NBA":
                pairs += [
                    ("context", "form"),
                    ("feed_hidden", "form"),
                    ("learn_hidden", "learn_spread"),
                ]
            for a, b in pairs:
                print("  delta", a, "minus", b, paired(d, errors[a] - errors[b]))
    return target, preds


def prices(db, target, preds):
    # Archive labels, not synchronized quotes. No T-30 features in opening prices.
    for season in (2026, 2027):
        rows = db.sql(
            f"""
          SELECT g.game_date,g.margin,b.open_home_moneyline,b.open_away_moneyline,
             b.close_home_moneyline,b.close_away_moneyline
          FROM games g LEFT JOIN betting_lines b ON b.game_id=g.game_id AND b.provider_id='100'
          WHERE g.season={season} ORDER BY g.game_date,g.game_id
        """
        ).fetchall()
        table = np.array([(day.toordinal(), margin, *nums) for day, margin, *nums in rows], float)
        subset = target[:, 0] == season
        assert np.array_equal(table[:, :2], target[subset][:, [1, 14]])
        ok = np.isfinite(table).all(1)
        d = table[ok, 0]
        y = (table[ok, 1] > 0).astype(int)
        quotes = table[ok, 2:]
        assert (abs(quotes) >= 100).all()
        implied = np.where(quotes > 0, 100.0, abs(quotes)) / (100 + abs(quotes))
        op, cl = (implied[:, i] / implied[:, i : i + 2].sum(1) for i in (0, 2))
        options = {
            "open": op,
            "close": cl,
            "spread": preds["spread"][subset][ok],
            "learn_spread": preds["learn_spread"][subset][ok],
        }
        # Fixed small log-odds correction. A sensitivity check, no test-set fit.
        for key in ("spread", "learn_spread"):
            p = options[key]
            options["90% close + 10% " + key] = expit(
                0.9 * np.log(cl / (1 - cl)) + 0.1 * np.log(p / (1 - p))
            )
        print(
            "NBA moneylines", season, len(y), "log loss, Brier, paired log loss difference vs close"
        )
        for name, p in options.items():
            loss = losses(y, p)
            print(
                name,
                round(loss.mean(), 6),
                round(np.mean((p - y) ** 2), 6),
                paired(d, loss - losses(y, cl)),
            )


def main(folder, task):
    with duckdb.connect(config={"threads": 1, "memory_limit": "512MB"}) as db, threadpool_limits(
        limits=1
    ):
        inputs(folder, db)
        start = time.perf_counter()
        nba, roster, reports = nba_inputs(db)
        if task in ("games", "all"):
            from adjustment import compare

            features = game_features(nba, "NBA", roster, reports)
            target, preds = game_test(features, "NBA")
            compare(nba, roster, reports, features, preds, paired, losses)
            prices(db, target, preds)
            nfl = nfl_inputs(db)
            game_test(game_features(nfl, "NFL"), "NFL")
        if task in ("players", "all"):
            run_players(db, paired, roster, reports)
        print(
            "Analysis wall seconds (cached files, excluding imports and setup)",
            round(time.perf_counter() - start, 2),
        )
        print(
            "Peak RSS MiB",
            round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                / (1048576 if sys.platform == "darwin" else 1024),
                1,
            ),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--task", choices=("games", "players", "all"), default="all")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        folder = args.cache or Path(tmp)
        folder.mkdir(exist_ok=True, parents=True)
        main(folder, args.task)
