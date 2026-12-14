"""Independent ESPN injury snapshot archive. No predictive use during W53."""

import gzip
import hashlib
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from research.arena.data import require
from research.rotation.pilot import state
from statseye.core import canonical, instant, stamp
from statseye.live import ESPN, fetch
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .audit import ROOT

URL = ESPN + "injuries"


def parse(payload, catalog, published, received):
    data = json.loads(payload)
    source = instant(data["timestamp"])
    require(
        data["status"] == "success"
        and data["season"]["year"] == 2027
        and data["season"]["type"] == 2
        and 0 <= (received - published).total_seconds() <= 150
        and 0 <= (received - source).total_seconds() <= 300,
        "invalid injury clock or season",
    )
    players = {}
    teams = set()
    entries = set()
    names = []
    conflicts = []
    for group in data["injuries"]:
        for item in group["injuries"]:
            athlete = item["athlete"]
            team = catalog.team(athlete)
            require(
                group["id"] == athlete["team"]["id"]
                and group["displayName"] == athlete["team"]["displayName"],
                "team mismatch",
            )
            teams.add(team)
            name = athlete["displayName"]
            key = catalog.player(name)
            reported = instant(datetime.fromisoformat(item["date"]))
            require(reported <= source and item["id"] not in entries, "future or duplicate injury")
            entries.add(item["id"])
            status = item["status"]
            fantasy = item.get("details", {}).get("fantasyStatus", {}).get("abbreviation")
            if (
                status == "Out"
                and fantasy == "GTD"
                or status == "Day-To-Day"
                and fantasy in ("OFS", "OUT")
            ):
                conflicts.append(name)
            if key is None:
                names.append(name)
                continue
            require(key not in players, "duplicate player")
            players[key] = dict(
                team=team,
                status=status,
                fantasy=fantasy,
                report=item["id"],
                updated=stamp(reported),
            )
    require(teams and players, "empty injury list")
    return dict(
        source=stamp(source),
        players=players,
        teams=len(teams),
        unresolved=names,
        conflicts=conflicts,
    )


def collect(catalog, folder, request=fetch, clock=now):
    requested = clock()
    meta = dict(url=URL, requested=stamp(requested))
    try:
        payload, published = request(URL)
        received = clock()
        sha = hashlib.sha256(payload).hexdigest()
        meta.update(sha256=sha, received=stamp(received), published=stamp(published))
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / (sha + ".gz")
        if not path.exists():
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(payload, compresslevel=2))
            os.replace(tmp, path)
        require(requested <= received, "clock regression")
        meta.update(parse(payload, catalog, published, received))
    except Exception as exc:
        meta["error"] = f"{type(exc).__name__}: {exc}"[:240]
    available = clock()
    require(
        available >= requested
        and ("received" not in meta or instant(meta["received"]) <= available),
        "clock regression",
    )
    meta["available"] = stamp(available)
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "receipts.jsonl").open("a") as f:
        f.write(canonical(meta) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return dict({k: v for k, v in meta.items() if k != "players"}, n=len(meta.get("players", {})))


def monitor(stop, end):
    folder = ROOT / "injuries"
    catalog = Catalog(Path(".data/nba"), 2027)
    while not stop.is_set() and now() < end:
        try:
            status = collect(catalog, folder)
        except Exception as exc:
            status = dict(error=str(exc)[:240], at=stamp(now()))
        state(ROOT / "injuries.json", status)
        stop.wait(min(timedelta(minutes=10).total_seconds(), max(0, (end - now()).total_seconds())))
