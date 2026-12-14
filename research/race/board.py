"""Read the separate E1 trial without placing orders or generating forecasts."""

import argparse
import json
import shutil
import sqlite3
import sys
import time
import zlib
from contextlib import closing
from pathlib import Path

from statseye.core import digest, instant
from statseye.nba_feeds import ET
from statseye.prospective import now

from .models import ROOT


def names():
    import duckdb

    folder = Path(".data/nba")
    with duckdb.connect(config={"threads": 1}) as db:
        teams = dict(
            db.execute(
                "SELECT team_id,nba_abbrev FROM read_parquet(?) WHERE is_nba",
                [str(folder / "team_seasons-2027.parquet")],
            ).fetchall()
        )
        players = dict(
            db.execute(
                "SELECT player_id,name FROM read_parquet(?)",
                [str(folder / "player_seasons-2027.parquet")],
            ).fetchall()
        )
    return teams, players


def load(status):
    rows = []
    with closing(
        sqlite3.connect((ROOT / "decisions.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        for g in status["games"]:
            key, blob = db.execute(
                "SELECT hash,payload FROM decisions WHERE trial=? AND event=? AND issued=?",
                (status["trial"], g["event"], g["finished"]),
            ).fetchone()
            data = zlib.decompress(blob).decode()
            if digest(data) != key:
                raise ValueError("trial integrity check failed")
            rows.append(json.loads(data))
    return rows


def percent(value):
    return f"{value:7.2%}" if value is not None else "      —"


def comparison(row, kind, at):
    line = next((r for r in row["lines"] if r["kind"] == kind and instant(r["expires"]) > at), None)
    if line:
        return [line[k] for k in ("price", "independent", "informed", "fallback", "routed")]
    if kind != "winner":
        return [None] * 5
    p, f = (row["estimates"][k]["winner"] for k in ("independent", "fallback"))
    return [None, p, None, f, p if all(v == "healthy" for v in row["health"].values()) else f]


def render(status, rows, score, at, labels, event=None, stat=None):
    teams, people = labels
    age = (at - instant(status["finished"])).total_seconds()
    stale = (
        age > 150
        or status.get("collector_stale")
        or status["errors"]
        or status.get("source_errors")
    )
    heading = "CHECK FEEDS" if stale else "CURRENT"
    lines = [
        f"StatsEye    {heading}    {status['finished']}    {age:.0f}s ago    {shutil.disk_usage(ROOT).free / 2**30:.1f} GiB free"
    ]
    if stale:
        lines.append("Check the collector and trial logs. Prices are hidden once expired.")
    lines.extend(
        [
            "",
            "Home win probability     Market    Sports  Informed  Fallback    Routed    Props   Reports",
        ]
    )
    for row in sorted(rows, key=lambda r: r["starts"]):
        if event and row["event"] != event or instant(row["starts"]) <= at:
            continue
        h, a = row["teams"]
        tip = instant(row["starts"]).astimezone(ET)
        title = f"{tip:%H:%M} ET  {teams[a]} @ {teams[h]}"
        props = [r for r in row["lines"] if r["kind"] == "prop" and instant(r["expires"]) > at]
        problems = [
            f"{teams[t]} {reason}" for t, reason in row["health"].items() if reason != "healthy"
        ]
        lines.append(
            f"{title:<23} "
            + "  ".join(map(percent, comparison(row, "winner", at)))
            + f"  {len(props):>6}   "
            + (", ".join(problems) or "OK")
        )
        if event:
            for kind in ("margin", "total"):
                entry = next(
                    (r for r in row["lines"] if r["kind"] == kind and instant(r["expires"]) > at),
                    None,
                )
                if entry:
                    title = f"{kind.title()} > {entry['line']:g}"
                    lines.append(
                        f"{title:<23} " + "  ".join(map(percent, comparison(row, kind, at)))
                    )
    lines.append("")
    if score and score["trial"] == status["trial"]:
        lines.append("Matched 30-minute Brier scores, lower is better")
        results = score["leads"]["30"]
        if not results["scores"]:
            lines.append("No scored comparisons yet.")
        for k in ("winner", "margin", "total", "prop"):
            if k in results["scores"]:
                group = results["scores"][k]
                values = group["scores"]
                lines.append(
                    f"{k:<8} {group['games']:>4} games {group['n']:>6} rows    "
                    + "   ".join(
                        f"{name} {values[name]['brier']:.5f}"
                        for name in ("price", "independent", "informed", "fallback")
                    )
                )
        lines.append(f"Scored through {score['as_of']}. Review {score['review']['state']}.")
    if event or stat:
        lines.extend(
            ["", "Player, conditional on playing    Market    Sports  Informed  Fallback    Routed"]
        )
        for row in rows:
            if event and row["event"] != event or instant(row["starts"]) <= at:
                continue
            for r in row["lines"]:
                if r["kind"] != "prop" or instant(r["expires"]) <= at or stat and r["stat"] != stat:
                    continue
                player = people.get(r["player"], r["player"])
                name = f"{player[:21]} {r['stat']} {int(r['line']) + 1}+"
                lines.append(
                    f"{name:<32} "
                    + "  ".join(
                        percent(r[k])
                        for k in ("price", "independent", "informed", "fallback", "routed")
                    )
                )
    else:
        lines.append(
            "Events   "
            + "   ".join(
                f"{teams[r['teams'][1]]} @ {teams[r['teams'][0]]} {r['event']}" for r in rows
            )
        )
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--event")
    parser.add_argument("--stat", choices=("pts", "ast", "reb", "pra", "fg3m"))
    args = parser.parse_args()
    labels = names()
    while True:
        status = json.loads((ROOT / "status.json").read_text())
        score = ROOT / "scores.json"
        state = json.loads(score.read_text()) if score.is_file() else None
        if args.watch and sys.stdout.isatty():
            print("\033[2J\033[H", end="")
        print(render(status, load(status), state, now(), labels, args.event, args.stat), flush=True)
        if not args.watch:
            break
        time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
