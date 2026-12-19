"""The frozen per-game player forecasts, shown beside the simulated seasons and never joined to them.

    frozen = Frozen.read(".data/models/season-2026.jsonl", bundle=".data/models/nba-2026.json")
    frozen.game(fixture, as_of)   # each player's chance to play, and what they are expected to do

These are the forecasts the frozen ``nba-linear-v1`` model made of each
game, at its trained lead time before the start. They are outputs that
already exist. Nothing here fits, tunes or grades anything.

Three rules keep them honest:

- A forecast is shown only once the time it was issued has passed. An
  answer as of an earlier time is told when it is due: its lead time
  before the start known then. Nothing in that answer comes from the
  forecast itself, or from whether there is one, so a forecast issued
  later never changes what was said before it.
- A forecast is shown only if it is intact. Its ``forecast_id`` must be
  the digest of its contents, and with a bundle, it must be that
  bundle's, and the bundle must check.
- A forecast comes from a model of its own. Its game chance is that
  model's, shown apart from the seasons' chance. No player is played in
  the seasons, and nothing here puts a player's forecast and a game's
  result into one chance. That needs a simulator that joins them, which
  there is not.

Where a game has no forecast, or a player none, it says why. What is
read is copied, so nothing changed by whoever gave it changes it here.
"""

import json
from collections.abc import Callable, Iterable, Mapping
from copy import deepcopy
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
    """Frozen per-game forecasts of one competition's games, by game.

    ``lead`` is how long before the start each is issued: the bundle's,
    where there is one; otherwise the one given, or the one every
    forecast has. Every forecast must have it.
    """

    def __init__(self, rows: Iterable[Mapping], *, bundle: Mapping | None = None,
                 source: str = "", lead: int | None = None):  # fmt: skip
        self.source = source
        self._bundle = None if bundle is None else deepcopy(dict(bundle))
        if self._bundle is not None:
            validate(dict(self._bundle))
            told = self._bundle.get("lead_seconds")
            if told is not None and lead is not None and told != lead:
                raise ValueError(f"the bundle issues {_lead(told)} before the start, not "
                                 f"{_lead(lead)}")  # fmt: skip
            lead = told if told is not None else lead
        self._rows: dict[str, dict] = {}
        for row in rows:
            row = deepcopy(dict(row))
            body = {k: v for k, v in row.items() if k != "forecast_id"}
            if digest(canonical(body)) != row.get("forecast_id"):
                raise ValueError(f"the frozen forecast of {row.get('event_id')} is not intact")
            if self._bundle is not None and row["model_id"] != self._bundle["model_id"]:
                raise ValueError(f"the frozen forecast of {row['event_id']} is another model's")
            if self._rows.setdefault(row["event_id"], row) is not row:
                raise ValueError(f"more than one frozen forecast of {row['event_id']}")
        leads = {row["lead_seconds"] for row in self._rows.values()}
        if lead is None and len(leads) > 1:
            raise ValueError("the frozen forecasts are issued at more than one time before the "
                             "start: give the bundle, or the lead time")  # fmt: skip
        self.lead = lead if lead is not None else next(iter(leads), None)
        if other := sorted(r["event_id"] for r in self._rows.values()
                           if r["lead_seconds"] != self.lead):  # fmt: skip
            raise ValueError(f"the frozen forecast of {other[0]} is issued "
                             f"{_lead(self._rows[other[0]]['lead_seconds'])} before the start, "
                             f"not {_lead(self.lead)}")  # fmt: skip

    @property
    def rows(self) -> dict[str, dict]:
        """A copy of every forecast, by game: changing it changes nothing here."""
        return deepcopy(self._rows)

    @property
    def bundle(self) -> dict | None:
        return deepcopy(self._bundle)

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

    def known(self, as_of: datetime) -> dict:
        """What there is of it as of a time: its source, model and lead time, how many forecasts
        had been issued by then and a digest of them. Nothing of one issued later is in it."""
        issued = sorted(r["forecast_id"] for r in self._rows.values()
                        if instant(r["cutoff"]) <= as_of)  # fmt: skip
        return {"source": self.source, "model_id": (self._bundle or {}).get("model_id"),
                "lead_seconds": self.lead, "issued": len(issued),
                "digest": digest(canonical(issued))}  # fmt: skip

    def game(self, f, as_of: datetime, book=None) -> dict:
        """One game's frozen forecast as known at a time, with what it does not cover.

        ``book``, where there is one, names the players and gives each
        team's roster, so those on it whom the forecast does not project
        are named too.
        """
        body = {"id": f.id, "home": f.home, "away": f.away, "status": UNCOVERED, "why": None,
                "origin": None, "game": None, "teams": {}, "warnings": []}  # fmt: skip
        row = self._rows.get(f.id)
        if row is None or instant(row["cutoff"]) > as_of:
            return body | self._due(f, as_of)
        if (row["home"], row["away"]) != (f.home, f.away):
            return body | {"why": "its frozen forecast is of other sides"}
        issued = instant(row["cutoff"])
        body["origin"] = {"model": MODEL, "model_id": row["model_id"],
                          "trained_through": row["trained_through"], "issued": stamp(issued),
                          "lead_seconds": row["lead_seconds"], "mode": row["mode"],
                          "rebuilt": row["mode"] == "historical",
                          "forecast_id": row["forecast_id"], "source": self.source}  # fmt: skip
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

    def _due(self, f, as_of: datetime) -> dict:
        """Of a game with no forecast issued by a time: when one is due, from its start as known
        then and the lead time, and from nothing a forecast issued later says."""
        b = self._bundle or {}
        starts = getattr(f, "starts", None)
        if self.lead is None:
            return {"why": "the frozen model made no forecast of this game by this time, and when "
                           "it would is not known: no bundle or lead time was given"}  # fmt: skip
        lead = _lead(self.lead)
        origin = {"model": MODEL, "model_id": b.get("model_id"),
                  "trained_through": b.get("trained_through"), "issued": None,
                  "lead_seconds": self.lead, "mode": b.get("mode"),
                  "rebuilt": None if b.get("mode") is None else b["mode"] == "historical",
                  "forecast_id": None, "source": self.source}  # fmt: skip
        if starts is None:
            return {"status": NOT_YET, "origin": origin, "why": f"the frozen model issues it "
                    f"{lead} before the start, which is not known yet"}  # fmt: skip
        due = instant(starts) - timedelta(seconds=self.lead)
        origin["issued"] = stamp(due)
        if due > as_of:
            return {"status": NOT_YET, "origin": origin, "why": f"the frozen model issues it "
                    f"{lead} before the start, at {stamp(due)}, which is after this time"}  # fmt: skip
        return {"why": "the frozen model made no forecast of this game by this time"}


def reread(path: str | Path, *, bundle: str | Path | None = None) -> Callable[[], Frozen]:
    """``Frozen.read``, read again whenever the file or the bundle has changed since."""
    paths, held = [Path(p) for p in (path, bundle) if p is not None], {}

    def read() -> Frozen:
        state = [(s.st_mtime_ns, s.st_size) for s in (p.stat() for p in paths)]
        if held.get("state") != state:
            held.update(frozen=Frozen.read(path, bundle=bundle), state=state)
        return held["frozen"]

    return read


def _player(who: str, told: Mapping, name, reported: str | None) -> dict:
    return {"id": who, "name": name(who), "reported": reported, "play": told["play"],
            "expected": {k: told["expected"][k] for k in STATS},
            "if_playing": None if told["if_playing"] is None
            else {k: told["if_playing"][k] for k in STATS}}  # fmt: skip


def _lead(seconds: int) -> str:
    left = timedelta(seconds=seconds)
    minutes = int(left.total_seconds() // 60)
    return f"{minutes} minutes" if minutes < 120 else f"{minutes / 60:g} hours"


__all__ = ["NOT_YET", "PROJECTED", "STATS", "STATUSES", "UNCOVERED", "Frozen", "reread"]
