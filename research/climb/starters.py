"""W601: who pitches and who is in goal.

The two sports of W600 with the starting pitcher or goalkeeper as a part of each side, and
that player's own record before the game as a factor. Settings are searched on earlier
seasons from results alone, as no prices of those are on file, beside an equal search that
is told nothing of starters. Later seasons are read only with the key.
"""

import json
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np

from statseye.presets import untuned
from statseye.refresh import edge
from statseye.skill import Contest, Kind, Settings, Skill

from . import data, unseen
from .blend import interval
from .extra import ROOT

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen11.json", HERE / "results12.json"
DECADE = HERE / "results13.json"
SEASONS = {"mlb": ((2022, 2023, 2024), (2025,)), "nhl": ((2023, 2024, 2025), (2026, 2027))}
OLD = {"mlb": tuple(range(2010, 2022)), "nhl": tuple(range(2011, 2023))}
"""Seasons nothing here had read before W602. The first of each only warms up."""
SCALE = {"nhl": 2.5, "mlb": 4.4}
USUAL = {"nhl": 28.0, "mlb": 22.0}
"""Shots a goalkeeper faces and batters a starter meets, so a record reads as per game."""


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()


def games(sport, sealed=False, key=None, old=False):
    """Every regular game in time order, with its starters and what each player did in it."""
    if sealed and key != data.KEY:
        raise PermissionError("later seasons are scored once")
    out = []
    years = OLD[sport] if old else SEASONS[sport][0] + (SEASONS[sport][1] if sealed else ())
    if old and key != data.KEY:
        raise PermissionError("earlier seasons are scored once")
    goalies, starters = ("oldgoalies", "oldstarters") if old else ("goalies", "starters")
    for season in years:
        did = defaultdict(list)  # game: (player, how much, how good)
        if sport == "nhl":
            body = json.loads((ROOT / f"{goalies}/nhl-{season}.json").read_text())
            rows, starts, shots = body["games"], defaultdict(dict), Counter()
            for g, side, who, first, faced, saved in body["goalies"]:
                if first:
                    starts[g][side] = who
                shots[g] += (faced or 0) * (1 if side == "away" else -1)
                if faced:
                    did[g].append((who, faced, saved))
            rows = [(*r, starts[r[0]]["home"], starts[r[0]]["away"], shots[r[0]]) for r in rows]
        else:
            body = json.loads((ROOT / f"{starters}/mlb-{season}.json").read_text())
            rows = [(g, at, h, a, x, y, p, q, None) for g, at, h, a, x, y, p, q, _ in body]
            for r in json.loads((ROOT / f"{starters}/mlb-logs-{season}.json").read_text()):
                who, g, _, _, met, struck, walked, hit, gone, _, _ = r
                if met:  # What a pitcher does alone, in thirteenths of a home run.
                    did[g].append((who, met, (2 * struck - 3 * (walked + hit) - 13 * gone) / 9))
        twice = {k for k, n in Counter(r[0] for r in rows).items() if n > 1}
        for g, at, h, a, x, y, p, q, shot in rows:
            if g not in twice and x != y:  # A game broken off and resumed has two starts.
                out.append(dict(event=str(g), at=when(at), season=str(season), home=h, away=a,
                                margin=float(x - y), starts=(p, q), shots=shot, did=did[g]))
    return sorted(out, key=lambda g: (g["at"], g["event"]))


class Record:
    """What each player did lately against what is usual, pulled towards the usual."""

    def __init__(self, half, prior):
        self.half, self.prior = half * 86400, prior
        self.held, self.much, self.good = {}, 1e-9, 0.0

    def add(self, who, at, much, good):
        self.much, self.good = self.much + much, self.good + good
        n, s, then = self.held.get(who, (0.0, 0.0, at))
        old = 0.5 ** (max(0.0, at - then) / self.half)
        self.held[who] = n * old + much, s * old + good, max(at, then)

    def ask(self, who, at):
        """How much better than usual per try, and how little is known of the player."""
        n, s, then = self.held.get(who, (0.0, 0.0, at))
        old = 0.5 ** (max(0.0, at - then) / self.half)
        n, s = n * old, s * old
        return (s - n * self.good / self.much) / (n + self.prior), self.prior / (n + self.prior)


def settings(sport, v):
    base = untuned(SCALE[sport])
    start = Kind(v.get("start_sd", 0.0), v.get("start_drift", 0.0), v.get("start_carry", 1.0),
                 v.get("start_new", 0.0))
    return Settings(
        scale=SCALE[sport], noise=v["noise"], line=base.line, cap=v["cap"], out=v["out"],
        stray=v["stray"], home=v["home"], home_sd=0.05, home_drift=0.001,
        kinds={"team": Kind(v["team_sd"], v["team_drift"], v["team_carry"]), "start": start},
        factors={k[2:]: x for k, x in v.items() if k.startswith("f_")},
        measures={"shots": (v["g_shots"], v["s_shots"])} if "s_shots" in v else {})


def run(rows, v, sport, lines=None):
    """A forecast of every game, half an hour before it, from what was out twelve hours after."""
    model = Skill(settings(sport, v))
    record = Record(v.get("half", 365.0), v.get("prior", 400.0))
    waiting, last, out = [], {}, []
    for g in rows:
        cut = g["at"] - 1800
        while waiting and waiting[0][0]["at"] + 43200 <= cut:
            r, came = waiting.pop(0)
            model.learn(came, r["margin"], (lines or {}).get(r["event"]),
                        None if r["shots"] is None else {"shots": r["shots"]})
            for who, much, good in r["did"]:
                record.add(who, r["at"], much, good)
        tired = [float(g["at"] - last.get(t, -1e12) < 30 * 3600) for t in (g["home"], g["away"])]
        last[g["home"]] = last[g["away"]] = g["at"]
        factors = {"tired": tired[0] - tired[1]}
        sides = [{"team:" + t: 1.0} for t in (g["home"], g["away"])]
        (good, less), (bad, more) = (record.ask(p, cut) for p in g["starts"])
        factors |= {"record": (good - bad) * USUAL[sport] / SCALE[sport], "unknown": less - more}
        for side, who in zip(sides, g["starts"], strict=True):
            if who is not None:
                side[f"start:{who}"] = 1.0
        ask = Contest(g["event"], cut, g["season"], *sides, factors=factors)
        out.append(model.forecast(ask))
        waiting.append((g, ask))
    return out


GAMES = {}


def setup(sport):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    GAMES[sport] = games(sport)


def losses(rows, told):
    """The loss on who wins, and on that with winning and losing by two or more."""
    lose = lambda p, y: -np.log(np.clip(p if y else 1 - p, 1e-9, 1))  # noqa: E731
    win = np.array([lose(f.home, g["margin"] > 0) for g, f in zip(rows, told, strict=True)])
    far = np.array([sum(lose(f.above(x), g["margin"] > x) for x in (-1.5, 1.5))
                    for g, f in zip(rows, told, strict=True)])
    return win, (win + far) / 3


def score(job):
    sport, v = job
    rows = GAMES[sport]
    try:
        told = run(rows, v, sport)
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    win, all_three = losses(rows, told)
    late = np.array([g["season"] != str(SEASONS[sport][0][0]) for g in rows])  # The first warms up.
    each = {s: float(win[[g["season"] == s for g in rows]].mean())
            for s in map(str, SEASONS[sport][0][1:])}
    return float(all_three[late].mean()), float(win[late].mean()), each


START = dict(noise=0.95, cap=1.9, out=0.95, stray=0.98, home=0.1, team_sd=0.2, team_drift=0.008,
             team_carry=0.6, f_tired=0.1)
SHOTS = dict(g_shots=0.02, s_shots=2.0)
MORE = dict(start_sd=0.1, start_drift=0.003, start_carry=0.9, start_new=-0.03, f_record=1.0,
            f_unknown=0.1, half=365.0, prior=400.0)


def search(sport, start, seed, rounds=60, workers=18):
    rng, step, dry, free = np.random.default_rng(seed), 0.35, 0, list(start)
    with ProcessPoolExecutor(workers, initializer=setup, initargs=(sport,)) as pool:
        at, best = dict(start), next(iter(pool.map(score, [(sport, start)])))
        for _ in range(rounds):
            tries = []
            for _ in range(workers):
                v = dict(at)
                for k in rng.choice(free, size=rng.integers(1, 4), replace=False):
                    if k.endswith("_carry"):
                        v[k] = float(np.clip(v[k] + rng.normal(0, step / 2), 0, 1))
                    elif k.endswith("_new") or k == "home":
                        v[k] = float(v[k] + rng.normal(0, step * 0.2))
                    else:
                        v[k] = float(v[k] * np.exp(rng.normal(0, step)))
                tries.append(v)
            got = list(pool.map(score, [(sport, v) for v in tries]))
            i = min(range(len(got)), key=lambda j: got[j][0])
            if got[i][0] < best[0] - 1e-7:
                best, at, dry = got[i], tries[i], 0
            else:
                dry, step = dry + 1, max(0.04, step * 0.85)
            if dry > 14:
                break
    return at, best


if __name__ == "__main__" and sys.argv[1] == "tune":
    kept = {}
    for sport in ("nhl", "mlb"):
        plain = START | (SHOTS if sport == "nhl" else {})
        prior = {"prior": 1500.0} if sport == "nhl" else {}
        for name, start in (("without", plain), ("with", plain | MORE | prior)):
            tried = [search(sport, start, seed) for seed in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[f"{sport}-{name}"] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(sport, name, "all three", round(best[0], 5), "win", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()}, "other seed",
                  round(max(x[1][0] for x in tried), 5), flush=True)
            print("   ", {k: round(x, 4) for k, x in v.items()}, flush=True)
    Path(".data/climb/starters.json").write_text(json.dumps(kept, indent=1))


def priced(sport, rows):
    """The official game of each game in the W600 price files: same start, score and teams."""
    sold = unseen.games(sport)
    by, votes, near = defaultdict(list), Counter(), []
    for g in rows:
        by[g["margin"]].append(g)
    for r in sold:
        close = [g for g in by[r["margin"]] if abs(g["at"] - r["at"]) < 6 * 3600]
        near.append(close)
        for g in close:
            votes[r["home"], g["home"]] += 1
            votes[r["away"], g["away"]] += 1
    team = {}
    for (name, t), _ in votes.most_common():
        if name not in team and t not in team.values():
            team[name] = t
    out = {}
    for r, close in zip(sold, near, strict=True):
        same = [g for g in close if (g["home"], g["away"]) == (team[r["home"]], team[r["away"]])]
        if same:
            g = min(same, key=lambda g: abs(g["at"] - r["at"]))
            out.setdefault(g["event"], r)
    return out


def measure():
    frozen, body = json.loads(FROZEN.read_text()), {}
    for sport in SEASONS:
        rows = games(sport, True, data.KEY)
        known = priced(sport, rows)
        before = {r["event"]: r for r in unseen.told(sport)}
        kept, loss = [], {}
        for name in ("with", "without"):
            v = frozen[f"{sport}-{name}"]
            lines = {e: edge(r["close"]) * v["out"] * SCALE[sport] for e, r in known.items()}
            told = run(rows, v, sport, lines)
            kept = [i for i, g in enumerate(rows)
                    if g["event"] in known and known[g["event"]]["event"] in before]
            loss[name] = np.array([data.logloss(told[i].chances, int(rows[i]["margin"] > 0))
                                   for i in kept])
        old = [before[known[rows[i]["event"]]["event"]] for i in kept]
        loss |= {name: np.array([r[k] for r in old]) for name, k in (
            ("untuned", "filter"), ("plain", "plain"), ("early", "early"), ("close", "close"))}
        mean = {k: float(x.mean()) for k, x in loss.items()}
        week = [r["week"] for r in old]
        body[sport] = dict(games=len(kept), of=len(before), loss=mean, captured={
            k: (mean["plain"] - mean[k]) / (mean["plain"] - mean["close"])
            for k in ("untuned", "without", "with")}, **{
                f"with_vs_{k}": dict(delta=float((loss["with"] - loss[k]).mean()),
                                     interval=interval(week, loss["with"] - loss[k]))
                for k in ("without", "untuned", "plain", "early", "close")})
    return body


def decade():
    """W602: the settings of W601 unchanged on the seasons before them, from results alone."""
    frozen, body = json.loads(FROZEN.read_text()), {}
    for sport in OLD:
        rows = games(sport, key=data.KEY, old=True)
        late = [i for i, g in enumerate(rows) if g["season"] != str(OLD[sport][0])]
        loss = {}
        for name in ("with", "without"):
            told = run(rows, frozen[f"{sport}-{name}"], sport)
            loss[name] = np.array([data.logloss(told[i].chances, int(rows[i]["margin"] > 0))
                                   for i in late])
        rate = np.mean([g["margin"] > 0 for g in games(sport)])  # From the tuning seasons.
        loss["plain"] = np.array([data.logloss((1 - rate, rate), int(rows[i]["margin"] > 0))
                                  for i in late])
        week = [(None, None, None, (sport, rows[i]["season"], int(
            (rows[i]["at"] / 86400 + 3) // 7))) for i in late]
        season = np.array([rows[i]["season"] for i in late])
        gap = loss["with"] - loss["without"]
        body[sport] = dict(
            games=len(late), loss={k: float(x.mean()) for k, x in loss.items()},
            with_vs_without=dict(delta=float(gap.mean()), interval=interval(week, gap)),
            with_vs_plain=dict(delta=float((loss["with"] - loss["plain"]).mean()),
                               interval=interval(week, loss["with"] - loss["plain"])),
            seasons={y: float(gap[season == y].mean()) for y in sorted(set(season))})
    return body


if __name__ == "__main__":
    what = sys.argv[1]
    if what == "decade":
        if DECADE.exists():
            raise SystemExit("these games were already scored for W602")
        body = decade()
        DECADE.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif what == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept = json.loads(Path(".data/climb/starters.json").read_text())
        FROZEN.write_text(json.dumps({k: x["settings"] for k, x in kept.items()}, indent=1,
                                     sort_keys=True) + "\n")
    elif what == "match":  # Counts only.
        for sport in SEASONS:
            rows = games(sport, True, data.KEY)
            print(sport, "games", len(rows), "priced", len(unseen.games(sport)), "matched",
                  len(priced(sport, rows)), "no starter named",
                  sum(None in g["starts"] for g in rows))
    elif what == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W601")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for sport, r in body.items():
            print(sport, r["games"], "of", r["of"], {k: round(x, 5) for k, x in r["loss"].items()},
                  "captured", {k: round(x, 3) for k, x in r["captured"].items()})
            for k, x in r.items():
                if k.startswith("with_vs"):
                    print("  ", k, round(x["delta"], 5), [round(i, 5) for i in x["interval"]])
    elif what == "verify":
        from .score import _numbers

        for name, path, count in (("W601", RESULT, measure), ("W602", DECADE, decade)):
            if not path.exists():
                continue
            kept, now = json.loads(path.read_text()), json.loads(json.dumps(count()))
            worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
            print(f"largest difference from the {name} count", worst)
            if worst > 1e-9:
                raise SystemExit(f"the {name} count is not reproduced")
