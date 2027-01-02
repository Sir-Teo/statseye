"""Score forecasts of soccer leagues that are learned from three seasons, as the site does, and from more.

    python -m research.history.replay fetch
    python -m research.history.replay develop
    python -m research.history.replay test      # once, after plan.md was committed

A game is told from earlier days of its season and of the two, four or six before it, in the same league. Settings are
found at the start of the season and again in January.
"""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from urllib.error import HTTPError

from research.europe.replay import interval
from research.freeze.matchday import _get
from research.small.replay import brier, lost, outcome, picked
from statseye import any_sport
from statseye.adapt import fit
from tools.leagues import FOOTBALL, _words, football_games

DATA = Path(".data/history")
LEAGUES = "de.1", "de.2", "en.1", "en.2", "es.1", "it.1", "fr.1", "nl.1"
YEARS = range(2012, 2026)
HALF = {"develop": (2018, 2020, 2022, 2024), "test": (2019, 2021, 2023, 2025)}
WAYS = 3, 5, 7


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    for code in LEAGUES:
        for y in YEARS:
            path = DATA / f"{code}-{y}.json"
            if not path.exists():
                try:
                    path.write_bytes(_get(FOOTBALL.format(f"{y}-{(y + 1) % 100:02}", code)))
                except HTTPError as why:
                    if why.code != 404:
                        raise


ALSO = {"Bor. Mönchengladbach": "Borussia Mönchengladbach", "Inter": "FC Internazionale Milano", "Lazio Roma": "SS Lazio",
        "RC Lens": "Racing Club de Lens", "CD Alavés": "Deportivo Alavés"}  # fmt: skip
APART = "Espanyol", "Saint-Germain"
"""Clubs whose names hold that of another."""


def named(names):
    """One name for each club, as it is not spelled the same in every season: the words of one are all in the other."""
    out, short = {}, {}
    for name in sorted(names, key=lambda n: (len(_words(n)), n)):
        if name in ALSO or any(a in name for a in APART):
            continue
        fits = {short[n] for n in short if _words(n) and _words(n) <= _words(name)}
        out[name] = short[name] = fits.pop() if len(fits) == 1 else name
    for name in set(names) - out.keys():
        out[name] = out.get(ALSO.get(name)) or next(a for a in APART if a in name)
    return out


def seasons():
    """Rows by league and year."""
    out = {}
    for code in LEAGUES:
        held = {y: football_games(json.loads((DATA / f"{code}-{y}.json").read_bytes()), y)
                for y in YEARS if (DATA / f"{code}-{y}.json").exists()}  # fmt: skip
        held = {y: [g for g in some if g.home_score != ""] for y, some in held.items()}
        club = named({n for some in held.values() for g in some for n in (g.home, g.away)})
        for y, some in held.items():
            out[code, y] = [dict(date=g.date, season=str(y), home=club[g.home], away=club[g.away], home_score=str(g.home_score),
                                 away_score=str(g.away_score)) for g in some]  # fmt: skip
    return out


def season(given):
    """The chances that one way gives to each game of one league and season."""
    way, league, year, rows = given
    rows = sorted(rows, key=lambda g: (g["date"], g["home"]))
    days = defaultdict(list)
    for row, g in zip(rows, any_sport.read(rows), strict=True):
        days[row["date"]].append((row, g))
    looks = [min(r["date"] for r in rows if r["season"] == str(year)), f"{year + 1}-01-15"]
    seen, model, out = [], None, []
    for day in sorted(days):
        if looks and day >= looks[0]:
            model = fit(seen).model()
            looks.pop(0)
        for row, g in days[day]:
            if model:
                f = model.forecast(g.contest)
                out.append(((league, year, day, row["home"], row["away"]), (f.home, f.draw, f.away), outcome(g.margin)))
        for _, g in days[day]:
            seen.append(g)
            if model:
                model.learn(g.contest, g.margin)
    return way, out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", choices=("fetch", *HALF))
    what = parser.parse_args().what
    if what == "fetch":
        return fetch()
    every, held, work = seasons(), defaultdict(dict), []
    for k in LEAGUES:
        for y in HALF[what]:
            # Somewhere no more than three seasons are there, and nothing can be compared.
            if (k, y) in every and {(k, y - 1), (k, y - 2), (k, y - 3)} <= every.keys():
                work += [(w, k, y, [r for x in range(y - w + 1, y + 1) for r in every.get((k, x), ())]) for w in WAYS]
    with ProcessPoolExecutor(4) as pool:
        for way, out in pool.map(season, sorted(work, key=lambda w: -w[0])):
            for key, p, came in out:
                held[key][way], held[key]["came"] = p, came
    parts = {"all": list(held), **{k: [x for x in held if x[0] == k] for k in LEAGUES},
             **{str(y): [x for x in held if x[1] == y] for y in HALF[what]},
             "August to October": [x for x in held if x[2][5:7] in ("07", "08", "09", "10")]}  # fmt: skip
    for title, keys in parts.items():
        if not keys:
            continue
        print(f"{title}: {len(keys)} games")
        for w in WAYS:
            print(f"  {w} seasons", *(f"{mean(f(held[k][w], held[k]['came']) for k in keys):.5f}" for f in (brier, lost, picked)))
        for w in WAYS[1:]:
            for name, f in (("half Brier", brier), ("log loss", lost)):
                weeks = defaultdict(list)
                for k in keys:
                    weeks[k[2][:7], int(k[2][8:]) // 8].append(f(held[k][w], held[k]["came"]) - f(held[k][3], held[k]["came"]))
                low, high = interval(list(weeks.values()))
                print(f"    {w} less 3, {name} {mean(x for v in weeks.values() for x in v):+.5f} [{low:+.5f}, {high:+.5f}]")


if __name__ == "__main__":
    main()
