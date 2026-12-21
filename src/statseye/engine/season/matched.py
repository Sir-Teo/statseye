"""What made the ranges of wins better: the doubt about a team, or the other way of playing a game.

``dynamics`` found a forecast with doubt in it nearer than the frozen one. It had changed two
things at once. The frozen forecast works a game out from its possessions and takes each strength
as rated. The other one plays a game by a margin and draws the strengths. Here each is changed
without the other, over the same ranges and with the same luck:

|             | strengths as rated | strengths drawn |
|-------------|--------------------|-----------------|
| possessions | ``frozen``         | ``drawn``       |
| margin      | ``margin``         | ``doubt``       |

``apart`` stands beside them. It has the doubt in the chance of each game and plays each game by
itself, so it tells how much of the doubt matters because all games of a team share it.

    python -m statseye.engine.season.matched --worlds 50
    python -m statseye.engine.season.matched --nba 2023 2024 2025 2026 --from FOLDER --known FOLDER

Nothing is fitted. Two of the four were counted before, and a run that does not give each of
their ranges again is refused. See ``docs/matched.md`` for the plan. It is development.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from math import fsum, sqrt
from pathlib import Path

import numpy as np

from ...core import instant
from . import dynamics, replays, yardstick
from .competition import REGULAR
from .dynamics import DEVELOPMENT, DOUBT, FROZEN, PARTIAL
from .providers import Matchup, Strengths
from .streams import normal

DRAWN, MARGIN, APART = "drawn", "margin", "apart"
WAYS = {
    FROZEN: "possessions, strengths as rated: the forecast as it is",
    DRAWN: "possessions, strengths drawn for each season",
    MARGIN: "a margin, strengths as rated",
    DOUBT: "a margin, strengths drawn for each season: what was counted before",
    APART: "a margin, the doubt in each game's chance, and each game by itself",
}
EFFECTS = {
    "doubt, by margin": (MARGIN, DOUBT),
    "doubt, by possessions": (FROZEN, DRAWN),
    "margin, strengths as rated": (FROZEN, MARGIN),
    "margin, strengths drawn": (DRAWN, DOUBT),
}
"""The score of the first less that of the second: above nothing, the change made it nearer."""
PARTS = {"in each game's chance": (MARGIN, APART), "shared by a team's games": (APART, DOUBT)}
"""What the doubt does by margin, in two parts that add up to it. Told beside the result."""
CAUSES = {"doubt": tuple(EFFECTS)[:2], "margin": tuple(EFFECTS)[2:]}
SEEDS = (42, 43, 44, 45)
"""The first is that of the kept replays, and the result is of it. The others only show how much
the luck of drawing matters."""
HELPED, HURT, UNTOLD = "helped", "hurt", "cannot be told"
REACH, STEP = 48.0, 4.0
"""How far from an average team, and how far apart, the strengths are that games are worked out
for by possessions. What lies between is read off."""


# How a game goes by possessions, for any two strengths.


class Curve:
    """How far a game leans to the home side by possessions, as the frozen forecast has it.

    It is told as the standard normal value of the home side's chance, for any two strengths. A
    game takes milliseconds to work out, and drawn strengths need millions. So a table of them is
    worked out, and read between its lines on that scale, where it is nearly straight.
    """

    def __init__(self, table: np.ndarray):
        self.table = table

    @classmethod
    def made(cls) -> Curve:
        from .story import Attacks

        at = np.arange(-REACH, REACH + STEP / 2, STEP)
        teams = {f"t{i}": float(v) for i, v in enumerate(at)}
        table = np.empty((len(at), len(at)))
        # The same strengths stand on both sides, so each is there twice, by two names.
        both = Attacks.rated(teams | {f"{t}'": v for t, v in teams.items()}, home=0.0)
        for i, home in enumerate(teams):
            for j, away in enumerate(teams):
                table[i, j] = both.law(Matchup(home, f"{away}'", REGULAR, neutral=True)).wins()
        return cls(normal(table))

    def __call__(self, home, away) -> np.ndarray:
        """``home`` has what the floor is worth in it, in points, as a rating does."""
        x, y = ((np.asarray(v, float) + REACH) / STEP for v in (home, away))
        # Past its edge the table goes on as straight as it ends.
        i, j = (np.clip(np.floor(v).astype(int), 0, len(self.table) - 2) for v in (x, y))
        x, y, z = x - i, y - j, self.table
        return (1 - x) * ((1 - y) * z[i, j] + y * z[i, j + 1]) + x * (
            (1 - y) * z[i + 1, j] + y * z[i + 1, j + 1])  # fmt: skip


# The seasons, each way, with the same luck.


def seasons(games: Mapping, luck: np.ndarray, draws: np.ndarray, curve: Curve) -> dict:
    """For each way, whether the home side wins each game in each season: seasons by games.

    ``games`` has ``home`` and ``away``, the places of the two teams; ``rating`` and ``error``
    of each team, ``edge``, what the floor is worth in each game, and ``sd``. ``luck`` is a number
    from 0 to 1 for each season and game, the same for every way, and ``draws`` a standard normal
    one for each season and team, the same for both that draw. The home side wins where its
    luck is at least 1 less its chance, as in the simulator. ``rated`` is the chance of each game
    by possessions with the strengths as they are, if it was worked out.
    """
    h, a, edge, sd = games["home"], games["away"], games["edge"], games["sd"]
    rating, error = games["rating"], games["error"]
    drawn, turn = rating + error * draws, normal(luck)
    mean = rating[h] - rating[a] + edge
    wide = np.sqrt(sd**2 + error[h] ** 2 + error[a] ** 2)
    rated = games.get("rated")
    return {
        FROZEN: turn >= -curve(rating[h] + edge, rating[a]) if rated is None else luck >= 1 - rated,
        DRAWN: turn >= -curve(drawn[:, h] + edge, drawn[:, a]),
        MARGIN: mean + sd * turn >= 0,
        DOUBT: drawn[:, h] - drawn[:, a] + edge + sd * turn >= 0,
        APART: mean + wide * turn >= 0,
    }


def totals(won: np.ndarray, games: Mapping, before: np.ndarray) -> np.ndarray:
    """How many games each team has won in the end: seasons by teams."""
    n = len(before)
    sides = np.zeros((len(games["home"]), n), np.float32)
    lost = sides.copy()
    row = np.arange(len(games["home"]))
    sides[row, games["home"]] = 1
    lost[row, games["away"]] = 1
    held = won.astype(np.float32)
    return before + np.rint(held @ sides + (1 - held) @ lost).astype(int)


def spread(wins: np.ndarray) -> list[list[float]]:
    """The chance of each number of wins, to the last bit as the simulator's own are. The end of a
    range can hang on that bit, where the chances up to it come to nine tenths exactly."""
    values, many = np.unique(wins, return_counts=True)
    return [[float(v), float(n / len(wins))] for v, n in zip(values, many, strict=True)]


# A moment of a season that was kept.


_OWN: dict = {}


def _begin(table) -> None:
    yardstick._begin(None)
    _OWN["curve"] = Curve(table)


def _moment(recipe, at: str, draws: int, seeds: Sequence[int]) -> dict:
    """The spread of every team's wins, by seed and way, and what is needed to check them."""
    from . import places
    from .simulate import Plan, _Run
    from .timeline import Projector
    from .travel import Clock, clocked

    place, when = yardstick._own(recipe), instant(at)
    held = clocked(place, Clock(when, place.records.competition.zone))
    fixed = {}

    def margin(season):
        fixed["doubt"] = told = Strengths.learned(season, scale=places.SCALE, home=places.HOME)
        return Strengths(told.rating, home=told.home, sd=told.sd, note="the doubt left out")

    projector = Projector(held.records, margin, draws=draws, seed=seeds[0], partial=held.partial)
    projection = projector.at(when)
    if projection.refused:
        raise ValueError(f"{place.title} at {at}: {projection.refused}")
    if projection.record["live"]:
        raise ValueError(f"{place.title} at {at}: a game is under way, which this does not play")
    future, told = projector.future(projection), fixed["doubt"]
    plan, teams = future.plan, future.plan.teams
    if plan.forced or plan.missing or plan.out:
        raise ValueError(f"{place.title} at {at}: something was put in")
    shipped = Plan(plan.season, places.learned(plan.season), seeds[0], {}, plan.play, plan.partial)
    where = [plan.matchup(f) for f in plan.games]
    games = {
        "home": np.array([plan.at[m.home] for m in where]),
        "away": np.array([plan.at[m.away] for m in where]),
        "edge": np.array([told.bonus(m) for m in where]), "sd": told.sd,
        "rating": np.array([told.rating[t] for t in teams]),
        "error": np.array([told.error[t] for t in teams]),
        "rated": np.array([law.wins() for law in shipped.laws]),
    }  # fmt: skip
    before = plan.base[0].sum(1)
    left = {t for f in plan.games for t in f.sides}
    found = {}
    for seed in seeds:
        run = _Run(Plan(plan.season, plan.provider, seed, {}, plan.play, plan.partial),
                   0, draws, False)  # fmt: skip
        luck = np.stack([run.uniform(f.id, "outcome") for f in plan.games], axis=1)
        own = np.stack([run.normal(f"strength {t}", "strength") for t in teams], axis=1)
        found[seed] = {
            way: {t: spread(wins[:, i]) for i, t in enumerate(teams) if t in left}
            for way, won in seasons(games, luck, own, _OWN["curve"]).items()
            for wins in [totals(won, games, before)]
        }
    # The simulator plays the margin without the doubt by itself, and has to say the same.
    for t in sorted(left):
        if replays._amount(future, future.team(t).wins) != found[seeds[0]][MARGIN][t]:
            raise ValueError(f"{place.title} at {at}: the simulator plays {t} otherwise")
    return {"spreads": found, "stands": dynamics.stands(place, when)}


def season(recipe: Sequence, folder: str | Path, known: Mapping, table: np.ndarray, *,
           draws: int = 4_000, seeds: Sequence[int] = SEEDS, code: str | None = None,
           workers: int = 4, most: int | None = None,
           tell: Callable[[str], None] = lambda text: None) -> tuple[dict, dict]:  # fmt: skip
    """The ranges of one season by seed, each way, and what they are from.

    ``known`` has what was counted before of each range, by season, moment and team: the forecast
    with doubt. That and the frozen one have to come out again, or it is refused.
    """
    frozen, told = dynamics.intake(recipe, folder, draws=draws, seed=seeds[0], code=code)
    moments = sorted({r["at"] for r in frozen})[:most]
    some = [r for r in frozen if r["at"] in set(moments)]
    with ProcessPoolExecutor(workers, initializer=_begin, initargs=(table,)) as pool:
        made = dict(zip(moments, pool.map(
            _moment, *zip(*[(list(recipe), at, draws, list(seeds)) for at in moments],
                          strict=True)), strict=True))  # fmt: skip
    found = {}
    for seed in seeds:
        rows = []
        for r in some:
            spreads, stands = (made[r["at"]][k] for k in ("spreads", "stands"))
            if r["owed"] != stands["owed"].get(r["target"]["team"], 0):
                raise ValueError(f"{r['target']['team']} at {r['at']} is owed other games now")
            team = r["target"]["team"]
            rows.append({
                "season": r["season"], "at": r["at"], "team": team, "played": r["played"],
                "left": r["left"], "owed": r["owed"], "came": r["came"],
                "said": {way: dynamics.said(spreads[seed][way][team], r["came"]) for way in WAYS},
            })  # fmt: skip
        found[seed] = rows
    for r, was in zip(found[seeds[0]], some, strict=True):
        again(r, FROZEN, was["said"])
        again(r, DOUBT, known[r["season"], r["at"], r["team"]])
    tell(f"{told['title']}: {len(some):,} ranges at {len(moments)} moments, both ways that were "
         "counted before come out again")  # fmt: skip
    return found, told | {"ranges": len(some)}


def again(row: Mapping, way: str, was: Mapping) -> None:
    """Refuse a range that does not say what was counted of it before."""
    now = row["said"][way]
    if any(abs(now[k] - was[k]) > 1e-9 for k in ("mean", "low", "high", "mass", "score")):
        raise ValueError(f"{way} does not come out again for {row['team']} at {row['at']}")


# What it comes to.


def _mean(values: Iterable[float]) -> float:
    held = list(values)
    return fsum(held) / len(held)


def effect(scores: Mapping[str, Mapping[str, float]], pair: Sequence[str]) -> dict:
    """What one change did in each season, and over them. ``scores`` are by season, then way.

    The interval takes the seasons as a random sample. They are none, and were looked at before.
    """
    from scipy.stats import t

    one, two = pair
    by = {s: told[one] - told[two] for s, told in scores.items()}
    mean, n = _mean(by.values()), len(by)
    out = {"seasons": by, "mean": mean, "nearer": sum(v > 0 for v in by.values())}
    if n > 1:
        error = sqrt(fsum((v - mean) ** 2 for v in by.values()) / (n - 1) / n)
        out |= {"low": mean - (reach := float(t.ppf(0.975, n - 1)) * error), "high": mean + reach}
    return out


def verdict(scores: Mapping[str, Mapping[str, float]]) -> dict[str, str]:
    """Of the doubt and of the margin: whether it helped, hurt, or cannot be told.

    It helped if the change made the forecast nearer in every season, whichever way the other
    one stood. That is two comparisons in each season, and all have to agree.
    """
    found = {}
    for cause, names in CAUSES.items():
        every = [v for n in names for v in effect(scores, EFFECTS[n])["seasons"].values()]
        found[cause] = HELPED if min(every) > 0 else HURT if max(every) < 0 else UNTOLD
    return found


def scores_of(rows: Iterable[Mapping]) -> dict[str, dict[str, float]]:
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["season"], []).append(r)
    return {s: {w: _mean(r["said"][w]["score"] for r in some) for w in WAYS}
            for s, some in sorted(by.items())}  # fmt: skip


def judged(found: Mapping[int, Sequence[Mapping]]) -> dict:
    """The result, which is of the first seed, and what is told beside it."""
    first, rows = next(iter(found)), next(iter(found.values()))
    if len({(r["season"], r["at"], r["team"]) for r in rows}) != len(rows):
        raise ValueError("the same range is there twice")
    by = {seed: scores_of(some) for seed, some in found.items()}
    scores, says = by[first], {seed: verdict(x) for seed, x in by.items()}
    # What another draw of luck would turn round is not told by this one.
    final = {c: v if all(s[c] == v for s in says.values()) else UNTOLD
             for c, v in says[first].items()}  # fmt: skip
    total = effect(scores, (FROZEN, DOUBT))
    effects = {n: effect(scores, pair) for n, pair in EFFECTS.items()}
    seasons = {s: {w: dynamics.summed([r for r in rows if r["season"] == s], w) for w in WAYS}
               for s in scores}  # fmt: skip
    return {
        "status": DEVELOPMENT, "ways": WAYS, "verdict": final, "seeds": {
            seed: {"verdict": says[seed], "effects": {
                n: effect(x, pair)["mean"] for n, pair in EFFECTS.items()}}
            for seed, x in by.items()},
        "total": total, "effects": effects,
        "parts": {n: effect(scores, pair) for n, pair in PARTS.items()},
        # The mean over both orders in which the two changes can be made. They add up.
        "shares": {c: _mean(effects[n]["mean"] for n in names) for c, names in CAUSES.items()},
        "seasons": seasons,
        "all": {w: {k: _mean(x[w][k] for x in seasons.values())
                    for k in ("score", "said", "held", "width")} for w in WAYS},
        "by_left": {dynamics.reach.called(g): {w: dynamics.summed(some, w) for w in WAYS}
                    for g, some in dynamics._left(rows)},
        "listed": {k: {"ranges": len(some), "effects": {
                       n: effect(scores_of(some), pair) for n, pair in EFFECTS.items()}}
                   for k, short in (("all listed", False), ("some not listed", True))
                   if (some := [r for r in rows if (r["owed"] > 0) == short])},
    }  # fmt: skip


def words(body: Mapping) -> str:
    n = len(body["seasons"])
    out = ["# The doubt, or the other way of playing a game", "",
           "**A try, of only some moments of each season.** It is no count, and is not kept."
           if body["status"] == PARTIAL else
           "**Development.** These seasons were looked at before the plan was written.", "",
           *(f"- The {c}: **{v}**." for c, v in body["verdict"].items()), "",
           "| | Score | Said to hold | Held | Width |", "|---|---|---|---|---|"]  # fmt: skip
    out += [f"| {w}: {body['ways'][w]} | {x['score']:.3f} | {x['said']:.0%} | {x['held']:.0%} | "
            f"{x['width']:.1f} |" for w, x in body["all"].items()]  # fmt: skip
    names = list(body["seasons"])
    out += ["", "Each season counts once. Lower is nearer. Below, above nothing is nearer.", "",
            "| What was changed | " + " | ".join(names) + " | Mean | 95% if seasons were a sample "
            "| Nearer in |", "|---|" + "---|" * (n + 3)]  # fmt: skip
    for k, x in [("both at once", body["total"]), *body["effects"].items(),
                 *((f"of the doubt by margin: {k}", x) for k, x in body["parts"].items())]:  # fmt: skip
        span = f"{x['low']:+.3f} to {x['high']:+.3f}" if "low" in x else ""
        out.append(f"| {k} | " + " | ".join(f"{x['seasons'][s]:+.3f}" for s in names)
                   + f" | {x['mean']:+.3f} | {span} | {x['nearer']} of {n} |")  # fmt: skip
    out += ["", "Over both orders: " + ", ".join(f"the {c} {v:+.3f}"
                                                for c, v in body["shares"].items()) + ".", "",
            "| Seed | " + " | ".join(EFFECTS) + " | Verdict |",
            "|---|" + "---|" * (len(EFFECTS) + 1)]  # fmt: skip
    out += [f"| {seed} | " + " | ".join(f"{x['effects'][k]:+.4f}" for k in EFFECTS) + " | "
            + ", ".join(f"{c} {v}" for c, v in x["verdict"].items()) + " |"
            for seed, x in body["seeds"].items()]  # fmt: skip
    out += ["", "| Season | " + " | ".join(WAYS) + " |", "|---|" + "---|" * len(WAYS)]
    out += [f"| {s} | " + " | ".join(f"{told[w]['score']:.3f}, held {told[w]['held']:.0%} of "
                                     f"{told[w]['said']:.0%}" for w in WAYS) + " |"
            for s, told in body["seasons"].items()]  # fmt: skip
    out += ["", "| Games left | Ranges | " + " | ".join(WAYS) + " |",
            "|---|---|" + "---|" * len(WAYS)]  # fmt: skip
    out += [f"| {g} | {told[FROZEN]['ranges']:,} | " + " | ".join(
                f"{told[w]['score']:.2f}, held {told[w]['held']:.0%} of {told[w]['said']:.0%}"
                for w in WAYS) + " |" for g, told in body["by_left"].items()]  # fmt: skip
    out += ["", "| The team's games | Ranges | " + " | ".join(EFFECTS) + " |",
            "|---|---|" + "---|" * len(EFFECTS)]  # fmt: skip
    out += [f"| {k} | {x['ranges']:,} | " + " | ".join(
                f"{e['mean']:+.3f}, {e['nearer']} of {len(e['seasons'])}"
                for e in x["effects"].values()) + " |" for k, x in body["listed"].items()]  # fmt: skip
    return "\n".join(out)


def count(recipes: Iterable[Sequence], folder: str | Path, known: str | Path,
          into: str | Path | None = None, *, draws: int = 4_000, seeds: Sequence[int] = SEEDS,
          code: str | None = None, workers: int = 4, most: int | None = None,
          tell: Callable[[str], None] = lambda text: None) -> dict:  # fmt: skip
    """Every season's ranges, each way, and what they come to. Kept in ``into`` if given."""
    from .. import version

    if into is not None and most is not None:
        raise ValueError("a try of some moments is printed and not kept: give --most or --into")
    if into is not None and (Path(into) / "report.json").exists():
        raise ValueError(f"{into} has a report already, and none is written over. Name another")
    was = {(r["season"], r["at"], r["team"]): r["said"][dynamics.name(0.0)]
           for r in json.loads((Path(known) / "rows.json").read_text(encoding="utf-8"))}  # fmt: skip
    table, found, sources = Curve.made().table, {seed: [] for seed in seeds}, []
    for recipe in recipes:
        some, told = season(recipe, folder, was, table, draws=draws, seeds=seeds, code=code,
                            workers=workers, most=most, tell=tell)  # fmt: skip
        if told["season"] in [x["season"] for x in sources]:
            raise ValueError(f"{told['title']} is given twice")
        sources.append(told)
        for seed, rows in some.items():
            found[seed] += rows
    body = judged(found) | {"draws": draws, "from": sources, "ran": version.running()}
    if most is not None:
        body["status"] = PARTIAL
    if into is not None:
        into = Path(into)
        into.mkdir(parents=True, exist_ok=True)
        (into / "rows.json").write_text(json.dumps(found[seeds[0]], sort_keys=True), "utf-8")
        (into / "report.json").write_text(json.dumps(body, sort_keys=True, indent=1) + "\n",
                                          "utf-8")  # fmt: skip
        (into / "report.md").write_text(words(body) + "\n", "utf-8")
    return body


# Worlds whose answer is known, to see whether the rule finds it.


LEARNED, KNOWN = "learned", "known"
WORLDS = {
    (LEARNED, 13.0): {"doubt": HELPED, "margin": HELPED},
    (LEARNED, 15.8): {"doubt": HELPED, "margin": HURT},
    (KNOWN, 13.0): {"doubt": HURT, "margin": HELPED},
    (KNOWN, 15.8): {"doubt": HURT, "margin": HURT},
}
"""How good teams are is learned from results as the rating filter does, or is told outright
while the filter still says it doubts. A game's margin is as wide as the filter takes it to be, or
as possessions make it. What is right of the doubt goes by the first, of the margin by the second."""


def world(rng: np.random.Generator, strengths: str, sd: float, curve: Curve, *, teams: int = 30,
          rounds: int = 82, moments: int = 23, draws: int = 500) -> dict[str, float]:  # fmt: skip
    """The score of each way over one invented season, forecast at moments like those kept."""
    from .places import HOME, SCALE

    rating, doubt = rng.normal(0, 3, teams), np.full(teams, 0.137)
    true = rating + rng.normal(0, 1, teams) * SCALE * np.sqrt(doubt)
    order = np.stack([rng.permutation(teams) for _ in range(rounds)])
    home, away = order[:, : teams // 2], order[:, teams // 2 :]
    at = set(np.linspace(9, rounds - 3, moments).round().astype(int).tolist())
    won, asked = np.zeros(teams, int), []
    for r in range(rounds):
        if r in at:
            told = (true, np.full(teams, 3.5)) if strengths == KNOWN else (
                rating, SCALE * np.sqrt(doubt))  # fmt: skip
            asked.append((r, won.copy(), told[0].copy(), told[1].copy()))
        h, a = home[r], away[r]
        gap = true[h] - true[a] + HOME + sd * rng.normal(0, 1, len(h))
        won[h] += gap >= 0
        won[a] += gap < 0
        rating, doubt = filtered(rating, doubt, h, a, gap)
        if strengths == LEARNED:
            true = true + rng.normal(0, dynamics.FILTER * SCALE, teams)
    found = {way: [] for way in WAYS}
    for r, before, rated, error in asked:
        games = {"home": home[r:].ravel(), "away": away[r:].ravel(), "edge": HOME, "sd": SCALE,
                 "rating": rated, "error": error}  # fmt: skip
        luck = rng.random((draws, len(games["home"])))
        for way, each in seasons(games, luck, rng.normal(0, 1, (draws, teams)), curve).items():
            wins = totals(each, games, before)
            found[way] += [replays.ranked(spread(wins[:, t]), int(won[t])) for t in range(teams)]
    return {way: _mean(x) for way, x in found.items()}


def filtered(rating, doubt, h, a, gap):
    """What the rating filter makes of a round of games, as ``statseye.strength`` does."""
    from .places import HOME

    off = gap - HOME - rating[h] + rating[a]
    total = doubt[h] + doubt[a] + 1.0
    rating, new = rating.copy(), doubt.copy()
    for side, way in ((h, 1), (a, -1)):
        gain = doubt[side] / total
        rating[side] += way * gain * off
        new[side] = doubt[side] * (1 - gain) + 0.004
    return rating, new


def _tried(kind, seed, table) -> dict[str, str]:
    curve = Curve(table)
    rng = np.random.default_rng([seed, list(WORLDS).index(tuple(kind))])
    return verdict({str(s): world(rng, *kind, curve) for s in range(4)})


def tried(times: int, *, workers: int = 4, seed: int = 1) -> dict:
    """In each world, how often the rule told the truth, told nothing and told the opposite, over
    so many studies of four seasons each."""
    table, out = Curve.made().table, {}
    with ProcessPoolExecutor(workers) as pool:
        for kind, right in WORLDS.items():
            told = list(
                pool.map(_tried, [kind] * times, range(seed, seed + times), [table] * times)
            )
            out[f"{kind[0]}, {kind[1]:g}"] = {c: {
                "truth": right[c], "right": sum(x[c] == right[c] for x in told) / times,
                "untold": sum(x[c] == UNTOLD for x in told) / times,
                "wrong": sum(x[c] not in (right[c], UNTOLD) for x in told) / times,
            } for c in CAUSES}  # fmt: skip
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m statseye.engine.season.matched", description=(
        "in development: whether the doubt or the margin made the ranges of wins better"))  # fmt: skip
    p.add_argument("--worlds", type=int, metavar="N", help="try the rule on N invented studies of "
                   "each world whose answer is known. Reads no season")  # fmt: skip
    p.add_argument("--nba", metavar="YEAR", nargs="+", default=[])
    p.add_argument("--data", type=Path, default=Path(".data/nba"))
    p.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    p.add_argument("--from", dest="kept", type=Path, metavar="FOLDER",
                   help="the folder replays kept its moments in")  # fmt: skip
    p.add_argument("--known", type=Path, metavar="FOLDER", help="what dynamics kept of its count")
    p.add_argument("--into", type=Path, metavar="FOLDER")
    p.add_argument("--code", metavar="NAME", help="forecasts of other code, by its name's start")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--most", type=int, metavar="N", help="only the first N moments of each season")
    args = p.parse_args(argv)
    if args.worlds:
        print(json.dumps(tried(args.worlds, workers=args.workers), indent=1))
        return 0
    if not (args.nba and args.kept and args.known):
        print("refused: give --nba, --from and --known, or --worlds", file=sys.stderr)
        return 2
    asked = [("nba", year, str(args.data), [str(x) for x in args.plays]) for year in args.nba]
    try:
        body = count(asked, args.kept, args.known, args.into, code=args.code, workers=args.workers,
                     most=args.most, tell=lambda s: print(s, file=sys.stderr))  # fmt: skip
    except (ValueError, KeyError, OSError) as why:
        print(f"refused: {why}", file=sys.stderr)
        return 2
    print(words(body))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
