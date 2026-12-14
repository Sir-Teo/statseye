"""Reconstruct profiles from released box scores plus each report vintage."""

import json
from collections import defaultdict, deque
from contextlib import closing

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import epoch, read_db
from research.frontier.robustness import predict
from research.tight.fetch import D1
from research.walkforward.longrun import sample
from statseye.learn import ROLE, STATS
from statseye.nba_features import ABSENCE

from .archive import selections
from .select import HERE, ROOT, save

MODELS = {
    2026: "16a6d819838f03a10083f72b2615073d017b6484c8d69043ee47a52540c2e23e",
    2027: "5a384f5fd072a672e8497e21d962a893ef505879cd95c26b7e1b3577eda8f9e0",
}


def past(reports, x):
    """Team-game means include zeros for absences. The team clock resets each season."""
    history = defaultdict(lambda: deque(maxlen=10))
    with closing(read_db(".data/dec13.sqlite")) as db:
        results = iter(
            db.execute("""SELECT event,available,body FROM facts WHERE source='nba-archive-v1'
         AND kind='result' AND (event LIKE '00225%' OR event LIKE '00226%') ORDER BY available,event""")
        )
        row = next(results, None)
        last = -1
        for b in reports:
            require(b["ts"] >= last, "report order")
            last = b["ts"]
            while row and epoch(row[1]) <= last:
                event, _, body = row
                box = json.loads(body)["value"]
                for team in box["teams"]:
                    roster = {
                        p: (v["min"], v["pts"])
                        for p, v in box["players"].items()
                        if v["team_id"] == team and v["min"] > 0
                    }
                    history[event[:5], team].append(roster)
                row = next(results, None)
            games = history[b["event"][:5], b["club"]]
            points = {}
            for pid, i in b["roles"].items():
                mins, pts = np.mean([g.get(pid, (0, 0)) for g in games], axis=0)
                require(
                    abs(mins - x[i, ROLE.index("role_min")]) < 1e-9
                    and len(games) == x[i, ROLE.index("games")],
                    "unreleased minutes",
                )
                points[pid] = pts
            yield points


def rebuild(x, roles, points, status, pid):
    i = roles[pid]
    profile = x[i].copy()
    other = {k: ABSENCE.get(status.get(k), 0.0) for k in roles if k != pid}
    mins = [v * x[roles[k], ROLE.index("role_min")] for k, v in other.items()]
    fields = dict(
        team_report=int(bool(status)),
        other_minutes=sum(mins),
        other_max=max(mins, default=0.0),
        other_points=sum(v * points[k] for k, v in other.items()),
    )
    for name in (*ABSENCE, "Available"):
        fields[name.lower()] = int(status.get(pid) == name)
    for k, v in fields.items():
        profile[ROLE.index(k)] = v
    return profile


def probabilities(year, features, stats, k):
    path = D1 / f"opportunity-{year}.npz"
    require(checksum(path) == MODELS[year], "D1 drift")
    model = dict(np.load(path))
    require(model["year"].item() == year, "wrong season")
    pmfs = predict(model, features)
    out = np.full(len(features), np.nan)
    for stat, pmf in pmfs.items():
        ix = np.flatnonzero(stats == stat)
        tail = pmf[:, ::-1].cumsum(axis=1)[:, ::-1]
        out[ix] = np.column_stack((tail, np.zeros(len(tail))))[ix, np.minimum(k[ix], tail.shape[1])]
    require(
        np.isfinite(out).all() and (out >= -1e-10).all() and (out <= 1 + 1e-10).all(),
        "invalid forecast",
    )
    return np.clip(out, 0, 1)


def run():
    reports, rows = selections()
    d = sample()
    pts = list(past(reports, d["px"]))
    history = [reports[r["b"]] for r in rows]
    index = np.array([r["i"] for r in rows])
    j = d["pg"][index]
    stats = np.array([r["stat"] for r in rows])
    strikes = np.array([r["k"] for r in rows])
    year = d["year"][j]
    require(
        np.array_equal(d["event"][j], [b["event"] for b in history])
        and np.array_equal(d["pids"][index], [r["pid"] for r in rows])
        and np.array_equal(d["ready"][j], [b["tip"] + 43200 for b in history]),
        "profile alignment",
    )
    predictions = {}
    for vintage in ("old", "new"):
        x = np.stack(
            [
                rebuild(d["px"], b["roles"], pts[r["b"]], b[vintage], r["pid"])
                for r, b in zip(rows, history, strict=True)
            ]
        )
        output = np.full(len(rows), np.nan)
        for y in MODELS:
            m = year == y
            output[m] = probabilities(y, x[m], stats[m], strikes[m])
        predictions[vintage] = output
        if vintage == "new":
            used = np.array([b["ts"] == b["tip"] - 1800 for b in history])
            require(
                used.any() and np.allclose(x[used], d["px"][index[used]], rtol=0, atol=1e-9),
                "T-30 reconstruction",
            )
    played = d["py"][index, 0] > 0
    actual = d["py"][index, [STATS.index(s) for s in stats]]
    y = np.where(played, (actual >= strikes).astype(float), np.nan)
    np.savez(
        ROOT / "projections.npz",
        ticker=[r["ticker"] for r in rows],
        stat=stats,
        pid=d["pids"][index],
        year=year,
        event=d["event"][j],
        ready=d["ready"][j],
        ts=[b["ts"] for b in history],
        lead=[(b["tip"] - b["ts"]) // 60 for b in history],
        k=strikes,
        y=y,
        paid=[r["paid"] for r in rows],
        common=[r["common"] for r in rows],
        delta=[b["delta"] for b in history],
        **predictions,
    )
    result = dict(
        plan=checksum(HERE / "estimators.md"),
        models=MODELS,
        file=checksum(ROOT / "projections.npz"),
        checked=int(used.sum()),
        reports=len(reports),
        lines=len(rows),
    )
    save("projection", result)
    print(result)


if __name__ == "__main__":
    run()
