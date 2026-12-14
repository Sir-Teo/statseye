"""Render a named, timestamped Markdown snapshot of current model and market coverage."""

from pathlib import Path

import duckdb

from statseye import Ledger, nba
from statseye.core import instant, parse_json, stamp
from statseye.exchange import central
from statseye.nba_feeds import ET, SOURCE
from statseye.prospective import SYSTEM, now


def build(root):
    folder = root / "live"
    status = parse_json((folder / "status.json").read_text())
    year = status["year"]

    def names(db, table, fields):
        return dict(
            db.execute(
                f"SELECT {fields} FROM read_parquet(?)",
                [str(root / "nba" / f"{table}-{year}.parquet")],
            ).fetchall()
        )

    with duckdb.connect() as db:
        teams = names(db, "team_seasons", "team_id,full_name")
        players = names(db, "player_seasons", "player_id,name")
    at = now()
    summary = []
    details = []
    total = covered = selected = 0
    with Ledger(folder / "observations.sqlite") as db:
        view = db.view(nba.scope(year))
        for s in view.at(at, kind="schedule"):
            if (
                s.source != SOURCE
                or s.data["status"] != "scheduled"
                or instant(s.data["starts_at"]) <= at
            ):
                continue
            home, away = map(teams.get, s.data["participants"])
            match = f"{away} at {home}"
            tip = instant(s.data["starts_at"]).astimezone(ET)
            f = next(
                (
                    r
                    for r in view.snapshot(s.event_id, at).facts
                    if r.kind == "prediction"
                    and r.source == SYSTEM
                    and r.subject == status["model"]
                ),
                None,
            )
            if f is None:
                continue
            out = f.data["output"]
            rows = []
            n = m = 0
            for stat, book in out.get("books", {}).items():
                if instant(book["expires_at"]) <= at:
                    continue
                m += len(book["quotes"])
                n += len(book["quotes"]) + book["unmatched"]
                for k in central(book["quotes"]):
                    pid, line, yes, no, p = book["quotes"][k]
                    name = players.get(pid, pid).replace("|", " ")
                    play = out["players"][pid]["roles"]["baseline"]["play"]
                    rows.append(
                        f"| {name} | {stat} | {line:g} | {play:.1%} | {p:.1%} | {yes / (yes + no):.1%} |"
                    )
            summary.append(
                f"| {match} | {tip:%H:%M} | {out['probabilities']['home']:.1%} | {n} | {m} | {len(rows)} |"
            )
            total += n
            covered += m
            selected += len(rows)
            details.extend(
                [
                    "",
                    f"## {match}",
                    "",
                    f"Game {s.event_id} · Forecast {stamp(f.available_at)}",
                    "",
                    "| Player | Stat | Line | Plays | Model over | Exchange reference |",
                    "|---|---|---:|---:|---:|---:|",
                    *sorted(rows),
                ]
            )
    return "\n".join(
        [
            "# StatsEye · NBA player projections",
            "",
            f"Snapshot taken {at.astimezone(ET):%B %d, %Y at %H:%M:%S %Z} · Ledger watermark {view.watermark}",
            "",
            f"Of {total:,} accepted thresholds, the model covered {covered:,}. The tables show {selected:,} comparisons, one per game, player and stat. Each uses the line with a normalized exchange price closest to 50%.",
            "",
            "These are pregame research estimates. Model over probabilities assume the player appears. The exchange reference normalizes Kalshi’s two asks. It excludes fees and settlement adjustments. Game times are Eastern. Each row reflects the latest eligible forecast at the time of this export.",
            "",
            "Stats include points (pts), rebounds (reb), assists (ast), made threes (fg3m) and combined points, rebounds and assists (pra).",
            "",
            "| Game | Tip | Home win | Accepted | Modeled | Shown |",
            "|---|---:|---:|---:|---:|---:|",
            *summary,
            *details,
            "",
        ]
    )


if __name__ == "__main__":
    print(build(Path(".data")))
