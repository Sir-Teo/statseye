"""Small independent calendar snapshots, reconstructed from recorded NBA facts."""

import json
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import endpoints, read_db, schedule
from research.flow.archive import OFFSETS, matrix
from research.frontier.archive import Fetch
from research.frontier.gamebook import decode
from statseye.nba_feeds import ET, Catalog

from .archive import prices
from .freeze import BOUNDARY
from .meta import HERE, ROOT, SERIES, save


def calendar(completed):
    codes = {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}
    with closing(read_db()) as db:
        db.execute("BEGIN")
        sched = schedule(db)
        labels = {
            event: json.loads(body)["value"]
            for event, body in db.execute(
                "SELECT event,body FROM facts WHERE kind='result' AND source='nba-observed-v1' ORDER BY batch,revision"
            )
        }
    games = {}
    for event, v in sorted(sched.items()):
        t = datetime.fromisoformat(v["starts_at"]).astimezone(ET)
        if t.date().isoformat() not in (
            ("2026-12-12", "2026-12-13") if completed else ("2026-12-14",)
        ):
            continue
        require(v["status"] == ("final" if completed else "scheduled"), "status changed")
        tag = endpoints(v, codes)["winner"].split("=")[-1].split("-")[1]
        entry = dict(tag=tag, date=str(t.date()), tip=int(t.timestamp()), teams=v["participants"])
        if completed:
            a, b = v["participants"]
            pts = labels[event]["teams"]
            require(set(pts) == {a, b} and event not in games, "team identity")
            entry["margin"] = pts[a]["pts"] - pts[b]["pts"]
        games[event] = entry
    require(len(games) == (14 if completed else 11), "unexpected calendar")
    return games


def markets(game, fetch, completed):
    tag = game["tag"]
    out = {}
    for series in (SERIES, "KXNBAGAME"):
        event = series + "-" + tag
        obj = fetch.get(event_ticker=event, limit=1000)
        require(not obj.get("cursor"), "incomplete markets")
        for r in obj["markets"]:
            k = r["ticker"]
            require(
                r["event_ticker"] == event and k not in out and r["market_type"] == "binary",
                "invalid market",
            )
            if series == SERIES:
                item = decode(r, series, tag)
                require(item and item[1] > 0, "unknown threshold")
                level = item[1] * item[2]
                reverse = level < 0
            else:
                require(k in {event + "-" + x for x in (tag[-3:], tag[-6:-3])}, "winner tag")
                level = 0
                reverse = k.endswith(tag[-6:-3])
            opened = datetime.fromisoformat(r["open_time"]).timestamp()
            if opened > game["tip"] - 600:
                continue
            if completed:
                y = float(game["margin"] > level)
                require(
                    r["status"] == "finalized"
                    and float(r["settlement_value_dollars"]) == (1 - y if reverse else y),
                    "settlement mismatch " + k,
                )
            out[k] = dict(cut=game["tip"] - 1800, opened=opened, level=level, reverse=reverse)
    require(
        len(out) > 2 and len({x["level"] for x in out.values()}) == len(out) - 1, "incomplete slate"
    )
    return out


def arrange(spec):
    spread = sorted((k for k, v in spec.items() if v["level"]), key=lambda k: spec[k]["level"])
    winner = sorted(
        (k for k, v in spec.items() if not v["level"]), key=lambda k: spec[k]["reverse"]
    )
    require(len(winner) == 2 and 0 < len(spread) <= 73, "wrong number of markets")
    return spread + winner


def build():
    lock = json.loads((HERE / "frozen.json").read_text())
    require(lock["plan"] == checksum(HERE / "later.md"), "unregistered replay")
    fetch = Fetch()
    fetch.folder = ROOT / "extra"
    fetch.folder.mkdir(exist_ok=True)
    calendar_path = ROOT / "later_games.json"
    if not calendar_path.exists():
        save("later_games", calendar(True))
    games = json.loads(calendar_path.read_text())
    require(min(r["tip"] - 5400 for r in games.values()) > BOUNDARY, "overlap")
    contracts = {}
    order = []
    sizes = set()
    for s in games.values():
        one = markets(s, fetch, True)
        require(not contracts.keys() & one.keys(), "duplicate events")
        contracts.update(one)
        order.extend(arrange(one))
        sizes.add(len(one))
    require(len(sizes) == 1, "unequal ladder sizes")
    size = sizes.pop()
    idx = {key: i for i, key in enumerate(order)}
    b = np.empty((len(idx), len(OFFSETS), 5))
    for k, r in prices(2027, contracts, fetch):
        v = contracts[k]
        b[idx[k]] = matrix(r, k, v["cut"], v["opened"], v["reverse"])
    levels = np.array([contracts[k]["level"] for k in order]).reshape(len(games), size)[:, :-2]
    values = list(games.values())
    margins = np.array([v["margin"] for v in values])
    bars = b.reshape(len(games), size, len(OFFSETS), 5)
    path = ROOT / "later.npz"
    np.savez(
        path,
        spread=bars[:, :-2],
        winner=bars[:, -2:],
        date=[v["date"] for v in values],
        level=levels,
        cut=[v["tip"] - 1800 for v in values],
        paid=(margins[:, None] > levels).astype(float),
        win=(margins > 0).astype(float),
    )
    save("later_sources", fetch.hashes)
    save(
        "extra",
        dict(
            games=checksum(calendar_path),
            raw=checksum(ROOT / "later_sources.json"),
            panel=checksum(path),
            model=checksum(HERE / "frozen.json"),
            contracts=len(contracts),
        ),
    )


if __name__ == "__main__":
    build()
