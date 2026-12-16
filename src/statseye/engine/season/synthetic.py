"""Made-up seasons, for trying everything out with no data. Nothing here happened.

``four`` is small enough to follow every outcome. ``nba_format`` has the
NBA's size and rules: thirty invented teams, 82 games each shared out as
the league shares them, the same tie-breaks, play-in and playoffs.
"""

from datetime import UTC, datetime, timedelta

import numpy as np

from .bracket import Bracket, Seed, Tie, Winner
from .competition import Competition, Team
from .nba import RANKING, bracket
from .providers import Strengths
from .ranking import Ranking
from .snapshot import Listing, Result, freeze
from .streams import normal, uniforms

START = datetime(2026, 10, 20, 23, tzinfo=UTC)
CITIES = {
    ("East", "Coast"): ("Alder Bay", "Brinmouth", "Corran", "Dunmere", "Eastwick"),
    ("East", "Lakes"): ("Fenlake", "Garrow", "Holmwater", "Ironmere", "Juniper"),
    ("East", "Hills"): ("Kestrel", "Larkhill", "Mossgate", "Norrow", "Oakham"),
    ("West", "Plains"): ("Pelham", "Quarry", "Redfield", "Stonebrook", "Tallgrass"),
    ("West", "Desert"): ("Umber", "Vistamar", "Westbury", "Xanthe", "Yarrow"),
    ("West", "Pines"): ("Zephyr", "Ashdown", "Birchport", "Cedarfall", "Driftwood"),
}


def teams() -> tuple[Team, ...]:
    return tuple(
        Team(name.lower().replace(" ", "-"), name, {"conference": side, "division": division})
        for (side, division), names in CITIES.items()
        for name in names
    )


def fixtures() -> list[tuple[str, str]]:
    """Home and away for each of 1,230 games.

    Four against each division rival, two against each team of the other
    conference, and against the ten others of its own four against six
    and three against four. Every team has 41 at home.
    """
    held = {key: [n.lower().replace(" ", "-") for n in names] for key, names in CITIES.items()}
    keys, games = list(held), []
    for at, one in enumerate(keys):
        for i, a in enumerate(held[one]):
            for b in held[one][i + 1 :]:
                games += [(a, b), (b, a)] * 2
        for two in keys[at + 1 :]:
            for i, a in enumerate(held[one]):
                for j, b in enumerate(held[two]):
                    games += [(a, b), (b, a)]
                    if one[0] == two[0]:
                        # Each has two of the other division three times, once more at home to one.
                        turn = (i + j) % 5
                        games += {3: [(a, b)], 4: [(b, a)]}.get(turn, [(a, b), (b, a)])
    return games


def strengths(*, doubt: float = 3.0) -> Strengths:
    """Invented points above average for every team, the same on every run."""
    where = ("basketball", "nba-format", "2027")
    rating = {
        t.id: round(float(normal(uniforms(1, where, t.id, "invented strength", 0, 1))[0]) * 5, 1)
        for t in teams()
    }
    return Strengths(
        rating, home=2.5, sd=13, error=dict.fromkeys(rating, doubt), note="invented for the example"
    )


def nba_format(days: int = 85):
    """A season of the NBA's format, some days in. Its results were drawn once from ``strengths``."""
    where = ("basketball", "nba-format", "2027")
    games = fixtures()
    order = np.argsort(
        uniforms(1, where, "calendar", "invented order", 0, len(games)), kind="stable"
    )
    busy: dict[int, set] = {}
    count: dict[int, int] = {}
    dated = []
    for k in order:
        home, away = games[k]
        day = 0
        while count.get(day, 0) >= 8 or {home, away} & busy.get(day, set()):
            day += 1
        busy.setdefault(day, set()).update((home, away))
        count[day] = count.get(day, 0) + 1
        dated.append((day, home, away))
    dated.sort()
    cutoff = START + timedelta(days=days, hours=-6)
    truth = strengths()
    listings = []
    for i, (day, home, away) in enumerate(dated):
        starts, result = START + timedelta(days=day), None
        if starts < cutoff:
            luck = float(normal(uniforms(1, where, f"game-{i + 1:04}", "invented result", 0, 1))[0])
            gap = truth.rating[home] - truth.rating[away] + truth.home + truth.sd * luck
            gap = max(1, round(gap)) if gap >= 0 else min(-1, round(gap))
            result = Result.score(110 + max(gap, 0), 110 - min(gap, 0))
        listings.append(
            Listing(
                source="invented",
                id=f"game-{i + 1:04}",
                home=home,
                away=away,
                starts=starts,
                result=result,
                basis="synthetic",
            )
        )
    rules = Competition(
        sport="basketball",
        key="nba-format",
        season="2027",
        version="nba-2022.1",
        teams=teams(),
        games=82,
        ranking=RANKING,
        bracket=bracket(),
        zone="America/New_York",
        notes=("thirty invented teams under the NBA's rules",),
    )
    season = freeze(rules, listings, cutoff, origin={"synthetic": "nba_format", "days": days})
    object.__setattr__(season, "provider", strengths())
    return season


def four(days: int = 14):
    """Four invented teams that meet twice, then a best of three and a final."""
    held = [t for t in teams() if t.groups["division"] == "Coast"][:4]
    seed = lambda place: Seed("four", place)  # noqa: E731
    late = dict(hosts="ABA", stage="playoffs")
    rules = Competition(
        sport="basketball",
        key="four",
        season="2027",
        version="four.1",
        teams=tuple(Team(t.id, t.name) for t in held),
        games=6,
        ranking=Ranking(two=("each_other", "margin"), many=("each_other", "margin")),
        bracket=Bracket(
            (
                Tie("1-4", "semifinals", seed(1), seed(4), **late),
                Tie("2-3", "semifinals", seed(2), seed(3), **late),
                Tie("final", "final", Winner("1-4"), Winner("2-3"), first="place", **late),
            ),
            ("semifinals", "final"),
            "semifinals",
        ),
    )
    a, b, c, d = (t.id for t in held)
    turns = [(a, b), (c, d), (a, c), (b, d), (d, a), (c, b)]
    scores = [(101, 96), (88, 90), (110, 102), (97, 99), (93, 104)]
    listings, cutoff = [], START + timedelta(days=days)
    for i, (home, away) in enumerate(turns + [(y, x) for x, y in turns]):
        starts = START + timedelta(days=3 * i)
        result = Result.score(*scores[i]) if starts < cutoff and i < len(scores) else None
        listings.append(
            Listing(
                source="invented", id=f"game-{i + 1:02}", home=home, away=away, starts=starts,
                result=result, basis="synthetic",
            )
        )  # fmt: skip
    season = freeze(rules, listings, cutoff, origin={"synthetic": "four", "days": days})
    rating = {a: 4.0, b: 2.0, c: 0.0, d: -3.0}
    given = Strengths(rating, home=2.5, sd=12, error=dict.fromkeys(rating, 2.0), note="invented")
    object.__setattr__(season, "provider", given)
    return season


__all__ = ["fixtures", "four", "nba_format", "strengths", "teams"]
