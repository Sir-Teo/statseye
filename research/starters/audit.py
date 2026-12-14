"""W49. Replay actual HTTP receipts, keeping final labels separate."""

import gzip
import hashlib
import json
from collections import Counter
from datetime import timedelta
from pathlib import Path

from research.arena.data import checksum, require
from research.margins.model import compare as paired_compare
from statseye.core import instant, stamp
from statseye.nba_feeds import Catalog, final, lineups, scoreboard

HERE = Path(__file__).parent
ROOT = Path(".data/starters")
LIVE = Path(".data/live")
DAY = "2026-12-13"
LEADS = (90, 60, 45, 30, 20, 15, 10, 5)


def compare(*args):
    result = paired_compare(*args)
    result["observations"] = result.pop("games")
    return result


def save(key, data):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{key}.json").write_text(
        json.dumps(
            dict(data, protocol=checksum(HERE / "plan.md")),
            indent=2,
            allow_nan=False,
            sort_keys=True,
        )
        + "\n"
    )


def raw(q):
    body = gzip.decompress((LIVE / "raw" / (q["sha256"] + ".gz")).read_bytes())
    require(hashlib.sha256(body).hexdigest() == q["sha256"], "raw drift")
    return json.loads(body)


def five(row):
    if row["game_status"] != 1:
        return None
    active = {pid: p for pid, p in row["players"].items() if p["position"]}
    if len(active) != 5 or any(v["rosterStatus"] != "Active" for v in active.values()):
        return None
    return (
        "confirmed"
        if all(v["lineupStatus"] == "Confirmed" for v in active.values())
        else "projected",
        frozenset(active),
    )


def observed(rows, t, original):
    for done, received, valid, values in reversed(rows):
        if done > t or (original and not valid):
            continue
        if not 0 <= (t - received).total_seconds() <= 150:
            return {}
        return values
    return {}


def starters(data, catalog, event, game):
    valid = final(data, catalog, event, game).value["players"]
    result = {}
    for t in data["boxscore"]["players"]:
        team = catalog.team(t)
        people = [
            catalog.player(v["athlete"]["displayName"])
            for v in t["statistics"][0]["athletes"]
            if v["starter"] is True
        ]
        require(
            team not in result
            and len(set(people)) == len(people) == 5
            and all(valid[p]["team_id"] == team for p in people),
            "starter labels",
        )
        result[team] = set(people)
    require(set(result) == set(game["participants"]), "teams")
    return result


def read(path):
    catalog = Catalog(Path(".data/nba"), 2027)
    rows = []
    games = {}
    reports = {}
    hashes = set()
    for poll in map(json.loads, path.read_text().splitlines()):
        done = instant(poll["finished"])
        for q in poll["requests"]:
            url = q.get("url", "")
            if "sha256" not in q:
                continue
            if url.endswith("scoreboard?dates=20261213") and "error" not in q:
                for u in scoreboard(raw(q), catalog, DAY, instant(q["response_at"]), 2027):
                    if u.kind == "schedule" and u.value["status"] == "scheduled":
                        previous = games.setdefault(u.event, u.value)
                        require(previous == u.value, "schedule change")
            if "summary?event=" in url and "error" not in q:
                reports[url.split("=")[-1]] = q
            if "00_daily_lineups_20261213" in url:
                received = instant(q["received_at"])
                require(
                    instant(q["requested_at"]) <= received <= done
                    and 0 <= (received - instant(q["response_at"])).total_seconds() <= 150,
                    "clocks",
                )
                updates = list(lineups(raw(q), catalog, DAY))
                values = {(u.event, u.subject): five(u.value) for u in updates}
                require(
                    len(values) == len(updates) and all(e in games for e, k in values),
                    "lineup identity",
                )
                rows.append((done, received, "error" not in q, values))
                hashes.add(q["sha256"])
    labels = {}
    for e, g in games.items():
        q = reports[g["espn_id"]]
        require(instant(q["received_at"]) > instant(g["starts_at"]), "early label")
        for t, ids in starters(raw(q), catalog, e, g).items():
            labels[e, t] = ids
    require(
        len(labels) == 12 and all(r[0] <= s[0] for r, s in zip(rows, rows[1:], strict=False)),
        "coverage",
    )
    return rows, games, labels, len(hashes)


def report(rows, games, labels, original):
    results = {}
    for lead in LEADS:
        counts = Counter()
        for pair, truth in labels.items():
            tip = instant(games[pair[0]]["starts_at"])
            value = observed(rows, tip - timedelta(minutes=lead), original).get(pair)
            if value is None:
                counts["unavailable"] += 1
                continue
            key, five = value
            counts[key] += 1
            counts[key + "_correct"] += int(five == truth)
            counts[key + "_players"] += len(five & truth)
        results[str(lead)] = dict(counts)
    first = {}
    for pair, truth in labels.items():
        tip = instant(games[pair[0]]["starts_at"])
        seen = [
            (done, values[pair][1])
            for done, received, valid, values in rows
            if (valid or not original)
            and done < tip
            and (done - received).total_seconds() <= 150
            and values.get(pair)
            and values[pair][0] == "confirmed"
        ]
        if seen:
            first["/".join(pair)] = dict(
                first=stamp(seen[0][0]),
                lead_seconds=(tip - seen[0][0]).total_seconds(),
                correct=seen[0][1] == truth,
                versions=len({f for t, f in seen}),
            )
    return dict(leads=results, confirmation=first)


def run():
    path = LIVE / f"polls-{DAY}.jsonl"
    rows, games, labels, n = read(path)
    result = dict(
        log=checksum(path),
        responses=len(rows),
        unique=n,
        recovered=sum(not v[2] for v in rows),
        original=report(rows, games, labels, True),
        reparsed=report(rows, games, labels, False),
    )
    save("receipt", result)
    for k in ("original", "reparsed"):
        print(k, result[k]["leads"], len(result[k]["confirmation"]))


if __name__ == "__main__":
    run()
