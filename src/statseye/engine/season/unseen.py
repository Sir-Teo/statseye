"""Whether one doubt, shared by all games of a team, helps in a sport nobody here has looked at.

``matched`` found that it does over four NBA seasons that had been looked at before. This asks the
same of the NFL's seasons 2000 to 2009, whose results no study here has read. The rating rule is
the one the repository has had for the NFL, and nothing is fitted.

    python -m statseye.engine.season.unseen --plan
    python -m statseye.engine.season.unseen --worlds 100
    python -m statseye.engine.season.unseen --decision FILE --published COMMIT --into FOLDER

The first two read who plays whom and when, and no result. The third reads the results, once. It
is refused unless the plan and all code are as they were published, and a person's decision names
the plan. See ``docs/unseen.md``.
"""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from collections.abc import Iterable, Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
from math import fsum, sqrt
from pathlib import Path
from typing import NamedTuple

import numpy as np

from ...core import Scope, canonical, digest, stamp
from ...online import Forecast, Key, Question, Resolution
from ...strength import Rating, Rules, Strength
from .. import version
from ..study import Decision
from . import replays
from .matched import HELPED, HURT, UNTOLD, effect

RATED, APART, SHARED, ALIKE = "as rated", "apart", "shared", "alike"
WAYS = {
    RATED: "each strength as rated",
    APART: "the doubt in each game's chance, and each game by itself",
    SHARED: "each strength drawn once for a season, from the same doubt",
    ALIKE: "every team as good as every other",
}
EFFECTS = {"the doubt": (RATED, SHARED), "that it is shared": (APART, SHARED)}
"""The score of the first less that of the second: above nothing, sharing the doubt was nearer."""
RULES = Rules(14, 2, 0.005)
"""As ``research/universal`` has had it for the NFL since December 14, 2026."""
WARM, SEASONS = 1999, tuple(range(2000, 2010))
DRAWS, SEEDS = 4_000, (42, 43, 44, 45)
PIN = "36681cdcb339140ebf727272d69ad9507f2618c333107972b4f8c4ef7b9a15bb"
PLAN = {
    "name": "one doubt for all games of a team, in the NFL",
    "file": PIN, "from": WARM, "seasons": SEASONS, "rule": "95% intervals over seasons", "draws": DRAWS, "seeds": SEEDS,
    "rules": (RULES.scale, RULES.home, RULES.draw_band), "ways": WAYS, "effects": EFFECTS,
}  # fmt: skip
ROOT = Path(__file__).resolve().parents[4]
PAGE = "docs/unseen.md"


# Who plays whom, and no result.


class Game(NamedTuple):
    id: str
    season: int
    week: int
    day: str
    home: str
    away: str
    neutral: bool


def _rows(path: str | Path, names: Sequence[str]) -> Iterator[dict[str, str]]:
    """The games of the plan's seasons, with the named columns and no others."""
    body = Path(path).read_bytes()
    if sha256(body).hexdigest() != PIN:
        raise ValueError(f"{path} is not the file the plan is about")
    for row in csv.DictReader(body.decode("utf-8").splitlines()):
        if row["game_type"] == "REG" and WARM <= int(row["season"]) <= SEASONS[-1]:
            yield {name: row[name] for name in names}


def schedule(path: str | Path) -> list[Game]:
    """Every game, in order. It is refused if a season is not whole."""
    names = ("game_id", "season", "week", "gameday", "home_team", "away_team", "location")
    games = sorted(
        (Game(r["game_id"], int(r["season"]), int(r["week"]), r["gameday"], r["home_team"],
              r["away_team"], r["location"] == "Neutral") for r in _rows(path, names)),
        key=lambda g: (g.season, g.week, g.day, g.id))  # fmt: skip
    if len({g.id for g in games}) != len(games):
        raise ValueError("a game is there twice")
    for season, some in _by(games, "season").items():
        played: dict[str, int] = {}
        until = ""
        for week, those in _by(some, "week").items():
            sides = [t for g in those for t in (g.home, g.away)]
            if len(set(sides)) != len(sides):
                raise ValueError(f"a team plays twice in week {week} of {season}")
            if min(g.day for g in those) <= until:
                raise ValueError(f"week {week} of {season} begins before the last one is over")
            until = max(g.day for g in those)
            for t in sides:
                played[t] = played.get(t, 0) + 1
        if set(played.values()) != {16}:
            raise ValueError(f"not every team plays 16 games in {season}")
    if set(_by(games, "season")) != {WARM, *SEASONS}:
        raise ValueError("a season of the plan is missing")
    return games


def _by(games: Iterable[Game], name: str) -> dict:
    held: dict = {}
    for g in games:
        held.setdefault(getattr(g, name), []).append(g)
    return held


def plan_id(games: Sequence[Game]) -> str:
    """What a decision has to name: the plan, the schedule it is about and the code of this file."""
    return digest(canonical({"plan": PLAN, "schedule": [list(g) for g in games],
                             "code": sha256(Path(__file__).read_bytes()).hexdigest()}))  # fmt: skip


# A season to come, each way, with the same luck.


def points(home, away, edge, rating, error, luck, own) -> dict[str, np.ndarray]:
    """What the home side gets of each game in each season: 1, a half if level, or 0.

    ``luck`` is a standard normal number for each season and game, the same for every way, and
    ``own`` one for each season and team. ``rating`` and ``error`` are in points.
    """
    sd, band = RULES.scale, RULES.draw_band * RULES.scale
    mean = rating[home] - rating[away] + edge
    wide = np.sqrt(sd**2 + error[home] ** 2 + error[away] ** 2)
    drawn = error * own
    gaps = {RATED: mean + sd * luck, APART: mean + wide * luck,
            SHARED: mean + drawn[:, home] - drawn[:, away] + sd * luck,
            ALIKE: edge + sd * luck}  # fmt: skip
    half = np.float32(0.5)
    return {way: half * (gap > band) + half * (gap >= -band) for way, gap in gaps.items()}


def totals(got: np.ndarray, home, away, before) -> np.ndarray:
    """How many games each team has won in the end, a tie as half of one: seasons by teams."""
    sides = np.zeros((2, len(home), len(before)), np.float32)
    row = np.arange(len(home))
    sides[0, row, home] = sides[1, row, away] = 1
    return before + got @ sides[0] + (1 - got) @ sides[1]


def scored(wins: np.ndarray, came: np.ndarray) -> np.ndarray:
    """The ranked score of each team's wins, in games. The same as ``replays.ranked`` gives."""
    halves, right = np.rint(2 * wins).astype(int), np.rint(2 * came).astype(int)
    top, n = int(max(halves.max(), right.max())) + 1, halves.shape[1]
    many = np.bincount((halves + top * np.arange(n)).ravel(), minlength=top * n).reshape(n, top)
    under = np.cumsum(many, axis=1) / len(halves)
    return ((under - (np.arange(top) >= right[:, None])) ** 2).sum(1) / 2


def spread(wins: np.ndarray) -> list[list[float]]:
    values, many = np.unique(wins, return_counts=True)
    return [[float(v), float(n / len(wins))] for v, n in zip(values, many, strict=True)]


# The seasons gone through week by week.


def learn(model: Strength, game: Game, margin: float) -> None:
    """The repository's own rating filter, told one result."""
    key = Key(_scope(game.season), game.id, "result")
    at = datetime.fromisoformat(game.day).replace(tzinfo=UTC)
    sides = {"participants": [game.home, game.away], "neutral": game.neutral}
    q = Question(key, at, RULES.classes, sides, ordered=True)
    end = "home" if margin > 0 else "away" if margin < 0 else "draw"
    model.learn(Forecast(q, {}, 0, "", ""),
                Resolution(key, at + timedelta(days=1), end, 1, {"margin": margin}))  # fmt: skip


def _scope(season: int) -> Scope:
    return Scope("american-football", "nfl", str(season))


def known(model: Strength, season: int, teams: Sequence[str]) -> tuple[np.ndarray, np.ndarray]:
    """Each team's strength and the doubt about it, in points, as the filter has them."""
    fresh = Rating(str(season))
    held = [model.ratings.get(("american-football", "nfl", t), fresh).for_season(str(season))
            for t in teams]  # fmt: skip
    return (np.array([r.mean for r in held]) * RULES.scale,
            np.array([sqrt(r.variance) for r in held]) * RULES.scale)  # fmt: skip


def weeks(games: Sequence[Game], margins: Mapping[str, float], *, truth=None) -> Iterator[tuple]:
    """Before each week of each season that counts: what was known, what is left and what came.

    No result of the week or of a later one is in what was known. ``truth`` gives the strengths
    outright in place of the learned ones, by season and week, for an invented world.
    """
    model = Strength(RULES)
    for season, some in _by(games, "season").items():
        teams = sorted({g.home for g in some})
        at = {t: i for i, t in enumerate(teams)}
        won = np.zeros(len(teams))
        for g in some:
            half = (np.sign(margins[g.id]) + 1) / 2
            won[at[g.home]] += half
            won[at[g.away]] += 1 - half
        before = np.zeros(len(teams))
        for week, those in _by(some, "week").items():
            if season != WARM:
                left = [g for g in some if g.week >= week]
                rating, error = known(model, season, teams)
                yield season, week, teams, {
                    "home": np.array([at[g.home] for g in left]),
                    "away": np.array([at[g.away] for g in left]),
                    "edge": np.array([0.0 if g.neutral else RULES.home for g in left]),
                    "rating": rating if truth is None else truth[season, week], "error": error,
                }, before.copy(), won  # fmt: skip
            for g in those:
                learn(model, g, margins[g.id])
                half = (np.sign(margins[g.id]) + 1) / 2
                before[at[g.home]] += half
                before[at[g.away]] += 1 - half


def forecast(season, week, left, before, *, seed: int, draws: int) -> dict[str, np.ndarray]:
    """Each team's wins at the end in each simulated season, each way."""
    rng = np.random.default_rng([seed, season, week])
    luck = rng.standard_normal((draws, len(left["home"])))
    own = rng.standard_normal((draws, len(before)))
    return {way: totals(got, left["home"], left["away"], before)
            for way, got in points(**left, luck=luck, own=own).items()}  # fmt: skip


def scores(games, margins, *, seed: int, draws: int, truth=None) -> dict[str, dict[str, float]]:
    """The mean score of each season, by way."""
    held: dict = {}
    for season, week, _, left, before, won in weeks(games, margins, truth=truth):
        for way, wins in forecast(season, week, left, before, seed=seed, draws=draws).items():
            held.setdefault(str(season), {}).setdefault(way, []).append(scored(wins, won))
    return {s: {w: float(np.concatenate(x).mean()) for w, x in by.items()}
            for s, by in held.items()}  # fmt: skip


# The verdict.


def verdict(told: Mapping[str, Mapping[str, float]]) -> str:
    """It helped if sharing the doubt was nearer than both others: for each, the 95% interval of
    what it did, with a season as one observation, is above nothing. It hurt if the interval
    against the strengths as rated is below nothing."""
    by = {n: effect(told, pair) for n, pair in EFFECTS.items()}
    if all(x["low"] > 0 for x in by.values()):
        return HELPED
    return HURT if by["the doubt"]["high"] < 0 else UNTOLD


def judged(rows: Sequence[Mapping], by_seed: Mapping[int, Mapping]) -> dict:
    """The result, which is of the first seed, and what is told beside it."""
    told = by_seed[SEEDS[0]]
    says = {seed: verdict(x) for seed, x in by_seed.items()}
    seasons = {s: {w: summed([r for r in rows if r["season"] == s], w) for w in WAYS} for s in told}
    spans = {"weeks 1 to 4": (1, 4), "weeks 5 to 8": (5, 8), "weeks 9 to 12": (9, 12),
             "weeks 13 to 17": (13, 17)}  # fmt: skip
    return {
        # What another draw of luck would turn round is not told by this one.
        "verdict": says[SEEDS[0]] if len(set(says.values())) == 1 else UNTOLD,
        "seeds": {seed: {"verdict": says[seed], "effects": {
            n: effect(x, pair)["mean"] for n, pair in EFFECTS.items()}}
            for seed, x in by_seed.items()},
        "effects": {n: effect(told, pair) for n, pair in EFFECTS.items()}, "seasons": seasons,
        "all": {w: {k: fsum(x[w][k] for x in seasons.values()) / len(seasons)
                    for k in ("score", "said", "held", "width")} for w in WAYS},
        "by_week": {name: {w: summed([r for r in rows if a <= r["week"] <= b], w) for w in WAYS}
                    for name, (a, b) in spans.items()},
        "ranges": len(rows),
    }  # fmt: skip


def summed(rows: Sequence[Mapping], way: str) -> dict:
    held, n = [(r["said"][way], r["came"]) for r in rows], len(rows)
    return {"ranges": n, "score": fsum(x["score"] for x, _ in held) / n,
            "said": fsum(x["mass"] for x, _ in held) / n,
            "held": sum(x["low"] <= came <= x["high"] for x, came in held) / n,
            "width": fsum(x["high"] - x["low"] for x, _ in held) / n}  # fmt: skip


def words(body: Mapping) -> str:
    out = ["# One doubt for all games of a team, in the NFL", "",
           f"**Sharing the doubt: {body['verdict']}.** {body['ranges']:,} ranges of wins in "
           f"{len(body['seasons'])} seasons.", "",
           "| | Score | Said to hold | Held | Width |", "|---|---|---|---|---|"]  # fmt: skip
    for w, x in body["all"].items():
        out.append(f"| {w}: {WAYS[w]} | {x['score']:.3f} | {x['said']:.0%} | {x['held']:.0%} | "
                   f"{x['width']:.1f} |")  # fmt: skip
    out += ["", "| Nearer by, in games | " + " | ".join(body["seasons"]) + " | Mean | "
            "95% | Nearer in |",
            "|---" * (len(body["seasons"]) + 4) + "|"]  # fmt: skip
    for n, x in body["effects"].items():
        out.append(f"| {n} | " + " | ".join(f"{v:+.3f}" for v in x["seasons"].values())
                   + f" | {x['mean']:+.3f} | {x['low']:+.3f} to {x['high']:+.3f} | "
                   f"{x['nearer']} of {len(x['seasons'])} |")  # fmt: skip
    out += ["", "| Seed | " + " | ".join(EFFECTS) + " | Verdict |", "|---" * 4 + "|"]
    for seed, x in body["seeds"].items():
        out.append(f"| {seed} | " + " | ".join(f"{v:+.4f}" for v in x["effects"].values())
                   + f" | {x['verdict']} |")  # fmt: skip
    for title, part in (("Season", "seasons"), ("Asked before", "by_week")):
        out += ["", f"| {title} | " + " | ".join(WAYS) + " |", "|---" * 5 + "|"]
        for name, x in body[part].items():
            out.append(f"| {name} | " + " | ".join(
                f"{x[w]['score']:.3f}, held {x[w]['held']:.0%} of {x[w]['said']:.0%}"
                for w in WAYS) + " |")  # fmt: skip
    return "\n".join(out)


# The results, which are read once and with leave.


def _git(*args: str) -> str:
    done = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    if done.returncode:
        raise ValueError(f"git {args[0]} says: {done.stderr.strip()}")
    return done.stdout.strip()


def allowed(games: Sequence[Game], decision: Decision, published: str, *, now=None) -> dict:
    """Refuse unless the plan was published as it stands, and a person decided to open it."""
    if len(published) != 40 or not set(published) <= set("0123456789abcdef"):
        raise ValueError("give the published commit in full")
    _git("cat-file", "-e", f"{published}:{PAGE}")
    if not _git("branch", "-r", "--contains", published):
        raise ValueError(f"{published[:7]} is on no branch that was pushed")
    if changed := _git("diff", "--name-only", published, "--", "src", PAGE):
        raise ValueError(f"not as it was published: {', '.join(changed.split())}")
    if _git("ls-files", "--others", "--exclude-standard", "--", "src"):
        raise ValueError("there is code that was not published")
    about, now = plan_id(games), now or datetime.now(UTC)
    if why := decision.refuses("open", about, now):
        raise ValueError(why)
    return {"plan": about, "published": published, "by": decision.by, "opened": stamp(now)}


def _margins(path: str | Path) -> dict[str, int]:
    found = {}
    names = ("game_id", "home_score", "away_score", "result")
    for r in _rows(path, names):
        found[r["game_id"]] = int(r["home_score"]) - int(r["away_score"])
        if found[r["game_id"]] != int(r["result"]):
            raise ValueError(f"the scores of {r['game_id']} do not give its result")
    return found


def count(path, decision: Decision, published: str, into: str | Path) -> dict:
    """The one count of the plan."""
    games, into = schedule(path), Path(into)
    if into.exists():
        raise ValueError(f"{into} is there already, and none is written over")
    leave = allowed(games, decision, published)
    into.mkdir(parents=True)
    # That the results were opened is on record before they are.
    (into / "opened.json").write_text(json.dumps(leave, indent=1) + "\n", "utf-8")
    margins = _margins(path)
    rows = []
    for season, week, teams, left, before, won in weeks(games, margins):
        made = forecast(season, week, left, before, seed=SEEDS[0], draws=DRAWS)
        for i, team in enumerate(teams):
            said = {}
            for way, wins in made.items():
                chances = spread(wins[:, i])
                low, high, mass = map(float, replays.between(chances))
                said[way] = {"mean": fsum(v * p for v, p in chances), "low": low, "high": high,
                             "mass": mass, "score": replays.ranked(chances, won[i])}  # fmt: skip
            rows.append({"season": str(season), "week": week, "team": team, "said": said,
                         "before": before[i], "came": won[i]})  # fmt: skip
    by_seed = {seed: scores(games, margins, seed=seed, draws=DRAWS) for seed in SEEDS}
    body = judged(rows, by_seed) | {"leave": leave, "ran": version.running(), "plan": PLAN}
    (into / "rows.json").write_text(json.dumps(rows, sort_keys=True), "utf-8")
    (into / "report.json").write_text(json.dumps(body, indent=1) + "\n", "utf-8")
    (into / "report.md").write_text(words(body) + "\n", "utf-8")
    return body


# Worlds whose answer is known, on the real schedule, to see whether the rule finds it.


class World(NamedTuple):
    spread: float
    """How far apart the teams really are, in points: one standard deviation."""
    drift: float = 0.0
    """How far a team moves from one game to the next."""
    told: bool = False
    """The strengths are told outright, and still doubted."""


def _world(share: float) -> World:
    """Teams so far apart, as a share of what the filter takes them to be, moving in proportion."""
    return World(share * 0.4 * RULES.scale, share * sqrt(0.004) * RULES.scale)


WORLDS = {
    "teams as far apart as the filter takes them to be": _world(1.0),
    "three quarters as far": _world(0.75),
    "half as far": _world(0.5),
    "all alike": _world(0.0),
    "as far, but their strengths are told outright": World(0.4 * RULES.scale, told=True),
}


def invented(games: Sequence[Game], kind: World, rng) -> tuple[dict, dict]:
    """Margins for the real schedule, and how good each team was before each week."""
    margins, truth, good = {}, {}, {}
    for season, some in _by(games, "season").items():
        teams = sorted({g.home for g in some})
        for t in teams:
            was = good.get(t)
            good[t] = kind.spread * rng.standard_normal() if was is None else (
                was / 2 + kind.spread * sqrt(0.75) * rng.standard_normal())  # fmt: skip
        for week, those in _by(some, "week").items():
            truth[season, week] = np.array([good[t] for t in teams])
            for g in those:
                gap = good[g.home] - good[g.away] + (0 if g.neutral else RULES.home)
                gap += RULES.scale * rng.standard_normal()
                margins[g.id] = 0.0 if abs(gap) <= RULES.draw_band * RULES.scale else gap
                for t in (g.home, g.away):
                    good[t] += kind.drift * rng.standard_normal()
    return margins, truth


def _tried(games, kind: World, draws: int, seed: int) -> dict[str, dict[str, float]]:
    margins, truth = invented(games, kind, np.random.default_rng([seed, 7]))
    return scores(games, margins, seed=seed, draws=draws, truth=truth if kind.told else None)


def tried(games: Sequence[Game], times: int, *, worlds: Mapping[str, World] = WORLDS,
          draws: int = 1_000, workers: int = 4) -> dict[str, list]:  # fmt: skip
    """The scores of so many invented studies of each world, by season and way."""
    with ProcessPoolExecutor(workers) as pool:
        return {name: list(pool.map(partial(_tried, games, kind, draws), range(1, times + 1)))
                for name, kind in worlds.items()}  # fmt: skip


def said_of(told: Sequence[Mapping]) -> dict:
    """How often the rule gave each verdict, and what sharing the doubt did in the mean."""
    says = [verdict(x) for x in told]
    return {v: says.count(v) / len(says) for v in (HELPED, UNTOLD, HURT)} | {
        n: fsum(effect(x, pair)["mean"] for x in told) / len(told) for n, pair in EFFECTS.items()}  # fmt: skip


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m statseye.engine.season.unseen", description=(
        "whether one doubt for all games of a team helps in the NFL, 2000 to 2009"))  # fmt: skip
    p.add_argument("--file", type=Path, default=Path(".data/nfl.csv"))
    p.add_argument("--plan", action="store_true", help="print the plan's ID. Reads no result")
    p.add_argument("--worlds", type=int, metavar="N", help="try the rule on N invented studies of "
                   "each world whose answer is known. Reads no result")  # fmt: skip
    p.add_argument("--decision", type=Path, metavar="FILE")
    p.add_argument("--published", metavar="COMMIT")
    p.add_argument("--into", type=Path, metavar="FOLDER")
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args(argv)
    try:
        games = schedule(args.file)
        if args.plan:
            print(json.dumps(PLAN | {"id": plan_id(games), "games": len(games)}, indent=1))
        elif args.worlds:
            found = tried(games, args.worlds, workers=args.workers)
            print(json.dumps({name: said_of(x) for name, x in found.items()}, indent=1))
        elif args.decision and args.published and args.into:
            decision = Decision.read(args.decision)
            print(words(count(args.file, decision, args.published, args.into)))
        else:
            raise ValueError("give --plan, --worlds, or --decision, --published and --into")
    except (ValueError, OSError) as why:
        print(f"refused: {why}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
