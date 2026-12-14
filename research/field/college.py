"""W330. Distinct college adapter with a strictly prior scoreboard."""

import json
from collections import Counter, defaultdict
from datetime import UTC, datetime

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from .campus import DESIGN, DIR, YEARS
from .data import HERE, ROOT
from .states import GRID, WINDOWS, first

UNTIL = int(datetime(2026, 12, 11, tzinfo=UTC).timestamp())
QUERY = """
with plays as (
 select game_id,game_play_number,homeTeamId,awayTeamId,homeFinalScore,awayFinalScore,
 period,"start.team.id" as offense, "start.down" as down,"start.distance" as distance,
 "start.yardsToEndzone" as yard,"clock.displayValue" as label,
 lag(homeScore-awayScore) over seq as lead_in,
 lag("end.homeTeamTimeouts"-"end.awayTeamTimeouts") over seq as timeouts,
 "start.homeScore"-"start.awayScore" as vendor_lead,home_wp_before
 from read_parquet(?)
 window seq as (partition by game_id order by game_play_number)
)
select * from plays where period=4 order by game_id,game_play_number
"""


def prepare(year, db):
    stats = Counter()
    games = {}
    for key, at, neutral, home, away, h, a, status in db.execute(
        """
    select game_id,game_date,
    neutral_site,home_id,away_id,home_score,away_score,status from read_parquet(?)""",
        [str(DIR / f"calendar_{year}.parquet")],
    ).fetchall():
        stats["listed"] += 1
        if at is not None:
            dt = datetime.fromisoformat(at)
            require(dt.tzinfo is not None, "timezone required")
            at = int(dt.timestamp())
        if status != "STATUS_FINAL" or at is None or at >= UNTIL:
            stats["outside"] += 1
            continue
        require(
            key not in games and home != away and None not in (h, a, home, away, neutral),
            "fixture mismatch",
        )
        games[key] = dict(home=home, away=away, h=h, a=a, tip=at, neutral=neutral, year=year)
    rows = defaultdict(list)
    issues = {}
    last = {}
    for key, ordinal, home, away, h, a, _, off, r, u, y, label, m, to, compare, p in db.execute(
        QUERY, [str(DIR / f"{year}.parquet")]
    ).fetchall():
        if key not in games:
            continue
        require(key not in last or ordinal > last[key], "nonunique ordinal")
        last[key] = ordinal
        g = games[key]
        if (home, away, h, a) != (g["home"], g["away"], g["h"], g["a"]):
            issues[key] = "identity_or_score"
            continue
        if r not in (1, 2, 3, 4):
            continue
        if not label or ":" not in label:
            stats["bad_clock"] += 1
            continue
        mins, sec = map(int, label.split(":"))
        t = 60 * mins + sec
        if t == 0:
            continue
        if (
            not (0 < t <= 900 and 0 <= sec < 60)
            or off not in (home, away)
            or m is None
            or not u
            or not 1 <= u <= 100
            or not y
            or not 1 <= y <= 99
        ):
            stats["invalid_state"] += 1
            continue
        if to is None or not -3 <= to <= 3:
            stats["fallback_timeout"] += 1
            to = 0
        stats["score_disagreement"] += m != compare
        rows[key].append(
            (ordinal, t, m, 1 if home == off else -1, r, u, y, to, p, int(m != compare))
        )
    for k in games:
        if k not in issues and not rows[k]:
            issues[k] = "no_quarter" if k not in last else "no_state"
    stats.update(issues.values())
    keep = {k: g for k, g in games.items() if k not in issues}
    require(keep, "no matched games")
    stats["included"] = len(keep)
    stats["states"] = sum(len(rows[k]) for k in keep)
    return keep, rows, dict(stats=stats, exclusions=issues)


def run():
    pin = json.loads((HERE / "campus.json").read_text())
    require(pin["design"] == checksum(HERE / "college.md") == DESIGN, "changed study")
    for name, sha in pin["files"].items():
        require(checksum(DIR / name) == sha, "source changed")
    fixtures = {}
    series = {}
    report = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for y in YEARS:
            games, rows, audit = prepare(y, db)
            require(not fixtures.keys() & games.keys(), "duplicate event")
            fixtures.update(games)
            series.update(rows)
            report[str(y)] = audit
            print(y, dict(audit["stats"]), flush=True)
    order = sorted(fixtures, key=lambda k: (fixtures[k]["tip"], k))
    train = []
    anchors = []
    records = []
    for i, k in enumerate(order):
        seq = series[k]
        base = len(records)
        records.extend((i, *v) for v in seq)
        clock = [v[1] for v in seq]
        loc = {w: first(clock, w) for w in GRID}
        train.extend(sorted({base + j for j in loc.values() if j >= 0}))
        for w in WINDOWS:
            if loc[w] >= 0:
                anchors.append((i, w, base + loc[w]))
    fields = "index ordinal clock lead side down distance yard timeouts vendor disagreement".split()
    out = {
        k: np.array(x, float if k == "vendor" else int)
        for k, x in zip(fields, zip(*records, strict=True), strict=True)
    }
    out.update({name: np.array([fixtures[k][name] for k in order]) for name in fixtures[order[0]]})
    path = ROOT / "college.npz"
    np.savez_compressed(
        path, event=np.array(order), **out, train=np.array(train), anchors=np.array(anchors)
    )
    write(
        ROOT / "college.json",
        dict(
            design=DESIGN, sources=checksum(HERE / "campus.json"), file=checksum(path), years=report
        ),
    )


def load():
    ref = json.loads((HERE / "college.json").read_text())
    path = ROOT / "college.npz"
    require(checksum(path) == ref["file"] and ref["design"] == DESIGN, "college archive drift")
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
