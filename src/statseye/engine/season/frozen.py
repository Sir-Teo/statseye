"""The frozen per-game player forecasts, shown beside the simulated seasons and never joined to them.

    frozen = Frozen.read(".data/models/season-2026.jsonl", bundle=".data/models/nba-2026.json")
    frozen.game(fixture, as_of)   # each player's chance to play, and what they are expected to do

These are the forecasts the frozen ``nba-linear-v1`` model made of each
game, at its trained lead time before the start. They are outputs that
already exist. Nothing here fits, tunes or grades anything.

Three rules keep them honest:

- A forecast is shown only once the time it was issued has passed. An
  answer as of an earlier time is told it was not yet issued.
- A forecast is shown only if it is intact. Its ``forecast_id`` must be
  the digest of its contents, and with a bundle, it must be that
  bundle's, and the bundle must check.
- A forecast comes from a model of its own. Its game chance is that
  model's, shown apart from the seasons' chance. No player is played in
  the seasons, and nothing here puts a player's forecast and a game's
  result into one chance. That needs a simulator that joins them, which
  there is not.

Where a game has no forecast, or a player none, it says why.
"""

import json
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path

from ...core import canonical, digest, instant, stamp
from ...predict import MODEL, validate

PROJECTED, NOT_YET, UNCOVERED = "projected", "not yet", "uncovered"
STATUSES = (PROJECTED, NOT_YET, UNCOVERED)
STATS = ("min", "pts", "reb", "ast", "fg3m", "pra")
GAME = "prior_prices"
"""The frozen model's own game chance that is shown: its default."""


class Frozen:
    """Frozen per-game forecasts of one competition's games, by game."""

    def __init__(self, rows: Iterable[Mapping], *, bundle: Mapping | None = None, source: str = ""):
        self.bundle, self.source = bundle, source
        if bundle is not None:
            validate(dict(bundle))
        self.rows: dict[str, dict] = {}
        for row in rows:
            row = dict(row)
            body = {k: v for k, v in row.items() if k != "forecast_id"}
            if digest(canonical(body)) != row.get("forecast_id"):
                raise ValueError(f"the frozen forecast of {row.get('event_id')} is not intact")
            if bundle is not None and row["model_id"] != bundle["model_id"]:
                raise ValueError(f"the frozen forecast of {row['event_id']} is another model's")
            if self.rows.setdefault(row["event_id"], row) is not row:
                raise ValueError(f"more than one frozen forecast of {row['event_id']}")

    @classmethod
    def read(cls, path: str | Path, *, bundle: str | Path | None = None) -> "Frozen":
        """From a file of one forecast a line, as ``nba-predict`` writes them."""
        path = Path(path)
        with path.open(encoding="utf-8") as lines:
            rows = [json.loads(line) for line in lines if line.strip()]
        made = None if bundle is None else json.loads(Path(bundle).read_text(encoding="utf-8"))
        return cls(rows, bundle=made, source=path.name)

    @property
    def model(self) -> str:
        return MODEL

    def game(self, f, as_of: datetime, book=None) -> dict:
        """One game's frozen forecast as known at a time, with what it does not cover.

        ``book``, where there is one, names the players and gives each
        team's roster, so those on it whom the forecast does not project
        are named too.
        """
        body = {"id": f.id, "home": f.home, "away": f.away, "status": UNCOVERED, "why": None,
                "origin": None, "game": None, "teams": {}, "warnings": []}  # fmt: skip
        row = self.rows.get(f.id)
        if row is None:
            return body | {"why": "the frozen model made no forecast of this game"}
        if (row["home"], row["away"]) != (f.home, f.away):
            return body | {"why": "its frozen forecast is of other sides"}
        issued = instant(row["cutoff"])
        origin = {"model": MODEL, "model_id": row["model_id"],
                  "trained_through": row["trained_through"], "issued": stamp(issued),
                  "lead_seconds": row["lead_seconds"], "mode": row["mode"],
                  "rebuilt": row["mode"] == "historical", "forecast_id": row["forecast_id"],
                  "source": self.source}  # fmt: skip
        body["origin"] = origin
        if issued > as_of:
            lead = _lead(row["lead_seconds"])
            return body | {"status": NOT_YET, "why": f"the frozen model issues it {lead} before "
                           f"the start, at {stamp(issued)}, which is after this time"}  # fmt: skip
        body["warnings"] = list(row["warnings"])
        if not row["players"]:
            why = "the frozen model projected no player of it"
            return body | {
                "why": f"{why}: {'; '.join(row['warnings'])}" if row["warnings"] else why
            }
        told = row["games"].get(GAME)
        body["game"] = None if told is None else {"home": told["home_win"], "model": GAME}
        name = (lambda who: who) if book is None else book.name
        for team in (f.home, f.away):
            rotation = row["rotation"].get(team, {"minutes": {}, "unassigned": 0.0})
            reported = row["reported"].get(team, {})
            players = [_player(who, row["players"][who], name, reported.get(who))
                       for who in rotation["minutes"] if who in row["players"]]  # fmt: skip
            players.sort(key=lambda p: (-p["expected"]["min"], p["id"]))
            projected = {p["id"] for p in players}
            body["teams"][team] = {
                "players": players,
                "unassigned": rotation["unassigned"],
                "reported": [{"id": who, "name": name(who), "status": status,
                              "projected": who in projected}
                             for who, status in sorted(reported.items())],  # fmt: skip
                "not_projected": None if book is None else [
                    {"id": who, "name": name(who)}
                    for who in book.roster(team) if who not in projected and who not in reported
                ],
            }  # fmt: skip
        return body | {"status": PROJECTED}


def _player(who: str, told: Mapping, name, reported: str | None) -> dict:
    return {"id": who, "name": name(who), "reported": reported, "play": told["play"],
            "expected": {k: told["expected"][k] for k in STATS},
            "if_playing": None if told["if_playing"] is None
            else {k: told["if_playing"][k] for k in STATS}}  # fmt: skip


def _lead(seconds: int) -> str:
    left = timedelta(seconds=seconds)
    minutes = int(left.total_seconds() // 60)
    return f"{minutes} minutes" if minutes < 120 else f"{minutes / 60:g} hours"


__all__ = ["NOT_YET", "PROJECTED", "STATS", "STATUSES", "UNCOVERED", "Frozen"]
