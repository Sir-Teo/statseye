"""Reproduce the descriptive benchmarks in nba.md. Requires duckdb==1.4.5."""

from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from math import exp, log
from pathlib import Path
from random import Random
from statistics import fmean
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import duckdb


def fetch(folder):
    urls = {}
    base = "https://basketball-data.billmill.org/nba"
    for end in range(2022, 2027):
        for source, name in (
            ("stats", "team_game_logs"),
            ("stats", "player_game_logs"),
            ("espn", "betting_lines"),
        ):
            urls[f"{name}-{end}.parquet"] = f"{base}/{source}/{name}/season={end}/data.parquet"
    for name in ("player_game_logs", "player_seasons", "team_seasons"):
        urls[f"current-{name}.parquet"] = f"{base}/stats/{name}/season=2027/data.parquet"
    urls["props.csv"] = (
        "https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl/"
        "resolve/4e6303ff614d49656ee110f8e73271aa5d52a799/pinnacle_player_props_nba_nhl_2026_10.csv"
    )
    urls["oddsData.csv"] = (
        "https://raw.githubusercontent.com/matteo6montrucchio/Dataset-Article/"
        "d7bacd6442824c40b9c62b16fbf5425d37fe34a9/oddsData.csv"
    )
    manifest = Path(__file__).with_name("sources.sha256").read_text().splitlines()
    for name, url in urls.items():
        with urlopen(url, timeout=60) as source:
            data = source.read()
        if f"{sha256(data).hexdigest()}  {name}" not in manifest:
            print("Source bytes have changed since the original run:", name)
        (folder / name).write_bytes(data)


def interval(pairs):
    """Paired difference of means, resampling intact clusters."""
    groups = defaultdict(list)
    for cluster, delta in pairs:
        groups[cluster].append(delta)
    totals = [(sum(v), len(v)) for v in groups.values()]
    rng = Random(20261212)
    draws = []
    for _ in range(5000):
        values, counts = zip(*rng.choices(totals, k=len(totals)), strict=False)
        draws.append(sum(values) / sum(counts))
    draws.sort()
    print(
        f"delta {fmean(v for _, v in pairs):+.5f}, 95% [{draws[125]:+.5f}, "
        f"{draws[4874]:+.5f}], {len(totals)} clusters"
    )


def prob(x):
    return 1 / (1 + exp(-x))


def fit(rows, model):
    # No intercept. Newton iterations for P(home win) from one or two signed margins.
    a = b = 0.0
    for _ in range(15):
        aa = bb = 1e-8
        ab = ga = gb = 0.0
        for _, y, team, market, *_ in rows:
            x = team if model == "team" else market
            z = team if model == "both" else 0
            p = prob(a * x + b * z)
            w = p * (1 - p)
            aa += w * x * x
            ab += w * x * z
            bb += w * z * z
            ga += (y - p) * x
            gb += (y - p) * z
        det = aa * bb - ab * ab
        a += (ga * bb - gb * ab) / det
        b += (gb * aa - ga * ab) / det
        if abs(ga) + abs(gb) < 1e-7:
            break
    return lambda team, market: prob(a * (team if model == "team" else market) + b * team)


def games(db):
    history, scored = [], []
    rating = defaultdict(float)
    for season in range(2022, 2027):
        for team in rating:
            rating[team] *= 0.5
        games = db.execute(
            """
            SELECT game_date, game_id, team_id, opp_team_id, home, plus_minus, pts,
                   -close_spread, close_total
            FROM teams t LEFT JOIN lines b USING(season, game_id)
            WHERE season=? AND coalesce(team_id=b.home_team_id, home)
            ORDER BY game_date, game_id
        """,
            [season],
        ).fetchall()
        assert len(games) == len({g[1] for g in games}) == 1230
        rows = []
        for day, _, h, v, home, margin, pts, market, total in games:
            assert home is not False and margin != 0
            pre = rating[h] - rating[v] + (2 if home else 0)
            if market is not None and total is not None:
                rows.append((day, int(margin > 0), pre, market, margin, 2 * pts - margin - total))
            change = 0.06 * (margin - pre)
            rating[h] += change
            rating[v] -= change
        if history:
            models = [fit(history, k) for k in ("team", "market", "both")]
            test = [
                (day, y, team, market, margin, err, *(m(team, market) for m in models))
                for day, y, team, market, margin, err in rows
            ]
            summarize(season, test)
            scored.extend(test)
        history.extend(rows)
    summarize("Pooled", scored)
    print("Weekly bootstrap, Brier difference, both minus market")
    interval(
        [
            (r[0] - timedelta(days=r[0].weekday()), (r[8] - r[1]) ** 2 - (r[7] - r[1]) ** 2)
            for r in scored
        ]
    )


def summarize(label, rows):
    print(
        label,
        len(rows),
        "team margin / market margin / total MAE:",
        *(round(fmean(abs(r[i] - r[4]) for r in rows), 3) for i in (2, 3)),
        round(fmean(abs(r[5]) for r in rows), 3),
    )
    for i, name in enumerate(("team", "market", "both"), 6):
        choices = [r for r in rows if r[i] != 0.5]
        hits = sum((r[i] > 0.5) == r[1] for r in choices)
        brier = fmean((r[i] - r[1]) ** 2 for r in rows)
        loss = -fmean(log(r[i] if r[1] else 1 - r[i]) for r in rows)
        print(
            f" {name} {hits}/{len(choices)} {hits/len(choices):.3%} "
            f"Brier {brier:.5f} log loss {loss:.5f}"
        )


def moneylines(db):
    # One provider for a consistent paired comparison. Proportional vig removal.
    odds = db.execute(
        """
        SELECT game_date, win, open_home_moneyline, open_away_moneyline,
               close_home_moneyline, close_away_moneyline
        FROM teams JOIN books USING(season,game_id)
        WHERE season=2026 AND provider_id='100' AND team_id=home_team_id
        ORDER BY game_id
    """
    ).fetchall()
    assert all(abs(x) >= 100 for row in odds for x in row[2:] if x is not None)

    def implied(price):
        return 100 / (100 + price) if price > 0 else -price / (100 - price)

    comparisons = []
    for day, y, *prices in odds:
        if None in prices:
            continue
        a, b, c, d = map(implied, prices)
        comparisons.append((day, y, a / (a + b), c / (c + d)))
    print("DraftKings 2025-26 paired games", len(comparisons), "of", len(odds))
    for i in (2, 3):
        print(
            ("open" if i == 2 else "close"),
            "Brier and log loss",
            fmean((r[i] - r[1]) ** 2 for r in comparisons),
            -fmean(log(r[i] if r[1] else 1 - r[i]) for r in comparisons),
        )
    print("Weekly bootstrap, closing minus opening Brier")
    interval(
        [
            (day - timedelta(days=day.weekday()), (c - y) ** 2 - (o - y) ** 2)
            for day, y, o, c in comparisons
        ]
    )


def players(db):
    print(
        "Appearance-only MAE, previous 10 / rates x prior 3 minutes mean / actual minutes (hindsight)"
    )
    for stat in ("pts", "reb", "ast", "fg3m", "pts+reb+ast"):
        print(
            stat,
            db.execute(
                f"""
            WITH prior AS (
                SELECT season, min AS minutes, {stat} AS actual, sum({stat}) OVER w AS production,
                       sum(min) OVER w AS exposure, count(*) OVER w AS n,
                       avg(min) OVER (PARTITION BY season,player_id ORDER BY game_date
                                     ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING) AS recent
                FROM players
                WINDOW w AS (PARTITION BY season,player_id ORDER BY game_date
                             ROWS BETWEEN 10 PRECEDING AND 1 PRECEDING))
            SELECT count(*), round(avg(abs(actual-production/10)), 6),
                   round(avg(abs(actual-production*recent/exposure)), 6),
                   round(avg(abs(actual-production*minutes/exposure)), 6)
            FROM prior WHERE season>=2023 AND n=10 AND exposure>0
        """
            ).fetchone(),
        )


def props(db):
    rows = db.execute(
        """
        SELECT stat,game_id,actual,open_line,close_line,close_under/(close_under+close_over),
               result,prop_id,opened_at<=closed_at AND closed_at<start_time_utc
        FROM quotes WHERE league='NBA' ORDER BY prop_id
    """
    ).fetchall()
    assert len(rows) == len(set(r[7] for r in rows))
    assert all(
        t and y != line and (result == ("over" if y > line else "under")) and 0 < p < 1
        for _, _, y, _, line, p, result, _, t in rows
    )
    print("Props: n, games, paired n, paired open/close MAE, all closing Brier, mean over rate")
    for stat in sorted({r[0] for r in rows}) + ["All"]:
        subset = [r for r in rows if stat == "All" or r[0] == stat]
        paired = [r for r in subset if r[3] is not None]
        print(
            stat,
            len(subset),
            len({r[1] for r in subset}),
            len(paired),
            *(round(fmean(abs(r[2] - r[i]) for r in paired), 4) for i in (3, 4)),
            round(fmean((r[5] - (r[2] > r[4])) ** 2 for r in subset), 5),
            round(fmean(r[2] > r[4] for r in subset), 4),
        )
    print("Game bootstrap, closing Brier minus 50/50")
    interval([(r[1], (r[5] - (r[2] > r[4])) ** 2 - 0.25) for r in rows])


def check_props(db, folder):
    """Check grades against NBA logs and compare the same listed props to recent form."""
    for name in ("player_game_logs", "player_seasons", "team_seasons"):
        db.read_parquet(str(folder / f"current-{name}.parquet")).create_view(name)
    db.execute(
        """
        CREATE MACRO norm(n) AS regexp_replace(lower(strip_accents(n)), ' (jr[.]?|iii)$', '');
        CREATE VIEW matched AS
        SELECT q.*, p.player_id, p.game_date, p.game_id AS nba_game,
               CASE stat WHEN 'Points' THEN pts WHEN 'Assists' THEN ast
                   WHEN 'Rebounds' THEN reb WHEN 'Threes Made' THEN fg3m
                   WHEN 'Pts & Rebs & Asts' THEN pts+reb+ast END AS checked
        FROM quotes q JOIN player_seasons s ON norm(s.name)=norm(q.player)
        JOIN player_game_logs p ON s.player_id=p.player_id
            AND p.game_date=(q.start_time_utc AT TIME ZONE 'America/New_York')::DATE
        JOIN team_seasons t ON p.team_id=t.team_id AND t.full_name IN (q.home_team,q.away_team)
        JOIN team_seasons v ON p.opp_team_id=v.team_id AND v.full_name IN (q.home_team,q.away_team)
        WHERE league='NBA' AND p.game_id LIKE '002%'
    """
    )
    checks = db.execute(
        """
        SELECT count(*), count(DISTINCT prop_id), count(checked), countif(actual<>checked),
               countif((actual>close_line)<>(checked>close_line)) FROM matched
    """
    ).fetchone()
    assert (
        checks[0]
        == checks[1]
        == checks[2]
        == db.execute("SELECT count(*) FROM quotes WHERE league='NBA'").fetchone()[0]
    )
    print("Matched, distinct, checked, stat differences, grade flips", checks)
    # The qualifying window crosses the summer. No current-game stats enter it.
    rows = db.execute(
        """
        WITH logs AS (
            SELECT player_id, game_date, pts, reb, ast, fg3m FROM players WHERE season=2026
            UNION ALL SELECT player_id, game_date, pts, reb, ast, fg3m
            FROM player_game_logs WHERE game_id LIKE '002%'
        ), prior AS (
            SELECT m.*, CASE stat WHEN 'Points' THEN pts WHEN 'Rebounds' THEN reb
                WHEN 'Assists' THEN ast WHEN 'Threes Made' THEN fg3m
                ELSE pts+reb+ast END AS value
            FROM matched m JOIN logs l ON m.player_id=l.player_id AND l.game_date<m.game_date
            QUALIFY row_number() OVER (PARTITION BY prop_id ORDER BY l.game_date DESC)<=10
        )
        SELECT stat, nba_game, checked, close_line, avg(value), (countif(value>close_line)+1)/12,
               close_under/(close_under+close_over)
        FROM prior GROUP BY prop_id,stat,nba_game,checked,close_line,close_under,close_over
        HAVING count(*)=10 ORDER BY prop_id
    """
    ).fetchall()
    print("Matched n, last10 MAE, closing MAE, last10 Brier, closing Brier")
    for stat in sorted({r[0] for r in rows}):
        sample = [r for r in rows if r[0] == stat]
        print(
            stat,
            len(sample),
            *(round(fmean(abs(r[2] - r[i]) for r in sample), 4) for i in (4, 3)),
            *(round(fmean((r[i] - (r[2] > r[3])) ** 2 for r in sample), 5) for i in (5, 6)),
        )
    print(
        "Pooled Brier, last10 and closing",
        len(rows),
        *(round(fmean((r[i] - (r[2] > r[3])) ** 2 for r in rows), 5) for i in (5, 6)),
    )
    interval(
        [
            (g, (market - (y > line)) ** 2 - (recent - (y > line)) ** 2)
            for _, g, y, line, _, recent, market in rows
        ]
    )


def run(folder):
    with duckdb.connect() as db:
        for table, name in (
            ("teams", "team_game_logs"),
            ("players", "player_game_logs"),
            ("lines", "betting_lines"),
        ):
            query = db.read_parquet(str(folder / (name + "-*.parquet"))).filter(
                "game_id LIKE '002%'"
            )
            if table == "lines":
                query.create_view("books")
                query = query.filter("provider_id='odds_api_consensus'")
            query.create_view(table)
        db.read_csv(str(folder / "props.csv")).create_view("quotes")
        db.read_csv(str(folder / "oddsData.csv")).create_view("paper")
        print(
            "2024 rows, nonempty home and away moneylines",
            db.execute(
                "SELECT count(*), count(moneyline_home), count(moneyline_away) FROM paper WHERE season=2024"
            ).fetchone(),
        )
        games(db)
        moneylines(db)
        players(db)
        props(db)
        check_props(db, folder)


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        fetch(Path(tmp))
        run(Path(tmp))
