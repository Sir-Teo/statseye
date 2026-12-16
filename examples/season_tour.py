"""A season from a date to its champion, on four made-up teams. Runs offline, with no data.

    python examples/season_tour.py

A date, a frozen schedule, the results known by then, chances anyone can
read, and a seed. Then the table, where everyone may finish, one whole
season to look at, and what one result would change for all of them.
"""

from datetime import UTC, datetime, timedelta

from statseye.engine.season import (
    Bracket,
    Competition,
    Listing,
    Margins,
    Matrix,
    Ranking,
    Result,
    Seed,
    Team,
    Tie,
    Winner,
    freeze,
)

TEAMS = {"ANT": "Antwerp", "BEE": "Beeston", "CAT": "Catania", "DOG": "Dogana"}
OPENING = datetime(2026, 11, 2, 19, tzinfo=UTC)
CHANCE = {
    ("ANT", "BEE"): 0.60, ("BEE", "ANT"): 0.52, ("ANT", "CAT"): 0.68, ("CAT", "ANT"): 0.43,
    ("ANT", "DOG"): 0.77, ("DOG", "ANT"): 0.32, ("BEE", "CAT"): 0.62, ("CAT", "BEE"): 0.50,
    ("BEE", "DOG"): 0.71, ("DOG", "BEE"): 0.38, ("CAT", "DOG"): 0.64, ("DOG", "CAT"): 0.47,
}  # fmt: skip
"""The home side's chance for every pair on either floor. Supplied, and worked out from nothing."""


def competition() -> Competition:
    """Everyone meets home and away. First plays fourth, second plays third, then a final."""
    seed = lambda place: Seed("toy", place)  # noqa: E731
    bracket = Bracket(
        (
            Tie("1-4", "semi-finals", seed(1), seed(4), hosts="ABA", stage="late"),
            Tie("2-3", "semi-finals", seed(2), seed(3), hosts="ABA", stage="late"),
            Tie(
                "final",
                "final",
                Winner("1-4"),
                Winner("2-3"),
                hosts="ABA",
                stage="late",
                first="place",
            ),
        ),
        rounds=("semi-finals", "final"),
        field="semi-finals",
    )
    return Competition(
        sport="basketball",
        key="toy",
        season="2027",
        version="toy.1",
        teams=tuple(Team(id, name) for id, name in TEAMS.items()),
        games=6,
        ranking=Ranking(two=("each_other", "margin"), many=("each_other", "margin")),
        bracket=bracket,
    )


def season():
    """The twelve games, with the five played by the cutoff settled."""
    turns = [
        ("ANT", "BEE"),
        ("CAT", "DOG"),
        ("ANT", "CAT"),
        ("BEE", "DOG"),
        ("DOG", "ANT"),
        ("CAT", "BEE"),
    ]
    games = turns + [(away, home) for home, away in turns]
    scores = [(101, 96), (88, 90), (110, 102), (97, 99), (93, 104)]
    listings = [
        Listing(
            source="made-up",
            id=f"game-{i + 1:02}",
            home=home,
            away=away,
            starts=OPENING + timedelta(days=3 * i),
            result=Result.score(*scores[i]) if i < len(scores) else None,
            basis="synthetic",
        )
        for i, (home, away) in enumerate(games)
    ]
    return freeze(competition(), listings, OPENING + timedelta(days=14))


def main(draws: int = 20_000) -> dict:
    held = season()
    provider = Margins(Matrix(CHANCE), sd=12)
    print(held.audit(), "\n")
    print("The table at the cutoff")
    print(held.standings(), "\n")

    future = held.simulate(draws, seed=42, provider=provider)
    print(f"{'':10}{'wins':>6}{'5%':>4}{'95%':>5}   first second  third fourth   final  title")
    for row in future.standings():
        team = future.team(row["team"])
        low, high = team.wins.quantiles([0.05, 0.95])
        places = team.seed_distribution()
        print(
            f"{team.name:10}{row['wins']:6.2f}{low:4.0f}{high:5.0f}   "
            + " ".join(f"{places.get(n, 0):6.3f}" for n in range(1, 5))
            + f"  {row['in:final']:6.3f} {row['champion']:6.3f}"
        )
    bee = future.team("BEE")
    print(f"\nBeeston champion: {future.estimate(bee.champion)}")
    top = future.given(bee.seed <= 2)
    print(
        f"  if it finishes first or second ({top.retained:.1%} of seasons): "
        f"{top.estimate(bee.champion)}"
    )

    lever = future.leverage(bee.champion, top=1)[0]
    print(
        f"\nThe game that moves Beeston's title chance most is {lever.fixture}, "
        f"{TEAMS[lever.away]} at {TEAMS[lever.home]}"
    )
    for branch in lever.branches:
        print(f"  {TEAMS[branch.winner]} win ({branch.chance:.1%}): {branch.then:.1%}")

    best = max(lever.branches, key=lambda branch: branch.then)
    other = held.scenario(force={lever.fixture: best.winner}).simulate(
        draws, seed=42, provider=provider
    )
    print(f"\nPut in as a {TEAMS[best.winner]} win, from the same random numbers")
    for team, change in future.compare(other).table().items():
        print(
            f"  {TEAMS[team]:10}{change.before:.3f} to {change.after:.3f}  "
            f"{change.delta:+.3f} (error {change.standard_error:.3f})"
        )

    draw = future.first_draw(bee.champion & (bee.seed == 4))
    path = future.path(draw)
    print(f"\nOne season in which Beeston come fourth and win it all\n{path}")
    print("  why they are fourth:")
    for step in path.standings.explain("BEE") or ["their record alone"]:
        print(f"    {step}")
    claim = held.certain("ANT", 2)
    print(f"\nCertain, with no chance in it: {claim}")
    print(f"\nsnapshot {held.id[:16]}  simulation {future.id[:16]}")
    for text in future.provenance()["assumptions"]:
        print(f"  assumes {text}")
    return {"snapshot": held.id, "simulation": future.id}


if __name__ == "__main__":
    main()
