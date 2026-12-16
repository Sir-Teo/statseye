"""One document with every answer about a season, and the files made from it.

``explain`` gathers the document from simulated seasons. ``save`` writes
it as JSON, its tables as CSV and a page that needs no network. All of
them say the same numbers. Nothing about when or how fast they were made
is in them, so the same inputs give the same files.
"""

import csv
import json
from collections.abc import Iterable, Mapping
from pathlib import Path

from ...core import canonical, digest
from ..future import Unsupported
from .outlook import SeasonFuture
from .page import render

FORMAT = 1
SHOWN = 8
"""Games kept for each team when they are ordered by how far they move its chances."""


def _round(value, digits: int = 6):
    """Plain numbers with the noise of the last digits cut off."""
    if isinstance(value, float):
        return round(value, digits)
    if isinstance(value, Mapping):
        return {k: _round(v, digits) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_round(v, digits) for v in value]
    return value


def _chance(held) -> dict:
    low, high = held.interval
    return {
        "p": held.probability,
        "low": low,
        "high": high,
        "successes": held.successes,
        "draws": held.draws,
        "unresolved": held.unresolved,
    }


def _targets(future: SeasonFuture, team) -> dict:
    if future.plan.bracket is None:
        places = future.competition.places
        if places:
            # The title first, then what else a place can mean.
            names = sorted(places, key=lambda name: (name != "champion", name))
            return {
                name if name == "champion" else f"place:{name}": team.finishes(name)
                for name in names
            }
        return {"first": team.seed == 1} if future.competition.ranking else {}
    found = {"makes_playoffs": team.makes_playoffs, "champion": team.champion}
    if all(side.place is None for tie in future.bracket.ties for side in (tie.a, tie.b)):
        return {"champion": team.champion}
    return found


def _look(future: SeasonFuture, focus: str | None) -> dict:
    """Everything the document says of one season at one cutoff."""
    season, rules = future.season, future.competition
    audit, ids = season.audit(), rules.ids
    ranked, staged = rules.ranking is not None, future.plan.bracket is not None
    rows, chances, examples, wanted = future.standings(), {}, {}, {0, 1, 2}
    for row in rows:
        team = future.team(row["team"])
        low, high = team.wins.quantiles([0.05, 0.95])
        row["wins_low"], row["wins_high"] = low, high
        asked = {}
        if staged:
            asked |= {f"in:{name}": team.reaches(name) for name in future.bracket.rounds}
            asked |= {"direct": team.qualifies_directly, "champion": team.champion}
        elif rules.places:
            asked |= _targets(future, team)
        chances[team.id], examples[team.id] = {}, {}
        for name, event in asked.items():
            try:
                chances[team.id][name] = _chance(future.estimate(event))
                examples[team.id][name] = future.first_draw(event)
            except Unsupported:
                continue
        wanted |= {
            v
            for k, v in examples[team.id].items()
            if k in ("champion", "in:" + (future.bracket.field if staged else ""))
        }
    leverage = {}
    for id in ids if season.remaining else ():
        team = future.team(id)
        leverage[id] = {
            name: [x.to_dict() for x in future.leverage(event, top=SHOWN)]
            for name, event in _targets(future, team).items()
        }
    certain = {}
    for id in ids:
        try:
            places = (
                len(
                    rules.groups(rules.ranking.level)[
                        next(g for g, m in rules.groups(rules.ranking.level).items() if id in m)
                    ]
                )
                if ranked
                else 0
            )
            marks = [p for p in ((1, 6, 10) if places > 10 else (1, 2)) if p < places]
            certain[id] = [season.certain(id, place).to_dict() for place in marks]
        except Unsupported:
            break
    paths = {}
    for draw in sorted(d for d in wanted if d < future.rows):
        record = future.path(draw).to_dict()
        # The games are many and can be made again. The page shows what came of them.
        record["games"] = len(record["games"])
        record.pop("names")
        paths[str(draw)] = record
    now = season.standings() if ranked else None
    return {
        "cutoff": audit.to_dict()["cutoff"],
        "audit": audit.to_dict(),
        "now": None if now is None else now.to_dict(),
        "standings": rows,
        "chances": chances,
        "examples": examples,
        "wins": {
            id: {int(v): float(p) for v, p in zip(d.values, d.probabilities, strict=True)}
            for id in ids
            for d in [future.team(id).wins.distribution()]
        },
        "seeds": future.seed_table() if ranked else {},
        "matchups": {
            name: {
                one: {two: p for two, p in line.items() if p > 0}
                for one, line in future.matchup_matrix(name).items()
            }
            for name in future.bracket.rounds
        }
        if staged and not future._held["open"].all()
        else {},
        "leverage": leverage,
        "certain": certain,
        "paths": paths,
        "focus": focus,
        "provider": future.plan.provider.to_dict(),
        "provenance": future.provenance(),
    }


def describe(rules) -> dict:
    """A competition as a page needs it: its teams and groups, its rounds and where it is from."""
    return {
        "key": rules.key,
        "season": rules.season,
        "version": rules.version,
        "sources": list(rules.sources),
        "notes": list(rules.notes),
        "rounds": [] if rules.bracket is None else list(rules.bracket.rounds),
        "ranked": rules.ranking is not None,
        "places": {name: list(at) for name, at in rules.places.items()},
        "field": None if rules.bracket is None else rules.bracket.field,
        "ties": [] if rules.bracket is None else [t.key for t in rules.bracket.ties],
        "teams": {t.id: {"name": t.name, "groups": dict(t.groups)} for t in rules.teams},
        "groups": {
            g: list(m)
            for g, m in rules.groups(rules.ranking.level if rules.ranking else None).items()
        },
    }


def explain(
    futures: SeasonFuture | Iterable[SeasonFuture],
    *,
    scenario: SeasonFuture | None = None,
    focus: str | None = None,
    target: str | None = None,
    title: str | None = None,
    note: str = "",
) -> dict:
    """Every answer as plain data: one look per cutoff, and a scenario of the last one.

    ``focus`` is the team the page opens on and ``target`` the chance it
    opens on, such as ``makes_playoffs``.
    """
    futures = [futures] if isinstance(futures, SeasonFuture) else list(futures)
    if not futures:
        raise ValueError("give at least one simulated season")
    futures.sort(key=lambda f: f.season.cutoff)
    rules = futures[0].competition
    if any(f.competition.id != rules.id for f in futures):
        raise ValueError("these are not one season of one competition")
    focus = futures[-1].team(focus).id if focus else None
    if focus is None:
        rows = futures[-1].standings()
        focus = max(rows, key=lambda r: (r.get("champion", 0), r["wins"]))["team"]
    body = {
        "format": FORMAT,
        "title": title or f"{rules.key} {rules.season}",
        "note": note,
        "competition": describe(rules),
        "focus": focus,
        "target": target,
        "looks": [_look(f, focus) for f in futures],
        "scenario": None
        if scenario is None
        else {**futures[-1].compare(scenario).summary(), "provenance": scenario.provenance()},
    }
    body = json.loads(json.dumps(_round(body)))
    return {"id": digest(canonical(body)), **body}


def tables(body: Mapping) -> dict[str, list[dict]]:
    """The document's tables, one row per line, by file name."""
    names = {id: t["name"] for id, t in body["competition"]["teams"].items()}
    found: dict[str, list[dict]] = {
        k: [] for k in ("standings", "wins", "seeds", "matchups", "leverage")
    }
    for look in body["looks"]:
        at = {"cutoff": look["cutoff"]}
        found["standings"] += [{**at, **row} for row in look["standings"]]
        for team, held in look["wins"].items():
            for wins, p in held.items():
                found["wins"].append({**at, "team": names[team], "wins": int(wins), "chance": p})
        for team, held in look["seeds"].items():
            for seed, p in held.items():
                found["seeds"].append({**at, "team": names[team], "seed": int(seed), "chance": p})
        for round_, grid in look["matchups"].items():
            for one, line in grid.items():
                for two, p in line.items():
                    if one < two and p > 0:
                        found["matchups"].append(
                            {
                                **at,
                                "round": round_,
                                "team": names[one],
                                "other": names[two],
                                "chance": p,
                            }
                        )
        for team, targets in look["leverage"].items():
            for target, levers in targets.items():
                for x in levers:
                    then = {b["winner"]: b["then"] for b in x["branches"]}
                    found["leverage"].append(
                        {
                            **at,
                            "team": names[team],
                            "target": target,
                            "fixture": x["fixture"],
                            "home": names[x["home"]],
                            "away": names[x["away"]],
                            "starts": x["starts"],
                            "baseline": x["baseline"],
                            "if_home_wins": then[x["home"]],
                            "if_away_wins": then[x["away"]],
                            "swing": x["swing"],
                            "standard_error": x["standard_error"],
                            "moves": x["moves"],
                        }
                    )
    if body["scenario"]:
        found["scenario"] = [
            {"team": names[team], "measure": measure, **change}
            for measure, held in sorted(body["scenario"].items())
            if measure in ("wins", "makes_playoffs", "champion") or measure.startswith("place:")
            for team, change in held.items()
        ]
    return {name: rows for name, rows in found.items() if rows}


def save(body: Mapping, folder: str | Path) -> dict[str, Path]:
    """Write the document, its tables and its page into a folder. Returns where each went."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = {"season.json": folder / "season.json", "index.html": folder / "index.html"}
    text = json.dumps(body, indent=1, sort_keys=True, allow_nan=False)
    made["season.json"].write_text(text + "\n", encoding="utf-8")
    made["index.html"].write_text(render(body), encoding="utf-8")
    for name, rows in tables(body).items():
        made[f"{name}.csv"] = folder / f"{name}.csv"
        with made[f"{name}.csv"].open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(
                file, list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
    return made


__all__ = ["explain", "save", "tables"]
