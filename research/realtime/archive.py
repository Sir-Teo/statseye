"""W312. Build decisions at exact minute endpoints, before inspecting book quality."""

import gzip
import hashlib
import json
import re
import sys
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.endgame.data import load
from research.execution.bars import parse
from statseye.feedclock import FeedClock

from .acquire import DESIGN, HERE, ROOT, get, identity, schedule
from .previous import PLAN

METHOD = "9b1eb4240669f67856208f77983c0e220e6404ed8912d55dc2a99082aecf28cd"
DELAYS = (0, 5, 15, 30)
WINDOWS = (120, 60, 30)


def prefix_arg():
    if sys.argv[1:] == ["previous"]:
        return "previous_"
    if sys.argv[1:]:
        raise SystemExit("expected no arguments or previous")
    return ""


def quotes(games, prefix="", *, worst=False):
    expected = json.loads((HERE / (prefix + "bars.json")).read_text())
    require(expected["plan"] == (PLAN if prefix else DESIGN), "bar design")
    positions = {
        r[k]: (i, j)
        for i, r in enumerate(games)
        for j, k in enumerate(("ticker",) if prefix else ("ticker", "inverse"))
    }
    v = np.full((len(games), 241, 2, 3), np.nan)
    count = 0
    for key, pin in expected["pins"].items():
        raw = gzip.decompress(
            (ROOT / ("earlier" if prefix else "bars") / (key + ".gz")).read_bytes()
        )
        require(hashlib.sha256(raw).hexdigest() == pin, "changed candles")
        body = json.loads(raw)
        for market in [body] if prefix else body["markets"]:
            i, j = positions.pop(market["ticker" if prefix else "market_ticker"])
            seen = set()
            for bar in market["candlesticks"]:
                delta = bar["end_period_ts"] - games[i]["tip"]
                require(delta % 60 == 0 and delta not in seen, "off-grid or duplicate price")
                seen.add(delta)
                if not 0 <= delta <= 14400:
                    continue
                close, high, vol = parse(bar)
                a, b = high if worst else close
                require(not vol < 0, "bad volume")
                v[i, delta // 60, j] = a, b, vol
                count += 1
    require(not positions, "missing contract")
    return v, count


def seconds(label):
    pieces = label.split(":")
    require(
        re.fullmatch(r"(?:[0-9]+:)?[0-9]+(?:\.[0-9]+)?", label)
        and (len(pieces) == 1 or float(pieces[-1]) < 60),
        "unknown clock",
    )
    v = float(pieces[-1]) + (60 * int(pieces[0]) if len(pieces) == 2 else 0)
    require(0 <= v <= 720, "invalid game clock")
    return v


def previous(r, teams, last):
    offense = teams.get(r.get("team", {}).get("id"), 0)
    kind = r["type"]["text"].lower()
    made = r.get("scoringPlay", False)
    if "defensive rebound" in kind:
        return -offense
    if "turnover" in kind:
        return offense
    if "free throw" in kind:
        f = re.search(r"(\d+) of (\d+)", kind)
        return offense if f and f[1] == f[2] and made else 0
    if "rebound" in kind or "jumpball" in kind or "jump ball" in kind:
        return 0
    if r.get("shootingPlay"):
        return offense if made else 0
    if "shooting foul" in kind:
        return 0
    return last


def timeline(plays, teams, win):
    side = 0
    back = 0
    prior = 0
    states = []
    for r in plays:
        if not r.get("wallclock"):
            break
        parsed = datetime.fromisoformat(r["wallclock"])
        require(parsed.tzinfo is not None, "missing time zone")
        stamp = parsed.timestamp()
        back += stamp < prior
        prior = stamp
        period = r["period"]["number"]
        side = previous(r, teams, side) if period == 4 else 0
        states.append(
            (
                stamp,
                period,
                seconds(r["clock"]["displayValue"]),
                r["homeScore"] - r["awayScore"],
                side,
                win.get(r["id"], np.nan),
            )
        )
    return (FeedClock(v[0] for v in states), states), int(back)


def observe(states, t, lag):
    feed, rows = states
    i = feed.as_of(t, lag=lag, max_age=60)
    if i is None:
        return None
    at, period, clock, margin, side, p = rows[i]
    if period != 4 or clock <= 0:
        return None
    return (i, clock, margin, side, p, t - at)


def run(prefix=""):
    if prefix:
        require(checksum(HERE / "previous.md") == PLAN, "replication drift")
    require(
        checksum(HERE / "method.md") == METHOD and checksum(HERE / "plan.md") == DESIGN,
        "design drift",
    )
    pin = json.loads((HERE / (prefix + "games.json")).read_text())
    require(pin["plan"] == (PLAN if prefix else DESIGN), "game design")
    rows = schedule(2026 if prefix else 2027)
    for event, r in rows.items():
        require(r.items() <= pin["rows"][event].items(), "schedule drift")
    d = load()
    events = list(rows)
    data = [pin["rows"][k] for k in events]
    book, count = quotes(data, prefix)
    pos = {e: i for i, e in enumerate(d["event"])}
    output = []
    discrepancies = {}
    audit = []
    for idx, (event, g) in enumerate(zip(events, data, strict=True)):
        i = pos[event]
        require(
            g["tip"] == d["cut"][i] + 1800 and g["paid"] == int(d["margin"][i] > 0), "W7 alignment"
        )
        if "id" not in g:
            continue
        pins = {}
        j = get(g["id"], pins)
        require(pins[g["id"]] == pin["pins"][g["id"]], "changed play data")
        header = j["header"]
        require(
            identity(header) == dict(home=g["home"], away=g["away"]) and header["id"] == g["id"],
            "wrong game",
        )
        teams = {
            c["id"]: 1 if c["homeAway"] == "home" else -1
            for c in header["competitions"][0]["competitors"]
        }
        plays = j["plays"]
        end = plays[-1]
        header_scores = {
            v["homeAway"]: int(v["score"]) for v in header["competitions"][0]["competitors"]
        }
        h, a = header_scores["home"], header_scores["away"]
        require(h - a == d["margin"][i] and h + a == d["total"][i], "header final score mismatch")
        if (end["homeScore"], end["awayScore"]) != (h, a):
            discrepancies[event] = dict(
                end_play=[end["homeScore"], end["awayScore"]], official=[h, a]
            )
        win = {v["playId"]: v["homeWinPercentage"] for v in j.get("winprobability", [])}
        require(
            len(win) == len(j.get("winprobability", [])) and all(0 <= x <= 1 for x in win.values()),
            "invalid comparison probabilities",
        )
        states, back = timeline(plays, teams, win)
        # This field is an ex-post execution veto only.
        ends = [
            datetime.fromisoformat(r["wallclock"]).timestamp()
            for r in plays
            if r["period"]["number"] == 4
            and r["type"]["text"] == "End Period"
            and r.get("wallclock")
        ]
        terminal = min(ends, default=0)
        audit.append(
            (
                len(plays),
                back,
                int(g["start"] != g["tip"]),
                len(plays) - len(states[1]),
                int(terminal == 0),
            )
        )
        for lag in DELAYS:
            todo = set(WINDOWS)
            for minute in range(241):
                t = g["tip"] + 60 * minute
                value = observe(states, t, lag)
                if value is None:
                    continue
                n, seconds_left, lead, side, espn, age = value
                for window in WINDOWS:
                    if window not in todo or seconds_left > window:
                        continue
                    todo.remove(window)
                    # Remove all later plays and re-evaluate the entire observation.
                    truncated, _ = timeline(plays[: n + 1], teams, win)
                    np.testing.assert_equal(observe(truncated, t, lag), value)
                    eligible = []
                    for delay in (1, 3, 5):
                        at = t + 60 * delay
                        eligible.append(
                            int(
                                0 < terminal
                                and at < terminal
                                and observe(states, at, lag) is not None
                            )
                        )
                    output.append(
                        (
                            idx,
                            minute,
                            lag,
                            window,
                            seconds_left,
                            lead,
                            side,
                            espn,
                            age,
                            int(0 < terminal <= t),
                            *eligible,
                        )
                    )
                if not todo:
                    break
    names = "index minute lag window seconds margin side espn age expired open1 open3 open5".split()
    out = {
        k: np.array(v, float if k in ("seconds", "espn", "age") else int)
        for k, v in zip(names, zip(*output, strict=True), strict=True)
    }
    path = ROOT / (prefix + "panel.npz")
    np.savez_compressed(
        path,
        **out,
        event=np.array(events),
        tip=np.array([g["tip"] for g in data]),
        book=book,
        paid=np.array([g["paid"] for g in data]),
    )
    summary = dict(
        zip(
            ("plays", "backwards", "tip_changes", "missing_clock_suffix", "missing_end"),
            map(int, np.sum(audit, 0)),
            strict=True,
        )
    )
    summary.update(
        discrepancies=discrepancies,
        matched=len(audit),
        candles=count,
        issued=len(output),
        expired=int(out["expired"].sum()),
    )
    print(summary, flush=True)
    write(
        ROOT / (prefix + "archive.json"),
        dict(
            method=METHOD,
            plan=pin["plan"],
            games=checksum(HERE / (prefix + "games.json")),
            bars=checksum(HERE / (prefix + "bars.json")),
            file=checksum(path),
            summary=summary,
        ),
    )


def panel(prefix=""):
    ref = json.loads((HERE / (prefix + "archive.json")).read_text())
    path = ROOT / (prefix + "panel.npz")
    require(
        checksum(path) == ref["file"] and checksum(HERE / "method.md") == ref["method"] == METHOD,
        "panel drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run(prefix_arg())
