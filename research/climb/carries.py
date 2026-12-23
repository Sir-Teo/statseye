"""W637: does what ships carry to sports it has never met? Nothing is changed for them.

    python -m research.climb.carries counts    # games and sides, and nothing of who won
    python -m research.climb.carries freeze
    python -m research.climb.carries score     # once
    python -m research.climb.carries verify
    python -m research.climb.carries since     # the same windows with what W638 changed

``statseye.adapt.fit`` as it shipped then, with only the games, beside an Elo tuned on the same games.
"""

import csv
import json
import os
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime
from functools import lru_cache
from math import log, sqrt
from pathlib import Path

import numpy as np

from statseye import adapt
from statseye.adapt import Played, fit, replay, surprise
from statseye.presets import untuned
from statseye.skill import Contest

from .newcomers import ROOT, _day, _game, _tidy
from .relations import resampled, told
from .yardstick import elo, loss

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen35.json", HERE / "results39.json"
SIZES, MOST = (100, 200, 400, 1000, 2500, 6000), 1500
SPORTS = {
    "handball, German league": ("handball",),
    "handball, Champions League, with the league": ("champions",),
    "ice hockey, German leagues": ("del", "del2"),
    "ice hockey, colleges": ("hockey",),
    "field hockey, colleges": ("field_hockey",),
    "women's football, colleges": ("soccer-w",),
    "rugby union, nations since 1950": ("mru",),
    "rugby sevens, men and women": ("mrs", "wrs"),
}
ALIKE = {"Bergischer HC 06": "Bergischer HC", "FA Göppingen": "Frisch Auf Göppingen", "PSG Handball": "Paris St. Germain",
         "RK Celje": "Celje Pivovarna Lasko", "HC Motor Saporoschje": "Motor Saporoschje", "KIF Kolding Elite A/S": "KIF Kopenhagen",
         "HC Croatia Osiguranje-Zagreb": "RK Zagreb", "FC Barcelona-Cifec": "FC Barcelona", "BM Ciudad Real": "BM Atletico Madrid",
         "EVR Tower Stars": "EV Ravensburg", "ETC Crimmitschau": "Eispiraten Crimmitschau", "SERC Wild Wings": "Schwenninger Wild Wings",
         "EC KAC": "KAC Klagenfurt", "Frölunda Gothenburg": "Frölunda HC", "Storhamar Hamar": "Storhamar Ishockey"}
HALL = {"handball": ("hbl", "HBL"), "champions": ("hcl",), "del": ("del-", "del1_h", "CHL"), "del2": ("EHBL2",)}


def before(games, *, home=True, odds=False):
    """As ``statseye.adapt.begin`` was until W638."""
    wide = sqrt(sum(g.margin**2 for g in games) / len(games))
    return untuned(wide, draws=sum(g.margin == 0 for g in games) / len(games), home=home, odds=False)


def hall(k):
    out, seen = [], set()
    for path in sorted((ROOT / "openligadb").glob("*.json")):
        if not path.stem.startswith(HALL[k]):
            continue
        for m in json.loads(path.read_text()):
            when, sides = m.get("matchDateTime"), [((m.get(t) or {}).get("teamName") or "").strip() for t in ("team1", "team2")]
            parts = sorted(m.get("matchResults") or (), key=lambda r: r["resultOrderID"])
            if not when or not all(sides) or not parts or not m.get("matchIsFinished"):
                continue
            run = [(r["pointsTeam1"], r["pointsTeam2"]) for r in parts]
            if named := [x for x, r in zip(run, parts, strict=True) if r["resultName"] == "Endergebnis"]:
                p = named[0]
            elif any(None in x for x in run) or any(x[0] > y[0] or x[1] > y[1] for x, y in zip(run, run[1:], strict=False)):
                continue  # Goals by the end of each period, which cannot fall.
            else:
                p = run[-1]  # After any extra time.
            h, a = (ALIKE.get(x, x) for x in sides)
            if None in p or not sum(p) or (when[:10], h, a) in seen:
                continue
            seen.add((when[:10], h, a))
            year = int(when[:4]) - (when[5:7] < "07")
            out.append(_game(f"{k} {when[:10]} {h} {a}", _day(when), str(year), h, a, False, p[0] - p[1]))
    return out


def college(sport):
    """Each game is told by both sides. One telling is kept, the host's if there is one."""
    held = {}
    for path in sorted((ROOT / "octonion" / sport).glob("*ncaa_games_*.csv")):
        with path.open(encoding="utf-8", errors="replace") as f:
            for r in csv.DictReader(f):
                if not re.fullmatch(r"\d\d/\d\d/\d{4}", r["game_date"]) or not (r["team_score"].isdigit() and r["opponent_score"].isdigit()):
                    continue
                us, them = (r["team_id"], r["team_name"]), (r["opponent_id"], r["opponent_name"])
                if not all(x.isdigit() for x in (us[0], them[0])) or us[0] == them[0] or r["location"] not in ("Home", "Away", "Neutral"):
                    continue
                m, d, y = r["game_date"].split("/")
                if int(y) != int(r["year"]) - (int(m) > 6):
                    continue  # A slip of the year.
                p = int(r["team_score"]), int(r["opponent_score"])
                a, b, margin = us[0], them[0], p[0] - p[1]
                if r["location"] == "Away" or (r["location"] == "Neutral" and int(a) > int(b)):
                    a, b, margin = b, a, -margin
                held.setdefault((f"{y}-{m}-{d}", *sorted((a, b))),
                                (r["year"], a, b, r["location"] == "Neutral", margin))
    out = []
    for i, ((day, *_), (year, a, b, neutral, margin)) in enumerate(held.items()):
        out.append(_game(f"{i:07}", _day(day), year, a, b, neutral, margin))
    return out


def nations(kind):
    out = []
    for path in sorted((ROOT / "octonion/rugby").glob("*.csv")):
        with path.open(encoding="utf-8", errors="replace") as f:
            for r in csv.reader(f):
                try:
                    m = json.loads(r[-1])
                except (ValueError, IndexError):
                    continue
                kinds = {e.get("sport") for e in m.get("events") or ()} or {"mru"}
                when = (m.get("time") or {}).get("millis")
                p, teams = m.get("scores") or (), m.get("teams") or ()
                if kinds != {kind} or m.get("status") != "C" or when is None or len(p) != 2 or None in p or len(teams) != 2:
                    continue
                day = datetime.fromtimestamp(when / 1000, UTC)
                if (day.month, day.day) in ((1, 1), (12, 31)):
                    continue  # Where the day is not known the first of the year is told.
                (h, a), land = (t["name"] for t in teams), ((m.get("venue") or {}).get("country") or "")
                if not m.get("events") and re.search(r"7s|U20|Women", h + a):
                    continue  # Told without its kind.
                margin, at_home = p[0] - p[1], [bool(land) and x.startswith(land) for x in (h, a)]
                if at_home[1] and not at_home[0]:
                    h, a, margin = a, h, -margin
                seven = kind.endswith("s")
                at = when / 1000 if seven else _day(day.date().isoformat())
                g = Contest(f"{int(m['matchId'])}", at, str(day.year), {"team:" + h: 1.0}, {"team:" + a: 1.0}, not any(at_home))
                # Many sevens are played in a day, each over in a quarter of an hour.
                out.append(Played(g, float(margin), at + (3600 if seven else 80000)))
    return out


@lru_cache(4)
def games(k):
    if k in HALL:
        return _tidy(hall(k))
    return _tidy(nations(k) if k in ("mru", "mrs", "wrs") else college(k))


@lru_cache(1)
def joint():
    """The Champions League with the league that its German sides play in."""
    out = [g._replace(contest=replace(g.contest, where=k, event=f"{g.contest.event}")) for k in ("handball", "champions") for g in games(k)]
    return sorted(out, key=lambda g: (g.contest.at, g.contest.event))


def jobs():
    out = []
    for sport, some in SPORTS.items():
        for k in some:
            n = len(games(k))
            for size in SIZES:
                after = min(MOST, max(400, size))
                room = n - size - after
                if room >= 0:
                    many = min(4, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def rated(part, asked, size, home=True):
    """The loss of the best Elo on each game asked about after ``size`` of them, chosen on those before."""
    learn = part[:next(i for i, n in enumerate(np.cumsum(asked)) if n == size) + 1]
    skip, best, some = size // 5, None, np.array(asked[:len(learn)])
    for wide in (False, True):
        at, step = [np.log(20.0), 60.0, 0.75], [0.7, 30.0, 0.15]

        def count(v, wide=wide):
            return loss(elo(learn, np.exp(v[0]), v[1], v[2], wide), learn)[some][skip:].mean()

        now = count(at)
        for _ in range(14):
            for i in range(3):
                for way in (1, -1):
                    v = list(at)
                    v[i] += way * step[i]
                    v[2] = min(1.0, max(0.0, v[2]))
                    if (x := count(v)) < now:
                        at, now = v, x
                        break
                else:
                    step[i] /= 2
        if best is None or now < best[0]:
            best = now, (np.exp(at[0]), at[1], at[2], wide)
    return best[0], loss(elo(part, *best[1]), part)[np.array(asked)][size:]


def then(job):
    """The same with what shipped when it was scored."""
    ships, adapt.begin = adapt.begin, before
    try:
        return one(job)
    finally:
        adapt.begin = ships


def one(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    _, size, at, after, k = job
    own = games(k)[at:at + size + after]
    theirs = [rated(own, [True] * len(own), size)]
    if k == "champions":
        first, last = own[0].contest.at, own[-1].contest.at
        part = [g for g in joint() if first <= g.contest.at <= last and (g.contest.where != k or g.contest.event in {x.contest.event for x in own})]
        past = [g for g in part if g.contest.at < own[size].contest.at]
        found = fit(past, about=k)
        # The Elo may learn from the league too, and is taken as it did best on the past.
        theirs.append(rated(part, [g.contest.where == k for g in part], size))
        ours = replay(part, found.settings)[0]
        assert [g.contest.event for g, _ in ours] == [g.contest.event for g in own]
        ours = ours[size:]
    else:
        found = fit(own[:size])
        ours = replay(own, found.settings)[0][size:]
    theirs = min(theirs, key=lambda t: t[0])[1]
    keep = np.array([g.margin != 0 for g, _ in ours])  # A level game is no question an Elo answers.
    mine = np.array([surprise(g, f) if not f.level else
                     -log((f.chances[-1] if g.margin > 0 else f.chances[0]) / (f.chances[0] + f.chances[-1]))
                     for g, f in ours if g.margin])
    week = [(int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for (g, _), x in zip(ours, keep, strict=True) if x]
    # And how often what it says comes: the chance given to the side it favours.
    says = [(max(f.chances[0], f.chances[-1]) / (f.chances[0] + f.chances[-1]), float((f.mean > 0) == (g.margin > 0))) for g, f in ours if g.margin]
    return job, [theirs[keep], mine], week, says


def measure(one=then):
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: -j[1])))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, sizes in (("all", SIZES), ("under 1000", SIZES[:3]), ("1000 and more", SIZES[3:])):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], 1, 0, sizes, seed=637) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["loss"] = {k: [float(np.mean([np.mean([r[1][w].mean() for r in got if (r[0][0], r[0][1]) == (k, z)]) for z in SIZES
                                       if any((r[0][0], r[0][1]) == (k, z) for r in got)])) for w in (0, 1)] for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    says = np.array([x for r in got for x in r[3]])
    body["said and came"] = [[float(lo), int(s.sum()), float(says[s, 0].mean()), float(says[s, 1].mean())]
                             for lo in (0.5, 0.6, 0.7, 0.8, 0.9) if (s := (says[:, 0] >= lo) & (says[:, 0] < lo + 0.1 + (lo == 0.9))).any()]
    return body


def show(body):
    for name, r in body.items():
        print(name)
        for k, v in r.items() if isinstance(r, dict) else enumerate(r):
            print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]])
                  if isinstance(v, dict) and "delta" in v else v)


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        for sport, some in SPORTS.items():
            print(sport)
            for k in some:
                g = games(k)
                day = [datetime.fromtimestamp(x.contest.at, UTC).date().isoformat() for x in (g[0], g[-1])]
                print("  ", k, len(g), *day, "sides", len({t for x in g for t in (*x.contest.home, *x.contest.away)}),
                      "neutral", round(np.mean([x.contest.neutral for x in g]), 2), "seasons", len({x.contest.season for x in g}),
                      dict(Counter(j[1] for j in jobs() if j[4] == k)))
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these sports were already scored for W637")
        assert json.loads(FROZEN.read_text()) == dict(windows=[list(j) for j in jobs()])
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        show(body)
    elif sys.argv[1] == "since":
        show(measure(one))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W637 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W637 count is not reproduced")
