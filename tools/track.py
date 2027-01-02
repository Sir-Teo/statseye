"""The track record: what StatsEye said of real games before they began, and what came.

    python -m tools.track --leagues LEAGUES          # lock what is to come, and add the results
    python -m tools.track --leagues LEAGUES --show   # only say how it stands

``LEAGUES`` is a folder that :mod:`tools.leagues` wrote. A lock is one file in ``track/locks`` with the
chances of every game of the next weeks that has not begun, and the chances of the season. It is written
once and never changed. ``track/results.json`` holds what came of the games that are in a lock.

Of several locks of a game the last before its start counts. A game is told by the number that its source
gives it, so one that is moved keeps its forecast. All games that were locked are scored, and none are
added later.

A season is scored once all of it is played, by the first lock of each month. The points told of each side are
set beside those it would have had at the pace it had then. ``track/seasons.json`` holds the final tables.
This was settled on 2 January 2027, before any locked season had ended.

:mod:`tools.publish` pushes each lock to the public repository before the site is built.
"""

import argparse
import csv
import json
import math
import pickle
import zlib
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean

from statseye import any_sport
from statseye.any_season import worth_after
from statseye.gui.answer import _day
from statseye.midgame import chances
from statseye.skill import Forecast

from . import playoffs
from .leagues import season_of

FOLDER = Path(__file__).resolve().parents[1] / "track"
AHEAD = 45
"""Days that a lock looks ahead. It is less than the time for which results are kept."""
WHEN = "%Y-%m-%dT%H:%M:%SZ"
KEPT = "mean", "spread", "close", "doubt", "level"
"""What a forecast is made of, so that the one at half-time can be made from it."""
LIVE = {"Soccer": (0.5,), "Ice hockey": (1 / 3, 2 / 3)}
"""The share played at each score on the way, where the source tells of any."""
ENOUGH = 100
"""Games before anything is said of how good the chances were."""


OLD = "3-1-0"
"""The rule of ice hockey in the locks that do not tell theirs."""


def _begun(game: dict, now: str) -> bool:
    return game["start"] <= now if game["start"] else game["date"] <= now[:10]


def _games(leagues: Path) -> dict[str, dict[str, dict]]:
    names = "id", "start", "date", "season", "home", "away", "home_score", "away_score", "neutral", "stages", "after"
    told = json.loads((leagues / "games.json").read_text("utf-8"))
    return {k: {g[0]: dict(zip(names, g, strict=True)) for g in some} for k, some in told.items()}


def _kept(path: Path):
    return pickle.loads(zlib.decompress(path.read_bytes()))


def lock(leagues: Path, now: str) -> dict:
    """The chances of all games that begin after ``now``, read off the work that the site is given too."""
    until, out = f"{datetime.strptime(now, WHEN) + timedelta(days=AHEAD):%Y-%m-%d}", {}
    games = _games(leagues)
    for league in json.loads((leagues / "leagues.json").read_text("utf-8")):
        name = league["id"]
        who = _kept(leagues / f"{name}-who.bin")
        told = {}
        for c, f in who.ahead:
            told[_day(c.at), *any_sport.names(c)] = f.winner if who.both else f
        some = []
        for g in games[name].values():
            if g["home_score"] != "" or _begun(g, now) or g["date"] > until:
                continue
            f = told[g["date"], g["home"], g["away"]]
            some.append({k: g[k] for k in ("id", "start", "date", "home", "away")}
                        | {"chances": [round(x, 5) for x in (f.home, f.draw, f.away)]}
                        | {k: round(getattr(f, k), 5) for k in KEPT})  # fmt: skip
        ends = [(g.margin > 0) - (g.margin < 0) for g in any_sport.games_of(who.past, who.about)]
        plain = [round((ends.count(s) + 1) / (len(ends) + 3), 5) for s in (1, 0, -1)]
        held = {"through": league["through"], "sport": league["sport"], "plain": plain, "games": some}
        if "rest" in league["learned"]:
            end = _kept(leagues / f"{name}-rest.bin").end(league["points"])
            held["season"] = {t["name"]: [round(t["mean"], 2), round(t["places"][0], 4)] for t in end["teams"]}
            held["rule"] = league["points"]
            if name == "nfl" and set(held["season"]) == set(playoffs.DIVISION):
                held["playoffs"] = {t: [round(x, 4) for x in p] for t, p in playoffs.play_offs(_kept(leagues / f"{name}-rest.bin")).items()}
        if some:
            out[name] = held
    return {"locked": now, "leagues": out}


def load(folder: Path = FOLDER) -> tuple[list[dict], dict]:
    """The locks from the first to the last, and the results."""
    locks = [json.loads(p.read_text("utf-8")) for p in sorted((folder / "locks").glob("*.json"))]
    kept = folder / "results.json"
    return locks, json.loads(kept.read_text("utf-8")) if kept.exists() else {}


def _ends(folder: Path) -> dict:
    kept = folder / "seasons.json"
    return json.loads(kept.read_text("utf-8")) if kept.exists() else {}


def standing(locks: list[dict]) -> dict[tuple[str, str], dict]:
    """The forecast that counts of each game: the last that was locked before it began. A later lock tells
    a new start, but one that was made after the game began counts for nothing."""
    out = {}
    for one in locks:
        for league, held in one["leagues"].items():
            for g in held["games"]:
                if not _begun(g, one["locked"]):
                    out[league, g["id"]] = g | {"league": league, "locked": one["locked"], "sport": held["sport"],
                                                "plain": held["plain"]}  # fmt: skip
    return out


def results(locks: list[dict], had: dict, leagues: Path) -> dict:
    """What came of the locked games, with what was known before. A game played before its lock, as when it
    was brought forward, is no forecast and is left out by :func:`scored`."""
    games, out = _games(leagues), {k: dict(v) for k, v in had.items()}
    for league, id in standing(locks):
        g = games.get(league, {}).get(id)
        if g and g["home_score"] != "":
            out.setdefault(league, {})[id] = {
                "start": g["start"], "date": g["date"], "score": [int(g["home_score"]), int(g["away_score"])],
                "stages": g["stages"]}  # fmt: skip
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def _table(games: list[dict], rule: str) -> dict[str, list[float]]:
    """Points by a rule such as 3-1-0 or 3-2-1-0, the sum of the margins and the games of each side."""
    points, extra = worth_after(rule)
    out = defaultdict(lambda: [0.0, 0, 0])
    for g in games:
        margin = int(g["home_score"]) - int(g["away_score"])
        for side, by, way in ((g["home"], margin, "home"), (g["away"], -margin, "away")):
            row = out[side]
            row[0] += points[0 if by > 0 else 1 if by == 0 else 2] + (extra if by == 0 and g.get("after_level") == way else 0)
            row[1] += by
            row[2] += 1
    return dict(out)


def _regular(games: list[dict], most: float) -> list[dict]:
    had, out = Counter(), []
    for g in sorted(games, key=lambda g: g["date"]):
        if max(had[g["home"]], had[g["away"]]) < most:
            had.update((g["home"], g["away"]))
            out.append(g)
    return out


def _order(table: dict[str, list[float]]) -> list[str]:
    return sorted(table, key=lambda s: (-table[s][0], -table[s][1], s))


def monthly(locks: list[dict]) -> dict[tuple[str, str], list[dict]]:
    """The chances of each season that count, of the first lock in each month that has any."""
    out = defaultdict(dict)
    for one in locks:
        for league, held in one["leagues"].items():
            if "season" in held:
                season = f"{season_of(datetime.strptime(one['locked'], WHEN).date())}"
                out[league, season].setdefault(one["locked"][:7], {"locked": one["locked"], "sides": held["season"]}
                                                | ({"rule": held["rule"]} if "rule" in held else {}))
    return {k: list(v.values()) for k, v in out.items()}


def finals(locks: list[dict], had: dict, leagues: Path) -> dict:
    """The final tables of the seasons that were locked, with what was known before.

    A season is over when none of its games is left and all sides have played as many. Where one is missing that is
    not so, and it waits. Play-offs count for nothing here: a side's first games up to ``regular`` make the table. With each
    table stands what every side would have come to at the pace it had at each lock that counts. A lock is held to the rule for
    points it was made by: those before one was written down left out what a win after a level game gives."""
    out = {k: dict(v) for k, v in had.items()}
    told = {x["id"]: x for x in json.loads((leagues / "leagues.json").read_text("utf-8"))}
    for (league, season), some in monthly(locks).items():
        if season in out.get(league, {}) or league not in told:
            continue
        with (leagues / f"{league}.csv").open(encoding="utf-8", newline="") as f:
            games = [g for g in csv.DictReader(f) if g["season"] == season]
        games = _regular(games, told[league].get("regular", math.inf))
        if not games or any(g["home_score"] == "" for g in games):
            continue
        rule = told[league]["points"]
        table = _table(games, rule)
        if {row[2] for row in table.values()} != {told[league].get("regular", max(row[2] for row in table.values()))}:
            continue
        paces = {}
        for one in some:
            own = one.get("rule") or (OLD if rule.count("-") == 3 else rule)
            then, last = _table([g for g in games if g["date"] < one["locked"][:10]], own), _table(games, own)
            played = sum(row[2] for row in then.values())
            usual = sum(row[0] for row in then.values()) / played if played else None
            if usual is not None:
                paces[one["locked"]] = {
                    "first": _order(then)[0],
                    "points": {s: round(then[s][0] + (row[2] - then[s][2]) * then[s][0] / then[s][2], 2) if s in then
                               else round(usual * row[2], 2) for s, row in last.items()}}  # fmt: skip
                if own != rule:
                    paces[one["locked"]]["table"] = {s: last[s][:2] for s in _order(last)}
        out.setdefault(league, {})[season] = {"ended": max(g["date"] for g in games), "pace": paces,
                                              "table": {s: table[s][:2] for s in _order(table)}}  # fmt: skip
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def seasons(locks: list[dict], ends: dict) -> dict:
    """How the chances of the seasons did, and what is told of those that still go on."""
    done, going = [], []
    for (league, season), some in sorted(monthly(locks).items()):
        end = ends.get(league, {}).get(season)
        if not end:
            last = [x["leagues"][league]["season"] for x in locks if "season" in x["leagues"].get(league, {})][-1]
            best = max(last, key=lambda s: last[s][1])
            going.append(dict(league=league, season=season, first=best, chance=last[best][1],
                              began=some[0]["sides"].get(best, [0, 0])[1]))  # fmt: skip
            continue
        table = end["table"]
        for one in some:
            if one["sides"].keys() != table.keys() or one["locked"] not in end["pace"]:
                done.append(dict(league=league, season=season, locked=one["locked"], lost=True))
                continue
            pace = end["pace"][one["locked"]]
            table = pace.get("table", end["table"])
            first = next(iter(table))
            done.append(dict(
                league=league, season=season, locked=one["locked"], first=first, chance=one["sides"][first][1],
                likeliest=max(one["sides"], key=lambda s: one["sides"][s][1]), leader=pace["first"],
                off=[round(mean(abs(x(s) - row[0]) for s, row in table.items()), 2)
                     for x in (lambda s, one=one: one["sides"][s][0], lambda s, pace=pace: pace["points"][s])],
            ))  # fmt: skip
    return {"scored": done, "going": going}


def came(home: int, away: int) -> int:
    return 0 if home > away else 1 if home == away else 2


def scored(locks: list[dict], found: dict) -> list[dict]:
    """Every locked game with a result, from the first played to the last."""
    out = []
    for (league, id), g in standing(locks).items():
        end = found.get(league, {}).get(id)
        if end and not _begun(end, g["locked"]):
            out.append(g | {"start": end["start"], "date": end["date"], "score": end["score"],
                            "stages": end["stages"], "came": came(*end["score"])})  # fmt: skip
    return sorted(out, key=lambda g: (g["date"], g["start"], g["league"], g["id"]))


def _loss(p: list[float], came: int) -> tuple[float, float]:
    """Half the Brier score over all three ways, and the log loss."""
    return sum((x - (i == came)) ** 2 for i, x in enumerate(p)) / 2, -math.log(max(p[came], 1e-9))


def summary(rows: list[dict]) -> dict:
    """How the forecasts did beside how often each way comes in the league, whoever plays."""
    if not rows:
        return {"games": 0}
    ours, plain = ([_loss(g[k], g["came"]) for g in rows] for k in ("chances", "plain"))
    return dict(
        games=len(rows),
        right=sum(g["chances"].index(max(g["chances"])) == g["came"] for g in rows),
        expected=round(sum(max(g["chances"]) for g in rows), 1),
        plain_right=sum(g["plain"].index(max(g["plain"])) == g["came"] for g in rows),
        brier=[round(mean(x[0] for x in s), 4) for s in (ours, plain)],
        loss=[round(mean(x[1] for x in s), 4) for s in (ours, plain)],
    )


def live(rows: list[dict]) -> dict:
    """How the forecasts did when they were carried on from the score on the way, beside those before."""
    out = []
    for g in rows:
        shares = LIVE.get(g["sport"], ())
        if len(g["stages"]) != len(shares):
            continue
        before = Forecast(event="", parts={}, **{k: g[k] for k in KEPT})
        for (home, away), share in zip(g["stages"], shares, strict=True):
            now = chances(before, home - away, share)
            out.append({"chances": list(now), "plain": g["chances"], "came": g["came"]})
    return summary(out)


def bands(rows: list[dict]) -> list[list[float]]:
    """Of the chances told in each tenth: how many, what was told on average and how often it came."""
    by = defaultdict(list)
    for g in rows:
        for i, p in enumerate(g["chances"]):
            by[min(9, int(p * 10))].append((p, g["came"] == i))
    return [[len(v), round(mean(p for p, _ in v), 4), round(mean(c for _, c in v), 4)] for _, v in sorted(by.items())]


def told(folder: Path = FOLDER, now: str | None = None) -> dict:
    """What the page shows of it."""
    locks, found = load(folder)
    rows, by = scored(locks, found), defaultdict(list)
    for g in rows:
        by[g["league"]].append(g)
    done = {(g["league"], g["id"]) for g in rows}
    names = "league", "id", "start", "date", "home", "away", "chances", "locked"
    waiting = [{k: g[k] for k in names} for key, g in standing(locks).items()
               if key not in done and not found.get(key[0], {}).get(key[1])]  # fmt: skip
    return dict(
        began=locks[0]["locked"] if locks else None, last=locks[-1]["locked"] if locks else None,
        locks=len(locks), enough=ENOUGH, all=summary(rows), live=live(rows), bands=bands(rows),
        leagues={k: summary(v) for k, v in sorted(by.items())},
        scored=[{k: g[k] for k in (*names, "score", "came")} for g in rows],
        seasons=seasons(locks, _ends(folder)),
        waiting=sorted(waiting, key=lambda g: (g["date"], g["start"], g["league"], g["id"])),
    )  # fmt: skip


def add(leagues: Path, now: str, folder: Path = FOLDER) -> str:
    """Write a new lock and the results. Gives the name of the lock."""
    (folder / "locks").mkdir(parents=True, exist_ok=True)
    name = now.replace(":", "")
    with (folder / "locks" / f"{name}.json").open("x", encoding="utf-8", newline="\n") as f:
        f.write(_lines(lock(leagues, now)))
    locks, had = load(folder)
    (folder / "results.json").write_text(json.dumps(results(locks, had, leagues), indent=0) + "\n", "utf-8")
    (folder / "seasons.json").write_text(
        json.dumps(finals(locks, _ends(folder), leagues), ensure_ascii=False, indent=0) + "\n", "utf-8")  # fmt: skip
    return name


def _lines(held: dict) -> str:
    """JSON with one game to a line, so that a person can read what was said of it."""
    parts = []
    for league, x in held["leagues"].items():
        games = ",\n".join(json.dumps(g, ensure_ascii=False) for g in x["games"])
        rest = json.dumps({k: v for k, v in x.items() if k != "games"}, ensure_ascii=False)
        parts.append(f'"{league}": {rest[:-1]}, "games": [\n{games}]}}')
    return f'{{"locked": "{held["locked"]}", "leagues": {{\n' + ",\n".join(parts) + "}}\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--leagues", type=Path, required=True, metavar="FOLDER")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args(argv)
    if not args.show:
        print("Locked", add(args.leagues, f"{datetime.now(UTC):{WHEN}}"))
    now = told()
    print(f"{now['locks']} locks, {now['all']['games']} games scored, {len(now['waiting'])} waiting")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
