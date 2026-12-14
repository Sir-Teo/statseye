"""Pregame NBA features from accepted observations only. No current box-score joins."""

from collections import defaultdict, deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from math import sqrt

from . import nba
from .core import canonical, digest, instant, stamp
from .ledger import Ledger
from .markets import market_rows
from .replay import Deadline, timeline
from .state import Completed, EventFold, rating_difference, update_rating

VERSION = "nba-roles-v1"
CONSENSUS = "odds_api_consensus"
ABSENCE = {"Out": 1.0, "Doubtful": 0.85, "Questionable": 0.5, "Probable": 0.1}
STATS = ("min", "pts", "reb", "ast", "fg3m", "pra")
_PRIOR = dict(zip(STATS[1:], (0.46, 0.18, 0.10, 0.05, 0.74), strict=True))


@dataclass(frozen=True)
class Game:
    event_id: str
    tip: datetime
    margin: int
    allowed: int
    players: dict


@dataclass
class State:
    strength: dict[str, float] = field(default_factory=dict)
    priced: dict[str, float] = field(default_factory=dict)
    teams: dict[str, deque] = field(default_factory=lambda: defaultdict(lambda: deque(maxlen=10)))
    players: dict[str, deque] = field(default_factory=lambda: defaultdict(lambda: deque(maxlen=30)))
    count: int = 0

    def offseason(self):
        return State(
            strength={k: 0.5 * v for k, v in self.strength.items()},
            priced={k: 0.5 * v for k, v in self.priced.items()},
            players=defaultdict(
                lambda: deque(maxlen=30), {p: h.copy() for p, h in self.players.items()}
            ),
        )


def _game_info(data):
    if data is None or len(data.get("participants", [])) != 2:
        raise ValueError("expected home and away IDs in NBA schedule")
    return tuple(data["participants"]), 0 if data.get("neutral") else 2


def _update(state: State, event: Completed):
    schedule = None
    spread = fallback = None
    for f in event.context:
        if f.kind == "schedule":
            schedule = f.data
        if f.kind == "price_archive" and f.subject == CONSENSUS:
            spread = f.data.get("close_spread")
        if f.kind == "price_archive" and f.subject == "100":
            fallback = f.data.get("close_spread")
    if spread is None:
        spread = fallback
    sides, bonus = _game_info(schedule)
    at = event.result.effective_at
    box = event.result.data
    if at is None or set(box["teams"]) != set(sides) or at > event.result.available_at:
        raise ValueError("invalid NBA result participants or effective time")
    h, a = sides
    margin = box["teams"][h]["plus_minus"]
    update_rating(state.strength, sides, margin, home_bonus=bonus, rate=0.06)
    if spread is not None:
        update_rating(state.priced, sides, -spread, home_bonus=bonus, rate=0.20)
    rosters = {h: {}, a: {}}
    for p, line in box["players"].items():
        if line["min"] <= 0:
            continue
        line["pra"] = line["pts"] + line["reb"] + line["ast"]
        rosters[line["team_id"]][p] = line
        state.players[p].append((at, line))
    for team, other in [(h, a), (a, h)]:
        state.teams[team].append(
            Game(
                event.result.event_id,
                at,
                box["teams"][team]["plus_minus"],
                box["teams"][other]["pts"],
                rosters[team],
            )
        )
    state.count += 1


def _mean(values):
    return sum(values) / len(values)


def _gap(now, then, limit):
    hours = (now - then).total_seconds() / 3600
    if hours <= 0:
        raise ValueError("NBA history overlaps scheduled start")
    return min(hours / 24, limit)


def _profile(state, games, player, tip, home):
    history = list(state.players[player])
    lines = [line for _, line in history]
    last = lines[-1]
    minutes = [game.players.get(player, {}).get("min", 0) for game in games]
    points = [game.players.get(player, {}).get("pts", 0) for game in games]
    average = _mean(minutes)
    role = {
        "home": int(home),
        "appearances": sum(m > 0 for m in minutes),
        "games": len(games),
        "fraction": sum(m > 0 for m in minutes) / len(games),
        "gap": _gap(tip, history[-1][0], 60),
        "role_min": average,
        "role_pts": _mean(points),
        "role_sd": sqrt(_mean([(m - average) ** 2 for m in minutes])),
        "recent_min": _mean(minutes[-3:]),
        "previous_min": minutes[-1],
        "last_played_min": last["min"],
        "career_window": len(lines),
    }
    # Team-game windows include DNPs. Appearance windows exclude DNPs.
    for key in (*STATS, "fga", "fg3a", "fta"):
        series = [line[key] for line in lines]
        for n in (3, 10, 30):
            role[f"{key}_{n}"] = _mean(series[-n:])
        if key in _PRIOR:
            role[f"{key}_rate"] = (sum(series) + 50 * _PRIOR[key]) / (
                sum(v["min"] for v in lines) + 50
            )
    return role


def _team(state, team, tip, home, listed):
    games = list(state.teams.get(team, ()))
    recent = [g.margin for g in games]
    gap = _gap(tip, games[-1].tip, 10) if games else None
    seen = sorted({p for g in games for p in g.players})
    # Without a verified roster, never infer candidates from the target box.
    roles = {
        p: _profile(state, games, p, tip, home)
        for p in seen
        if state.players[p][-1][1]["team_id"] == team
    }
    return {
        "games": [g.event_id for g in games],
        "margin10": _mean(recent) if recent else None,
        "margin3": _mean(recent[-3:]) if recent else None,
        "allowed": _mean([g.allowed for g in games]) if games else None,
        "rest_days": gap,
        "coverage": "listed" if listed else "unknown",
        "listed": listed,
        "roles": roles,
        "listed_without_role": sorted(listed.keys() - roles.keys()),
    }


def frame(deadline: Deadline, state: State, state_id: str, source: str, first: int) -> dict:
    snap = deadline.snapshot
    current = {f.kind: f for f in snap.facts if f.source == source and f.subject == "_"}
    schedule = current["schedule"].data
    tip = instant(schedule["starts_at"])
    sides, bonus = _game_info(schedule)
    report = current.get("availability")
    players = report.data["players"] if report else {}
    teams = {}
    for i, team in enumerate(sides):
        listed = {p: v["status"] for p, v in players.items() if v["team_id"] == team}
        teams[team] = _team(state, team, tip, i == 0, listed)
    result = {
        "version": VERSION,
        "first_season": first,
        "source": source,
        "mode": snap.mode,
        "state_id": state_id,
        "snapshot_id": snap.to_dict()["snapshot_id"],
        "event_id": snap.event_id,
        "season": snap.scope.season,
        "cutoff": stamp(snap.cutoff),
        "starts_at": stamp(tip),
        "schedule_revision": deadline.schedule_revision,
        "lead_seconds": int(deadline.lead.total_seconds()),
        "home": sides[0],
        "away": sides[1],
        "report_at": stamp(report.available_at) if report else None,
        "report_age_minutes": (snap.cutoff - report.available_at).total_seconds() / 60
        if report
        else None,
        "rating": rating_difference(state.strength, sides, bonus),
        "previous_price_rating": rating_difference(state.priced, sides, bonus),
        "teams": teams,
    }
    if quotes := list(market_rows(snap)):
        result["markets"] = quotes
    return {**result, "feature_id": digest(canonical(result)), "watermark": snap.watermark}


def inputs(row: dict, overrides: dict[str, str] | None = None) -> tuple[dict, dict]:
    """Build game and player predictors. What-if statuses never mutate the source frame."""
    sides = (row["home"], row["away"])
    overrides = overrides or {}
    known = set().union(*(row["teams"][t]["roles"] for t in sides))
    if overrides.keys() - known or not set(overrides.values()) <= {"Out", "Available"}:
        raise ValueError("override needs a recent player and Out or Available")
    game = {"rating": row["rating"], "previous_price_rating": row["previous_price_rating"]}
    players = {}
    for i, t in enumerate(sides):
        team = row["teams"][t]
        statuses = team["listed"] | overrides
        roles = team["roles"]
        loss = {p: ABSENCE.get(statuses.get(p), 0) for p in roles}
        minutes = {p: loss[p] * r["role_min"] for p, r in roles.items()}
        points = {p: loss[p] * r["role_pts"] for p, r in roles.items()}
        rest = team["rest_days"] if team["rest_days"] is not None else 10
        features = {
            "margin10": team["margin10"] or 0,
            "margin3": team["margin3"] or 0,
            "rest": rest,
            "back_to_back": int(rest <= 1.4),
            "short_rest": int(rest <= 5),
            "lost_minutes": sum(minutes.values()),
            "lost_points": sum(points.values()),
            "largest_loss": max(points.values(), default=0),
        }
        for k, v in features.items():
            game[k] = game.get(k, 0) + (1 if i == 0 else -1) * v
        for p, r in roles.items():
            status = statuses.get(p)
            players[p] = {
                **r,
                "rest": rest,
                "opponent_allowed": row["teams"][sides[1 - i]]["allowed"] or 112,
                "team_report": int(bool(team["listed"])),
                "out": int(status == "Out"),
                "doubtful": int(status == "Doubtful"),
                "questionable": int(status == "Questionable"),
                "probable": int(status == "Probable"),
                "available": int(status == "Available"),
                "other_minutes": features["lost_minutes"] - minutes[p],
                "other_points": features["lost_points"] - points[p],
                "other_max": max((m for q, m in minutes.items() if q != p), default=0),
            }
    return game, players


def frames(
    db: Ledger,
    *,
    first: int,
    year: int,
    until: datetime,
    leads: Iterable[timedelta],
    mode: str = "recorded",
    source: str = nba.SOURCE,
    watermark: int | None = None,
    since: datetime | None = None,
    event_id: str | None = None,
    emit_from: int | None = None,
) -> Iterator[dict]:
    """Carry ratings and player history through fixed July 1 UTC offseason boundaries."""
    if first > year or first < 2 or year > 9999:
        raise ValueError("invalid season range")
    pin = db.watermark if watermark is None else watermark
    leads = tuple(leads)
    state, state_id = State(), ""
    for n in range(first, year + 1):
        end = instant(until) if n == year else datetime(n, 7, 1, tzinfo=UTC)
        if end <= datetime(n - 1, 7, 1, tzinfo=UTC):
            raise ValueError("cutoff precedes season boundary")
        view = db.view(nba.scope(n), mode=mode, watermark=pin)
        fold = EventFold(
            view.scope,
            source,
            state.offseason,
            _update,
            version=VERSION,
            context=("schedule", "price_archive"),
            seed_id=state_id,
        )
        # Earlier seasons only need state updates when no decisions are requested.
        if n < (first if emit_from is None else emit_from) or (since and since > end):
            for fact in view.changes(end):
                fold.accept(fact)
        else:
            stream = timeline(view, source=source, until=end, leads=leads, since=since)
            for deadline, live, key in fold.decisions(stream):
                if deadline.snapshot.cutoff <= datetime(n - 1, 7, 1, tzinfo=UTC):
                    raise ValueError("overlapping NBA seasons")
                if event_id is None or deadline.snapshot.event_id == event_id:
                    yield frame(deadline, live, key, source, first)
        state, state_id = fold.read(end)
        if n < year and state.count == 0:
            raise ValueError(f"no usable results for season {n} before carry-over")
