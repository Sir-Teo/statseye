"""Replay historical NBA participation features from information available at a lead."""

import json
from collections import defaultdict, deque
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import checksum, load, require
from research.edge.capture import epoch, read_db
from research.frontier.counts import get
from statseye.learn import ROLE
from statseye.nba_features import ABSENCE

HERE = Path(__file__).parent
ROOT = Path(".data/participation")
NBA = Path(".data/arena")
NAMES = (*ABSENCE, "Available")
REPORT = ("team_report", *(k.lower() for k in NAMES), "other_minutes", "other_points", "other_max")
COLS = [ROLE.index(k) for k in REPORT]
LEADS = (90, 30, 15, 5, 32)


def save(name, result):
    path = ROOT / (name + ".json")
    path.write_text(json.dumps(result, sort_keys=True, allow_nan=False, indent=2) + "\n")


def games():
    d = load(NBA, "nba")
    d["tip"] = d["cut"] + 1800
    ready = np.sort(d["ready"])
    release = np.searchsorted(ready, d["cut"], "right")
    for lead in LEADS:
        require(
            np.array_equal(release, np.searchsorted(ready, d["tip"] - lead * 60, "right")),
            "role clock",
        )
    return d


def archive(d):
    wanted = set(d["event"][np.isfinite(d["ready"])])
    reports = defaultdict(list)
    results = []
    with closing(read_db(".data/dec13.sqlite")) as db:
        for (
            event,
            ts,
            kind,
            body,
        ) in db.execute("""SELECT event,available,kind,body FROM facts WHERE source='nba-archive-v1'
           AND event LIKE '0022%' AND kind IN ('availability','result') ORDER BY available,event,revision"""):
            if event not in wanted:
                continue
            r = json.loads(body)
            require(not r["withdrawn"], "withdrawal")
            v = r["value"]
            if kind == "availability":
                require(ts == r["published_at"], "report timing")
                reports[event].append((int(epoch(ts)), v["players"]))
            else:
                results.append((int(epoch(ts)), event, v))
    require(len(results) == len(wanted) == len({x[1] for x in results}), "result coverage")
    return reports, results


def at(rows, cut):
    return [(ts, v) for ts, v in rows if ts <= cut]


def snapshot(rows, club, ids, minutes, points, cut):
    """Return only the status-dependent slice plus report history features."""
    zero = np.zeros((len(ids), len(COLS) + 14))
    if not rows:
        return zero
    ts, raw = rows[-1]
    require(ts <= cut, "future report")
    listed = {p: v for p, v in raw.items() if v["team_id"] == club}
    flags = np.array([listed.get(p, {}).get("status", "") for p in ids])
    status = flags[:, None] == np.array(NAMES)
    loss = status[:, :4] @ np.array(list(ABSENCE.values()))
    mins = loss * minutes
    pts = loss * points
    top = np.argmax(mins)
    other = np.full(len(ids), mins[top])
    other[top] = np.max(np.delete(mins, top), initial=0.0)
    zero[:, : len(COLS)] = np.column_stack(
        (np.full(len(ids), bool(listed)), status, mins.sum() - mins, pts.sum() - pts, other)
    )
    zero[:, len(COLS) : len(COLS) + 3] = [
        min((cut - ts) / 60, 360),
        min(len(rows), 12),
        len(listed),
    ]
    for i, pid in enumerate(ids):
        path = [(t, v[pid]) for t, v in rows if pid in v and v[pid]["team_id"] == club]
        if not path:
            continue
        info = listed.get(pid, {})
        reason = str(info.get("reason") or "").lower()
        detail = str(info.get("detail") or "").lower()
        statuses = [r["status"] for _, r in path]
        last = statuses[-1]
        zero[i, len(COLS) + 3 :] = [
            min((cut - path[0][0]) / 60, 1440),
            min((cut - path[-1][0]) / 60, 360),
            sum(a != b for a, b in zip(statuses, statuses[1:], strict=False)),
            int(last != statuses[0]),
            ABSENCE.get(statuses[0], 0),
            int("injury" in reason),
            int("illness" in detail),
            int("g league" in reason),
            int("personal" in reason),
            int("rest" in detail or "rest" in reason),
            int("management" in detail),
        ]
    return zero


def team_history(pids, history):
    """Signed prior rotation history without current player availability."""
    out = []
    for pid in pids:
        minutes = np.array([game.get(pid, (0.0, 0.0))[0] for game, _ in history])
        points = np.array([game.get(pid, (0.0, 0.0))[1] for game, _ in history])
        loss = np.array([ABSENCE.get(news.get(pid), 0) for _, news in history])
        played = minutes > 0
        healthy = loss < 0.15
        counts = np.cumprod((played[::-1] == played[-1]).astype(int)).sum()
        share = (1 + (played & healthy).sum()) / (2 + healthy.sum())
        out.append(
            [
                minutes.mean(),
                points.mean(),
                counts * (1 if played[-1] else -1),
                played[-3:].sum(),
                played[-5:].sum(),
                played[-2] if len(played) > 1 else 0,
                loss[-1],
                loss[-3:].mean(),
                loss.mean(),
                share,
                ((~played) & healthy).sum(),
                minutes[healthy].mean() if healthy.any() else 0.0,
                minutes[played].mean() if played.any() else 0.0,
                np.mean([len(game) for game, _ in history]),
                sum(pid in game for game, _ in list(history)[-2:]),
                np.mean([game.get(pid, (0.0, 0.0))[0] >= 20 for game, _ in history]),
            ]
        )
    return np.array(out)


def build(d, reports, results):
    g = d["pg"]
    index = np.searchsorted(g, np.arange(len(d["cut"]) + 1))
    x = d["px"]
    m = get(x, "role_min")
    is_home = get(x, "home") == 1
    valid = np.isfinite(d["ready"])
    paths = np.zeros((len(LEADS), len(g), len(COLS) + 14), np.float64)
    rolling = np.zeros((len(g), 16))
    history = defaultdict(lambda: deque(maxlen=10))
    cursor = 0
    tip = dict(zip(d["event"], d["tip"], strict=True))
    for j, event in enumerate(d["event"]):
        if not valid[j]:
            continue
        while cursor < len(results) and results[cursor][0] <= d["cut"][j]:
            _, past, box = results[cursor]
            previous = at(reports[past], tip[past] - 1800)
            raw = previous[-1][1] if previous else {}
            for team in box["teams"]:
                roster = {
                    p: (r["min"], r["pts"])
                    for p, r in box["players"].items()
                    if r["team_id"] == team and r["min"] > 0
                }
                listed = {p: r["status"] for p, r in raw.items() if r["team_id"] == team}
                history[past[:5], team].append((roster, listed))
            cursor += 1
        rows = np.arange(index[j], index[j + 1])
        for home, team in ((True, d["home"][j]), (False, d["away"][j])):
            ix = rows[is_home[rows] == home]
            if not len(ix):
                continue
            ids = d["pids"][ix]
            h = team_history(ids, history[event[:5], team])
            require(np.allclose(h[:, 0], m[ix], rtol=0, atol=1e-9), "historical profile mismatch")
            rolling[ix] = h
            for k, lead in enumerate(LEADS):
                cut = d["tip"][j] - lead * 60
                paths[k, ix] = snapshot(at(reports[event], cut), team, ids, h[:, 0], h[:, 1], cut)
        if j % 1000 == 0:
            print(j, flush=True)
    use = valid[g]
    ref = paths[LEADS.index(30), use, : len(COLS)]
    require(np.allclose(ref, x[use][:, COLS], atol=1e-9, rtol=0), "T-30 feature mismatch")
    return rolling, paths


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d = games()
    reports, results = archive(d)
    history, paths = build(d, reports, results)
    np.savez_compressed(ROOT / "features.npz", history=history, paths=paths)
    result = dict(
        plan=checksum(HERE / "plan.md"),
        panels=checksum(ROOT / "features.npz"),
        source=checksum(NBA / "nba.npz"),
        games=len(results),
        reports=sum(map(len, reports.values())),
        rows=int(np.isfinite(d["ready"][d["pg"]]).sum()),
    )
    save("features", result)
    print(result)


if __name__ == "__main__":
    run()
