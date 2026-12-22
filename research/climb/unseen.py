"""W600: ice hockey and baseball, which nothing here was made or tuned for.

Only the usual spread of a margin is given, from general knowledge: 2.5 goals and 4.4 runs.
The filter learns from released results and past closing prices, as in every other sport.
"""

import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.presets import untuned
from statseye.refresh import edge
from statseye.skill import Contest, Skill

from . import data
from .blend import interval
from .extra import ROOT

HERE = Path(__file__).parent
RESULT = HERE / "results11.json"
SPORTS = {"nhl": (2.5, "2025-11-07"), "mlb": (4.4, "2025-05-01")}
PLAIN = (0.46, 0.54)
"""What is known of a game when nothing is known of its sides, in both sports."""


def games(sport):
    out = []
    for path in sorted(ROOT.glob(f"newsports/{sport}_*.csv")):
        with path.open(encoding="utf8") as f:
            for r in csv.DictReader(f):
                if r["season_type"] != "regular" or r["home_score"] == r["away_score"]:
                    continue
                at = datetime.fromisoformat(r["start_time_utc"].replace("Z", "+00:00"))
                p, q = float(r["close_home_win_prob"]), float(r["open_home_win_prob"])
                out.append(dict(event=r["game_id"], at=at.astimezone(UTC).timestamp(),
                                season=path.stem[:11], home=r["home_team"], away=r["away_team"],
                                margin=float(r["home_score"]) - float(r["away_score"]),
                                close=(1 - p, p), early=(1 - q, q)))
    return sorted(out, key=lambda g: (g["at"], g["event"]))


def told(sport):
    scale, first = SPORTS[sport]
    first = datetime.fromisoformat(first).replace(tzinfo=UTC).timestamp()
    model, waiting, out = Skill(untuned(scale)), [], []
    for g in games(sport):
        while waiting and waiting[0][0] <= g["at"] - 1800:
            _, _, c, margin, line = waiting.pop(0)
            model.learn(c, margin, line)
        c = Contest(g["event"], g["at"] - 1800, g["season"], {"team:" + g["home"]: 1.0},
                    {"team:" + g["away"]: 1.0})
        p = model.forecast(c).chances
        waiting.append((g["at"] + 43200, g["event"], c, g["margin"], edge(g["close"]) * scale))
        if g["at"] >= first:
            y = int(g["margin"] > 0)
            out.append(dict(event=g["event"], week=(None, None, None, (sport, g["season"], int(
                (g["at"] / 86400 + 3) // 7))), **{k: data.logloss(x, y) for k, x in (
                    ("filter", p), ("plain", PLAIN), ("early", g["early"]),
                    ("close", g["close"]))}))
    return out


def measure():
    body = {}
    for sport in SPORTS:
        rows = told(sport)
        mean = {k: float(np.mean([r[k] for r in rows])) for k in ("filter", "plain", "early",
                                                                  "close")}
        week = [r["week"] for r in rows]
        gap = lambda a, b: np.array([r[a] - r[b] for r in rows])  # noqa: B023, E731
        body[sport] = dict(games=len(rows), loss=mean, captured=(
            mean["plain"] - mean["filter"]) / (mean["plain"] - mean["close"]), **{
                f"filter_vs_{b}": dict(delta=float(gap("filter", b).mean()),
                                       interval=interval(week, gap("filter", b)))
                for b in ("plain", "early", "close")})
    return body


if __name__ == "__main__":
    if sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W600")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W600 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W600 count is not reproduced")
