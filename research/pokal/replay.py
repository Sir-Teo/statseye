"""Score forecasts of German Cup games with and without the leagues of the clubs.

    python -m research.pokal.replay fetch
    python -m research.pokal.replay develop
    python -m research.pokal.replay test      # once, after plan.md was committed

As in :mod:`research.europe.replay`, a game is told from earlier days of its season and the two before it, with
settings found at the start of the season and again in January.

    own    the cup alone
    band   the cup alone, with the division in which each club plays. Those below the third are one
    home   the same, and the games of the first three divisions
"""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

from research.europe.replay import interval
from research.freeze.matchday import GERMANY, _get
from research.small.replay import brier, lost, outcome, picked
from statseye import any_sport
from statseye.adapt import fit
from tools.leagues import open_games

DATA = Path(".data/pokal")
YEARS = range(2016, 2026)
HALF = {"develop": (2018, 2020, 2022, 2024), "test": (2019, 2021, 2023, 2025)}
WAYS = "own", "band", "home"
CUP = "German Cup"


def name(league, year):
    if league != "dfb" or year >= 2023:
        return league
    return "dfbp" if year == 2017 else f"dfb{year}"  # The other one of 2017 does not tell which games were level.


def fetch():
    DATA.mkdir(parents=True, exist_ok=True)
    for year in YEARS:
        for league in ("dfb", "bl1", "bl2", "bl3"):
            path = DATA / f"{league}-{year}.json"
            if not path.exists():
                path.write_bytes(_get(f"{GERMANY}{name(league, year)}/{year}"))


def seasons():
    """Rows of the cup and of the leagues by year. Clubs have one name in all of them, by their number."""
    raw = {
        (k, y): json.loads((DATA / f"{k}-{y}.json").read_bytes())
        for y in YEARS
        for k in ("dfb", "bl1", "bl2", "bl3")
    }
    known = {m[t]["teamId"]: (m[t]["teamName"] or m[t]["shortName"] or f"Club {m[t]['teamId']}").strip() for k, y in sorted(raw, key=lambda x: x[1])
             for m in raw[k, y] for t in ("team1", "team2")}  # fmt: skip
    for some in raw.values():
        for m in some:
            for t in ("team1", "team2"):
                m[t]["teamName"] = known[m[t]["teamId"]]
    out = {}
    for y in YEARS:
        games = {
            k: [g for g in open_games({y: raw[k, y]}, k == "dfb") if g.home_score != ""]
            for k in ("dfb", "bl1", "bl2", "bl3")
        }
        where = {s: k for k in ("bl3", "bl2", "bl1") for g in games[k] for s in (g.home, g.away)}
        rows = {k: [dict(date=g.date, season=str(y), competition=CUP if k == "dfb" else k, home=g.home, away=g.away,
                         home_league=where.get(g.home, "below"), away_league=where.get(g.away, "below"),
                         home_score=str(g.home_score), away_score=str(g.away_score), neutral="") for g in some]
                for k, some in games.items()}  # fmt: skip
        out[y] = rows["dfb"], rows["bl1"] + rows["bl2"] + rows["bl3"]
    return out


def season(given):
    """The chances that one way gives to each cup game of one season."""
    way, year, held = given
    rows = [
        g
        for y in range(year - 2, year + 1)
        for g in held[y][0] + (held[y][1] if way == "home" else [])
    ]
    if way == "own":
        rows = [{k: v for k, v in g.items() if "league" not in k} for g in rows]
    rows.sort(key=lambda g: (g["date"], g["home"]))
    days = defaultdict(list)
    for row, g in zip(rows, any_sport.read(rows), strict=True):
        days[row["date"]].append((row, g))
    looks, seen, model, out = (
        [min(g["date"] for g in held[year][0]), f"{year + 1}-01-15"],
        [],
        None,
        [],
    )
    for day in sorted(days):
        if looks and day >= looks[0]:
            model = fit(seen, about=CUP).model()
            looks.pop(0)
        for row, g in days[day]:
            if model and row["competition"] == CUP:
                f = model.forecast(g.contest)
                out.append(
                    ((day, row["home"], row["away"]), (f.home, f.draw, f.away), outcome(g.margin))
                )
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
    every, held = seasons(), defaultdict(dict)
    below = {
        (g["date"], g["home"], g["away"]): "below" in (g["home_league"], g["away_league"])
        for y in HALF[what]
        for g in every[y][0]
    }
    work = [
        (w, y, {k: every[k] for k in range(y - 2, y + 1)})
        for w in reversed(WAYS)
        for y in HALF[what]
    ]
    with ProcessPoolExecutor(4) as pool:
        for way, out in pool.map(season, work):
            for key, p, came in out:
                held[key][way], held[key]["came"] = p, came
    for title, keys in (("all", list(held)), ("a club from below the third division", [k for k in held if below[k]]),
                        ("no such club", [k for k in held if not below[k]])):  # fmt: skip
        print(f"{title}: {len(keys)} games")
        for w in WAYS:
            print(
                f"  {w:5}",
                *(
                    f"{mean(f(held[k][w], held[k]['came']) for k in keys):.5f}"
                    for f in (brier, lost, picked)
                ),
            )
    for a, b in (("home", "own"), ("band", "own"), ("home", "band")):
        for title, f in (("half Brier", brier), ("log loss", lost)):
            weeks = defaultdict(list)
            for k, r in held.items():
                weeks[k[0][:7], int(k[0][8:]) // 8].append(f(r[a], r["came"]) - f(r[b], r["came"]))
            low, high = interval(list(weeks.values()))
            print(
                f"  {a} less {b}, {title} {mean(x for w in weeks.values() for x in w):+.5f} [{low:+.5f}, {high:+.5f}]"
            )


if __name__ == "__main__":
    main()
