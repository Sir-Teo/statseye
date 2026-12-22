"""W599: an opening NBA price brought up to date by injury reports up to ten minutes before.

The shipped filter is run with the reports of 20 hours before the start and with those of 10
minutes before. The opening price moves by a share of the difference, and by a share of the
gap between the filter and the price. The game's own closing price is never read.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.refresh import Shares, edge, refresh

from . import data
from .blend import interval
from .extra import ROOT
from .model import forecasts
from .rotation import attach
from .score import _numbers

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen10.json", HERE / "results10.json"


def prices(rows):
    """Opening and closing chances by game, matched by start and score, teams by vote."""
    sold = []
    for path in sorted(ROOT.glob("nbaodds/*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                at = datetime.fromisoformat(r["start_time_utc"].replace("Z", "+00:00"))
                sold.append((at.astimezone(UTC).timestamp(), r))
    by = defaultdict(list)
    for m in rows:
        by[m.margin].append(m)
    votes = Counter()
    near = []
    for at, r in sold:
        close = [m for m in by[float(r["home_score"]) - float(r["away_score"])]
                 if abs(m.tip - at) < 6 * 3600]
        near.append(close)
        for m in close:
            votes[r["home_team"], m.home[0][0]] += 1
            votes[r["away_team"], m.away[0][0]] += 1
    team = {}
    for (name, t), _ in votes.most_common():
        if name not in team and t not in team.values():
            team[name] = t
    out = {}
    for (_, r), close in zip(sold, near, strict=True):
        for m in close:
            if (team.get(r["home_team"]), team.get(r["away_team"])) == (m.home[0][0], m.away[0][0]):
                a, b = float(r["open_home_win_prob"]), float(r["close_home_win_prob"])
                out[m.event] = ((1 - a, a), (1 - b, b))
    return out


def games(seasons, key=None):
    v = json.loads((HERE / "frozen.json").read_text())["settings"]["nba"]
    runs = [attach(key is not None, key, late=s) for s in (20 * 3600, 1800, 600)]
    told = [forecasts(r, v) for r in runs]
    known, out = prices(runs[0]), []
    for i, m in enumerate(runs[0]):
        if m.season in seasons and m.event in known:
            first, last = known[m.event]
            out.append(dict(early=first, close=last, y=data.outcome(m, 2), tip=m.tip,
                            before=told[0][i].chances, half=told[1][i].chances,
                            after=told[2][i].chances,
                            week=("nba", m.season, int((m.tip / 86400 + 3) // 7))))
    return out


def fit(held):
    x = np.array([[edge(g["after"]) - edge(g["before"]), edge(g["after"]) - edge(g["early"])]
                  for g in held])
    y = np.array([edge(g["close"]) - edge(g["early"]) for g in held])
    w = np.linalg.lstsq(x, y, rcond=None)[0]
    return dict(news=float(w[0]), gap=float(w[1]))


def report(held, v):
    shares = Shares(v["news"], v["gap"])
    new = [refresh(g["early"], g["after"], g["before"], g["after"], shares=shares) for g in held]
    p = dict(new=new, early=[g["early"] for g in held], close=[g["close"] for g in held],
             filter=[g["after"] for g in held], filter_30=[g["half"] for g in held])
    loss = {k: np.array([data.logloss(q, g["y"]) for q, g in zip(x, held, strict=True)])
            for k, x in p.items()}
    far = {k: np.array([(edge(q) - edge(g["close"])) ** 2 for q, g in zip(x, held, strict=True)])
           for k, x in p.items() if k != "close"}
    week = [(None, None, None, g["week"]) for g in held]
    told = lambda d: dict(delta=float(d.mean()), interval=interval(week, d))  # noqa: E731
    return dict(games=len(held), loss={k: float(x.mean()) for k, x in loss.items()},
                distance={k: float(x.mean()) for k, x in far.items()},
                move_told=float(1 - far["new"].mean() / far["early"].mean()),
                **{f"new_vs_{k}": told(loss["new"] - loss[k]) for k in ("early", "filter", "close")},
                closer_than_early=told(far["new"] - far["early"]),
                closer_than_filter=told(far["new"] - far["filter"]))


def show(r):
    print(r["games"], {k: round(x, 5) for k, x in r["loss"].items()}, "move told",
          round(r["move_told"], 3), "distance", {k: round(x, 4) for k, x in r["distance"].items()})
    for k, x in r.items():
        if isinstance(x, dict) and "delta" in x:
            print("  ", k, round(x["delta"], 5), [round(i, 5) for i in x["interval"]])


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "tune":
        held = games((2025, 2026))
        print("all", fit(held))
        for a, b in ((2025, 2026), (2026, 2025)):
            v = fit([g for g in held if g["week"][1] == a])
            print("fitted on", a, v, "used on", b)
            show(report([g for g in held if g["week"][1] == b], v))
    elif what == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(fit(games((2025, 2026))), indent=1, sort_keys=True) + "\n")
        print(FROZEN.read_text())
    elif what in ("score", "verify"):
        if what == "score" and RESULT.exists():
            raise SystemExit("these games were already scored for W599")
        body = report(games((2027,), data.KEY), json.loads(FROZEN.read_text()))
        if what == "score":
            RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
            show(body)
        else:
            kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(body))
            worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
            print("largest difference from the W599 count", worst)
            if worst > 1e-9:
                raise SystemExit("the W599 count is not reproduced")
