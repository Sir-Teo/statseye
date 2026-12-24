"""Count the study once.

    python -m research.ranges.evaluate COMMIT     # real games, into results.json. COMMIT has the plan
    python -m research.ranges.evaluate rehearse   # invented leagues of the same shape, printed
"""

import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from math import log
from pathlib import Path

import numpy as np

from statseye.adapt import Played, fit
from statseye.doubt import Wider, learn
from statseye.engine import (
    SOCCER,
    Contests,
    EventKey,
    FinishLive,
    GameState,
    Listed,
    Sport,
    Unsupported,  # fmt: skip
    away,
    draw,
    home,
)
from statseye.finish import Finish
from statseye.skill import DAY, Contest
from statseye.table import play_out

from . import data

LEARN, CUTS, SHARE, TIMES, DRAWS, SEED = 3, (0.25, 0.5), 0.8, 10_000, 10_000, 1
WIDTH = 0.975
"""Of each interval: two questions share 5%."""
WORSE = 0.03
OUT = Path(__file__).with_name("results.json")
FOOTY = Sport("australian-football", "points", draws=True, periods=(1500,) * 4, period_code="Q")
TABLES = {"soccer": (SOCCER, 12, 3), "Australian football": (FOOTY, 160, 16)}


def played(g: data.Game, i: int) -> Played:
    """Told at noon of its day and out twelve hours later, so games of one day teach nothing of each other."""
    at = (g.day + 0.5) * DAY
    asked = Contest(f"{g.season}-{i:05}", at, str(g.season), {f"team:{g.home}": 1.0}, {f"team:{g.away}": 1.0})
    return Played(asked, float(g.score[0] - g.score[1]), at + DAY / 2)


def table(games, points):
    """Points at the end of each, and the share of the title of each."""
    total, gaps = {}, {}
    for g in games:
        m = g.score[0] - g.score[1]
        for t, way in ((g.home, m), (g.away, -m)):
            total[t] = total.get(t, 0) + points[0 if way > 0 else 2 if way < 0 else 1]
            gaps[t] = gaps.get(t, 0) + way
    best = max((total[t], gaps[t]) for t in total)
    first = [t for t in total if (total[t], gaps[t]) == best]
    return total, {t: (t in first) / len(first) for t in total}


def _rps(draws, came):
    """Ranked probability score of whole points."""
    top = int(max(draws.max(), came)) + 1
    below = np.cumsum(np.bincount(draws.astype(int), minlength=top + 1)) / len(draws)
    return float(((below - (np.arange(top + 1) >= came)) ** 2).sum())


def ranges(job):
    """One season from both cuts: for each way a list of (stated, held, rps), and the title's loss."""
    name, season, games, points = job
    past = [g for g in games if g.season < season]
    now = [g for g in games if g.season == season]
    came, title = table(now, points)
    out = []
    for cut in CUTS:
        day = now[int(np.ceil(cut * len(now))) - 1].day
        known = [played(g, i) for i, g in enumerate([*past, *(g for g in now if g.day <= day)])]
        coming = [played(g, len(games) + i).contest for i, g in enumerate(g for g in now if g.day > day)]
        found = fit(known)
        wide = learn(known, found.settings)
        row = {"league": name, "season": season, "cut": cut, "times": wide.times, "unsure": wide.unsure}
        for way, wider in (("told", Wider(1.0, 0.0, 0.0, 0)), ("right", wide)):
            end = play_out(known, coming, found, points=points, wider=wider, times=TIMES, seed=SEED)
            each = []
            for i, t in enumerate(end.teams):
                _, low, high = end.points(t, SHARE)
                drawn = end.totals[:, i]
                each.append((float(((drawn >= low) & (drawn <= high)).mean()), float(low <= came[t] <= high),
                             _rps(drawn, came[t])))  # fmt: skip
            row[way] = each
            row[way + " title"] = -sum(title[t] * log((p * TIMES + 0.5) / (TIMES + 1)) for t, p in end.first.items())
        out.append(row)
    return out


def inplay(job):
    """The loss of the result at halftime with less without strength, by game: (season, week, with, without)."""
    name, games, scored = job
    sport, limit, cap = TABLES[data.LEAGUES[name].sport]
    start = datetime(1970, 1, 1, tzinfo=UTC)
    listed = [Listed(EventKey(sport.key, "x", str(g.season), f"g{i:05}"), start + timedelta(days=g.day, hours=12),
                     g.home, g.away, tuple(map(int, g.score)), start + timedelta(days=g.day + 1))
              for i, g in enumerate(games)]  # fmt: skip
    before = Contests(sport, listed)
    ways = [FinishLive(sport, {"halftime": Finish(limit, cap, reflect=False)}, before=b) for b in (before, None)]
    mark, out, left = sport.checkpoint("halftime"), [], 0

    def slip(g):
        """A side has less at the end than at halftime."""
        return any(h > e for h, e in zip(g.half, g.score, strict=True))

    for x, g in zip(listed, games, strict=True):
        if g.half is None or slip(g):
            continue
        rest = [e - h for e, h in zip(g.score, g.half, strict=True)]
        if max(rest) > limit:
            continue
        for w in ways:
            w.learn("halftime", g.half[0] - g.half[1], *rest, released=x.ready, event=x.event)
    for x, g in zip(listed, games, strict=True):
        if g.season not in scored:
            continue
        if g.half is None or slip(g):
            left += 1
            continue
        came = home.wins() if g.score[0] > g.score[1] else away.wins() if g.score[0] < g.score[1] else draw()
        state = GameState(mark.elapsed, *map(int, g.half))
        try:
            loss = [-log(max(w.forecast(x.event, checkpoint=mark, state=state, at=x.at + timedelta(hours=1))
                             .probability(came), 1e-9)) for w in ways]  # fmt: skip
        except Unsupported:
            left += 1
            continue
        out.append((g.season, (g.day + 3) // 7, *loss))
    return name, out, left


def _gap(rows, way):
    """How far the share that held is from the share that was stated."""
    each = np.array([x[:2] for r in rows for x in r[way]])
    return float(abs(each[:, 0].mean() - each[:, 1].mean()))


def _span(draws):
    return [float(x) for x in np.quantile(draws, [(1 - WIDTH) / 2, (1 + WIDTH) / 2])]


def judge_ranges(rows, sports):
    rng, by = np.random.default_rng(SEED), {}
    for r in rows:
        by.setdefault(r["league"], {}).setdefault(r["season"], []).append(r)
    # Sums by season make drawing seasons quick: stated less held, and how many, for each way.
    sums = {k: np.array([[[sum(x[0] - x[1] for r in s for x in r[w]), sum(len(r[w]) for r in s)]
                          for w in ("told", "right")] for s in seasons.values()]) for k, seasons in by.items() if len(seasons) > 1}  # fmt: skip

    def nearer(s):
        two = s.sum(0)
        return abs(two[0, 0] / two[0, 1]) - abs(two[1, 0] / two[1, 1])

    drawn = [np.mean([nearer(s[rng.integers(len(s), size=len(s))]) for s in sums.values()]) for _ in range(DRAWS)]
    mean, span = float(np.mean([nearer(s) for s in sums.values()])), _span(drawn)
    kinds = {}
    for r in rows:
        kinds.setdefault(sports[r["league"]], []).append(r)
    worse = {k: _gap(v, "right") - _gap(v, "told") for k, v in kinds.items()}

    def about(some):
        out = {"seasons": len({(r["league"], r["season"]) for r in some})}
        for w in ("told", "right"):
            each = np.array([x for r in some for x in r[w]])
            out[w] = dict(zip(("stated", "held", "rps"), map(float, each.mean(0)), strict=True))
            out[w]["title"] = float(np.mean([r[w + " title"] for r in some]))
        return out | {"times": float(np.mean([r["times"] for r in some]))}

    enough = len(sums) >= 6 and len({sports[k] for k in sums}) >= 3
    return {"nearer": mean, "interval": span, "worse by sport": worse, "enough": enough,
            "passes": bool(enough and span[0] > 0 and max(worse.values()) <= WORSE),
            "leagues": {k: about([r for r in rows if r["league"] == k]) for k in by}, "all": about(rows),
            "cuts": {str(c): about([r for r in rows if r["cut"] == c]) for c in CUTS}}  # fmt: skip


def judge_inplay(told):
    rng, leagues, drawn = np.random.default_rng(SEED), {}, []
    for name, rows, left in told:
        if not rows:
            continue
        a = np.array(rows)
        _, week = np.unique(a[:, 1], return_inverse=True)
        gap = a[:, 2] - a[:, 3]
        total, many = np.bincount(week, gap), np.bincount(week)
        pick = rng.integers(len(many), size=(DRAWS, len(many)))
        d = total[pick].sum(1) / many[pick].sum(1)
        drawn.append(d)
        leagues[name] = {"games": len(a), "left out": left, "with": float(a[:, 2].mean()),
                         "without": float(a[:, 3].mean()), "difference": float(gap.mean()), "interval": _span(d)}  # fmt: skip
    if len(leagues) < 2:
        return {"enough": False, "passes": False, "leagues": leagues}
    span = _span(np.mean(drawn, 0))
    return {"difference": float(np.mean([x["difference"] for x in leagues.values()])), "interval": span,
            "enough": True, "passes": bool(span[1] < 0 and all(x["interval"][0] <= 0 for x in leagues.values())),
            "leagues": leagues}  # fmt: skip


def count(leagues, workers=4, raw=None):
    """``leagues`` is games and the ``data.League`` by name. ``raw`` is a file for what is counted, before it is judged."""
    jobs, plays, dropped = [], [], {}
    for name, (games, league) in leagues.items():
        good = []
        for y in league.seasons:
            why = data.whole(league, y, [g for g in games if g.season == y])
            if why:
                dropped[f"{name} {y}"] = why
            elif sum(any(g.season == z for g in games) for z in league.seasons if z < y) >= LEARN:
                good.append(y)
        jobs += [(name, y, games, league.points) for y in good]
        some = [g for g in games if g.season in good]
        if name in data.HALVES and some:
            share = float(np.mean([g.half is not None for g in some]))
            if share >= 0.95:
                plays.append((name, games, set(good)))
            else:
                dropped[f"{name} in play"] = f"{share:.0%} of games have a halftime score"
    jobs.sort(key=lambda j: -sum(g.season <= j[1] for g in j[2]))
    with ProcessPoolExecutor(workers) as pool:
        halves = [pool.submit(inplay, p) for p in plays]
        rows = [r for some in pool.map(ranges, jobs) for r in some]
        told = [h.result() for h in halves]
    if raw is not None:
        raw.write_text(json.dumps([rows, told, dropped]))
    sports = {k: v[1].sport for k, v in leagues.items()}
    return {"ranges": judge_ranges(rows, sports), "in play": judge_inplay(told), "not counted": dropped,
            "seasons": [{k: v for k, v in r.items()} for r in rows]}  # fmt: skip


def invented(seed):
    """Leagues of the shape of the real ones, with strengths that drift and go back a third each summer."""
    rng, out = np.random.default_rng(seed), {}
    shape = {"3. Liga": (20, 38), "Segunda Division": (22, 42), "Serie B": (22, 42), "Ligue 2": (20, 38),
             "NHL": (6, 70), "VFL": (12, 18), "Volleyball, men": (11, 20), "Volleyball, women": (12, 22)}  # fmt: skip
    for name, (n, each) in shape.items():
        league, games = data.LEAGUES[name], []
        soccer, footy = league.sport == "soccer", league.sport == "Australian football"
        size, luck, edge = {"soccer": (0.35, 1.6, 0.35), "ice hockey": (0.8, 2.6, 0.5),
                            "Australian football": (18.0, 30.0, 8.0), "volleyball": (1.3, 2.0, 0.3)}[league.sport]  # fmt: skip
        good = rng.normal(0, size, n)
        for y in league.seasons:
            good = 0.67 * good + rng.normal(0, size * 0.74, n)
            pairs = [(a, b) for a in range(n) for b in range(n) if a != b]
            many = max(1, round(each / (2 * (n - 1))))
            for r in range(many * 2 * (n - 1)):
                pool = [t for t in range(n)]
                k, half = r % (n - 1 + n % 2), n + n % 2
                line = [0, *((np.arange(half - 1) + k) % (half - 1) + 1)]
                for i in range(half // 2):
                    a, b = line[i], line[half - 1 - i]
                    if max(a, b) >= len(pool):
                        continue
                    a, b = (a, b) if (r // (half - 1) + i + k) % 2 else (b, a)
                    gap = good[a] - good[b] + edge
                    if soccer:
                        rate = np.array([1.3 * np.exp(gap / 2.6), 1.3 * np.exp(-gap / 2.6)])
                        h = rng.poisson(rate * 0.45)
                        s = h + rng.poisson(rate * 0.55)
                    elif footy:
                        h = np.maximum(0, np.rint(rng.normal([41 + gap / 4, 41 - gap / 4], luck / 2))).astype(int)
                        s = h + np.maximum(0, np.rint(rng.normal([41 + gap / 4, 41 - gap / 4], luck / 2))).astype(int)
                    elif league.sport == "volleyball":
                        m = gap + rng.normal(0, luck)
                        lose = int(rng.integers(0, 3)) if abs(m) < 1.5 else int(rng.integers(0, 2))
                        s, h = ((3, lose) if m > 0 else (lose, 3)), None
                    else:
                        s, h = rng.poisson([3 * np.exp(gap / 6), 3 * np.exp(-gap / 6)]), None
                    games.append(data.Game(365 * (y - 1970) + 5 * r, y, f"c{a}", f"c{b}", tuple(map(int, s)),
                                           None if h is None else tuple(map(int, h))))  # fmt: skip
            good = good + rng.normal(0, size * 0.25, n)
            del pairs
        out[name] = games, league._replace(games=None)
    return out


def main():
    if sys.argv[1:2] == ["rehearse"]:
        for seed in map(int, sys.argv[2:] or ["1"]):
            told = count(invented(seed), 7)
            told.pop("seasons")
            print(json.dumps(told, indent=1))
        return
    if OUT.exists():
        raise SystemExit("this was counted, and is counted once")
    if len(sys.argv) != 2 or not re.fullmatch(r"[0-9a-f]{40}", sys.argv[1]):
        raise SystemExit("give the full commit of the plan")
    if not data.same():
        raise SystemExit("the files are not those that were recorded")
    told = count({k: (data.read(k), v) for k, v in data.LEAGUES.items()}, 7, data.ROOT / "raw.json")
    told["files"] = data.HASHES.read_text().splitlines()
    told["plan"] = sys.argv[1]
    OUT.write_text(json.dumps(told, indent=1) + "\n")
    print(json.dumps({k: v for k, v in told.items() if k not in ("seasons", "files")}, indent=1))


if __name__ == "__main__":
    main()
