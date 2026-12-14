"""Past-only player models and a compact empirical distribution lookup."""

import time
from collections import defaultdict, deque

import numpy as np
from scipy.linalg import solve
from scipy.linalg.blas import dgemm
from scipy.special import pdtr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.preprocessing import StandardScaler

STATS = ["Points", "Rebounds", "Assists", "Threes Made", "Pts & Rebs & Asts"]
OUTPUT = ["pts", "reb", "ast", "fg3m", "pra"]
BASE = [
    "home_side",
    "new_team",
    "gap",
    "mean3_min",
    "last_min",
    "sd_min",
    "mean10_min",
    "mean30_min",
    "mean10_fga",
    "mean30_fga",
    "mean10_fg3a",
    "mean10_fta",
]
for col in OUTPUT:
    BASE += [f"mean3_{col}", f"mean10_{col}", f"mean30_{col}", f"rate_{col}"]
EXTRA = [
    "team_seen",
    "tag_out",
    "tag_question",
    "tag_likely",
    "lost_minutes",
    "lost_points",
    "big_loss",
]


def build(db, roster, reports):
    # Build role features from the previous ten TEAM games, even if a player sat.
    team = defaultdict(lambda: deque(maxlen=10))
    lost = {}
    for g, h, v in db.sql(
        "select game_id,home_team_id,away_team_id from games order by game_date,game_id"
    ).fetchall():
        for t in (h, v):
            hist = team[t]
            states = reports.get((g, t), {})
            missing = {}
            if hist:
                for p, state in sorted(states.items()):
                    if state == "Out":
                        missing[p] = np.mean([box.get(p, (0.0, 0.0)) for box in hist], axis=0)
            total = sum(missing.values(), np.zeros(2))
            for p in roster[g, t]:
                other = total - missing.get(p, 0)
                state = states.get(p)
                lost[g, p] = [
                    bool(states),
                    state == "Out",
                    state in ("Doubtful", "Questionable"),
                    state in ("Available", "Probable"),
                    *other,
                    max((m[0] for q, m in missing.items() if q != p), default=0.0),
                ]
            hist.append(roster[g, t])
    # Only participation is conditioned on. No current stats or actual minutes as features.
    windows = ", ".join(
        f"avg({c}) over w{k} as mean{k}_{c}"
        for k in (3, 10, 30)
        for c in ["min", "fga", "fg3a", "fta"] + OUTPUT
    )
    rates = ", ".join(
        f"(mean30_{c}*n30+{prior}*50)/(mean30_min*n30+50) rate_{c}"
        for c, prior in zip(OUTPUT, [0.46, 0.18, 0.10, 0.05, 0.74], strict=False)
    )
    df = db.sql(
        f"""
      WITH logs AS (
        SELECT p.season,p.game_date,p.game_id,p.player_id,p.team_id,p.opp_team_id,
          (p.team_id=s.home_team_id)::int home_side, min, fga,fg3a,fta,
          pts,reb,ast,fg3m,pts+reb+ast as pra
        FROM player_game_logs p JOIN sched s USING (game_id,season)
      ), prior AS (
        SELECT *,count(*) over w30 n30,lag(min) over w30 last_min,
          stddev_pop(min) over w10 sd_min,
          (team_id!=lag(team_id) over w30)::int new_team,
          least(60,game_date-lag(game_date) over w30) gap,
          {windows} FROM logs
        WINDOW w3 AS (PARTITION BY player_id ORDER BY game_date ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING),
               w10 AS (PARTITION BY player_id ORDER BY game_date ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING),
               w30 AS (PARTITION BY player_id ORDER BY game_date ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING)
      )
      SELECT *,{rates} FROM prior WHERE n30>=10 ORDER BY game_date,game_id,player_id
    """
    ).fetchnumpy()
    keys = list(zip(df["game_id"], df["player_id"], strict=False))
    assert len(set(keys)) == len(keys) and np.min(df["gap"]) > 0
    x = np.column_stack([*(df[k] for k in BASE), np.asarray([lost[k] for k in keys])])
    assert np.isfinite(x).all()
    return df, keys, x


def quotes(db, keys):
    # Same normalization and restricted matchup join as bench.check_props.
    rows = db.sql(
        """
      WITH p AS (
        SELECT a.game_id,a.player_id,a.game_date,s.name,t.full_name AS team,v.full_name AS opp
        FROM player_game_logs a JOIN player_seasons s USING(season,player_id)
        JOIN team_seasons t USING(season,team_id)
        JOIN team_seasons v ON a.season=v.season AND a.opp_team_id=v.team_id
        WHERE a.season=2027 AND a.game_id LIKE '002%'
      )
      SELECT q.prop_id,p.game_id,p.player_id,q.stat,q.close_line,q.close_under/(q.close_over+q.close_under),
             q.actual
      FROM quotes q JOIN p ON p.game_date=(q.start_time_utc AT TIME ZONE 'America/New_York')::date
      AND p.team IN (q.home_team,q.away_team) AND p.opp IN (q.home_team,q.away_team)
      AND regexp_replace(lower(strip_accents(p.name)), ' (jr[.]?|iii)$', '')=
          regexp_replace(lower(strip_accents(q.player)), ' (jr[.]?|iii)$', '')
      WHERE q.league='NBA' ORDER BY q.prop_id
    """
    ).fetchall()
    assert len(rows) == len(set(r[0] for r in rows)) == 2278
    lookup = {k: i for i, k in enumerate(keys)}
    return [
        (lookup[g, p], STATS.index(stat), line, prob, y, g)
        for _, g, p, stat, line, prob, y in rows
        if (g, p) in lookup
    ]


def enrich(db, df, x):
    # Aggregate opponent box scores of strictly earlier games only.
    games = db.sql(
        """
        SELECT game_id,opp_team_id,avg(pts) over w,avg(reb) over w,
               avg(ast) over w,avg(fg3m) over w,avg(poss) over w
        FROM team_game_logs WHERE game_id LIKE '002%' AND game_date<=DATE '2026-12-12'
        WINDOW w AS (PARTITION BY opp_team_id ORDER BY game_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
    """
    ).fetchall()
    allowed = {(g, t): v if v[0] is not None else (112, 44, 25, 13, 100) for g, t, *v in games}
    opp = np.array([allowed[g, t] for g, t in zip(df["game_id"], df["opp_team_id"], strict=False)])
    minutes = df["mean10_min"]
    lost = x[:, len(BASE) + EXTRA.index("lost_minutes")] / 48
    lost_pts = x[:, len(BASE) + EXTRA.index("lost_points")] / 20
    columns = [opp, lost * minutes, lost_pts * minutes, lost**2, df["sd_min"] * df["gap"]]
    for c in OUTPUT:
        base = df["mean30_" + c]
        rate = df["rate_" + c]
        columns.extend(
            [
                minutes * rate,
                df["mean3_min"] * rate,
                base * lost,
                base * lost_pts,
                base * df["gap"],
                base * df["new_team"],
                base * df["home_side"],
            ]
        )
    return np.column_stack([x, *columns])


def multi_ridge(x, y, a, b, name, profile):
    # Same least squares objective for five targets. Factor the Gram matrix once.
    start = time.perf_counter()
    scale = StandardScaler()
    z = np.asfortranarray(scale.fit_transform(x[a]))
    center = y[a].mean(0)
    gram = dgemm(1.0, z, z, trans_a=True)
    coef = solve(
        gram + 300 * np.eye(z.shape[1]), dgemm(1.0, z, y[a] - center, trans_a=True), assume_a="pos"
    )
    mid = time.perf_counter()
    out = dgemm(1.0, scale.transform(x[b]), coef) + center
    profile[name] += np.array([mid - start, time.perf_counter() - mid])
    assert np.isfinite(out).all()
    return np.maximum(out, 0.01)


def predict(df, x, extended, end, profile):
    season = df["season"]
    a, b = season < end, season == end
    assert df["game_date"][a].max() < df["game_date"][b].min()

    def fit(name, model, y, width, values=x):
        start = time.perf_counter()
        model.fit(values[a, :width], y[a])
        mid = time.perf_counter()
        out = model.predict(values[b, :width])
        assert np.isfinite(out).all()
        profile[name] += np.array([mid - start, time.perf_counter() - mid])
        return np.maximum(out, 0.01)

    outcomes = np.column_stack([df[c] for c in OUTPUT]).astype(float)
    linear = multi_ridge(x, outcomes, a, b, "ridge", profile)
    roles = multi_ridge(extended, outcomes, a, b, "roles", profile)

    def tree():
        return HistGradientBoostingRegressor(
            max_iter=60,
            max_leaf_nodes=12,
            min_samples_leaf=80,
            l2_regularization=10,
            early_stopping=False,
            random_state=8,
        )

    predmin = fit("minutes", tree(), df["min"], x.shape[1])
    result = {}
    for j, c in enumerate(OUTPUT):
        y = df[c]
        pred = {
            "last10": df["mean10_" + c][b],
            "last30": df["mean30_" + c][b],
            "ridge": linear[:, j],
            "roles": roles[:, j],
            "min_rate": predmin * df["rate_" + c][b],
            "boost": fit("boost", tree(), y, x.shape[1]),
        }
        pred["role_boost"] = fit("role_boost", tree(), y, extended.shape[1], extended)
        pred["role_blend"] = 0.5 * (pred["role_boost"] + pred["roles"])
        pred["blend"] = 0.5 * (pred["boost"] + pred["ridge"])
        if j == 0:
            pred["no_report"] = fit("no_report", tree(), y, len(BASE))
        result[c] = pred
    return result


class Lookup:
    """Use prior-season out-of-sample forecasts to build equal-count bins."""

    def __init__(self, mu, actual, n=40):
        order = np.argsort(mu, kind="stable")
        chunks = np.array_split(order, n)
        self.breaks = np.array([(mu[left[-1]] + mu[r[0]]) / 2 for left, r in zip(chunks[:-1], chunks[1:], strict=True)])
        self.freq = np.array(
            [np.bincount(actual[g].astype(int), minlength=151) / len(g) for g in chunks]
        )
        self.cdf = self.freq.cumsum(1)
        assert np.allclose(self.cdf[:, -1], 1)

    def ids(self, mu):
        return np.searchsorted(self.breaks, mu)

    def crps(self, mu, y):
        # Discrete CRPS sums the Brier score over all integer thresholds.
        sq = np.cumsum(self.cdf**2, axis=1)
        rev = np.cumsum((1 - self.cdf[:, ::-1]) ** 2, axis=1)[:, ::-1]
        return (np.column_stack([np.zeros(len(sq)), sq[:, :-1]]) + rev)[self.ids(mu), y.astype(int)]


def poisson_crps(mu, y):
    vals = np.zeros(len(y))
    for k in range(0, 151, 16):
        z = np.arange(k, min(k + 16, 151))
        vals += np.sum((pdtr(z, mu[:, None]) - (y[:, None] <= z)) ** 2, axis=1)
    return vals


def run_players(db, paired, roster, reports):
    df, keys, x = build(db, roster, reports)
    seasons = df["season"]
    days = df["game_date"].astype("datetime64[D]").astype(int) + 719163
    profile = defaultdict(lambda: np.zeros(2))
    test = seasons == 2027
    q = quotes(db, [k for k, ok in zip(keys, test, strict=False) if ok])
    print("PLAYER", len(keys), "historical rows. Quoted props with history:", len(q))
    start = time.perf_counter()
    extended = enrich(db, df, x)
    print("Additional role features seconds", round(time.perf_counter() - start, 3))
    predictions = {year: predict(df, x, extended, year, profile) for year in range(2024, 2028)}
    print(
        "Player fit+bulk prediction seconds, all folds (5 targets for ridge / roles / boost / role_boost, 1 otherwise)",
        ", ".join(f"{m} {s:.3f}+{t:.3f}" for m, (s, t) in profile.items()),
    )
    briers = []
    for j, c in enumerate(OUTPUT):
        errors = defaultdict(list)
        dist = defaultdict(list)
        for end in (2025, 2026, 2027):
            mask = seasons == end
            actual = df[c][mask]
            assert actual.max() < 151
            pred = predictions[end][c]
            print(
                c,
                end,
                len(actual),
                "MAE",
                ", ".join(f"{m} {np.mean(abs(v-actual)):.4f}" for m, v in pred.items()),
            )
            for name, v in pred.items():
                if end < 2027:
                    errors[name].extend(abs(v - actual))
            sel = [r for r in q if r[1] == j]
            if end == 2027:
                ix, _, line, price, reported, games = map(np.asarray, zip(*sel, strict=False))
                assert np.all(line % 1 == 0.5)
                y = (actual[ix] > line).astype(int)
                assert np.all(y == (reported > line))
                prob = {
                    "flat": np.full(len(y), 0.5),
                    "book": price,
                    "poisson": 1 - pdtr(line, pred["ridge"][ix]),
                }
            for name in (
                "last10",
                "ridge",
                "roles",
                "boost",
                "blend",
                "min_rate",
                "role_boost",
                "role_blend",
            ):
                lookup = Lookup(predictions[end - 1][c][name], df[c][seasons == end - 1])
                if end < 2027:
                    dist[name].extend(lookup.crps(pred[name], actual))
                else:
                    prob[name] = 1 - lookup.cdf[lookup.ids(pred[name][ix]), line.astype(int)]
            if end < 2027:
                dist["poisson"].extend(poisson_crps(pred["ridge"], actual))
            else:
                prob["90% price + 10% roles"] = 0.9 * price + 0.1 * prob["roles"]
                block = np.column_stack([(v - y) ** 2 for v in prob.values()])
                briers.append((games, block))
                print(
                    "  PROP",
                    c,
                    len(y),
                    "Brier",
                    ", ".join(f"{m} {v:.5f}" for m, v in zip(prob, block.mean(0), strict=False)),
                )
        completed = (seasons == 2025) | (seasons == 2026)
        print("  pooled MAE", ", ".join(f"{k} {np.mean(v):.4f}" for k, v in errors.items()))
        print("  pooled CRPS", ", ".join(f"{k} {np.mean(v):.4f}" for k, v in dist.items()))
        for a, b in [
            ("ridge", "last10"),
            ("boost", "ridge"),
            ("roles", "ridge"),
            ("role_boost", "roles"),
            ("role_blend", "roles"),
            ("min_rate", "ridge"),
        ] + ([("boost", "no_report")] if j == 0 else []):
            print("  MAE", a, "minus", b, paired(days[completed], np.subtract(errors[a], errors[b])))
        for a, b in [("roles", "poisson"), ("role_boost", "roles"), ("role_blend", "roles")]:
            print("  CRPS", a, "minus", b, paired(days[completed], np.subtract(dist[a], dist[b])))
        if j == 0:
            subset = x[completed, -1] >= 25
            delta = np.subtract(errors["boost"], errors["no_report"])
            print(
                "  25+ min teammate missing",
                subset.sum(),
                "points MAE delta",
                paired(days[completed][subset], delta[subset]),
            )
    games = np.concatenate([g for g, _ in briers])
    block = np.vstack([b for _, b in briers])
    _, idx = np.unique(games, return_inverse=True)
    print(
        "Pooled props",
        len(games),
        len(set(games)),
        "games, Brier; differences vs book resampled by game",
    )
    for m, v in zip(prob, block.T, strict=False):
        print(m, round(v.mean(), 6), paired(idx * 7 + 1, v - block[:, 1]))
    from dependence import compare

    compare(df, predictions, days, paired, Lookup)
