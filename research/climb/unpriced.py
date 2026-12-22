"""W626: the soccer settings for those without odds, with draws learned, on seasons not used before."""

import csv
import io
import json
import sys
import tarfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from statseye.adapt import ENDS, replay, surprise
from statseye.presets import preset

from .blend import interval
from .newcomers import ROOT, _game, _tidy

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen29.json", HERE / "results31.json"
WARM = 200
LEAGUES = {"England": ("england", "eng.1", 1992, 2018), "Germany": ("deutschland", "de.1", 2010, 2018),
           "Spain": ("espana", "es.1", 2012, 2018)}
"""First and last season by the year they begin. Those from 2019 on were used before."""


def games(league):
    country, which, first, last = LEAGUES[league]
    out = []
    with tarfile.open(ROOT / f"footballcsv-{country}/{country}.tar.gz") as t:
        for m in t.getmembers():
            p = m.name.split("/")
            if p[-1] != which + ".csv" or not first <= int(p[-2][:4]) <= last:
                continue
            for r in csv.DictReader(io.StringIO(t.extractfile(m).read().decode("utf8"))):
                score = (r["FT"] or "").split("-")
                if len(score) == 2 and all(x.strip().isdigit() for x in score):
                    at = datetime.strptime(r["Date"], "%a %b %d %Y").replace(tzinfo=UTC).timestamp()
                    out.append(_game("|".join((p[-2], r["Date"], r["Team 1"], r["Team 2"])), at, p[-2][:4],
                                     r["Team 1"], r["Team 2"], False, int(score[0]) - int(score[1])))
    return _tidy(out)


def measure():
    s, body, every, weeks = replace(preset("soccer", odds=False), ends=()), {}, [], []
    for k in LEAGUES:
        told = [replay(games(k), x)[0][WARM:] for x in (s, replace(s, ends=ENDS))]
        lost = [np.array([surprise(g, f) for g, f in x]) for x in told]
        week = [(None, None, None, (k, int(g.contest.season), int((g.contest.at / 86400 + 3) // 7))) for g, _ in told[0]]
        d = lost[1] - lost[0]
        every.append(d)
        weeks += week
        body[k] = dict(games=len(d), loss=[float(x.mean()) for x in lost], delta=float(d.mean()),
                       interval=interval(week, d), came=float(np.mean([g.margin == 0 for g, _ in told[0]])),
                       draws=[float(np.mean([f.chances[1] for _, f in x])) for x in told])
    d = np.concatenate(every)
    body["all"] = dict(games=len(d), delta=float(d.mean()), interval=interval(weeks, d))
    return body


if __name__ == "__main__":
    if sys.argv[1] == "counts":  # Nothing here is told of who won.
        for k in LEAGUES:
            g = games(k)
            print(k, len(g), "seasons", len({x.contest.season for x in g}),
                  *(datetime.fromtimestamp(x.contest.at, UTC).date() for x in (g[0], g[-1])))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        s = replace(preset("soccer", odds=False), ends=())
        FROZEN.write_text(json.dumps(dict(ends=ENDS, warm=WARM, leagues=LEAGUES, settings=s.to_dict()), indent=1) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these seasons were already scored for W626")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for k, v in body.items():
            print(k, v)
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W626 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W626 count is not reproduced")
