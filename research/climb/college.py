"""W619: college football against its closing prices.

The lines are for research only: the repository's licence does not cover them. No setting that
ships is fitted on them. Seasons from 2015 on are not read before the plan is frozen.
"""

import json
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

import duckdb
import numpy as np

from statseye.adapt import fit, replay
from statseye.skill import Settings

from . import data
from .blend import interval
from .market import fit as weigh
from .newcomers import ROOT, games

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen24.json", HERE / "results26.json"
LINES = f"read_parquet('{ROOT}/collegelines/cfb_line_odds.parquet')"
SEALED = 2015


def number(us):
    """What a price pays back in all, per unit staked."""
    return 1 + (us / 100 if us > 0 else 100 / -us)


def power(a, b):
    """The home chance once each price is raised to the one power that makes them sum to one."""
    lo, hi = 1.0, 4.0
    for _ in range(50):
        k = (lo + hi) / 2
        lo, hi = (k, hi) if a**k + b**k > 1 else (lo, k)
    return a**k


def even(a, b):
    """The home chance if the same is taken off each price, or None where nothing is left."""
    off = (a + b - 1) / 2
    return a - off if min(a, b) > off else None


def lines(last):
    """For each game, over the books: the spread and the fair chance of the home side, last and first."""
    rows = duckdb.sql(f"""select distinct game_id, season::int, market_type, abbr, book, lines, odds,
        opening_lines, opening_odds, home_team_id, away_team_id from {LINES}
        where season <= {int(last)} and market_type in ('spread', 'money_line') and odds is not null
          and game_id is not null and abbr is not null and home_team_id is not null
          and away_team_id is not null
        order by all""").fetchall()
    # A game names two sides in short, and not which is at home. A side's short name is in all its
    # games, so of the two ways round the likelier is the one both have been seen in more often.
    seen, short = defaultdict(Counter), defaultdict(set)
    for g, abbr, a, b in sorted({(r[0], r[3], r[9], r[10]) for r in rows}):
        seen[abbr].update((a, b))
        short[g, a, b].add(abbr)
    whose = {}
    for (g, a, b), two in short.items():
        if len(two) == 2:
            x, y = sorted(two)
            gap = seen[x][a] + seen[y][b] - seen[x][b] - seen[y][a]
            if gap:
                whose[g] = {x: "home", y: "away"} if gap > 0 else {x: "away", y: "home"}
    books = defaultdict(lambda: defaultdict(dict))
    for g, _, kind, abbr, book, line, odds, first, early, *_ in rows:
        side = whose.get(g, {}).get(abbr)
        if side:
            books[g][kind, book][side] = (line, odds, first, early)
    out = {}
    for g, by in books.items():
        got = defaultdict(list)
        for (kind, _), two in by.items():
            if len(two) < 2:
                continue
            h, a = two["home"], two["away"]
            for name, x, y in (("close", h[:2], a[:2]), ("open", h[2:], a[2:])):
                if x[1] is None or y[1] is None or abs(x[1]) < 100 or abs(y[1]) < 100:
                    continue
                p = 1 / number(x[1]), 1 / number(y[1])
                if not 1 <= sum(p) < 1.15:
                    continue
                if kind == "money_line":
                    got[name + " chance"].append(p[0] / sum(p))
                    got[name + " power"].append(power(*p))
                    if (x := even(*p)) is not None:
                        got[name + " even"].append(x)
                elif x[0] is not None and y[0] is not None and abs(x[0] + y[0]) < 0.01:
                    got[name + " spread"].append(-x[0])
        out[str(g)] = {k: float(np.median(v)) for k, v in got.items()} | {"books": len(got["close spread"])}
    return out


def history(last):
    known = lines(last)
    out = []
    for g in games("college-football"):
        if int(g.contest.season) <= last:
            at = known.get(g.contest.event, {})
            out.append(g._replace(line=at.get("close spread")))
    return out, known


def table(told, known, seasons):
    """One row for each priced game: what each side of the question says, and what came."""
    out = []
    for g, f in told:
        at = known.get(g.contest.event, {})
        if int(g.contest.season) in seasons and "close spread" in at and "close chance" in at:
            out.append((f.mean, at["close spread"], data.norm.inv_cdf(at["close chance"]),
                        at.get("open spread", np.nan), g.margin, int(g.contest.season),
                        int((g.contest.at / 86400 + 3) // 7), f.close))
    return np.array(out)


def loss(z, y):
    p = np.clip([data.norm.cdf(v) for v in z], 1e-9, 1 - 1e-9)
    return -np.log(np.where(y > 0, p, 1 - p))


WAYS = ("chance", "power", "even")
"""The money line with its margin taken off in proportion, by a power, and in equal parts."""
HELD = range(SEALED, 2020)


def priced(told, known, seasons):
    """Each game with a spread and money lines: ours, the spread, the three readings, what came."""
    out = []
    for g, f in told:
        at = known.get(g.contest.event, {})
        if int(g.contest.season) in seasons and all(f"close {k}" in at for k in ("spread", *WAYS)):
            z = [data.norm.inv_cdf(min(1 - 1e-6, max(1e-6, at[f"close {k}"]))) for k in WAYS]
            out.append((f.mean, at["close spread"], *z, g.margin, int(g.contest.season),
                        int((g.contest.at / 86400 + 3) // 7), f.close))
    return np.array(out)


def measure():
    held = json.loads(FROZEN.read_text())
    past, known = history(HELD[-1])
    t = priced(replay(past, Settings.from_dict(held["filter"]))[0], known, HELD)
    ours, spread, *money, margin, season, week, wide = t.T
    weeks = [(None, None, None, ("cfb", int(a), int(b))) for a, b in zip(season, week, strict=True)]
    read = held["weight"] * spread / held["sd"]
    said = {"reading of the spread": read,
            "reading and ours": held["both"][0] * spread / held["sd"] + held["both"][1] * (ours - spread) / held["sd"],
            "ours": ours / wide, "spread as it stands": spread / held["sd"],
            **{f"money line, {k}": z for k, z in zip(WAYS, money, strict=True)}}
    lost = {k: loss(z, margin) for k, z in said.items()}

    def less(a, b, level=0.95):
        d = lost[a] - lost[b]
        return dict(delta=float(d.mean()), interval=interval(weeks, d, level=level),
                    seasons={str(int(y)): float(d[season == y].mean()) for y in sorted(set(season))})

    y = (margin > 0).astype(float)
    alone, e1 = weigh((spread / held["sd"])[:, None], y)
    both, e2 = weigh(np.array([spread, ours - spread]).T / held["sd"], y)
    return dict(games=len(t), loss={k: float(x.mean()) for k, x in lost.items()},
                first=less("reading of the spread", "money line, power", 0.975),
                second=less("reading and ours", "reading of the spread", 0.975),
                looked_at={b: less("reading of the spread", b) for b in
                           ("money line, chance", "money line, even", "spread as it stands", "ours")},
                weights_here=dict(spread=[float(alone[0]), float(e1[0])], ours=[float(both[1]), float(e2[1])]))


if __name__ == "__main__":
    if sys.argv[1] == "look":
        past, known = history(SEALED - 1)
        names = Counter(int(g.contest.season) for g in past if g.line is not None)
        print("games with a line", dict(sorted(names.items())))
        d = np.array([(g.line, g.margin) for g in past if g.line is not None])
        print("margin less line: mean", d[:, 1].mean() - d[:, 0].mean(), "sd", (d[:, 1] - d[:, 0]).std(),
              "correlation", np.corrcoef(d.T)[0, 1])
        learn = [g for g in past if int(g.contest.season) < 2010]
        for name, s in (("scores only", fit([g._replace(line=None) for g in learn])),
                        ("with past lines", fit(learn, replace(fit(learn).settings, line=0.2), give=0.5))):
            use = past if name != "scores only" else [g._replace(line=None) for g in past]
            t = table(replay(use, s.settings)[0], known, range(2010, SEALED))
            mean, spread, z, first, margin, season, week, wide = t.T
            sd = np.std(margin - spread)
            print(name, len(t), "sd of margin about: ours", round(np.std(margin - mean), 3), "line", round(sd, 3))
            print("  loss of who won: ours", round(loss(mean / wide, margin).mean(), 5), "spread",
                  round(loss(spread / sd, margin).mean(), 5), "money line", round(loss(z, margin).mean(), 5))
            for label, x in (("money line, ours", [z, mean / sd - z]),
                             ("spread, ours", [spread / sd, (mean - spread) / sd]),
                             ("spread, money line, ours", [spread / sd, z - spread / sd, (mean - spread) / sd])):
                w, e = weigh(np.array(x).T, (margin > 0).astype(float))
                print("  ", label, "weights", np.round(w, 3), "over their errors", np.round(w / e, 1))
            x = np.array([mean - spread]).T
            slope = float((x[:, 0] @ (margin - spread)) / (x[:, 0] @ x[:, 0]))
            print("   margin past the line explained by ours past the line", round(slope, 3), "+-",
                  round(float(sd / np.sqrt(x[:, 0] @ x[:, 0])), 3))
            has = np.isfinite(first)
            print("   openings", has.sum())
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        past, known = history(SEALED - 1)
        # The weights are for a filter that had not seen their games, then it learns from them too.
        early = [g for g in past if int(g.contest.season) < 2010]
        s = fit(early, replace(fit(early).settings, line=0.2), give=0.5).settings
        t = priced(replay(past, s)[0], known, range(2006, SEALED))
        ours, spread, *_, margin, season, _, _ = t.T
        sd, y = float(np.std(margin - spread)), (margin > 0).astype(float)
        late = season >= 2010
        body = dict(sd=sd, weight=float(weigh((spread / sd)[:, None], y)[0][0]),
                    both=[float(x) for x in weigh(np.array([spread, ours - spread]).T[late] / sd, y[late])[0]],
                    filter=fit(past, replace(fit(past).settings, line=s.line), give=0.5).settings.to_dict())
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(len(t), body)
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these seasons were already scored for W619")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        print(json.dumps(body, indent=1))
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W619 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W619 count is not reproduced")
