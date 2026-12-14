"""W323–325. Preserve pre-play states and freeze observation IDs ahead of price joins."""

import json
from collections import Counter, defaultdict

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.feedclock import FeedClock

from .data import HERE, PLAN, ROOT, YEARS, schedule, source
from .prices import END, START

METHOD = "3ce4b7691f2b51480df867fbbc99e8f05d6514e29b34031765d63d6e471ff913"
WINDOWS = (900, 300, 120)
GRID = (900, 600, 450, 300, 180, 120, 60, 30)
LAGS = (0, 5, 15, 30)
QUERY = """
with states as (
 select game_id,home_team,away_team,home_score,away_score,play_id,file_row_number,
 qtr,quarter_seconds_remaining,posteam,down,ydstogo,yardline_100,
 posteam_score,defteam_score,
 lag(home_timeouts_remaining-away_timeouts_remaining) over
 (partition by game_id order by file_row_number) as previous_timeouts,
 home_wp,vegas_home_wp,epoch(try_cast(time_of_day as timestamptz)) as stamp,
 lag(total_home_score-total_away_score) over
 (partition by game_id order by file_row_number) as prior_lead
 from read_parquet(?,file_row_number=true)
)
select * from states where qtr=4 and quarter_seconds_remaining>0 and down between 1 and 4
order by file_row_number
"""


def team(name):
    return dict(SD="LAC", STL="LA", OAK="LV").get(name, name)


def extract():
    refs = json.loads((HERE / "data.json").read_text())
    require(refs["plan"] == PLAN, "sources changed")
    games = schedule()
    pos = {k: i for i, k in enumerate(games)}
    rows = defaultdict(list)
    counts = Counter()
    with duckdb.connect(config={"threads": 1}) as db:
        for year in YEARS:
            path = source(year)
            require(checksum(path) == refs["files"][str(year)], "play hash")
            for r in db.execute(QUERY, [str(path)]).fetchall():
                (
                    key,
                    home,
                    away,
                    h,
                    a,
                    pid,
                    row,
                    _,
                    clock,
                    off,
                    down,
                    dist,
                    yard,
                    pf,
                    pa,
                    to,
                    p,
                    v,
                    stamp,
                    prior_lead,
                ) = r
                if key not in pos:
                    counts["outside_schedule"] += 1
                    continue
                g = games[key]
                require(
                    (home, away, h, a) == (team(g["home"]), team(g["away"]), g["h"], g["a"]),
                    "identity " + key,
                )
                if None in (pf, pa, yard, dist) or off not in (home, away):
                    counts["missing_state"] += 1
                    continue
                sign = 1 if off == home else -1
                require(sign * (pf - pa) == prior_lead, "pre-play score mismatch")
                require(
                    0 < clock <= 900
                    and 0 < yard < 100
                    and 0 < dist <= 100
                    and 0 <= p <= 1
                    and 0 <= v <= 1
                    and (to is None or abs(to) <= 3),
                    "state range",
                )
                counts["missing_timeout"] += to is None
                rows[key].append(
                    (
                        pos[key],
                        row,
                        pid,
                        stamp,
                        clock,
                        sign * (pf - pa),
                        sign,
                        down,
                        dist,
                        yard,
                        to or 0,
                        p,
                        v,
                    )
                )
    require(set(rows) == set(games), "missing fixture")
    return games, rows, counts


def first(times, window):
    return next((i for i, t in enumerate(times) if 0 < t <= window), -1)


def views(stamps, times, tip):
    feed = FeedClock(stamps)
    paths = {}
    for lag in LAGS:
        path = np.full(END + 1, -1, int)
        for minute in range(START, END + 1):
            ix = feed.as_of(tip + minute * 60, lag=lag, max_age=60)
            if ix is not None:
                path[minute] = ix
        paths[lag] = path
    # A later reported fourth-quarter down is required only to veto
    # simulated execution. It is never consulted to select forecasts.
    terminal = feed.stamps[-1] if feed.stamps else 0
    wall = []
    for window in WINDOWS:
        minute = next((m for m, i in enumerate(paths[5]) if i >= 0 and times[i] <= window), -1)
        if minute >= 0:
            i = paths[5][minute]
            sub = FeedClock(stamps[: i + 1])
            require(sub.as_of(tip + minute * 60, lag=5, max_age=60) == i, "hidden play")
            flags = [
                int(
                    minute + h <= END
                    and tip + (minute + h) * 60 < terminal
                    and paths[5][minute + h] >= 0
                )
                for h in (1, 3, 5)
            ]
            wall.append((window, i, minute, *flags))
    same = []
    for window in WINDOWS:
        minute = next((m for m, i in enumerate(paths[0]) if i >= 0 and times[i] <= window), -1)
        if minute >= 0:
            same.append((window, minute, *(paths[lag][minute] for lag in LAGS)))
    return wall, same, len(feed.stamps)


def run():
    require(checksum(HERE / "method.md") == METHOD, "method drift")
    games, rows, counts = extract()
    records = []
    anchors = []
    train = []
    wall = []
    same = []
    by_year = {}
    for idx, (key, g) in enumerate(games.items()):
        values = rows[key]
        base = len(records)
        records.extend(values)
        clocks = [v[4] for v in values]
        stamps = [v[3] for v in values]
        local = by_year.setdefault(str(g["year"]), Counter())
        local["games"] += 1
        local["ties"] += g["h"] == g["a"]
        local["states"] += len(values)
        local["untimed"] += stamps.count(None)
        local["time_reversals"] += sum(
            b < a
            for a, b in zip(stamps, stamps[1:], strict=False)
            if a is not None and b is not None
        )
        local["id_reversals"] += int((np.diff([v[2] for v in values]) < 0).sum())
        local["clock_reversals"] += int((np.diff(clocks) > 0).sum())
        loc = {w: first(clocks, w) for w in GRID}
        train.extend(sorted({base + i for i in loc.values() if i >= 0}))
        for w in WINDOWS:
            if loc[w] >= 0:
                anchors.append([idx, w, base + loc[w]])
        if g["year"] < 2020:
            continue
        observed, matched, available = views(stamps, clocks, g["tip"])
        local["blocked_suffix"] += len(stamps) - available
        for w, i, m, *flags in observed:
            wall.append([idx, w, base + i, m, *flags])
        for w, m, *ix in matched:
            same.append([idx, w, m, *(base + k if k >= 0 else -1 for k in ix)])
    fields = "index row play stamp clock lead side down distance yard timeouts public vegas".split()
    out = {
        k: np.array(x, float if k in ("stamp", "public", "vegas") else int)
        for k, x in zip(fields, zip(*records, strict=True), strict=True)
    }
    out.update({k: np.array([g[k] for g in games.values()]) for k in next(iter(games.values()))})
    path = ROOT / "states.npz"
    np.savez_compressed(
        path,
        event=np.array(list(games)),
        **out,
        train=np.array(train),
        anchors=np.array(anchors),
        wall=np.array(wall),
        same=np.array(same),
    )
    write(
        ROOT / "states.json",
        dict(
            method=METHOD,
            source=checksum(HERE / "data.json"),
            file=checksum(path),
            counts=dict(counts),
            years=by_year,
        ),
    )
    print(
        len(games),
        len(records),
        len(train),
        len(anchors),
        len(wall),
        len(same),
        dict(counts),
        flush=True,
    )


def load():
    ref = json.loads((HERE / "states.json").read_text())
    path = ROOT / "states.npz"
    require(
        checksum(path) == ref["file"] and checksum(HERE / "method.md") == ref["method"] == METHOD,
        "panel drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
