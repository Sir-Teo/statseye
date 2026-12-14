"""NBA-specific adapters. Match games by day and both ordered teams, never fuzzy names."""

import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

from . import nba
from .core import instant, stamp
from .prospective import Update

ET = ZoneInfo("America/New_York")
SOURCE = "nba-observed-v1"
ALIASES = {
    "GS": "GSW",
    "SA": "SAS",
    "NO": "NOP",
    "NY": "NYK",
    "WSH": "WAS",
    "UTAH": "UTA",
    "PHO": "PHX",
}


def norm(s):
    text = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", text.lower())


class Catalog:
    def __init__(self, folder, year):
        import duckdb

        self.games = {}
        self.players = defaultdict(set)
        with duckdb.connect(config={"threads": 1}) as db:

            def rows(name, fields, where):
                return db.execute(
                    f"SELECT {fields} FROM read_parquet(?) WHERE {where}",
                    [str(folder / f"{name}-{year}.parquet")],
                ).fetchall()

            clubs = rows("team_seasons", "team_id,nba_abbrev,full_name", "is_nba")
            self.teams = {a: t for t, a, n in clubs}
            self.names = {norm(n): a for t, a, n in clubs}
            for pid, name in rows("player_seasons", "player_id,name", "true"):
                self.players[norm(name)].add(pid)
            for event, day, h, a in rows(
                "schedule", "game_id,game_date,home_team_id,away_team_id", "game_id LIKE '002%'"
            ):
                key = (str(day), h, a)
                if key in self.games:
                    raise ValueError("ambiguous scheduled matchup")
                self.games[key] = event

    def player(self, name):
        found = self.players.get(norm({"Bobby Portis": "Bobby Portis Jr."}.get(name, name)), set())
        if len(found) == 1:
            return next(iter(found))
        return None

    def team(self, entry):
        k = entry["team"]["abbreviation"]
        return self.teams[ALIASES.get(k, k)]


def american(value):
    n = int(value)
    if abs(n) < 100:
        raise ValueError("invalid American odds")
    return 1 + (n / 100 if n > 0 else -100 / n)


def prices(event, contest, published, tip):
    # These are observed response snapshots, never projected opening or closing histories.
    expiry = min(tip, published + timedelta(seconds=150))
    books = [row for row in contest.get("odds", []) if str(row["provider"]["id"]) == "100"]
    book = books[0] if len(books) == 1 and expiry > published else {}
    for name, market, sides in [
        ("moneyline", "moneyline", ("home", "away")),
        ("pointSpread", "spread", ("home", "away")),
        ("total", "total", ("over", "under")),
    ]:
        value = None
        try:
            pair = [book[name][s]["close"] for s in sides]
            odds = {s: american(row["odds"]) for s, row in zip(sides, pair, strict=True)}
            extra = {}
            if name != "moneyline":
                x, y = [float(str(row["line"]).lstrip("ou")) for row in pair]
                if x != (-y if name == "pointSpread" else y):
                    raise ValueError("inconsistent line")
                extra["line"] = x
            value = dict(market=market, odds=odds, expires_at=stamp(expiry), **extra)
        except (KeyError, ValueError, TypeError):
            pass  # Incomplete offers suspend the slot immediately.
        yield Update(event, "price_quote", value, "espn.100." + market, published, tip)


def scoreboard(data, catalog, day, published, year):
    for game in data["events"]:
        if game["season"]["type"] != 2:
            continue
        if game["season"]["year"] != year:
            raise ValueError("unexpected season")
        (c,) = game["competitions"]
        teams = {t["homeAway"]: catalog.team(t) for t in c["competitors"]}
        h, a = teams["home"], teams["away"]
        event = catalog.games[day, h, a]
        tip = instant(datetime.fromisoformat(game["date"]))
        if str(tip.astimezone(ET).date()) != day:
            raise ValueError("unexpected Eastern game day")
        status = c["status"]["type"]
        state = {
            "STATUS_SCHEDULED": "scheduled",
            "STATUS_POSTPONED": "postponed",
            "STATUS_CANCELED": "cancelled",
            "STATUS_CANCELLED": "cancelled",
        }.get(status["name"], "final" if status["completed"] else "started")
        if state == "scheduled" and not c.get("timeValid", True):
            state = "postponed"
        value = dict(
            participants=[h, a],
            starts_at=stamp(tip),
            status=state,
            neutral=c["neutralSite"],
            espn_id=game["id"],
        )
        yield Update(event, "schedule", value, published=published, effective=tip)
        yield from prices(event, c if state == "scheduled" else {}, published, tip)


def _lineup_row(entries):
    """An active roster confirmation alone never confirms a starting position."""
    if len(entries) == 1:
        return entries[0]
    if len(entries) == 2:
        starter, roster = sorted(entries, key=lambda row: not row["position"])
        if (
            starter["position"]
            and not roster["position"]
            and roster["lineupStatus"] == "Confirmed"
            and starter["playerName"] == roster["playerName"]
            and starter["rosterStatus"] == "Active"
        ):
            if roster["rosterStatus"] == "Inactive":
                return roster
            if roster["rosterStatus"] == "Active":
                return starter
    raise ValueError("ambiguous lineup rows")


def lineups(data, catalog, day, *, on_error=None):
    """Validate both sides before publishing a game. Strict unless a quarantine hook is set."""
    games = data["games"]
    if not isinstance(games, list):
        raise ValueError("invalid lineup games")
    from collections import Counter

    ids = Counter(
        g.get("gameId") for g in games if isinstance(g, dict) and isinstance(g.get("gameId"), str)
    )
    for i, g in enumerate(games):
        key = g.get("gameId") if isinstance(g, dict) else None
        try:
            if not isinstance(key, str) or not key:
                raise ValueError("missing game ID")
            if not key.startswith("002"):
                continue
            if ids[key] != 1:
                raise ValueError("repeated lineup game")
            updates = list(_game_lineups(g, catalog, day))
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            if on_error is None:
                raise
            on_error(
                dict(
                    row=i,
                    event=key if isinstance(key, str) else None,
                    error=f"{type(exc).__name__}: {exc}"[:200],
                )
            )
            continue
        yield from updates


def _game_lineups(g, catalog, day):
    sides = [g[k] for k in ("homeTeam", "awayTeam")]
    ids = [str(t["teamId"]) for t in sides]
    event = catalog.games[day, *ids]
    if event != g["gameId"]:
        raise ValueError("lineup matchup mismatch")
    seen = set()
    for team, t in zip(sides, ids, strict=True):
        rows = {}
        for p in team["players"]:
            key = str(p["personId"])
            if (
                key in seen
                or str(p["teamId"]) != t
                or p["lineupStatus"] not in ("Expected", "Confirmed")
            ):
                raise ValueError("invalid lineup")
            rows.setdefault(key, []).append(p)
        seen.update(rows)
        roster = {}
        for key, entries in rows.items():
            player = _lineup_row(entries)
            roster[key] = {
                k: player[k] for k in ("position", "rosterStatus", "lineupStatus", "playerName")
            }
        yield Update(event, "lineup", dict(players=roster, game_status=g["gameStatus"]), t)


def pdf_rows(content, publication):
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(content))
    for page in reader.pages:
        lines = defaultdict(lambda: [""] * 6)

        def visit(text, cm, tm, font, size, lines=lines):
            x, y = tm[4:6]
            if text.strip() and 75 < y < 532:
                col = sum(x >= edge for edge in [190, 259, 420, 580, 660])
                lines[round(y, 1)][col] += text.strip() + " "

        header = " ".join(page.extract_text(visitor_text=visit).split())
        if not header.startswith(
            publication.astimezone(ET).strftime("Injury Report: %m/%d/%y %I:%M %p")
        ):
            raise ValueError("unexpected report time")
        for _, cells in sorted(lines.items()):
            yield [s.strip() for s in cells]


def injuries(rows, catalog, day, publication):
    teams = {}
    match = club = current = None
    for time, pair, team, name, status, reason in rows:
        if time == "Game Date Game Time":
            continue
        if re.match(r"\d\d/\d\d/\d{4}", time):
            current = datetime.strptime(time[:10], "%m/%d/%Y").date().isoformat()
        if current != day:
            continue
        if pair:
            away, home = pair.split("@")
            match = catalog.games[day, catalog.teams[home], catalog.teams[away]]
            club = None
        if team:
            code = catalog.names[norm(team)]
            if code not in (away, home):
                raise ValueError("wrong team on injury report")
            club = catalog.teams[code]
            teams.setdefault(match, dict(players={}, unresolved=[], coverage={}))["coverage"][
                club
            ] = "pending" if "NOT YET SUBMITTED" in reason else "reported"
        if not name and not status:
            continue
        if not club or status not in nba._STATUS or "," not in name:
            raise ValueError("unrecognized injury row")
        last, first = name.split(",", 1)
        pid = catalog.player(first + " " + last)
        entry = dict(team_id=club, status=status, name=name)
        if pid is None:
            teams[match]["unresolved"].append(entry)
        elif pid in teams[match]["players"]:
            raise ValueError("duplicate player on report")
        else:
            teams[match]["players"][pid] = entry
    if not teams:
        raise ValueError("no matching injury report")
    for event, report in teams.items():
        yield Update(event, "availability", report, published=publication)


def final(data, catalog, event, schedule):
    (game,) = data["header"]["competitions"]
    if str(game["id"]) != schedule["espn_id"] or not game["status"]["type"]["completed"]:
        raise ValueError("unconfirmed final")
    home, away = schedule["participants"]
    scores = {catalog.team(t): int(t["score"]) for t in game["competitors"]}
    margin = scores[home] - scores[away]
    if not margin:
        raise ValueError("tied NBA final")
    teams = {
        home: dict(pts=scores[home], plus_minus=margin),
        away: dict(pts=scores[away], plus_minus=-margin),
    }
    players = {}
    for team in data["boxscore"]["players"]:
        club = catalog.team(team)
        stats = team["statistics"][0]
        for p in stats["athletes"]:
            if p["didNotPlay"]:
                continue
            s = dict(zip(stats["keys"], p["stats"], strict=True))
            if len(s) != len(stats["keys"]):
                raise ValueError("duplicate box score column")
            if s["minutes"] == "-":
                # ESPN can return didNotPlay=false for unused reserves. Require
                # affirmative corroboration before excluding an appearance.
                required = {
                    "points",
                    "rebounds",
                    "assists",
                    "fieldGoalsMade-fieldGoalsAttempted",
                    "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
                    "freeThrowsMade-freeThrowsAttempted",
                }
                if (
                    p["didNotPlay"] is False
                    and p.get("starter") is False
                    and p.get("reason") == "COACH'S DECISION"
                    and required <= s.keys()
                    and all(
                        v == ("0-0" if "-" in k else "0") for k, v in s.items() if k != "minutes"
                    )
                ):
                    continue
                raise ValueError("ambiguous participation in final box score")
            name = p["athlete"]["displayName"]
            key = catalog.player(name)
            if key is None or key in players or club not in teams:
                raise ValueError(f"unresolved or duplicate final player {name}")
            fg, three, ft = (
                [int(n) for n in s[k].split("-")]
                for k in (
                    "fieldGoalsMade-fieldGoalsAttempted",
                    "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
                    "freeThrowsMade-freeThrowsAttempted",
                )
            )
            points, reb, ast = map(int, [s["points"], s["rebounds"], s["assists"]])
            if points != 2 * fg[0] + three[0] + ft[0]:
                raise ValueError("inconsistent player scoring")
            players[key] = dict(
                team_id=club,
                min=int(s["minutes"]),
                pts=points,
                reb=reb,
                ast=ast,
                fg3m=three[0],
                fga=fg[1],
                fg3a=three[1],
                fta=ft[1],
                pra=points + reb + ast,
            )
    for t in teams:
        lines = [v for v in players.values() if v["team_id"] == t]
        if sum(v["pts"] for v in lines) != scores[t] or sum(v["min"] for v in lines) < 230:
            raise ValueError("incomplete box score")
    return Update(
        event,
        "result",
        dict(teams=teams, players=players, outcome="home" if margin > 0 else "away"),
        effective=instant(schedule["starts_at"]),
    )
