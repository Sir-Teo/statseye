"""Synthetic-only rehearsal of a locked, paired season evaluation.

The simulated clock controls access. Nothing in this module takes an external season,
training set or outcome file. A local rehearsal cannot establish a publication date.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import canonical, digest, instant, parse_json, stamp
from .. import version
from . import dynamics, places, replays

ZONE = ZoneInfo("America/New_York")
PUBLICATION = datetime(2026, 10, 18, 12, tzinfo=ZONE)
LAST = datetime(2026, 11, 15, 12, tzinfo=ZONE)
LOCK = instant("2026-11-24T16:00:00Z")
PACE, DRAWS, SEED = 0.5, 4000, 42
WAYS = ("frozen", "moving")


def calendar() -> tuple[datetime, ...]:
    """Sundays at local noon, strictly after the simulated publication instant."""
    at, dates = PUBLICATION, []
    while (at := at + timedelta(weeks=1)) <= LAST:
        dates.append(instant(at))
    return tuple(dates)


def plan() -> dict:
    return {
        "status": "synthetic rehearsal",
        "format": 1,
        "league": "four",
        "fixture_seed": 3,
        "games_per_team": 12,
        "zone": ZONE.key,
        "publication": stamp(PUBLICATION),
        "cutoffs": list(map(stamp, calendar())),
        "lock": stamp(LOCK),
        "pace": PACE,
        "draws": DRAWS,
        "seed": SEED,
        "code": version.code(),
        "comparison": "moving minus frozen, ranked score for final wins",
        "eligibility": "complete schedule and at least one game left for the team",
    }


def _issue(place, at: datetime) -> dict:
    """Issue both distributions from a single immutable snapshot. No later read."""
    if not place.invented or place.key != ("basketball", "four") or at not in calendar():
        raise ValueError("only the scheduled cutoffs of the invented league are eligible")
    season = place.read(at).season
    audit = season.audit()
    record = {
        "at": stamp(at),
        "snapshot": season.id,
        "owed": dict(audit.short),
        "scheduled_games": {},
        "excluded": {},
        "rows": {},
    }
    if audit.over or audit.unresolved or audit.in_progress:
        raise ValueError(f"unusable rehearsal snapshot at {stamp(at)}: {audit.blocks}")
    for team, row in season.table().items():
        # The general audit forgives cancellations. This endpoint requires the full schedule.
        games = row.played + sum(team in game.sides for game in season.remaining)
        record["scheduled_games"][team] = games
        if games != season.competition.games:
            record["excluded"][team] = "incomplete schedule"
        elif row.played == season.competition.games:
            record["excluded"][team] = "no games left"
        else:
            record["rows"][team] = {}
    if record["rows"]:
        for name, provider in zip(WAYS, (places.learned, dynamics.forecast(PACE)), strict=True):
            future = season.simulate(
                DRAWS, seed=SEED, provider=provider(season), partial=bool(audit.short)
            )
            for team, distributions in record["rows"].items():
                distributions[name] = replays._amount(future, future.team(team).wins)
    return record


def _publish(path: Path, data: dict) -> None:
    """Publish a complete file once. Never replace an existing issue or score."""
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "complete.json"
        staged.write_text(canonical(data) + "\n", encoding="utf-8")
        os.link(staged, path)


def _journal(place, folder: Path, at: datetime, *, scoring: bool) -> list[dict]:
    schedule = calendar()
    due = {d.strftime("issue-%Y-%m-%d.json"): d for d in schedule if d <= at}
    existing = {p.name for p in folder.glob("issue-*.json")}
    if existing - due.keys() or (scoring and existing != set(due)):
        raise ValueError("missing, unexpected or future issue files")
    expected = plan()
    journal = folder / "plan.json"
    if not scoring and not journal.exists() and not existing:
        _publish(journal, expected)
    if not journal.exists() or canonical(parse_json(journal.read_text())) != canonical(expected):
        raise ValueError("missing or changed rehearsal plan")
    held = []
    for name, cutoff in due.items():
        path = folder / name
        issue = _issue(place, cutoff)
        if name in existing:
            stored = parse_json(path.read_text())
            if canonical(stored) != canonical(issue):
                raise ValueError(f"{name} differs from the locked rehearsal")
            held.append(stored)
        elif not scoring:
            _publish(path, issue)
            held.append(issue)
    return held


def _score(place, held: list[dict], at: datetime) -> dict:
    if at < LOCK or not place.invented:
        raise ValueError("scoring is locked")
    if [r["at"] for r in held] != list(map(stamp, calendar())):
        raise ValueError("each scheduled cutoff must appear exactly once")
    final = place.read(LOCK).season
    table = final.table()
    if any(row.played != final.competition.games for row in table.values()):
        raise ValueError("incomplete final standings at the lock")
    rows = []
    for issue in held:
        for team, forecasts in issue["rows"].items():
            if set(forecasts) != set(WAYS):
                raise ValueError("unpaired forecasts")
            came = table[team].won
            said = {name: dynamics.said(forecasts[name], came) for name in WAYS}
            rows.append({"at": issue["at"], "team": team, "came": came, "said": said})
    if not rows:
        raise ValueError("no eligible pairs")
    summary = {name: dynamics.summed(rows, name) for name in WAYS}
    return {
        "status": "synthetic rehearsal",
        "plan": digest(canonical(plan())),
        "issues": [digest(canonical(issue)) for issue in held],
        "standings": final.id,
        "pairs": len(rows),
        "excluded": {issue["at"]: issue["excluded"] for issue in held},
        "summary": summary,
        "difference": summary["moving"]["score"] - summary["frozen"]["score"],
        "rows": rows,
    }


def run(folder: str | Path, at: str | datetime, *, score: bool = False) -> dict:
    """Advance the invented clock, or verify a complete run and score it once."""
    at, folder = instant(at), Path(folder)
    if score and at < LOCK:
        raise ValueError(f"scoring is locked until {stamp(LOCK)}")
    if not score and at >= LOCK:
        raise ValueError("issuing is closed at the result lock")
    report = folder / "report.json"
    if report.exists():
        raise ValueError("this rehearsal has already been scored")
    if not score:
        folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        place = places.league(Path(tmp) / "four.sqlite", games=12, seed=3)
        held = _journal(place, folder, at, scoring=score)
        if not score:
            return {"status": "synthetic rehearsal", "issued": [x["at"] for x in held]}
        result = _score(place, held, at)
        _publish(report, result)
        return {k: v for k, v in result.items() if k != "rows"}
