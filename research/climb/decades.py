"""W594, part two: tour tennis since 2007 with odds, linked to the archive of every level.

The odds files give a match's day and not its hour. A forecast is made as the day begins and
knows only results of earlier days. Players are linked by both rankings of a match in the same
weeks, which is close to unique, and not by guessing from names.
"""

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import log

from statseye.recall import Recall
from statseye.skill import _phi

from . import data
from .extra import ROOT, _day
from .lower import attach, fit, matches

DAY = 86400
DIRS = ("older", "tennis")
TUNED, SEALED, END = _day(20110101), _day(20170101), _day(20250401)


def archive(tour):
    """Tour matches of the archive, by both rankings."""
    out = defaultdict(list)
    for d in DIRS:
        for path in sorted(ROOT.glob(f"{d}/{tour}_matches_[0-9]*.csv")):
            with path.open(encoding="utf8") as rows:
                for r in csv.DictReader(rows):
                    r["start"] = _day(r["tourney_date"])
                    out[r["winner_rank"].split(".")[0], r["loser_rank"].split(".")[0]].append(r)
    return out


def histories(tour):
    out = defaultdict(set)
    for d, part in (("older", "00s"), ("older", "10s"), ("tennis", "20s"), ("tennis", "current")):
        with (ROOT / f"{d}/{tour}_rankings_{part}.csv").open() as rows:
            for r in csv.DictReader(rows):
                if r["ranking_date"] >= "20060101" and r["points"]:
                    out[r["player"]].add((_day(r["ranking_date"]) + DAY, int(r["rank"]),
                                          int(float(r["points"]))))
    return {k: sorted(v) for k, v in out.items()}


def fair(first, second, power=None):
    """Chance of the first from two decimal odds, the margin taken out by a power."""
    a, b = 1 / first, 1 / second
    k = power or 1.0
    if power is None:  # Solve a^k + b^k = 1, which takes more from the outsider.
        lo, hi = 0.5, 3.0
        for _ in range(50):
            k = (lo + hi) / 2
            lo, hi = (k, hi) if a**k + b**k > 1 else (lo, k)
    return a**k / (a**k + b**k)


def games(score):
    """Games won by each of the two, first as listed."""
    sets = [tuple(map(int, s)) for s in re.findall(r"(\d+)-(\d+)", score)]
    return sum(a for a, _ in sets), sum(b for _, b in sets)


def number(text):
    try:
        return float(text)
    except ValueError:
        return None


def load(tour, sealed=False, key=None):
    data.unlock(sealed, key)
    end, book, raw = END if sealed else SEALED, archive(tour), []
    with (ROOT / f"odds/{tour}.csv").open(encoding="utf8") as rows:
        for r in csv.DictReader(rows):
            if not r["Date"][:4].isdigit() or r["Date"] < "2007":
                continue
            at = datetime.strptime(r["Date"][:10], "%Y-%m-%d").replace(tzinfo=UTC).timestamp()
            if at < end and any(games(r["Score"])):
                raw.append((at, r))
    raw.sort(key=lambda x: (x[0], x[1]["Player_1"], x[1]["Player_2"]))
    votes, found = defaultdict(Counter), []
    for at, r in raw:
        won = r["Winner"] == r["Player_1"]
        names = (r["Player_1"], r["Player_2"]) if won else (r["Player_2"], r["Player_1"])
        ranks = (r["Rank_1"], r["Rank_2"]) if won else (r["Rank_2"], r["Rank_1"])
        near = [x for x in book.get(tuple(k.split(".")[0] for k in ranks), ())
                if x["start"] - 4 * DAY <= at <= x["start"] + 21 * DAY]
        found.append((names, near))
        if len(near) == 1:
            votes[names[0]][near[0]["winner_id"]] += 1
            votes[names[1]][near[0]["loser_id"]] += 1
    ids = {}
    for name, c in votes.items():
        (who, n), total = c.most_common(1)[0], sum(c.values())
        if n >= 0.6 * total:
            ids[name] = who
    out = []
    for (at, r), ((winner, loser), near) in zip(raw, found, strict=True):
        w, x = ids.get(winner), ids.get(loser)
        a = next((k for k in near if (k["winner_id"], k["loser_id"]) == (w, x)), None)
        out.append(_match(tour, at, r, w, x, a))
    seen = Counter(m.event for m in out)
    out = [m for m in out if seen[m.event] == 1]
    data._condition(data._rest(out, 14))
    return out, {k: v for k, v in ids.items()}


def _match(tour, at, r, winner, loser, a):
    first = r["Player_1"]
    won = r["Winner"] == first
    who = [winner, loser] if won else [loser, winner]
    who = [i or "n:" + r[f"Player_{k}"] for k, i in enumerate(who, 1)]
    surface = {"Greenset": "hard", "Carpet": "carpet"}.get(r["Surface"], r["Surface"].lower())
    odds = [number(r[f"Odd_{k}"]) for k in (1, 2)]
    p = fair(*odds) if all(o and o > 1 for o in odds) else None
    parts = [[(i, "team", 1.0), (f"{i}:{surface}", "surface", 1.0)] for i in who]
    m = data.Match(f"{tour}-{r['Date'][:10]}-{who[0]}-{who[1]}", tour + "-old", 2025, at + 1800,
                   at + DAY, *parts, True, 1.0 if won else -1.0,
                   float("nan") if p is None else data.norm.inv_cdf(p),
                   None if p is None else (1 - p, p))
    g = games(r["Score"])
    m.measures["games"] = 10 * (g[0] - g[1]) / sum(g)
    m.long = r["Best of"] == "5"
    points = [number(r[f"Pts_{k}"]) or 0 for k in (1, 2)]
    points = [max(0, x) for x in points]
    m.factors["points"] = log(10 + points[0]) - log(10 + points[1])
    m.factors["unranked"] = float(points[0] == 0) - float(points[1] == 0)
    m.load = (90.0, None)
    keys = ("winner", "loser") if won else ("loser", "winner")
    ages, lands, tall, hand = ([a[f"{k}_{n}"] if a else "" for k in keys]
                               for n in ("age", "ioc", "ht", "hand"))
    ages = [number(x) or 26 for x in ages]
    m.factors["youth"] = (max(0, 24 - ages[0]) - max(0, 24 - ages[1])) / 4
    m.factors["older"] = (max(0, ages[0] - 31) - max(0, ages[1] - 31)) / 4
    m.factors["left"] = (hand[0] == "L") - (hand[1] == "L") + 0.0
    tall = [number(x) or 0 for x in tall]
    m.factors["tall"] = (tall[0] - tall[1]) / 10 if all(tall) else 0.0
    if a:
        out = "RET" in a["score"] or "DEF" in a["score"].upper()
        m.load = (number(a["minutes"]) or 90.0, who[1] if out and won else who[0] if out else None)
        sv = [number(a[k]) or 0 for k in ("w_svpt", "w_1stWon", "w_2ndWon",
                                          "l_svpt", "l_1stWon", "l_2ndWon")]
        if sv[0] + sv[3] > 20 and not out:
            taken = sv[1] + sv[2] + sv[3] - sv[4] - sv[5]
            m.measures["points"] = (1 if won else -1) * (2 * taken / (sv[0] + sv[3]) - 1) * 10
        for side, land in zip((m.home, m.away), lands, strict=True):
            side.append((land, "pool", 1.0))
    return m


def ready(tour, sealed=False, key=None):
    """Every match with all that a study can use."""
    v = json.loads((data.ROOT / f"climb/decades-{tour}.json").read_text())
    return rated(tour, load(tour, sealed, key)[0], v)


def rated(tour, rows, v=None):
    """Add the rating from every level, which also refuses a match's own result."""
    ids = {p[0][0]: p[0][0] for m in rows for p in (m.home, m.away) if p[0][0][:2] != "n:"}
    attach(rows, tour, ids, v, histories(tour), DIRS)
    recalled(rows)
    return rows


def recalled(rows):
    """Add past meetings and late form, against the chance the every-level rating gave."""
    book, courts = Recall(), defaultdict(list)
    for m in rows:
        sides = m.home[0][0], m.away[0][0]
        here = [courts[side[1][0]] for side in (m.home, m.away)]
        used = [log(1 + sum(r <= m.cut and m.tip - r < 800 * DAY for r in x)) for x in here]
        m.factors["court"] = used[0] - used[1]
        for x in here:
            x.append(m.ready)
        m.factors.update(book.factors(*sides, m.tip, m.cut))
        book.add(*sides, _phi(m.factors["rating"]), float(m.margin > 0), m.tip, m.ready,
                 m.close and m.close[1])


if __name__ == "__main__":
    import sys

    tour = sys.argv[1]
    fit(tour, rows=[r for r in matches(tour, dirs=DIRS) if r[0] < TUNED],
        history=histories(tour), count=_day(20090101), name="decades")
