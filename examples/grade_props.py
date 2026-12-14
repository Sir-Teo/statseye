"""Offline check on the pinned minmaxxxer sample. Player names are used only for grading."""

import argparse
import hashlib
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from random import Random

import duckdb

from statseye.core import canonical, digest, instant, parse_json
from statseye.predict import distribution, tails, validate

STATS = {
    "Points": "pts",
    "Assists": "ast",
    "Rebounds": "reb",
    "Threes Made": "fg3m",
    "Pts & Rebs & Asts": "pra",
}
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def matched(folder):
    pins = {
        k: v
        for v, k in (
            line.split()
            for line in (Path(__file__).resolve().parents[1] / "research/trials.sha256")
            .read_text()
            .splitlines()
        )
    }
    with duckdb.connect(config={"threads": 1}) as db:
        for name in ("props", "player_seasons", "team_seasons", "player_game_logs"):
            path = folder / ("props.csv" if name == "props" else f"{name}-2027.parquet")
            if hashlib.sha256(path.read_bytes()).hexdigest() != pins[path.name]:
                raise ValueError(f"unrecognized {path.name}")
            data = db.read_csv(str(path)) if name == "props" else db.read_parquet(str(path))
            data.create_view(name)
        raw = db.sql("select count(*) from props where league='NBA'").fetchone()[0]
        grouped = db.sql("""
        WITH p AS (
            SELECT a.game_id,a.player_id,a.game_date,s.name,t.full_name AS team,
                   v.full_name AS opp,a.pts,a.reb,a.ast,a.fg3m
            FROM player_game_logs a JOIN player_seasons s USING(season,player_id)
            JOIN team_seasons t USING(season,team_id)
            JOIN team_seasons v ON a.season=v.season AND a.opp_team_id=v.team_id
            WHERE a.season=2027 AND a.game_id LIKE '002%' AND a.min>0
        )
        SELECT q.prop_id,p.game_id,p.player_id,q.stat,
               epoch_us(q.opened_at),q.open_line,q.open_over,q.open_under,
               epoch_us(q.closed_at),q.close_line,q.close_over,q.close_under,
               q.actual,p.pts,p.reb,p.ast,p.fg3m
        FROM props q JOIN p ON p.game_date=(q.start_time_utc AT TIME ZONE 'America/New_York')::date
        AND p.team IN (q.home_team,q.away_team) AND p.opp IN (q.home_team,q.away_team)
        AND regexp_replace(lower(strip_accents(p.name)), ' (jr[.]?|iii)$', '')=
            regexp_replace(lower(strip_accents(q.player)), ' (jr[.]?|iii)$', '')
        WHERE q.league='NBA' ORDER BY q.prop_id
        """).fetchall()
    if len({r[0] for r in grouped}) != len(grouped) or len(grouped) != raw:
        raise ValueError("ambiguous or missing quote matches")
    return grouped


def select_quote(cutoff, opening, closing):
    # Select only by timestamps. A historical last price is not necessarily executable.
    eligible = [q for q in (opening, closing) if None not in q and q[0] <= cutoff]
    return max(eligible, key=lambda q: q[0]) if eligible else None


def verified_run(folder):
    model = parse_json((folder / "nba-2027.json").read_text())
    validate(model)
    audit = parse_json((folder / "audit-2027.json").read_text())
    run_id = ""
    forecasts = {}
    with (folder / "season-2027-to-dec12.jsonl").open() as f:
        for line in f:
            forecast = parse_json(line)
            claimed = forecast.pop("forecast_id")
            g = forecast["event_id"]
            if (
                digest(canonical(forecast)) != claimed
                or forecast["model_id"] != model["model_id"]
                or g in forecasts
                or forecast["overrides"]
            ):
                raise ValueError("invalid forecast input")
            run_id = digest(canonical([run_id, claimed]))
            forecasts[g] = forecast
    if audit["run_id"] != run_id or model["lead_seconds"] != 1800:
        raise ValueError("expected the audited 30-minute run")
    return model, forecasts


def score(rows):
    if not rows:
        return {"quotes": 0}
    grouped = defaultdict(list)
    for event, model, market, y in rows:
        grouped[event].append((model - y) ** 2 - (market - y) ** 2)
    blocks = [(sum(vals), len(vals)) for vals in grouped.values()]
    rng = Random(20261213)

    def resample():
        sample = rng.choices(blocks, k=len(blocks))
        return sum(s for s, _ in sample) / sum(n for _, n in sample)

    draws = sorted(resample() for _ in range(4000))
    return {
        "quotes": len(rows),
        "games": len(grouped),
        "model_brier": sum((m - y) ** 2 for _, m, _, y in rows) / len(rows),
        "market_brier": sum((p - y) ** 2 for _, _, p, y in rows) / len(rows),
        "model_minus_market_interval_95": [draws[99], draws[3899]],
    }


def run(data, models):
    model, forecasts = verified_run(models)
    rows = matched(data)
    samples = defaultdict(list)
    missed = late = conflicts = differences = 0
    for r in rows:
        _, event, player, stat = r[:4]
        actual, pts, reb, ast, threes = r[12:]
        key = STATS[stat]
        checked = {"pts": pts, "reb": reb, "ast": ast, "fg3m": threes, "pra": pts + reb + ast}[key]
        differences += int(checked != actual)
        prediction = forecasts[event]
        cutoff = (instant(prediction["cutoff"]) - EPOCH).total_seconds() * 1e6
        quote = select_quote(cutoff, r[4:8], r[8:12])
        if not quote:
            late += 1
            continue
        if player not in prediction["players"]:
            missed += 1
            continue
        mu = prediction["players"][player]["if_playing"][key]
        _, line, over, under = quote
        if line % 1 != 0.5 or min(over, under) <= 1:
            raise ValueError("expected a two-sided half-point quote")
        if (checked > line) != (actual > line):
            conflicts += 1
            continue
        p = tails(distribution(model, key, mu), line)["over"]
        entry = (event, p, under / (over + under), actual > line)
        samples["all"].append(entry)
        samples[key].append(entry)
    return {
        "source_quotes": len(rows),
        "no_eligible_price": late,
        "outside_rotation": missed,
        "raw_stat_differences": differences,
        "excluded_grade_conflicts": conflicts,
        "scores": {k: score(v) for k, v in samples.items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(".data/nba"))
    parser.add_argument("--models", type=Path, default=Path(".data/models"))
    args = parser.parse_args()
    print(canonical(run(args.data, args.models)))
