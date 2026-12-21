"""How far ahead the frozen forecast sees, by what it said over whole seasons gone by.

    python -m statseye.engine.season reach --nba 2023 2024 2025 2026 --from FOLDER --into FOLDER

    look(recipes, folder)           # every forecast kept by ``replays`` there, held to what came

``replays`` keeps what was said at each moment. This makes no forecast. It puts
every one that is kept in a line of its own, with the code and the files it was
made by, the season, the moment, the seed, how many seasons were drawn, what it
was of and what came of it. Then it counts them by how far ahead they were.

Five things are kept apart (``AIMS``): who wins a game, how many games a team wins,
whether it gets into the playoffs, in which place it ends, and who wins the title.
A season has one end. So what hangs on that end is shown season by season first,
and every count of rows stands beside the number of teams and seasons it is of.

The groups, what stands beside the forecast and what is counted were written down
before the four seasons were counted. That the ranges for a season's wins were too
narrow had been seen before, in one of them, and is why this was made. It is of
seasons long over, so it is development evidence. Nothing is fitted or chosen by it.
"""

from __future__ import annotations

import gzip
import json
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from math import fsum, inf
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, digest, instant, stamp
from .. import version
from . import replays, yardstick
from .challenge import VOID
from .competition import REGULAR
from .replays import between, ranked
from .settle import NO, OPEN, YES, came_about, listed
from .yardstick import FORECAST, score

PLAIN = "alike"
"""What the forecast is set beside: the same seasons, with every team as good as every other."""


@dataclass(frozen=True, slots=True)
class Aim:
    """One of the things that are kept apart."""

    title: str
    asks: str
    kinds: tuple[str, ...]
    by: str
    """What says how far ahead it is: the ``games`` a team has left, or the ``days`` to a game."""


AIMS = {
    "winner": Aim("Who wins a game", "which side wins", ("game", "later"), "days"),
    "wins": Aim("How many games a team wins", "its wins at the end of the regular season",
                ("record",), "games"),
    "playoffs": Aim("Who gets into the playoffs", "whether it plays in the first round of them",
                    ("round",), "games"),
    "seed": Aim("Where a team ends", "its place in its group at the end of the regular season",
                ("place",), "games"),
    "title": Aim("Who wins the title", "whether it wins the title", ("round", "season"), "games"),
}  # fmt: skip
LEFT = ((61, inf), (41, 60), (21, 40), (11, 20), (1, 10), (0, 0))
"""Games a team has left in the table, as the groups have them."""
DAYS = ((0, 1), (1, 7), (7, 30), (30, 90), (90, inf))
"""Days until a game begins: more than the first and up to the second. 30 are called a month."""
WORDS = {
    (0, 1): "within a day", (1, 7): "a day to a week", (7, 30): "a week to a month",
    (30, 90): "one to three months", (90, inf): "more than three months",
}  # fmt: skip
SURE = 0.9
"""Who gives something at least this, or at most the rest of it, was sure. Where it goes the other
way that is a miss."""
BINS = 10
WORST = 10
"""How many of the furthest misses are told of each thing."""
TRIES = 2
"""How many misses of each thing are offered to play in each season, with as many that were none."""


# One line for each forecast.


def lines(records: Iterable[Mapping], place, end: tuple) -> Iterator[dict]:
    """Every forecast of the five things, with where it is from and what came of it.

    How many games a team has left is what the schedule of that day had. Games
    it was owed and that nobody listed yet stand apart as ``owed``: nothing from
    later is put in for them.
    """
    from .travel import Clock, clocked, mode

    rules = place.records.competition
    base = {"sport": place.sport, "competition": place.competition, "season": rules.season,
            "mode": mode(place)}  # fmt: skip
    proper = rules.bracket and f"reaches {rules.bracket.field}"
    for r in records:
        issued = r["issued"]
        at = instant(issued["at"])
        season = clocked(place, Clock(at, rules.zone)).read(at).season
        short, table = season.audit().short, season.table()
        left = Counter(t for f in season.remaining for t in f.sides)
        head = base | {
            "at": issued["at"], "code": r["code"], "inputs": r["inputs"], "draws": issued["draws"],
            "seed": issued["seed"], "moment": r["id"],
            "simulation": issued["simulations"].get(FORECAST),
        }  # fmt: skip

        def row(aim: str, q: Mapping, kind: str, target: Mapping) -> dict:
            way = replays.came(kind, q, end, r["after"])  # noqa: B023 - used at once.
            said = q.get("chances") or {}
            told = {"aim": aim, **head, "id": q["id"], "target": target}  # noqa: B023
            if "team" in target:
                t = target["team"]
                won = table[t]  # noqa: B023
                told |= {"played": won.won + won.drew + won.lost, "left": left[t],  # noqa: B023
                         "owed": short.get(t, 0)}  # noqa: B023  # fmt: skip
            else:
                told["days"] = (instant(target["starts"]) - at).total_seconds() / 86_400  # noqa: B023
            if any(n not in said for n in (FORECAST, PLAIN)):
                return told | {"status": "refused", "came": None}
            if way in (OPEN, VOID):
                return told | {"status": way, "came": None, "said": _said(kind, said[FORECAST])}
            way = int(way) if replays.KINDS[kind].counts else way
            return told | {"status": "scored", "came": way, **{
                name: _said(kind, said[n], way)
                for name, n in (("said", FORECAST), ("plain", PLAIN))}}  # fmt: skip

        told = issued["told"]
        for kind in ("game", "later"):
            for q in told.get(kind, ()):
                f = listed(season, q["game"])
                yield row("winner", q, kind, {
                    "game": f.id, "home": f.home, "away": f.away, "starts": stamp(f.starts),
                    "stage": f.stage})  # fmt: skip
        for kind in ("season", "round"):
            for q in told.get(kind, ()):
                what = q["ask"]["what"]
                if what in ("champion", proper):
                    yield row("title" if what == "champion" else "playoffs", q, kind,
                              {"team": q["ask"]["team"], "what": what})  # fmt: skip
        for kind, aim, what in (("record", "wins", "games won"), ("place", "seed", "place")):
            for q in told.get(kind, ()):
                yield row(aim, q, kind, {"team": q["team"], "what": what})


def _said(kind: str, chances, way=None) -> dict:
    """What was said, short: the middle of an amount, or the chance of each way. With what came,
    how far it was from that, and how far it would be on average if its chances were right."""
    if replays.KINDS[kind].counts:
        low, high, mass = map(float, between(chances))
        told = {"mean": fsum(v * p for v, p in chances), "low": low, "high": high, "mass": mass}
        return told if way is None else told | {"score": ranked(chances, way)}
    told = {"chances": dict(chances)}
    if way is None:
        return told
    return told | {"score": score(chances, way), "right": right(chances)}


def right(chances: Mapping[str, float]) -> float:
    """What chances score on average where each of them is right."""
    return (1 - fsum(p * p for p in chances.values())) / 2


def group(row: Mapping) -> tuple | None:
    """How far ahead a forecast was, as one of the groups. None for a game of the postseason: there
    only the next ones are known, and who is in them."""
    if "days" in row:
        if row["target"]["stage"] != REGULAR:
            return None
        return next(g for g in DAYS if row["days"] <= g[1])
    return next(g for g in LEFT if g[0] <= row["left"] <= g[1])


def called(g: tuple | None, whole: int | None = None) -> str:
    if g is None:
        return "postseason"
    if g in WORDS:
        return WORDS[g]
    low, high = g
    if high == 0:
        return "none left"
    return f"{low}–{high}" if high < inf else f"{low}–{whole}" if whole else f"{low} or more"


# What some of them come to.


def amounts(rows: Sequence[Mapping]) -> dict:
    """How ranges for an amount did: how much of the chances was in them and how often what came
    was, on which side it was where not, how wide they were, and how far all of it was off."""
    n, mean = len(rows), lambda what: fsum(map(what, rows)) / len(rows)
    said, plain = (lambda r: r["said"]), (lambda r: r["plain"])
    return {
        **_of(rows), "mass": mean(lambda r: said(r)["mass"]),
        "held": sum(said(r)["low"] <= r["came"] <= said(r)["high"] for r in rows),
        "below": sum(r["came"] < said(r)["low"] for r in rows),
        "above": sum(r["came"] > said(r)["high"] for r in rows),
        "width": mean(lambda r: said(r)["high"] - said(r)["low"]),
        "off": mean(lambda r: abs(r["came"] - said(r)["mean"])),
        "score": mean(lambda r: said(r)["score"]), "plain": mean(lambda r: plain(r)["score"]),
        "plain_mass": mean(lambda r: plain(r)["mass"]),
        "plain_held": sum(plain(r)["low"] <= r["came"] <= plain(r)["high"] for r in rows),
        "share": sum(said(r)["low"] <= r["came"] <= said(r)["high"] for r in rows) / n,
    }  # fmt: skip


def chances(rows: Sequence[Mapping]) -> dict:
    """How chances did: how far they were from what came, how far chances like them are on average
    where they are right, and how often what was nearly sure went the other way."""
    mean = lambda what: fsum(map(what, rows)) / len(rows)  # noqa: E731
    firm = [r for r in rows if max(r["said"]["chances"].values()) >= SURE]
    even = [r for r in rows if not _likelier(r)]
    return {
        **_of(rows), "score": mean(lambda r: r["said"]["score"]),
        "right": mean(lambda r: r["said"]["right"]), "plain": mean(lambda r: r["plain"]["score"]),
        "likelier": sum(_likelier(r) == r["came"] for r in rows), "level": len(even),
        "sure": len(firm), "sure_said": fsum(max(r["said"]["chances"].values()) for r in firm)
        / len(firm) if firm else None,
        "sure_came": sum(_likelier(r) == r["came"] for r in firm),
    }  # fmt: skip


def _likelier(row: Mapping) -> str | None:
    told = sorted(row["said"]["chances"].items(), key=lambda x: -x[1])
    return None if len(told) > 1 and told[0][1] == told[1][1] else told[0][0]


def _of(rows: Sequence[Mapping]) -> dict:
    teams = {r["target"].get("team") for r in rows} - {None}
    return {"rows": len(rows), "moments": len({(r["season"], r["at"]) for r in rows}),
            "seasons": len({r["season"] for r in rows}), "teams": len(teams) or None,
            "games": len({(r["season"], r["target"]["game"]) for r in rows if "game" in r["target"]})
            or None}  # fmt: skip


def bins(rows: Iterable[Mapping]) -> list[dict]:
    """Chances of the same size together, what they were on average and how often it came about. Of
    a game it is the side at home, so that each counts once."""
    held: dict[int, list] = {}
    for r in rows:
        way = YES if YES in r["said"]["chances"] else "home"
        p = r["said"]["chances"][way]
        held.setdefault(min(int(p * BINS + 1e-9), BINS - 1), []).append((p, r["came"] == way))
    return [{"from": k / BINS, "to": (k + 1) / BINS, "rows": len(x),
             "said": fsum(p for p, _ in x) / len(x), "came": sum(c for _, c in x)}
            for k, x in sorted(held.items())]  # fmt: skip


def missed(row: Mapping) -> bool:
    """Whether a forecast was far from what came: an amount outside the range it gave, or
    something that came about although it was nearly ruled out, or the other way round."""
    if "chances" not in row["said"]:
        return not row["said"]["low"] <= row["came"] <= row["said"]["high"]
    return row["said"]["chances"][row["came"]] <= 1 - SURE + 1e-12


def steady(rows: Iterable[Mapping]) -> list[dict]:
    """The same games at every distance, so that a later one is not set beside an earlier one.

    Each game that was asked about in every group counts once in each, by the mean of what it
    scored there. A week is one group here, since few games are on the day after a moment.
    """
    spans = ((0, 7), (7, 30), (30, 90), (90, inf))
    held: dict[tuple, dict] = {}
    for r in rows:
        if group(r) is not None:
            span = next(s for s in spans if r["days"] <= s[1])
            held.setdefault((r["season"], r["target"]["game"]), {}).setdefault(span, []).append(r)
    whole = [x for x in held.values() if len(x) == len(spans)]
    mean = lambda found: fsum(found) / len(found)  # noqa: E731
    return [{"from": s[0], "to": s[1], "games": len(whole), **{
        n: mean([mean([r[side][key] for r in x[s]]) for x in whole])
        for n, side, key in (("score", "said", "score"), ("right", "said", "right"),
                             ("plain", "plain", "score"))}}
        for s in spans] if whole else []  # fmt: skip


# A season.


def counted(rows: Iterable[Mapping]) -> list[Mapping]:
    """The forecasts that are held to what came: those that were scored, without what hangs on
    the end of a season of which something is still open.

    Each season is looked at by itself. One that is not over takes nothing from those that are:
    not from what all seasons come to together, nor from the misses or the cases picked of them.
    """
    rows = list(rows)
    early = {(str(r["season"]), r["aim"]) for r in rows
             if r["status"] == OPEN and AIMS[r["aim"]].by == "games"}  # fmt: skip
    return [r for r in rows if r["status"] == "scored"
            and (str(r["season"]), r["aim"]) not in early]  # fmt: skip


def season(rows: Sequence[Mapping], records: Sequence[Mapping], place, end: tuple) -> dict:
    """What the forecasts of one season come to, thing by thing and by how far ahead they were."""
    found, rules = {}, place.records.competition
    for aim, how in AIMS.items():
        mine = [r for r in rows if r["aim"] == aim]
        scored = [r for r in mine if r["status"] == "scored"]
        # What hangs on the end of a season is not looked at before all of it is there.
        early = len(scored) if how.by == "games" and any(r["status"] == OPEN for r in mine) else 0
        scored = [] if early else scored
        told = {"left": dict(Counter(r["status"] for r in mine if r["status"] != "scored")),
                "early": early, "groups": _grouped(aim, scored)}  # fmt: skip
        if how.by == "games":
            told["partial"] = _grouped(aim, [r for r in scored if r["owed"]])
            told["whole"] = _grouped(aim, [r for r in scored if not r["owed"]])
        if aim in ("winner", "playoffs", "title"):
            told["bins"] = bins(scored)
        found[aim] = told
    won = next((t for t in rules.ids if rules.bracket and came_about(end[0], t, "champion") == YES),
               None)  # fmt: skip
    return {
        **{k: rows[0][k] for k in ("sport", "competition", "season", "mode", "code", "inputs",
                                   "draws", "seed")},
        "title": place.title, "games": rules.games, "aims": found, "covered": covered(records, end),
        "steady": steady(r for r in rows if r["aim"] == "winner" and r["status"] == "scored"),
        "champion": won and _champion(rows, won),
        "missed": {aim: sum(r["status"] == "scored" and missed(r) for r in rows if r["aim"] == aim)
                   for aim in AIMS},
    }  # fmt: skip


def _grouped(aim: str, rows: Iterable[Mapping]) -> list[dict]:
    held: dict[tuple | None, list] = {}
    for r in rows:
        held.setdefault(group(r), []).append(r)
    tell = amounts if aim in ("wins", "seed") else chances
    order = [*(DAYS if AIMS[aim].by == "days" else LEFT), None]
    return [{"group": g and [g[0], None if g[1] == inf else g[1]], **tell(held[g])}
            for g in order if g in held]  # fmt: skip


def covered(records: Sequence[Mapping], end: tuple) -> dict:
    """Which games were asked about while they were still to come, and which never were."""
    asked = {listed(end[0], q["game"]).id for r in records for k in ("game", "later")
             for q in r["issued"]["told"].get(k, ())}  # fmt: skip
    first = min(instant(r["issued"]["at"]) for r in records)
    done = [f for f in end[0].fixtures if f.status == "settled"]
    never = sorted((f for f in done if f.id not in asked), key=lambda f: (f.starts, f.id))
    stages = {s: {"played": sum((f.stage == REGULAR) == (s == "regular") for f in done),
                  "asked": sum((f.stage == REGULAR) == (s == "regular") and f.id in asked
                               for f in done)} for s in ("regular", "post")}  # fmt: skip
    return {**stages, "before_first": sum(f.starts <= first for f in never),
            # Nobody had it on a schedule at any moment before it began.
            "unlisted": [{"game": f.id, "starts": stamp(f.starts), "stage": f.stage, "home": f.home,
                          "away": f.away} for f in never if f.starts > first]}  # fmt: skip


def _champion(rows: Iterable[Mapping], team: str) -> dict:
    """What was given to the team that won, at each moment, and how many were given more."""
    by: dict[str, dict] = {}
    for r in rows:
        if r["aim"] == "title" and r["status"] == "scored":
            by.setdefault(r["at"], {})[r["target"]["team"]] = r
    found = []
    for at, held in sorted(by.items()):
        if team in held:
            p = {t: r["said"]["chances"][YES] for t, r in held.items()}
            found.append({"at": at, "left": held[team]["left"], "chance": p[team],
                          "more": sum(x > p[team] for x in p.values()), "best": max(p.values()),
                          "plain": held[team]["plain"]["chances"][YES]})  # fmt: skip
    return {"team": team, "moments": found}


# Days to try.


def cases(rows: Sequence[Mapping], place, *, tries: int = TRIES) -> tuple[list[dict], list[dict]]:
    """A few misses of each thing, with as many forecasts of the same distance that were none.

    The first has what is needed to begin a round on each of them, in an order that says nothing.
    The second has the same with whether it was a miss and what came. Which ones are taken goes by
    a name that hangs on neither.
    """
    from .travel import Clock, clocked, lines, questions

    rules, offers = place.records.competition, {}

    def asked(r) -> str | None:
        """What to ask of the team: the thing itself, or the number that the table of that day
        gives. None where that is no longer open. A game is asked about beside a question of the
        side at home, whoever the forecast was for."""
        if r["aim"] in ("playoffs", "title"):
            return r["target"]["what"]
        at, t = instant(r["at"]), r["target"].get("team") or r["target"]["home"]
        if at not in offers:
            season = clocked(place, Clock(at, rules.zone)).read(at).season
            offers[at] = season, lines(season)
        season, told = offers[at]
        begins = "place " if r["aim"] == "seed" else "wins "
        what = next((q["what"] for q in told.get(t, ()) if q["what"].startswith(begins)), None)
        if what is None and r["aim"] == "winner":
            what = next((q["what"] for q in questions(rules)
                         if came_about(season, t, q["what"]) == OPEN), None)  # fmt: skip
        return what

    name = lambda r: digest(canonical([r["season"], r["at"], r["id"]]))  # noqa: E731
    whose = lambda r: r["target"].get("team") or r["target"]["game"]  # noqa: E731
    found = []
    for aim in AIMS:
        mine = sorted((r for r in counted(rows) if r["aim"] == aim), key=name)
        taken: set[str] = set()
        for r in mine:
            if len(taken) >= 2 * tries:
                break
            if not missed(r) or whose(r) in taken or not asked(r):
                continue
            like = next((x for x in mine if not missed(x) and group(x) == group(r)
                         and whose(x) not in taken | {whose(r)} and asked(x)), None)  # fmt: skip
            if like is not None:
                taken |= {whose(r), whose(like)}
                found += [(r, True), (like, False)]
    found.sort(key=lambda x: name(x[0] | {"season": "tried"}))
    tried = []
    for r, _ in found:
        t = r["target"]
        # How it was made, so that whoever opens it can tell that forecast from one made again. A
        # game's chance is the one it was played with. Anything else is a count of those seasons.
        made = {**{k: r.get(k) for k in ("code", "inputs", "draws", "seed", "simulation")},
                "scored": "direct" if r["aim"] == "winner" else "sampled"}  # fmt: skip
        tried.append({k: r[k] for k in ("sport", "competition", "season", "mode", "at")}
                     | {"team": t.get("team") or t["home"], "what": asked(r), "made": made}
                     | ({"game": t["game"], "against": t["away"], "starts": t["starts"]}
                        if "game" in t else {}))  # fmt: skip
    return tried, [c | {"aim": r["aim"], "id": r["id"], "simulation": r["simulation"], "miss": miss,
                        "came": r["came"], "said": r["said"]}
                   for c, (r, miss) in zip(tried, found, strict=True)]  # fmt: skip


def worst(rows: Iterable[Mapping], n: int = WORST) -> dict[str, list[dict]]:
    """The misses that were furthest off, one for each team or game of a season."""
    found: dict[str, list[dict]] = {}
    held = counted(rows)
    for aim in AIMS:
        mine = [r for r in held if r["aim"] == aim and missed(r)]
        mine.sort(key=lambda r: (-r["said"]["score"], r["season"], r["at"], r["id"]))
        seen, told = set(), []
        for r in mine:
            key = r["season"], r["target"].get("team") or r["target"]["game"]
            if key not in seen and len(told) < n:
                seen.add(key)
                told.append(r)
        found[aim] = told
    return found


# All of it.


def kept(
    folder: str | Path | Sequence, name: str, *, draws: int, seed: int,
    code: str | Sequence[str] | None,
) -> Path:  # fmt: skip
    """Where ``replays`` has a season: of this code, or of the one whose name begins so.

    Several folders and several codes can be given, for seasons that were replayed at different
    times. A season that more than one of them has is refused: which of them is meant is not
    guessed.
    """
    folders = [Path(p) for p in ([folder] if isinstance(folder, str | Path) else folder)]
    codes = [code or version.code.__wrapped__()] if code is None or isinstance(code, str) else code
    runs = [p for f in dict.fromkeys(folders) for p in sorted(f.glob(f"*-{draws}-{seed}"))
            if (p / name).is_dir()]  # fmt: skip
    roots = [p for p in runs if any(p.name.startswith(c[:12]) for c in codes)]
    if len(roots) == 1:
        return roots[0] / name
    others = sorted({p.name.split("-")[0] for p in runs})
    raise ValueError(
        f"{', '.join(map(str, folders))} has {'several runs' if roots else 'no run'} of {name} by "
        f"the code {', '.join(c[:12] for c in codes)}, {draws:,} seasons and seed {seed}. "
        + (f"By other code there is {', '.join(others)}: name it with --code" if others
           else "Make it with replays first"))  # fmt: skip


def look(
    recipes: Iterable[Sequence], folder: str | Path, into: str | Path | None = None, *,
    draws: int = 4_000, seed: int = 42, code: str | None = None, partly: bool = False,
    tell: Callable[[str], None] = lambda text: None,
) -> dict:  # fmt: skip
    """What every forecast that is kept of some seasons comes to, each season apart and then all.

    Each season goes into a folder of its own: every line, and what it comes to. A season that is
    not whole is refused, unless ``partly`` says that it is to be looked at all the same.
    """
    found, every, tried, key, names = [], [], [], [], {}
    seen = set()
    for recipe in recipes:
        with tempfile.TemporaryDirectory() as own:
            place = yardstick.opened(recipe, Path(own))
            rules = place.records.competition
            identity = (place.sport, place.competition, rules.season)
            if identity in seen:
                raise ValueError(f"{place.title} was given twice")
            seen.add(identity)
            name = f"{place.sport}-{place.competition}-{rules.season}-{replays.inputs(recipe)[:12]}"
            where = kept(Path(folder), name, draws=draws, seed=seed, code=code)
            records = replays.taken(place, where, replays.inputs(recipe), draws=draws, seed=seed,
                                    partly=partly)  # fmt: skip
            when = [stamp(at) for at, _ in yardstick.moments(place)]
            gone = sorted(set(when) - {r["issued"]["at"] for r in records})
            end = replays.end_of(place)
            rows = list(lines(records, place, end))
            made, why = cases(rows, place)
            told = season(rows, records, place, end) | {"of": len(when), "missing": gone,
                                                        "moments": len(records)}  # fmt: skip
            names |= {(rules.season, t.id): place.names.get(t.id) or t.name or t.id
                      for t in rules.teams}  # fmt: skip
            found.append(told)
            every += rows
            tried += made
            key += why
            tell(f"{place.title}: {len(rows):,} forecasts at {len(records)} moments")
            if into is not None:
                at = Path(into) / f"{place.sport}-{place.competition}-{rules.season}"
                at.mkdir(parents=True, exist_ok=True)
                _zipped(at / "rows.jsonl.gz", rows)
                _whole(at / "season.json", told)
                (at / "misses.md").write_text(misses(rows, told, names, rules.zone) + "\n",
                                              encoding="utf-8")  # fmt: skip
    if len({(s["sport"], s["competition"]) for s in found}) > 1:
        raise ValueError("seasons of one competition are looked at together, and of no other")
    body = {
        "code": found[0]["code"], "counted_by": version.running()
        | {"code": version.code.__wrapped__()}, "finished": stamp(datetime.now(UTC)),
        "draws": draws, "seed": seed, "zone": rules.zone, "seasons": found,
        "all": _all(every, found), "cases": len(tried),
        "worst": {aim: [r | {"name": _whose(r, names)} for r in held]
                  for aim, held in worst(every).items()},
        "champions": {s["season"]: names[s["season"], s["champion"]["team"]]
                      for s in found if s["champion"]},
    }  # fmt: skip
    if into is not None:
        _whole(Path(into) / "report.json", body)
        _whole(Path(into) / "cases.json", {"cases": tried})
        _whole(
            Path(into) / "answers.json", {"cases": [{"n": n, **x} for n, x in enumerate(key, 1)]}
        )
        (Path(into) / "report.md").write_text(words(body) + "\n", encoding="utf-8")
    return body


def _all(rows: Sequence[Mapping], found: Sequence[Mapping]) -> dict:
    """All seasons together, each thing by how far ahead, with how many seasons it was nearer in."""
    told, held = {}, counted(rows)
    for aim in AIMS:
        mine = [r for r in held if r["aim"] == aim]
        groups = _grouped(aim, mine)
        for g in groups:
            own = [x for s in found for x in s["aims"][aim]["groups"] if x["group"] == g["group"]]
            g["nearer"] = [sum(x["score"] < x["plain"] for x in own), len(own)]
        told[aim] = {"groups": groups}
        if aim in ("wins", "seed"):
            told[aim]["partial"] = _grouped(aim, [r for r in mine if r["owed"]])
            told[aim]["whole"] = _grouped(aim, [r for r in mine if not r["owed"]])
        else:
            told[aim]["bins"] = bins(mine)
    told["steady"] = steady(r for r in rows if r["aim"] == "winner" and r["status"] == "scored")
    return told


def _whole(path: Path, body) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps(body, indent=1) + "\n", encoding="utf-8")
    part.replace(path)


def _zipped(path: Path, rows: Iterable[Mapping]) -> None:
    part = path.with_suffix(".part")
    part.write_bytes(gzip.compress("".join(canonical(r) + "\n" for r in rows).encode(), mtime=0))
    part.replace(path)


# To read.


def words(body: Mapping) -> str:
    """What was found, as a page."""
    S, by = body["seasons"], body["counted_by"]
    whole = S[0]["games"]
    out = [
        "# How far ahead it saw", "",
        f"{len(S)} season{'s' * (len(S) > 1)}, {sum(s['moments'] for s in S)} moments, "
        f"{body['draws']:,} seasons drawn at each, seed {body['seed']}. The forecasts are of code "
        f"`{body['code'][:12]}`, counted by `{by['code'][:12]}`. 0 is the best score everywhere. "
        "“Alike” is the same seasons with every team as good as every other.", "",
        *_table(["Season", "Moments", "Games of the table asked about", "Before the first moment",
                 "Never on a schedule at a moment before it", "Postseason asked about", "Files"],
                [[s["title"], f"{s['moments']} of {s['of']}",
                  _part(s["covered"]["regular"]["asked"], s["covered"]["regular"]["played"]),
                  s["covered"]["before_first"],
                  len(s["covered"]["unlisted"]),
                  _part(s["covered"]["post"]["asked"], s["covered"]["post"]["played"]),
                  f"`{s['inputs'][:12]}`"] for s in S]),
        "", "## In short", "",
        "How much nearer the forecast was than with all teams alike, in each season and then over "
        "all of them, and whether it was as sure as it could be.", "",
        *_table(["", "How far ahead", *(s["season"] for s in S), *(["All"] if len(S) > 1 else []),
                 "Forecasts", "It said", "It came"], _short(body, whole)),
    ]  # fmt: skip
    for aim, how in AIMS.items():
        out += ["", f"## {how.title}", "", f"{how.asks[0].upper()}{how.asks[1:]}."]
        tell = _amounts if aim in ("wins", "seed") else _chances
        parts = [("", "groups")]
        if aim in ("wins", "seed") and body["all"][aim]["partial"]:
            parts = [("Every game of theirs on the schedule", "whole"),
                     ("Some of their games not on any schedule yet", "partial")]  # fmt: skip
        for title, part in parts:
            out += [""] if not title else ["", f"### {title}", ""]
            rows = [tell(s["season"], x, whole) for s in S for x in s["aims"][aim][part]]
            rows += [tell("all", x, whole) for x in body["all"][aim][part]] if len(S) > 1 else []
            out += _table(AMOUNTS if aim in ("wins", "seed") else CHANCES, rows)
        if body["all"][aim].get("bins"):
            out += ["", "Chances of the same size together, all seasons:", "", *_table(
                ["It said", "Forecasts", "On average", "It came"],
                [[f"{b['from']:.0%} to {b['to']:.0%}", f"{b['rows']:,}", _pct(b["said"]),
                  f"{_pct(b['came'] / b['rows'])} ({b['came']:,})"] for b in body["all"][aim]["bins"]])]  # fmt: skip
        if aim == "winner" and body["all"]["steady"]:
            out += ["", "The same games at every distance:", "", *_table(
                ["Days before", "Games", "Score", "If its chances were right", "Alike"],
                [[f"more than {x['from']}" + (f", up to {x['to']}" if x["to"] < inf else ""),
                  x["games"], *(f"{x[k]:.4f}" for k in ("score", "right", "plain"))]
                 for x in body["all"]["steady"]])]  # fmt: skip
        if aim == "title" and body["champions"]:
            out += ["", "What the team that won it was given:", "", *_table(
                ["Season", "Won by", "Games it had left", "Its chance", "Alike", "Given more",
                 "The most given to one"], _titles(body))]  # fmt: skip
        left = [f"{s['season']}: {n:,} {why}" for s in S
                for why, n in sorted(s["aims"][aim]["left"].items())]  # fmt: skip
        left += [f"{s['season']}: {s['aims'][aim]['early']:,} not counted before the season is over"
                 for s in S if s["aims"][aim]["early"]]  # fmt: skip
        out += ["", "Not scored: " + ("; ".join(left) if left else "none") + "."]
        if body["worst"][aim]:
            out += ["", f"The {len(body['worst'][aim])} furthest off, one for each "
                    f"{'game' if aim == 'winner' else 'team'} and season:", "",
                    *_table(["Season", "As of", "", "It said", "It came", "Simulation"],
                            [_miss(aim, r, body["zone"]) for r in body["worst"][aim]])]  # fmt: skip
    return "\n".join(out)


AMOUNTS = ["Season", "Games left", "Forecasts", "Teams", "Moments", "In its range, it said",
           "It came", "Below", "Above", "Width", "Off by", "Score", "Alike"]  # fmt: skip
CHANCES = ["Season", "How far ahead", "Forecasts", "Teams or games", "Moments", "Score",
           "If its chances were right", "Alike", "The likelier came", f"At least {SURE:.0%} sure",
           "It came"]  # fmt: skip


def misses(rows: Iterable[Mapping], told: Mapping, names: Mapping, zone: str) -> str:
    """Every miss of one season, by thing and distance, so that each number of the report can be
    followed to the days and teams behind it. It tells what came."""
    out = [f"# {told['title']}: every miss", "",
           "Each of them can be opened as it was: begin a round on its day with `travel`, choose the "
           "team and the question, answer, and go on to what came. This page tells what came."]  # fmt: skip
    held: dict[tuple, list] = {}
    for r in rows:
        if r["status"] == "scored" and missed(r) and not told["aims"][r["aim"]]["early"]:
            held.setdefault((r["aim"], group(r)), []).append(r)
    for aim, how in AIMS.items():
        for g in (*(DAYS if how.by == "days" else LEFT), None):
            if found := held.get((aim, g)):
                found.sort(key=lambda r: (r["at"], r["id"]))
                far = called(g, told["games"]) + (
                    " games left" if how.by == "games" and g[1] else ""
                )
                out += ["", f"## {how.title}, {far}: {len(found):,}", "", *_table(
                    ["Season", "As of", "", "It said", "It came", "Simulation"],
                    [_miss(aim, r | {"name": _whose(r, names)}, zone) for r in found])]  # fmt: skip
    return "\n".join(out)


def _whose(r: Mapping, names: Mapping) -> str:
    t = r["target"]
    if "team" in t:
        return names[r["season"], t["team"]]
    return " at ".join(names[r["season"], t[s]] for s in ("away", "home"))


def _pct(p: float) -> str:
    return f"{p:.1%}"


def _part(n: int, of: int) -> str:
    return f"{n:,} of {of:,}"


def _table(head: Sequence[str], rows: Iterable[Sequence]) -> list[str]:
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head),
            *("| " + " | ".join(map(str, r)) + " |" for r in rows)]  # fmt: skip


def _told(g, whole) -> str:
    return called(None if g is None else (g[0], inf if g[1] is None else g[1]), whole)


def _amounts(name: str, x: Mapping, whole) -> list:
    return [name, _told(x["group"], whole), f"{x['rows']:,}", x["teams"], x["moments"],
            _pct(x["mass"]), f"{_pct(x['held'] / x['rows'])} ({x['held']:,})", x["below"], x["above"],
            f"{x['width']:.1f}", f"{x['off']:.2f}", f"{x['score']:.3f}", f"{x['plain']:.3f}"]  # fmt: skip


def _chances(name: str, x: Mapping, whole) -> list:
    return [name, _told(x["group"], whole), f"{x['rows']:,}", x["teams"] or f"{x['games']:,}",
            x["moments"], f"{x['score']:.4f}", f"{x['right']:.4f}", f"{x['plain']:.4f}",
            _pct(x["likelier"] / x["rows"]),
            f"{x['sure']:,}" + (f", {_pct(x['sure_said'])} on average" if x["sure"] else ""),
            f"{_pct(x['sure_came'] / x['sure'])} ({x['sure_came']:,})" if x["sure"] else "–"]  # fmt: skip


def _short(body: Mapping, whole) -> Iterator[list]:
    """One line for each thing and distance: how much nearer it was than something plain, season by
    season, and whether it was as sure as it could be."""
    seasons = body["seasons"]
    for aim, how in AIMS.items():
        for n, x in enumerate(body["all"][aim]["groups"]):
            own = [next((g for g in s["aims"][aim]["groups"] if g["group"] == x["group"]), None)
                   for s in seasons]  # fmt: skip
            if aim in ("wins", "seed"):
                said, came = f"{_pct(x['mass'])} in its range", _pct(x["held"] / x["rows"])
            else:
                said, came = f"{x['right']:.4f} off if it is right", f"{x['score']:.4f} off"
            far = _told(x["group"], whole) + (
                "" if how.by == "days" or x["group"] in (None, [0, 0]) else " games left")  # fmt: skip
            yield ["" if n else how.title, far, *map(_nearer, own),
                   *([_nearer(x)] if len(seasons) > 1 else []), f"{x['rows']:,}", said, came]  # fmt: skip


def _nearer(x: Mapping | None) -> str:
    if x is None:
        return "–"
    if not x["plain"]:  # Nothing was open any more.
        return "as near" if not x["score"] else "further"
    return f"{1 - x['score'] / x['plain']:+.0%}".replace("-", "−")


def _titles(body: Mapping) -> Iterator[list]:
    for s in body["seasons"]:
        if not s["champion"]:
            continue
        held: dict[tuple, list] = {}
        for m in s["champion"]["moments"]:
            held.setdefault(next(g for g in LEFT if g[0] <= m["left"] <= g[1]), []).append(m)
        for g, x in held.items():
            mean = lambda k: fsum(m[k] for m in x) / len(x)  # noqa: B023, E731
            most = max(m["more"] for m in x)
            least = min(m["more"] for m in x)
            yield [s["season"], body["champions"][s["season"]], called(g, s["games"]),
                   _pct(mean("chance")), _pct(mean("plain")),
                   f"{least} to {most} teams" if most > least else f"{most} teams",
                   _pct(mean("best"))]  # fmt: skip


def _miss(aim: str, r: Mapping, zone: str) -> list:
    at = f"{instant(r['at']).astimezone(ZoneInfo(zone)):%Y-%m-%d}"
    if aim == "winner":
        home = r["said"]["chances"]["home"]
        said = f"{_pct(home)} for the side at home"
        came = {"home": "it won", "away": "it lost", "draw": "a draw"}[r["came"]]
        name = f"{r['name']}, {instant(r['target']['starts']).astimezone(ZoneInfo(zone)):%Y-%m-%d}"
    elif "chances" in r["said"]:
        said, came, name = (
            _pct(r["said"]["chances"][YES]),
            {YES: "yes", NO: "no"}[r["came"]],
            r["name"],
        )
        name += f", {r['left']} left"
    else:
        low, high = r["said"]["low"], r["said"]["high"]
        said, came = f"{low:.0f} to {high:.0f}", f"{r['came']:.0f}"
        name = f"{r['name']}, {r['left']} left"
    return [r["season"], at, name, said, came, f"`{r['simulation'][:12]}`"]


__all__ = ["AIMS", "DAYS", "LEFT", "amounts", "bins", "cases", "chances", "counted", "covered", "group",
           "kept",
           "lines", "look", "missed", "misses", "right", "season", "steady", "words", "worst"]  # fmt: skip
