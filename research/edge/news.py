"""Match announcement times and price paths, without attributing causality."""

import json
from collections import defaultdict
from contextlib import closing

import numpy as np

from .capture import ROOT, epoch, read_db


def changes(rows):
    old = {}
    for event, at, data in rows:
        players = data["players"]
        if event in old:
            for pid, info in players.items():
                prev = old[event].get(pid)
                if prev and prev["team_id"] == info["team_id"] and prev["status"] != info["status"]:
                    yield event, at, pid, info["team_id"], prev["status"], info["status"]
        old[event] = players


def announcements(db):
    rows = db.execute(
        "SELECT event,available,body FROM facts WHERE kind='availability' AND event LIKE '00226%' ORDER BY available,revision"
    )
    return list(changes((event, epoch(at), json.loads(body)["value"]) for event, at, body in rows))


def starters(db):
    seen = set()
    for e, t, ts, b in db.execute(
        "SELECT event,subject,available,body FROM facts WHERE kind='lineup' ORDER BY available,revision"
    ):
        data = json.loads(b)["value"]
        people = [
            pid
            for pid, v in data["players"].items()
            if v["position"] and v["lineupStatus"] == "Confirmed" and v["rosterStatus"] == "Active"
        ]
        if len(people) == 5 and (e, t) not in seen:
            seen.add((e, t))
            yield e, epoch(ts), t, people


def home_prices():
    return json.loads((ROOT / "winners.json").read_text())["games"]


def reaction(events, books):
    # Use the final minute ending strictly before release. Start post windows
    # at the first minute ending at least the requested lag after receipt.
    samples = []
    for event, ts in sorted(set(events)):
        if event not in books:
            continue
        tip, bars = books[event]
        x = (ts - tip) / 60
        if not -110 <= x <= -11:
            continue
        pre = int(np.ceil(x)) - 1
        indices = [pre - 5, pre, *[int(np.ceil(x)) + k for k in (1, 5, 10)]]
        if not all(str(i) in bars for i in indices):
            continue
        quotes = [bars[str(i)] for i in indices]
        if max(a - b for b, a, _ in quotes) > 0.05 + 1e-10:
            continue
        p = np.array([(b + a) / 2 for b, a, _ in quotes])
        samples.append((event, np.abs(p[[0, 2, 3, 4]] - p[1])))
    return dict(
        windows=len(samples),
        games=len({e for e, v in samples}),
        mean_abs_change=dict(
            zip(
                ["before5", "after1", "after5", "after10"],
                np.mean([v for _, v in samples], axis=0).tolist(),
                strict=True,
            )
        )
        if samples
        else {},
    )


def historical(d):
    with closing(read_db(".data/dec13.sqlite")) as db:
        news = announcements(db)
    by_event = defaultdict(list)
    for event, ts, pid, _team, _old, _new in news:
        by_event[event].append((ts, pid))
    recent = np.array(
        [
            [
                any(t - 3600 < ts <= t for ts, _ in by_event[e]),
                any(t - 3600 < ts <= t and pid == p for ts, pid in by_event[e]),
            ]
            for e, t, p in zip(d["event"], d["cut"], d["pid"], strict=True)
        ]
    )
    books = home_prices()
    return recent, dict(
        signed=signed(news, books),
        any_revision=reaction([(e, t) for e, t, *_ in news], books),
        newly_out=reaction([(e, t) for e, t, p, team, a, b in news if b == "Out"], books),
        available=reaction([(e, t) for e, t, p, team, a, b in news if b == "Available"], books),
    )


def signed(news, books):
    """Out announcements on one side only. Controls at same lead with no nearby change."""
    with np.load(".data/arena/nba.npz") as data:
        teams = dict(zip(data["event"], zip(data["home"], data["away"], strict=True), strict=True))
    by_time = defaultdict(list)
    revisions = defaultdict(set)
    for e, t, _p, team, _old, new in news:
        if e in books:
            revisions[e].add(t)
            by_time[e, t].append((team, new))

    def movement(e, i):
        bars = books[e][1]
        pairs = [bars.get(str(i + k)) for k in (-7, -1, 1, 5, 10)]
        if any(x is None or x[1] - x[0] > 0.05 + 1e-10 for x in pairs):
            return None
        p = np.array([(a + b) / 2 for a, b, _ in pairs])
        return p[[1, 2, 3, 4]] - p[[0, 1, 1, 1]]

    groups = defaultdict(list)
    for (e, t), items in by_time.items():
        sides = {team for team, status in items if status == "Out"}
        offset = (t - books[e][0]) / 60
        if len(sides) != 1 or not -110 <= offset <= -11 or not offset.is_integer():
            continue
        side = next(iter(sides))
        if side not in teams[e]:
            continue
        i = int(offset)
        delta = movement(e, i)
        if delta is None:
            continue
        controls = []
        for g, (tip, _bars) in books.items():
            if (
                g not in teams
                or g == e
                or any(abs(at - tip - 60 * i) <= 660 for at in revisions[g])
            ):
                continue
            v = movement(g, i)
            if v is not None:
                controls.append(np.abs(v))
        if not controls:
            continue
        direction = -1 if side == teams[e][0] else 1
        groups["one_side_out"].append((e, delta * direction, np.mean(controls, axis=0)))
        if len(items) == 1:
            groups["isolated_out"].append((e, delta * direction, np.mean(controls, axis=0)))
    return {
        k: dict(
            n=len(r),
            games=len(set(e for e, _, _ in r)),
            away_from_absent_team=np.mean([v for _, v, _ in r], axis=0).tolist(),
            abs_change=np.mean([abs(v) for _, v, _ in r], axis=0).tolist(),
            control_abs=np.mean([v for _, _, v in r], axis=0).tolist(),
        )
        for k, r in groups.items()
    }
