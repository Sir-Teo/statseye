"""The NBA as a declared competition: thirty teams, the tie-break rules and the postseason.

The tie-break criteria are the league's own, from the procedures printed
under its standings, paragraphs L.2.a to L.2.c, read on 2026-12-16 at
nba.com/standings for 2021-22 to 2026-27. The six pages carried one
text, so it shows the rules as the league prints them now. It does not
prove what each earlier season's rule book said. Those seasons' seeds
are checked against the postseasons they led to, in the tests.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from ...core import instant
from .bracket import Bracket, Seed, Tie, Winner
from .bracket import Loser as _Loser
from .competition import REGULAR, Competition, Team
from .ranking import Ranking
from .snapshot import Listing, Result, freeze

FIRST, LAST = 2022, 2027
"""The seasons declared, by the year each ends in."""
PLAY_IN, PLAYOFFS = "play_in", "playoffs"
STANDINGS = "https://www.nba.com/standings"
TEAMS = {
    "1610612737": ("ATL", "East", "Southeast"),
    "1610612738": ("BOS", "East", "Atlantic"),
    "1610612739": ("CLE", "East", "Central"),
    "1610612740": ("NOP", "West", "Southwest"),
    "1610612741": ("CHI", "East", "Central"),
    "1610612742": ("DAL", "West", "Southwest"),
    "1610612743": ("DEN", "West", "Northwest"),
    "1610612744": ("GSW", "West", "Pacific"),
    "1610612745": ("HOU", "West", "Southwest"),
    "1610612746": ("LAC", "West", "Pacific"),
    "1610612747": ("LAL", "West", "Pacific"),
    "1610612748": ("MIA", "East", "Southeast"),
    "1610612749": ("MIL", "East", "Central"),
    "1610612750": ("MIN", "West", "Northwest"),
    "1610612751": ("BKN", "East", "Atlantic"),
    "1610612752": ("NYK", "East", "Atlantic"),
    "1610612753": ("ORL", "East", "Southeast"),
    "1610612754": ("IND", "East", "Central"),
    "1610612755": ("PHI", "East", "Atlantic"),
    "1610612756": ("PHX", "West", "Pacific"),
    "1610612757": ("POR", "West", "Northwest"),
    "1610612758": ("SAC", "West", "Pacific"),
    "1610612759": ("SAS", "West", "Southwest"),
    "1610612760": ("OKC", "West", "Northwest"),
    "1610612761": ("TOR", "East", "Atlantic"),
    "1610612762": ("UTA", "West", "Northwest"),
    "1610612763": ("MEM", "West", "Southwest"),
    "1610612764": ("WAS", "East", "Southeast"),
    "1610612765": ("DET", "East", "Central"),
    "1610612766": ("CHA", "East", "Southeast"),
}
"""The league's own team IDs, with the conference and division of each."""

RANKING = Ranking(
    order="pct",
    level="conference",
    two=(
        "each_other",
        "leader",
        "division",
        "conference",
        "eligible_own",
        "eligible_other",
        "margin",
    ),
    many=("leader", "each_other", "division", "conference", "eligible_own", "margin"),
    leaders="division",
    eligible=10,
    lots="a random drawing, which is left undrawn here",
)
"""L.2.a for two teams and L.2.b for more. Ten are eligible, with any level with the tenth."""


def _conference(name: str) -> list[Tie]:
    seed = lambda n: Seed(name, n)  # noqa: E731
    tie = lambda key, round_, a, b, **more: Tie(f"{name} {key}", round_, a, b, **more)  # noqa: E731
    series = dict(hosts="AABBABA", stage=PLAYOFFS)
    single = dict(hosts="A", stage=PLAY_IN)
    return [
        tie("7-8", "play_in", seed(7), seed(8), **single),
        tie("9-10", "play_in", seed(9), seed(10), **single),
        tie("for 8", "play_in", _Loser(f"{name} 7-8"), Winner(f"{name} 9-10"), **single),
        tie("1-8", "first_round", seed(1), Winner(f"{name} for 8", place=8), **series),
        tie("4-5", "first_round", seed(4), seed(5), **series),
        tie("3-6", "first_round", seed(3), seed(6), **series),
        tie("2-7", "first_round", seed(2), Winner(f"{name} 7-8", place=7), **series),
        tie(
            "semifinal A",
            "conference_semifinals",
            Winner(f"{name} 1-8"),
            Winner(f"{name} 4-5"),
            first="place",
            **series,
        ),
        tie(
            "semifinal B",
            "conference_semifinals",
            Winner(f"{name} 3-6"),
            Winner(f"{name} 2-7"),
            first="place",
            **series,
        ),
        tie(
            "final",
            "conference_finals",
            Winner(f"{name} semifinal A"),
            Winner(f"{name} semifinal B"),
            first="place",
            **series,
        ),
    ]


def bracket() -> Bracket:
    """The play-in and the playoffs, from the order of each conference.

    The seventh hosts the eighth for the seventh place, the ninth hosts
    the tenth, and the first game's loser hosts the second's winner for
    the eighth. Then every round is best of seven, the side with home
    court hosting games 1, 2, 5 and 7, and the bracket is never reseeded.
    """
    ties = [*_conference("East"), *_conference("West")]
    ties.append(
        Tie(
            "final",
            "finals",
            Winner("East final"),
            Winner("West final"),
            hosts="AABBABA",
            stage=PLAYOFFS,
            first="record",
        )
    )
    return Bracket(
        tuple(ties),
        rounds=(
            "play_in",
            "first_round",
            "conference_semifinals",
            "conference_finals",
            "finals",
        ),
        field="first_round",
        assumptions=(
            "home court in the Finals goes to the better record, then by the two-team "
            "criteria. The league's own text for level records was not found",
        ),
    )


def nba(season: int | str) -> Competition:
    """One NBA season, named for the year it ends in."""
    year = int(season)
    if not FIRST <= year <= LAST:
        raise ValueError(f"the rules are declared for {FIRST} to {LAST}, not {year}")
    return Competition(
        sport="basketball",
        key="nba",
        season=str(year),
        version="nba-2022.1",
        teams=tuple(
            Team(id, name, {"conference": conference, "division": division})
            for id, (name, conference, division) in TEAMS.items()
        ),
        games=82,
        ranking=RANKING,
        bracket=bracket(),
        zone="America/New_York",
        sources=(f"{STANDINGS} (L.2.a to L.2.c, read 2026-12-16)",),
        notes=(
            "the cup final is played outside the standings",
            "the tie-break text was the same on each season's page when it was read",
        ),
    )


RELEASE = timedelta(hours=12)
"""How long after a game began the archive's result of it counts as known."""
STAGES = {"002": REGULAR, "004": PLAYOFFS, "005": PLAY_IN, "006": "cup_final", "003": "all_star"}
"""What the first three digits of one of the league's game IDs say of it."""


def stage(id: str, value=None) -> tuple[str, bool]:
    """A game's stage by its ID, and whether it counts in the standings."""
    found = STAGES.get(id[:3], "preseason")
    return found, found == REGULAR


def unset(id: str) -> bool:
    """Whether who plays in a regular game was only settled once the season was on.

    Since 2023–24 each team's last two games are added in December, by how the cup's groups ended.
    They have the last thirty numbers of the season. The archive lists them from the first, and
    does not say when they were set.
    """
    return id.startswith("002") and int(id[3:5]) >= 23 and int(id[5:]) > 1200


def archive(folder, season: int | str, *, as_of=None, results: str = "team_game_logs"):
    """A season from the archive's schedule and result tables, as of a time.

    The files were put together after the games in them. Which of a
    season's fixtures were listed by an earlier time, and when, is not in
    them, so each fixture's basis is ``archive``: the dates are the ones
    the season ended with. Results count twelve hours after a game began,
    the delay the repository's archive has always assumed. Until then it
    is under way. Without a time it is read as of its last result.
    """
    import duckdb

    year, folder = int(season), Path(folder)
    for name in ("schedule", results):
        if not (folder / f"{name}-{year}.parquet").is_file():
            raise FileNotFoundError(f"{folder} holds no {name}-{year}.parquet")
    with duckdb.connect(config={"threads": 1}) as db:
        games = db.execute(
            "SELECT game_id, epoch_us(start_time), home_team_id, away_team_id, neutral_site, "
            "status FROM read_parquet(?) ORDER BY game_id",
            [str(folder / f"schedule-{year}.parquet")],
        ).fetchall()
        scores = {
            (game, team): (points, win)
            for game, team, points, win in db.execute(
                "SELECT game_id, team_id, pts, win FROM read_parquet(?)",
                [str(folder / f"{results}-{year}.parquet")],
            ).fetchall()
        }
    if as_of is None:
        last = max(tip for id, tip, home, *_ in games if (id, home) in scores)
        cutoff = datetime.fromtimestamp(last / 1e6, UTC) + RELEASE
    else:
        cutoff = instant(as_of)
    listings = []
    for id, tip, home, away, neutral, status in games:
        kind, counts = stage(id)
        if kind in ("preseason", "all_star"):
            continue
        starts = datetime.fromtimestamp(tip / 1e6, UTC)
        result, said = None, "scheduled"
        over = starts + RELEASE <= cutoff
        if over and status == "final" and (id, home) in scores:
            result, said = Result.score(scores[id, home][0], scores[id, away][0]), "final"
        elif starts <= cutoff and not over:
            said = "started"
        if kind != REGULAR and starts > cutoff:
            # Who met after the regular stage was not known before it ended.
            continue
        listings.append(
            Listing(
                source="nba-archive",
                id=id,
                home=home,
                away=away,
                starts=starts,
                status=said,
                result=result,
                neutral=bool(neutral),
                stage=kind,
                counts=counts,
                basis="archive",
            )
        )
    return freeze(
        nba(year),
        listings,
        cutoff,
        origin={
            "archive": f"schedule-{year}, {results}-{year}",
            "release_hours": RELEASE / timedelta(hours=1),
        },
    )


def team_lines(folder, season: int | str) -> list:
    """Each team's counts in every game of the archive, and its opponent's beside them.

    Known twelve hours after the game began. ``made`` counts a three as
    one and a half, and ``loose`` the misses that might have been an
    offensive rebound. What the opponent did begins with ``their_``.
    """
    from ..context import Line

    counts = ("pts", "fgm", "fg3m", "fga", "ftm", "tov", "oreb", "dreb", "poss")
    held: dict[str, dict] = {}
    for game, tip, _, team, *told in _joined(folder, season, "team_game_logs", counts):
        held.setdefault(game, {})[team] = _when(tip), dict(zip(counts, told, strict=True))
    found = []
    for game, sides in held.items():
        if len(sides) != 2 or any(None in told.values() for _, told in sides.values()):
            continue
        for team, (tip, own) in sides.items():
            other = next(told for t, (_, told) in sides.items() if t != team)
            line = {}
            for mark, one, two in (("", own, other), ("their_", other, own)):
                more = {"made": one["fgm"] + 0.5 * one["fg3m"], "loose": one["oreb"] + two["dreb"]}
                line |= {mark + k: float(v) for k, v in {**one, **more}.items()}
            line["margin"] = line["pts"] - line["their_pts"]
            found.append(
                Line(participant=team, team=team, event=game, seconds=None,
                     known_at=tip + RELEASE, source="nba-archive", basis="archive", counts=line)
            )  # fmt: skip
    return found


def player_lines(folder, season: int | str) -> list:
    """Each player's time and counts in every game of the archive, known twelve hours after it began.

    Preseason and exhibition games are among them. ``stage`` tells which a game's ID is.
    """
    from ..context import Line

    counts = ("pts", "reb", "ast", "tov", "poss")
    rows = _joined(folder, season, "player_game_logs", ("min", *counts), who="h.player_id")
    return [
        Line(
            participant=player, team=team, event=game, seconds=60.0 * (minutes or 0),
            known_at=_when(tip) + RELEASE, source="nba-archive", basis="archive",
            counts={k: float(v) for k, v in zip(counts, held, strict=True) if v is not None},
        )
        for game, tip, player, team, minutes, *held in rows
    ]  # fmt: skip


def injury_reports(folder, season: int | str) -> list:
    """Each line of the league's injury reports in the archive, known when its report came out."""
    from ..context import Report

    rows = _joined(
        folder,
        season,
        "injury_report",
        ("epoch_us(h.report_time)", "status", "reason", "detail"),
        who="h.player_id",
    )
    return [
        Report(
            participant=player, team=team, event=game, status=status.lower(),
            known_at=_when(at), source="nba-injury-report", basis="archive",
            reason=": ".join(x for x in (reason, detail) if x),
        )
        for game, _, player, team, at, status, reason, detail in rows
        if None not in (at, status, player)
    ]  # fmt: skip


def _when(microseconds: int) -> datetime:
    return datetime.fromtimestamp(microseconds / 1e6, UTC)


def _joined(folder, season, name: str, columns, who: str = "h.team_id") -> list[tuple]:
    """Rows of one of the archive's tables with when each game began, and whom each is of."""
    import duckdb

    year, folder = int(season), Path(folder)
    for part in ("schedule", name):
        if not (folder / f"{part}-{year}.parquet").is_file():
            raise FileNotFoundError(f"{folder} holds no {part}-{year}.parquet")
    chosen = ", ".join(c if "(" in c else f"h.{c}" for c in columns)
    with duckdb.connect(config={"threads": 1}) as db:
        return db.execute(
            f"SELECT h.game_id, epoch_us(s.start_time), {who}, h.team_id, {chosen} "
            "FROM read_parquet(?) h JOIN read_parquet(?) s USING (game_id) "
            f"ORDER BY h.game_id, h.team_id, {who}",
            [str(folder / f"{name}-{year}.parquet"), str(folder / f"schedule-{year}.parquet")],
        ).fetchall()


__all__ = [
    "RANKING",
    "TEAMS",
    "archive",
    "bracket",
    "injury_reports",
    "nba",
    "player_lines",
    "stage",
    "team_lines",
]
