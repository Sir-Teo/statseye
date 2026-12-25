"""Who played: what it is worth to say so in a file of any sport of sides. See plan-dev.md and log.md.

    PYTHONPATH=src python research/who/study.py choose afl      # one group of the choosing leagues
    PYTHONPATH=src python research/who/study.py told choose     # the tables from what was kept

It reads ready downloads from WHO_DATA (afl, sdv, volley.pkl, tm, bb) and keeps the loss of each game in WHO_OUT.
"""

import csv
import gzip
import io
import os
import pickle
import random
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import UTC, date, datetime
from math import sqrt
from pathlib import Path

import numpy as np

from statseye._rerun import Parts
from statseye.adapt import Played, fit, surprise
from statseye.skill import Contest, Kind, Skill

DATA, OUT = Path(os.environ.get("WHO_DATA", ".data/who")), Path(os.environ.get("WHO_OUT", ".data/who/out"))
DAY, WARM = 86400, 0.3
CHOSEN = (0.3, 1.0, "all")
XS, DRIFTS, CARRIES = (0.3, 0.5, 0.7, 0.85), (0.0, 0.5, 1.0), ("all", "side")


# The files ------------------------------------------------------------------------------------------------------


def game(event, day, season, sides, margin, people, share=None):
    """A game as ``statseye sport`` would read it: known by its day, and out the day after. Line-ups that are not
    complete are left blank on both sides."""
    at = datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp()
    people = tuple(tuple(sorted(set(p))) for p in people) if all(people) else ((), ())
    did = {p: {"share": share[p]} for side in people for p in side if share and share.get(p) is not None}
    return Played(Contest(str(event), at, str(season), *({"team:" + str(s): 1.0} for s in sides), people=people), margin, at + DAY, None, None, did or None)


def afl(years):
    names, out = {}, []
    for path in sorted((DATA / "afl").glob("l_*.csv")):
        with open(path, encoding="utf8", newline="") as f:
            for r in csv.DictReader(f):
                names[r["date"][:10], r["team_name"]] = [p.strip() for p in r["players"].split(";") if p.strip()]
    for y in years:
        with open(DATA / f"afl/m{y}.csv", encoding="utf8", newline="") as f:
            for i, r in enumerate(csv.DictReader(f)):
                if not r["team_1_final_goals"]:
                    continue  # Three finals stand there without sides or score.
                day, sides = r["date"][:10], [r[f"team_{k}_team_name"] for k in (1, 2)]
                points = [6 * float(r[f"team_{k}_final_goals"]) + float(r[f"team_{k}_final_behinds"]) for k in (1, 2)]
                people = [names.get((day, s), ()) for s in sides]
                out.append(game(f"{y}-{i}", date.fromisoformat(day), y, sides, points[0] - points[1], people if min(map(len, people)) >= 15 else ((), ())))
    return out


def basket(which, years):
    import duckdb
    out = []
    for y in years:
        found = defaultdict(dict)
        for g, day, where, team, x, person, minutes, starter in duckdb.sql(
                "select game_id, cast(game_date as date), home_away, team_id, team_score, athlete_id, coalesce(minutes, 0), starter "
                f"from read_parquet('{DATA}/sdv/{which}{y}.pq') where athlete_id is not null").fetchall():
            side = found[g].setdefault(where, (day, team, x, {}))
            if starter:
                side[3][str(person)] = float(minutes)
        for g, two in found.items():
            if len(two) != 2:
                continue
            h, a = two["home"], two["away"]
            if h[2] is None or a[2] is None or h[2] == a[2]:
                continue
            full = len(h[3]) == len(a[3]) == 5
            out.append(game(g, h[0], y, (h[1], a[1]), h[2] - a[2], (h[3], a[3]) if full else ((), ()), {**h[3], **a[3]}))
    return out


def nhl(years):
    import duckdb
    out = []
    for y in years:
        found = defaultdict(dict)
        for g, day, where, team, person, place, time, goals, starter in duckdb.sql(
                "select game_id, game_date, home_away, team_id, player_id, position, toi, goals, starter "
                f"from read_parquet('{DATA}/sdv/nhl{y}.pq')").fetchall():
            side = found[g].setdefault(where, [day, team, 0, {}])
            if place == "G":
                if starter:
                    side[3][str(person)] = None
                continue
            a, b = (time or "0:0").split(":")
            side[2] += goals or 0
            side[3][str(person)] = int(a) + int(b) / 60
        for g, two in found.items():
            if len(two) != 2:
                continue
            h, a = two["home"], two["away"]
            full = min(len(h[3]), len(a[3])) >= 15
            out.append(game(g, date.fromisoformat(h[0][:10]), y, (h[1], a[1]), h[2] - a[2], (h[3], a[3]) if full else ((), ()), {**h[3], **a[3]}))
    return out


def volley(sex):
    with open(DATA / "volley.pkl", "rb") as f:
        held = pickle.load(f)
    m, s, p = held["matches"], held["matchstats"], held["players"]
    names = {(g, int(y), int(t), i): f"{first} {last}" for g, y, t, last, first, i in
             zip(p["league_gender"], p["season_id"], p["team_id"], p["lastname"], p["firstname"], p["player_id"], strict=True)}
    who = defaultdict(dict)
    for g, y, i, t, person, hits in zip(s["league_gender"], s["season_id"], s["match_id"], s["team_id"], s["player_id"], s["att_tot"], strict=True):
        if g == sex:
            y, i, t = int(y), int(i), int(t)
            who[y, i, t][names.get((g, y, t, person), f"{t}-{person}")] = float(hits) if hits is not None and hits == hits else 0.0
    found = defaultdict(dict)
    for g, y, i, side, when, t, name, won in zip(m["league_gender"], m["season_id"], m["match_id"], m["match"], m["date_time"], m["team_id"], m["team_name"], m["set_won"], strict=True):
        if g == sex:
            found[int(y), int(i)][str(side)] = when, int(t), str(name), won
    out = []
    for (y, i), two in found.items():
        if len(two) != 2 or two["home"][3] == two["away"][3]:
            continue
        h, a = two["home"], two["away"]
        ours, theirs = who.get((y, i, h[1]), {}), who.get((y, i, a[1]), {})
        full = min(len(ours), len(theirs)) >= 6
        out.append(game(f"{y}-{i}", datetime.fromtimestamp(h[0], UTC).date(), 2000 + y % 100, (h[2], a[2]), float(h[3]) - float(a[3]),
                        (ours, theirs) if full else ((), ()), {**ours, **theirs}))
    return out


def soccer(league, first, last):
    import duckdb
    t = lambda name: f"read_csv('{DATA}/tm/{name}.csv.gz', all_varchar=true)"  # noqa: E731
    mine = f"competition_id = '{league}' and cast(season as int) between {first} and {last}"
    who = defaultdict(set)
    for g, club, person in duckdb.sql(f"select l.game_id, l.club_id, l.player_id from {t('game_lineups')} l join (select game_id from {t('games')} where {mine}) using (game_id) "
                                      "where l.type = 'starting_lineup'").fetchall():
        who[g, club].add(person)
    share = defaultdict(dict)
    for g, person, minutes in duckdb.sql(f"select a.game_id, a.player_id, a.minutes_played from {t('appearances')} a join (select game_id from {t('games')} where {mine}) using (game_id)").fetchall():
        share[g][person] = float(minutes)
    out = []
    for g, day, y, h, a, x, z in duckdb.sql(f"select game_id, date, season, home_club_id, away_club_id, home_club_goals, away_club_goals from {t('games')} where {mine}").fetchall():
        if x is None or z is None:
            continue
        people = who[g, h], who[g, a]
        out.append(game(g, date.fromisoformat(day[:10]), y, (h, a), float(x) - float(z), people if len(people[0]) == len(people[1]) == 11 else ((), ()), share[g]))
    return out


def baseball(years):
    years, two, out = set(map(str, years)), defaultdict(dict), []
    with zipfile.ZipFile(DATA / "bb/teamstats.zip") as z, z.open("teamstats.csv") as f:
        for r in csv.DictReader(io.TextIOWrapper(f, "utf8", newline="")):
            if r["date"][:4] in years and r["gametype"] == "regular" and r["stattype"] == "value":
                who = {r[f"start_l{i}"] for i in range(1, 10)} | {r["start_f1"]}
                two[r["gid"]][r["vishome"]] = r["team"], r["b_r"], who - {""}, r["date"], r["number"]
    for g, sides in two.items():
        if len(sides) != 2 or not sides["h"][1] or not sides["v"][1]:
            continue
        h, a = sides["h"], sides["v"]
        if h[1] == a[1]:
            continue
        full = min(len(h[2]), len(a[2])) >= 9
        out.append(game(g, date(int(h[3][:4]), int(h[3][4:6]), int(h[3][6:8])), h[3][:4], (h[0], a[0]), float(h[1]) - float(a[1]), (h[2], a[2]) if full else ((), ())))
    return out


CHOOSE = {
    "afl": [("Australian football", "AFL", lambda: afl(range(1996, 2025)), range(1999, 2025), 3)],
    "nba": [("Basketball", "NBA", lambda: basket("nba", range(2016, 2025)), range(2019, 2025), 3)],
    "wnba": [("Basketball", "WNBA", lambda: basket("wnba", range(2016, 2025)), range(2019, 2025), 3)],
    "nhl": [("Ice hockey", "NHL", lambda: nhl(range(2016, 2025)), range(2019, 2025), 3)],
    "volley": [("Volleyball", sex, lambda sex=sex: volley(sex), range(2016, 2020), 2) for sex in ("Men", "Women")],
    "soccer": [("Soccer", x, lambda x=x: soccer(x, 2013, 2024), range(2016, 2025), 3) for x in ("ES1", "FR1", "PO1")],
}
CONFIRM = {
    "vfl": [("Australian football", "VFL", lambda: afl(range(1946, 1996)), range(1949, 1996), 3)],
    "baseball": [("Baseball", "Majors", lambda: baseball([*range(1901, 1959), *range(1991, 2010)]), [*range(1904, 1959, 3), *range(1994, 2010, 3)], 3)],
    "college": [("Basketball", "Men's colleges", lambda: basket("mens", range(2010, 2014)), range(2012, 2014), 2)],
    "soccer2": [("Soccer", x, lambda x=x: soccer(x, 2024, 2025), range(2025, 2026), 1) for x in ("A1", "BRA1", "PL1", "SA1", "MLS1")],
}


# What is done with them -----------------------------------------------------------------------------------------


def nameless(g):
    return g._replace(contest=replace(g.contest, people=((), ())), did=None)


def bare(g):
    return g._replace(did=None)


def manned(c, people=None):
    """The contest with its people as parts of the sides, one over how many they are each."""
    people = people or c.people
    if not all(people):
        return c
    return replace(c, **{k: {**side, **{"player:" + p: 1 / len(some) for p in some}} for k, side, some in zip(("home", "away"), (c.home, c.away), people, strict=True)})


def strong(s, x, many, drift, carry):
    """Settings with a share ``x`` of the spread between sides given to their people."""
    t = s.kinds["team"]
    left, each = sqrt(1 - x * x), x * sqrt(many)
    side = replace(t, sd=t.sd * left, new=t.new * left, drift=t.drift * sqrt(1 - (x * drift) ** 2))
    return replace(s, kinds={**s.kinds, "team": side, "player": Kind(t.sd * each, t.drift * drift * each, 1.0 if carry == "all" else t.carry)})


def shuffled(games, seed):
    """The same line-ups, dealt out anew among all sides of all games."""
    rng, full = random.Random(seed), [i for i, g in enumerate(games) if all(g.contest.people)]
    hands = [(games[i].contest.people[k], games[i].did) for i in full for k in (0, 1)]
    rng.shuffle(hands)
    out = [*games]
    for n, i in enumerate(full):
        (one, did), (two, more) = hands[2 * n], hands[2 * n + 1]
        share = {p: d[p] for some, d in ((one, did), (two, more)) if d for p in some if p in d}
        out[i] = games[i]._replace(contest=replace(games[i].contest, people=(one, two)), did=share or None)
    return out


def quick(games, s):
    """The loss of every game, in order of time."""
    p = Parts(games, "")
    if not p.can(s):
        raise RuntimeError("build the compiled loop first: python -m statseye._fast")
    return p.told(s)


def guessed(games, s, how):
    """The same with a line-up guessed from the games before, in place of the one that came."""
    asked = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
    done, first, model, seen, out = sorted(asked, key=lambda g: (g.ready, g.contest.event)), 0, Skill(s), defaultdict(list), []
    side = lambda c: tuple(next(iter(x)) for x in (c.home, c.away))  # noqa: E731
    for g in asked:
        while first < len(done) and done[first].ready <= g.contest.at:
            r = done[first]
            first += 1
            model.learn(r.contest, r.margin, r.line, {}, r.did)
            for name, some in zip(side(r.contest), r.contest.people, strict=True):
                if some:
                    seen[name].append(some)
        people = []
        for name in side(g.contest):
            last = seen[name][-5:]
            if how == "last" or not last:
                people.append(last[-1] if last else ())
            else:
                often = Counter(p for i, some in enumerate(last) for p in some)
                late = {p: i for i, some in enumerate(last) for p in some}
                people.append(tuple(sorted(often, key=lambda p: (-often[p], -late[p], p))[:len(last[-1])]))
        out.append(surprise(g, model.forecast(replace(g.contest, people=tuple(people) if all(people) else ((), ())))))
    return np.array(out)


def one(sport, league, games, year, back, full=True, chosen=None):
    """Every variant on one file. The losses of all its games are kept, those the settings were found on too."""
    mine = sorted((g for g in games if year - back <= int(g.contest.season) <= year), key=lambda g: (g.contest.at, g.contest.event))
    past = [g for g in mine if int(g.contest.season) < year]
    names = fit([bare(g) for g in past]).settings
    side = fit([nameless(g) for g in past]).settings
    assert replace(names, people=()) == side and not names.each
    many = float(np.mean([len(p) for g in past for p in g.contest.people if p] or [1]))
    kept = {"side": quick([nameless(g) for g in mine], side), "names": quick([bare(g) for g in mine], names)}
    if any(g.did for g in past):
        share = fit(past).settings
        kept["share"] = quick(mine, share)
        kept["share none"] = unasked(mine, share)
        for how in ("last", "five"):
            kept[f"share {how}"] = guessed(mine, share, how)
    kept["names none"] = unasked([bare(g) for g in mine], names)
    for how in ("last", "five"):
        kept[f"names {how}"] = guessed([bare(g) for g in mine], names, how)
    if full:
        parts = [g._replace(contest=manned(g.contest), did=None) for g in mine]
        p = Parts(parts, "")
        for x in XS:
            for d in DRIFTS:
                for c in CARRIES:
                    kept["men", x, d, c] = p.told(strong(names, x, many, d, c))
                    kept["only men", x, d, c] = p.told(strong(side, x, many, d, c))
    else:  # What was chosen to confirm.
        parts = [g._replace(contest=manned(g.contest), did=None) for g in mine]
        kept["men", *CHOSEN] = Parts(parts, "").told(strong(names, CHOSEN[0], many, *CHOSEN[1:]))
        for seed in range(5):
            p = Parts([g._replace(contest=manned(g.contest), did=None) for g in shuffled(mine, seed)], "")
            kept["mixed men", *CHOSEN, seed] = p.told(strong(names, CHOSEN[0], many, *CHOSEN[1:]))
    for seed in range(5 if full else 20):
        mixed = shuffled(mine, seed)
        kept["mixed", seed] = quick([bare(g) for g in mixed], names)
        if any(g.did for g in past):
            kept["mixed share", seed] = quick(mixed, replace(share, did=fit([g for g in mixed if int(g.contest.season) < year]).settings.did))
        if full:
            p = Parts([g._replace(contest=manned(g.contest), did=None) for g in mixed], "")
            for x in XS:
                kept["mixed men", x, 0.5, "all", seed] = p.told(strong(names, x, many, 0.5, "all"))
    return {"sport": sport, "league": league, "year": year, "past": np.array([int(g.contest.season) < year for g in mine]),
            "told": np.array([bool(all(g.contest.people)) for g in mine]), "week": np.array([g.contest.at // (7 * DAY) for g in mine]), "kept": kept}


def unasked(games, s):
    """Asked without a line-up of a model that learned with them."""
    asked = sorted(games, key=lambda g: (g.contest.at, g.contest.event))
    done, first, model, out = sorted(asked, key=lambda g: (g.ready, g.contest.event)), 0, Skill(s), []
    for g in asked:
        while first < len(done) and done[first].ready <= g.contest.at:
            r = done[first]
            first += 1
            model.learn(r.contest, r.margin, r.line, {}, r.did)
        out.append(surprise(g, model.forecast(replace(g.contest, people=((), ())))))
    return np.array(out)


def main(which, group):
    OUT.mkdir(parents=True, exist_ok=True)
    full = which == "choose"
    for sport, league, load, years, back in (CHOOSE if full else CONFIRM)[group]:
        games = load()
        out = []
        for y in years:
            out.append(one(sport, league, games, y, back, full))
            print(league, y, len(out[-1]["past"]), "games", round(out[-1]["told"].mean(), 3), "with line-ups", flush=True)
        with gzip.open(OUT / f"{which}-{group}-{league}.pkl.gz", "wb") as f:
            pickle.dump(out, f)


if __name__ == "__main__":
    main(*sys.argv[1:])
