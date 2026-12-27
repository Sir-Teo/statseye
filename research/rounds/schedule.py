"""Verify the two archived schedules and prepare the predeclared NFL cohort."""

import csv
import hashlib
import io
import sys
from collections import Counter
from pathlib import Path

PINS = {
    "nfl-games.csv": "21b73502376909c85d812ac275df90011b2eebb7c0f57a26d7d8213ea2ed3cf0",
    "release-commit.csv": "e13a7240567a808281e85c6c9f8cd2abefce1e37f20f901fa18b0d12ad0e94d7",
}
FIELDS = ("date", "season", "competition", "home", "away", "home_score", "away_score", "neutral")
ISSUE_DAY = "2026-12-27"


def season(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"Unexpected snapshot at {path}")
    rows = {}
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
        if (r["season"], r["game_type"]) != ("2026", "REG"):
            continue
        key = r["game_id"]
        if not key or key in rows or r["location"] not in ("Home", "Neutral"):
            raise ValueError(f"Unexpected game {key}")
        rows[key] = (
            r["gameday"],
            r["season"],
            "NFL",
            r["home_team"],
            r["away_team"],
            r["home_score"],
            r["away_score"],
            int(r["location"] == "Neutral"),
        )
    return rows


def prepare(archive, output):
    one, two = (season(archive / name, pin) for name, pin in PINS.items())
    if one != two or len(one) != 272:
        raise ValueError("Schedules or results disagree")
    history, future = [], []
    today = 0
    for row in sorted(one.values()):
        when, _, _, _, _, h, a, _ = row
        if when < ISSUE_DAY:
            if not h.isdecimal() or not a.isdecimal():
                raise ValueError("Missing earlier result")
            history.append(row)
        elif h or a:
            raise ValueError("Unexpected result on or after issuance date")
        elif when == ISSUE_DAY:
            today += 1
        else:
            future.append(row)
    if (len(history), today, len(future)) != (230, 9, 33) or history[-1][0] != "2026-12-26":
        raise ValueError("Unexpected coverage")
    played = Counter(team for row in history for team in row[3:5])
    if any(played[team] < 5 for row in future for team in row[3:5]):
        raise ValueError("Unexpected newcomer")
    output.mkdir(parents=True, exist_ok=True)
    for name, batch in [("schedule.csv", history + future), ("results-template.csv", future)]:
        with (output / name).open("x", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(FIELDS)
            writer.writerows(batch)
    print(
        f"{len(history)} completed through 26 December, {today} same-day exclusions, {len(future)} future fixtures"
    )


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
