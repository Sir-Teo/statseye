"""W623, a look and no test: which of last week's results does an NFL opening line lack?

A result of Thursday is out days before a line of Sunday night, and one of Monday night is not.
What the filter made of each day's results is set beside where the line went after it opened.
"""

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from statseye.adapt import replay
from statseye.skill import Settings

from . import carry
from .adapt import history

RESULT = Path(__file__).parent / "weekday.json"
DAY = 86400
HOLD = {"Thursday": 12.5, "Saturday": 10.5, "Sunday, afternoon": 9.5, "Sunday, night": 9.5, "Monday": 8.5}
"""Days after which a result is told, so that it comes after the side's next game a week on."""


def day(m):
    t = datetime.fromtimestamp(m.tip, ZoneInfo("America/New_York"))
    name = t.strftime("%A")
    if name == "Sunday":
        return "Sunday, night" if t.hour >= 19 else "Sunday, afternoon"
    return name if name in HOLD else "Thursday" if name in ("Wednesday", "Friday") else "Monday"


if __name__ == "__main__":
    rows = carry.rows()
    known, _ = carry.lines(rows)
    when = {m.event: day(m) for m, in rows}
    games, s = history(rows), Settings.from_dict(json.loads(carry.FROZEN.read_text())["filter"])

    def ask(held):
        late = [g._replace(ready=g.contest.at + HOLD[when[g.contest.event]] * DAY)
                if when[g.contest.event] in held else g for g in games]
        return {g.contest.event: f.mean for g, f in replay(late, s)[0]}

    full, none = ask(()), ask(tuple(HOLD))
    without = {d: ask((d,)) for d in HOLD}
    keys = [g.contest.event for g in games if g.contest.event in known]
    first, close = np.array([known[k] for k in keys]).T
    went = close - first
    week = np.array([int(g.contest.at // (7 * DAY)) for g in games if g.contest.event in known])
    x = np.array([[none[k] - known[k][0] for k in keys]] + [[full[k] - without[d][k] for k in keys] for d in HOLD]).T
    names = ["the filter without last week, less the opening", *HOLD]

    def solve(i):
        return np.linalg.lstsq(x[i], went[i], rcond=None)[0]

    b, rng, weeks = solve(np.arange(len(went))), np.random.default_rng(623), {}
    for i, w in enumerate(week):
        weeks.setdefault(w, []).append(i)
    weeks = [np.array(v) for v in weeks.values()]
    many = np.array([solve(np.concatenate([weeks[j] for j in rng.integers(0, len(weeks), len(weeks))]))
                     for _ in range(2000)])
    body = {}
    for j, name in enumerate(names):
        lo, hi = np.quantile(many[:, j], [0.025, 0.975])
        body[name] = dict(points=float(b[j]), interval=[float(lo), float(hi)], sd=float(x[:, j].std()),
                          games=int((abs(x[:, j]) > 0.25).sum()))
        print(f"{name:48} line went {b[j]:+.3f} [{lo:+.3f}, {hi:+.3f}] per point, sd {x[:, j].std():.2f},",
              body[name]["games"], "games moved by a quarter point or more")
    # How much of each day's news is in the opening already, and how much in the close.
    z = np.column_stack([[none[k] for k in keys], x[:, 1:]])

    def held(i):
        both = np.column_stack([first, close])[i]
        return np.linalg.lstsq(z[i], both, rcond=None)[0]

    b = held(np.arange(len(went)))
    many = np.array([held(np.concatenate([weeks[j] for j in rng.integers(0, len(weeks), len(weeks))]))
                     for _ in range(2000)])
    for j, name in enumerate(["the filter without last week", *HOLD]):
        at = body.setdefault(name, {})
        for q, line in enumerate(("opening", "closing")):
            lo, hi = np.quantile(many[:, j, q], [0.025, 0.975])
            at[f"in the {line}"] = dict(points=float(b[j, q]), interval=[float(lo), float(hi)])
        print(f"{name:30}", {k: (round(v["points"], 2), [round(t, 2) for t in v["interval"]])
                              for k, v in at.items() if k.startswith("in the")})
    apart = many[:, 1 + list(HOLD).index("Monday"), 0] - many[:, 1 + list(HOLD).index("Sunday, afternoon"), 0]
    body["Monday less Sunday afternoon, in the opening"] = dict(
        interval=[float(v) for v in np.quantile(apart, [0.025, 0.975])])
    print("Monday less Sunday afternoon, in the opening", np.quantile(apart, [0.025, 0.975]).round(2))
    # The same asked of next week's results, which no opening can have known.
    def wednesday(at):
        t = datetime.fromtimestamp(at, ZoneInfo("America/New_York"))
        return at + (((2 - t.weekday()) % 7) or 7) * DAY

    ghosts = []
    for g in games:
        for tag, more in (("a", 0), ("b", 7)):
            at = wednesday(g.contest.at) + more * DAY
            c = replace(g.contest, event=tag + "|" + g.contest.event, at=at)
            ghosts.append(g._replace(contest=c, ready=at + 1e10))
    later = {g.contest.event: f.mean
             for g, f in replay(sorted(games + ghosts, key=lambda g: g.contest.at), s)[0]}
    worst = max(abs(later[k] - full[k]) for k in keys)
    print("the ghosts change the filter by", worst)
    z = np.array([[none[k], full[k] - none[k], later["a|" + k] - full[k], later["b|" + k] - later["a|" + k]]
                  for k in keys])
    b = held(np.arange(len(went)))
    many = np.array([held(np.concatenate([weeks[j] for j in rng.integers(0, len(weeks), len(weeks))]))
                     for _ in range(2000)])
    for j, name in ((1, "all of last week"), (2, "the game's own week"), (3, "next week, unknowable")):
        at = body.setdefault(name, {})
        for q, line in enumerate(("opening", "closing")):
            lo, hi = np.quantile(many[:, j, q], [0.025, 0.975])
            at[f"in the {line}"] = dict(points=float(b[j, q]), interval=[float(lo), float(hi)])
        print(f"{name:30}", {k: (round(v["points"], 2), [round(t, 2) for t in v["interval"]])
                              for k, v in at.items()})
    lo, hi = np.quantile(many[:, 1, 0] - many[:, 3, 0], [0.025, 0.975])
    body["last week less next week, in the opening"] = dict(points=float(b[1, 0] - b[3, 0]), interval=[float(lo), float(hi)])
    print("last week less next week, in the opening", round(b[1, 0] - b[3, 0], 2), round(lo, 2), round(hi, 2))
    RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
