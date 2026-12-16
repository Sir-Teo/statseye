"""Seasons played out: against every outcome counted by hand, and the same however they are made."""

import os
from datetime import UTC, datetime, timedelta
from itertools import product
from math import comb, erf
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye.engine.future import Unsupported
from statseye.engine.season import (
    Bracket,
    Competition,
    Law,
    Listing,
    Margins,
    Matrix,
    Ranking,
    Result,
    Seed,
    Strengths,
    Team,
    Tie,
    Winner,
    freeze,
    knockout,
)
from statseye.engine.season.providers import Matchup
from statseye.engine.season.streams import normal, uniforms

D = datetime(2026, 11, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)
TEAMS = ("ANT", "BEE", "CAT", "DOG")
ROUND = [
    ("ANT", "BEE"),
    ("CAT", "DOG"),
    ("ANT", "CAT"),
    ("BEE", "DOG"),
    ("ANT", "DOG"),
    ("BEE", "CAT"),
]
FAIR = Matrix({(a, b): 0.5 for a in TEAMS for b in TEAMS if a != b}, neutral="average")
BEST_OF_SEVEN = "AABBABA"
Z = 4.5
"""Standard errors a sampled answer may be from the exact one. One answer in 150,000 is further."""


def toy(*, bracket=None, teams=TEAMS, **more):
    fields = dict(
        sport="basketball",
        key="toy",
        season="2027",
        version="toy.1",
        teams=tuple(Team(t) for t in teams),
        games=3,
        bracket=bracket,
        ranking=Ranking(two=("each_other", "margin"), many=("each_other", "margin")),
    )
    return Competition(**{**fields, **more})


def semis(hosts="A", final="N"):
    """First hosts fourth, second hosts third, and the winners meet."""
    s = lambda n: Seed("toy", n)  # noqa: E731
    return Bracket(
        (
            Tie("one", "semis", s(1), s(4), hosts=hosts, stage="late"),
            Tie("two", "semis", s(2), s(3), hosts=hosts, stage="late"),
            Tie(
                "final",
                "final",
                Winner("one"),
                Winner("two"),
                hosts=final,
                stage="late",
                first="a" if set(final) == {"N"} else "place",
            ),
        ),
        ("semis", "final"),
        "semis",
    )


def league(done=(), *, rules=None, cutoff=D, extra=(), order=None, **more):
    """The six games, the first few settled with the winners named."""
    listings = []
    for i, (home, away) in enumerate(ROUND):
        result = None
        if i < len(done):
            result = Result.score(101, 100) if done[i] == home else Result.score(100, 101)
        listings.append(
            Listing(
                source="made",
                id=f"g{i}",
                home=home,
                away=away,
                basis="synthetic",
                starts=D + (i + 1) * DAY,
                result=result,
            )
        )
    for i in order or ():
        listings.append(listings.pop(i))
    return freeze(rules or toy(**more), [*listings, *extra], cutoff)


def by_hand(chance, done=()):
    """Every way the six games can go, counted with nothing but a loop."""
    for winners in product(*([g] for g in done), *(ROUND[i] for i in range(len(done), 6))):
        share = 1.0
        for i, winner in enumerate(winners):
            if i >= len(done):
                p = chance[ROUND[i]]
                share *= p if winner == ROUND[i][0] else 1 - p
        yield winners, share


UNEVEN = {
    (a, b): round(0.35 + 0.1 * i - 0.06 * j, 2)
    for i, a in enumerate(TEAMS)
    for j, b in enumerate(TEAMS)
    if a != b
}


def near(estimate, p):
    """Within the sampling error allowed of the exact answer."""
    return abs(estimate.probability - p) <= Z * (p * (1 - p) / estimate.draws) ** 0.5 + 1e-12


def test_six_even_games_between_four_teams():
    future = league().simulate(exact=True, provider=FAIR)
    assert future.exact and future.rows == 64 and set(future._held["weight"]) == {1 / 64}
    wins = [future.team(t).wins for t in TEAMS]
    assert [w.mean() for w in wins] == [1.5] * 4
    total = wins[0] + wins[1] + wins[2] + wins[3]
    assert future.probability(total == 6) == 1
    for team, held in zip(TEAMS, wins, strict=True):
        assert future.probability(held == 3) == 1 / 8, team
        assert list(held.distribution().probabilities) == [1 / 8, 3 / 8, 3 / 8, 1 / 8]
        assert held.quantiles([0.05, 0.5, 0.95]) == [0, 1, 3]
    # Two teams cannot both be undefeated: they met.
    assert future.probability((wins[0] == 3) & (wins[1] == 3)) == 0


def test_a_place_a_tie_leaves_open_is_unknown_and_not_one_of_those_it_could_be():
    """Of 64 tables 8 have a ring of three below one team and 8 a ring of three above one.

    Nothing parts a ring here. Each team is in 12 of the 16, and first
    without doubt in the 8 in which it wins all three and in those of
    the rest where it wins the games that count.
    """
    season = league()
    exact, sampled = (
        season.simulate(exact=True, provider=FAIR),
        season.simulate(4000, provider=FAIR),
    )
    first = 0
    for winners, _ in by_hand(dict.fromkeys(ROUND, 0.5)):
        count = {t: winners.count(t) for t in TEAMS}
        level = [t for t in TEAMS if count[t] == count["ANT"] and t != "ANT"]
        if count["ANT"] == max(count.values()) and len(level) < 2:
            beat = not level or any(
                winners[i] == "ANT" for i, g in enumerate(ROUND) if set(g) == {"ANT", level[0]}
            )
            first += beat
    held = exact.estimate(exact.team("ANT").seed == 1)
    assert held.unresolved == 12 / 64 and held.low == first / 64
    assert held.probability == first / 52 and held.high == (first + 12) / 64
    near_ = sampled.estimate(sampled.team("ANT").seed == 1)
    assert near_.high - near_.low == pytest.approx(near_.unresolved) and near_.unresolved > 0.1
    assert near_.low < near_.probability < near_.high


def test_home_court_that_nothing_decides_leaves_the_season_open():
    """Two pairs play for a side each, and the first pair's A also meets C. The better record hosts."""
    teams = tuple(Team(t, groups={"side": s}) for t, s in zip("ABCD", "XXYY", strict=True))
    last = Tie("final", "final", Seed("X", 1), Seed("Y", 1), hosts="ABA", first="record")
    rules = Competition(
        "basketball",
        "pairs",
        "1",
        "1",
        teams,
        ranking=Ranking(level="side", two=("each_other",)),
        bracket=Bracket((last,), ("final",), "final"),
    )
    games = [("A", "B"), ("C", "D"), ("A", "C")]
    season = freeze(
        rules,
        [
            Listing(source="m", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
            for i, (a, b) in enumerate(games)
        ],
        D,
    )
    always = {(a, b): 0.75 for a in "ABCD" for b in "ABCD" if a != b}
    exact = season.simulate(exact=True, provider=Matrix(always))
    host, open_ = dict.fromkeys("ABCD", 0.0), 0.0
    for winners in product(*games):
        share = 1.0
        for (home, _), winner in zip(games, winners, strict=True):
            share *= 0.75 if winner == home else 0.25
        won, lost = {t: winners.count(t) for t in "ABCD"}, dict.fromkeys("ABCD", 0)
        for g, winner in zip(games, winners, strict=True):
            lost[(set(g) - {winner}).pop()] += 1
        x, y = winners[0], winners[1]
        rate = {t: won[t] / (won[t] + lost[t]) for t in (x, y)}
        if rate[x] != rate[y]:
            host[max(rate, key=rate.get)] += share
        elif {x, y} == {"A", "C"}:
            host[winners[2]] += share
        else:
            open_ += share
    assert 0 < open_ < 1 and exact.unresolved == pytest.approx(open_, abs=1e-12)
    held, ids = exact._held, "ABCD"
    for t in ids:
        first = np.where(held["second"][:, 0], held["b"][:, 0], held["a"][:, 0])
        mine = held["weight"][(first == ids.index(t)) & ~held["open"]].sum()
        assert mine == pytest.approx(host[t], abs=1e-12)


@pytest.mark.parametrize("done", [(), ("BEE", "CAT"), ("ANT", "CAT", "ANT", "DOG", "DOG")])
def test_uneven_chances_and_games_already_played(done):
    season = league(done)
    provider = Matrix(UNEVEN)
    exact = season.simulate(exact=True, provider=provider)
    sampled = season.simulate(40_000, seed=3, provider=provider)
    assert exact.rows == 2 ** (6 - len(done))
    for team in TEAMS:
        for n in range(4):
            p = sum(s for w, s in by_hand(UNEVEN, done) if w.count(team) == n)
            event = exact.team(team).wins == n
            assert exact.probability(event) == pytest.approx(p, abs=1e-12)
            assert near(sampled.estimate(event), p)
        place = exact.team(team).wins
        assert exact.mean(place).value == pytest.approx(
            sum(s * w.count(team) for w, s in by_hand(UNEVEN, done)), abs=1e-12
        )
    both = (exact.team("ANT").wins >= 2) & (exact.team("DOG").wins >= 2)
    p = sum(s for w, s in by_hand(UNEVEN, done) if w.count("ANT") >= 2 and w.count("DOG") >= 2)
    assert exact.probability(both) == pytest.approx(p, abs=1e-12)
    assert near(sampled.estimate(both), p)


def test_a_finished_table_has_one_future():
    season = league(("ANT", "CAT", "ANT", "DOG", "DOG", "BEE"))
    exact = season.simulate(exact=True, provider=FAIR)
    sampled = season.simulate(500, provider=FAIR)
    assert exact.rows == 1
    for future in (exact, sampled):
        for team, row in season.table().items():
            assert future.probability(future.team(team).wins == row.won) == 1
        assert future.team("DOG").seed_distribution() == {
            1 + (season.standings().seed("DOG") != 1): 1.0
        }
    assert season.remaining == () and sampled.path(3).games == ()


def title(chance, seeds):
    """Each team's chance of the title from a fixed order, by one loop over three games."""
    won = dict.fromkeys(TEAMS, 0.0)
    flat = lambda a, b: (chance[a, b] + 1 - chance[b, a]) / 2  # noqa: E731
    for one, two in product((0, 3), (1, 2)):
        first = chance[seeds[0], seeds[3]]
        second = chance[seeds[1], seeds[2]]
        p = (first if one == 0 else 1 - first) * (second if two == 1 else 1 - second)
        a, b = seeds[one], seeds[two]
        won[a] += p * flat(a, b)
        won[b] += p * (1 - flat(a, b))
    return won


def test_a_bracket_follows_from_the_table_of_its_own_season():
    """With uneven chances, against a loop that orders each of the 64 tables itself."""
    chance = {**UNEVEN}
    season = league(rules=toy(bracket=semis()))
    exact = season.simulate(exact=True, provider=Matrix(chance, neutral="average"))
    want, open_ = dict.fromkeys(TEAMS, 0.0), 0.0
    for winners, share in by_hand(chance):
        count = {t: winners.count(t) for t in TEAMS}
        beat = {(winners[i], (set(g) - {winners[i]}).pop()) for i, g in enumerate(ROUND)}
        groups = [[t for t in TEAMS if count[t] == n] for n in (3, 2, 1, 0)]
        if any(len(g) == 3 for g in groups):
            open_ += share  # a ring of three, which only a margin could part
            continue
        seeds = [
            t for g in groups for t in sorted(g, key=lambda t: -sum((t, o) in beat for o in g))
        ]
        for team, p in title(chance, seeds).items():
            want[team] += share * p
    assert exact.unresolved == pytest.approx(open_, abs=1e-12) and open_ > 0.1
    for team in TEAMS:
        held = exact.estimate(exact.team(team).champion)
        assert held.low == pytest.approx(want[team], abs=1e-12)
        assert held.probability == pytest.approx(want[team] / (1 - open_), abs=1e-12)
        assert held.high == pytest.approx(want[team] + open_, abs=1e-12)
    sampled = season.simulate(40_000, seed=11, provider=Matrix(chance, neutral="average"))
    for team in TEAMS:
        assert near(sampled.estimate(sampled.team(team).champion), want[team] / (1 - open_))
        assert sampled.estimate(sampled.team(team).champion).unresolved > 0.1
    # What does not depend on the order is known in every season.
    assert sampled.estimate(sampled.team("ANT").wins == 3).unresolved == 0


def test_a_fair_knockout_gives_each_of_four_a_quarter():
    rules = toy(bracket=knockout(TEAMS, hosts="N"), games=None, ranking=None)
    season = freeze(rules, [], D)
    exact = season.simulate(exact=True, provider=FAIR)
    assert exact.rows == 8
    assert [c.probability for c in exact.championship_odds().values()] == [0.25] * 4
    assert exact.matchup("ANT", "CAT", round="final").chance.probability == 0.25
    assert exact.matchup("ANT", "BEE", round="final").chance.probability == 0
    assert exact.matchup("ANT", "BEE").chance.probability == 1


def series(p_home, p_away, hosts):
    """The first side's chance of a series, by recursion on the score."""
    need = len(hosts) // 2 + 1

    def go(won, lost):
        if won == need or lost == need:
            return float(won == need), {won + lost: 1.0}
        p = p_home if hosts[won + lost] == "A" else p_away
        (x, i), (y, j) = go(won + 1, lost), go(won, lost + 1)
        lengths = {k: p * i.get(k, 0) + (1 - p) * j.get(k, 0) for k in i.keys() | j.keys()}
        return p * x + (1 - p) * y, lengths

    return go(0, 0)


@pytest.mark.parametrize("p_home, p_away", [(0.5, 0.5), (0.7, 0.45), (0.9, 0.2)])
def test_a_best_of_seven_stops_at_four(p_home, p_away):
    rules = Competition(
        "basketball",
        "duel",
        "1",
        "1",
        (Team("A"), Team("B")),
        bracket=knockout(["A", "B"], hosts=BEST_OF_SEVEN),
    )
    season = freeze(rules, [], D)
    provider = Matrix({("A", "B"): p_home, ("B", "A"): 1 - p_away})
    want, lengths = series(p_home, p_away, BEST_OF_SEVEN)
    exact = season.simulate(exact=True, provider=provider)
    assert exact.rows == 2 * sum(comb(g - 1, 3) for g in range(4, 8)) == 70
    assert exact.probability(exact.team("A").champion) == pytest.approx(want, abs=1e-12)
    assert exact.series_lengths("final") == pytest.approx(lengths, abs=1e-12)
    sampled = season.simulate(20_000, seed=5, provider=provider)
    assert near(sampled.estimate(sampled.team("A").champion), want)
    assert set(sampled.series_lengths("final")) == {4, 5, 6, 7}
    for draw in range(20):
        (held,) = sampled.path(draw).series
        winners = [g[2] for g in held.games]
        assert winners.count(held.winner) == 4 and winners[-1] == held.winner
        assert [g[0] for g in held.games] == [{"A": "A", "B": "B"}[h] for h in BEST_OF_SEVEN][
            : len(winners)
        ]


def columns(future):
    held = future._held
    return [
        held[k] for k in ("wins", "seed", "tied", "a", "b", "winner", "length", "outcome", "open")
    ]


def same(one, two, rows=None):
    return all(
        np.array_equal(x[:rows], y[:rows]) for x, y in zip(columns(one), columns(two), strict=True)
    )


PLAYED = Strengths(
    {"ANT": 4, "BEE": 1, "CAT": -1, "DOG": -4}, home=2, sd=12, error=dict.fromkeys(TEAMS, 3)
)


@pytest.mark.parametrize("provider", [Margins(Matrix(UNEVEN, neutral="average"), sd=12), PLAYED])
def test_the_same_draw_however_it_is_reached(provider):
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    whole = season.simulate(1000, seed=9, provider=provider)
    for how in (dict(batch=1), dict(batch=7), dict(batch=333, workers=4), dict(batch=999)):
        assert same(whole, season.simulate(1000, seed=9, provider=provider, **how)), how
    assert same(whole, season.simulate(130, seed=9, provider=provider), 130)
    grown = season.simulate(130, seed=9, provider=provider).extend(601).extend(1000)
    assert same(whole, grown) and grown.id == whole.id
    # The order teams and games are written down in is nothing.
    other = league(
        rules=toy(bracket=semis(final=BEST_OF_SEVEN), teams=TEAMS[::-1]), order=(3, 0, 1)
    )
    assert other.id == season.id
    assert same(whole, other.simulate(1000, seed=9, provider=provider))
    assert not same(whole, season.simulate(1000, seed=10, provider=provider))
    assert whole.id != season.simulate(1000, seed=10, provider=provider).id
    assert whole.id != season.simulate(999, seed=9, provider=provider).id


def test_in_every_season_the_bracket_holds_together():
    season = league(rules=toy(bracket=semis(hosts="ABA", final=BEST_OF_SEVEN)))
    future = season.simulate(3000, seed=2, provider=PLAYED)
    held = future._held
    clear = ~held["open"]
    assert clear.mean() > 0.95
    # One owner for each seed, and the four of them are the field.
    assert (np.sort(held["seed"][clear], axis=1) == [1, 2, 3, 4]).all()
    a, b, won = held["a"][clear], held["b"][clear], held["winner"][clear]
    assert (np.sort(np.concatenate([a[:, :2], b[:, :2]], axis=1), axis=1) == range(4)).all()
    # Whoever plays the final won a semi-final, and whoever wins it played it.
    assert (a[:, 2] == won[:, 0]).all() and (b[:, 2] == won[:, 1]).all()
    assert ((won[:, 2] == a[:, 2]) | (won[:, 2] == b[:, 2])).all()
    assert (held["wins"].sum(1) == 6).all()
    picture = future.playoff_picture()
    assert sum(r["semis"] for r in picture.values()) == pytest.approx(4)
    assert sum(r["final"] for r in picture.values()) == pytest.approx(2)
    assert sum(r["champion"] for r in picture.values()) == pytest.approx(1)
    grid = future.matchup_matrix("final")
    for team in TEAMS:
        assert sum(grid[team].values()) == pytest.approx(picture[team]["final"])
        assert sum(future.team(team).seed_distribution().values()) == pytest.approx(1)


@pytest.mark.parametrize("provider", [Margins(Matrix(UNEVEN, neutral="average"), sd=12), PLAYED])
def test_a_path_is_the_whole_of_one_season_and_goes_on_from_anywhere(provider):
    season = league(("BEE",), rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    future = season.simulate(200, seed=4, provider=provider)
    for draw in (0, 1, 57, 199):
        path = future.path(draw)
        wins = {t: int(future._held["wins"][draw, i]) for i, t in enumerate(TEAMS)}
        assert {t: r[0] for t, r in path.standings.records.items()} == wins
        assert path.standings.seed("ANT") in (None, future._held["seed"][draw, 0])
        assert len(path.games) == 5 and path.games[0][0].id == "g1"
        assert path.season.audit().ready and not path.season.remaining
        record = path.to_dict()
        assert record["champion"] == path.champion and all(g["simulated"] for g in record["games"])
        # From any point of it, the same provider and seed finish it the same way.
        for at in (1, 3, 5):
            rest = path.upto(at).simulate(draw + 1, seed=4, provider=provider)
            again = rest.path(draw)
            assert [(f.id, r.winner) for f, r in again.games] == [
                (f.id, r.winner) for f, r in path.games[at:]
            ]
            assert again.series == path.series
        assert path.upto(2).changes[-1]["change"] == "simulated" and path.upto(2).id != season.id
    with pytest.raises(IndexError):
        future.path(200)
    assert "champion:" in str(future.path(0))
    team = future.team("ANT")
    draw = future.first_draw(team.champion & (team.seed == 4))
    assert future.path(draw).champion == "ANT" and future.path(draw).standings.seed("ANT") == 4
    assert all("ANT" in s.tied for s in future.explain_seed("ANT", draw=draw))


DONE = ("ANT", "CAT", "ANT", "BEE", "ANT", "BEE")
"""ANT 3-0, BEE 2-1, CAT 1-2, DOG 0-3."""


def late(id, home, away, day, winner=None, **more):
    result = None if winner is None else Result(1 if winner == home else -1)
    return Listing(
        source="made",
        id=id,
        home=home,
        away=away,
        starts=D + day * DAY,
        stage="late",
        counts=False,
        basis="synthetic",
        result=result,
        **more,
    )


def test_rounds_already_played_are_kept():
    rules = toy(bracket=semis(hosts="ABA", final=BEST_OF_SEVEN))
    started = [
        late("s1", "ANT", "DOG", 8, "DOG"),
        late("s2", "DOG", "ANT", 9, "DOG"),
        late("s3", "BEE", "CAT", 8, "CAT"),
        late("s4", "CAT", "BEE", 9, "BEE"),
    ]
    season = league(DONE, rules=rules, extra=started)
    want = UNEVEN["BEE", "CAT"]
    exact = season.simulate(exact=True, provider=Matrix(UNEVEN))
    assert exact.probability(exact.team("DOG").reaches("final")) == 1
    assert exact.probability(exact.team("ANT").reaches("final")) == 0
    assert exact.probability(exact.team("BEE").reaches("final")) == pytest.approx(want)
    # Third in the table has the choice against fourth, and second against both.
    sampled = season.simulate(300, provider=Matrix(UNEVEN))
    for draw in range(5):
        one, _, final = sampled.path(draw).series
        assert [g[2] for g in one.games] == ["DOG", "DOG"]
        assert final.games[0][0] == ("BEE" if "BEE" in (final.a, final.b) else "CAT")
    # How many of a round's games had really been played, whoever was at home in them.
    path = season.simulate(5, provider=Matrix(UNEVEN)).path(0)
    for x in path.series:
        real = [f for f in started if {f.home, f.away} == {x.a, x.b}]
        assert x.observed == sum(f.result is not None for f in real) <= x.length
    assert {x.observed for x in path.series} >= {0, 2}
    assert [x["observed"] for x in path.to_dict()["series"]] == [x.observed for x in path.series]
    # Whoever was at home, the winner is the one who won.
    moved = [late("s1", "DOG", "ANT", 8, "DOG"), late("s2", "ANT", "DOG", 9, "DOG"), *started[2:]]
    held = league(DONE, rules=rules, extra=moved).simulate(exact=True, provider=Matrix(UNEVEN))
    assert held.probability(held.team("DOG").reaches("final")) == 1
    # A game the rules have no room for is not passed over.
    stray = league(DONE, rules=rules, extra=[late("s9", "ANT", "BEE", 8, "ANT"), *started[2:]])
    with pytest.raises(ValueError, match="s9 of late, between ANT and BEE, has no place"):
        stray.simulate(10, provider=Matrix(UNEVEN))
    third = league(DONE, rules=rules, extra=[*started, late("s5", "ANT", "DOG", 10, "ANT")])
    with pytest.raises(ValueError, match="s5 of late"):
        third.simulate(10, provider=Matrix(UNEVEN))
    early = league(DONE[:5], rules=rules, extra=started[:1])
    with pytest.raises(Unsupported, match="still has games to come"):
        early.simulate(10, provider=Matrix(UNEVEN))
    live = league(
        DONE, rules=rules, extra=[*started, late("s6", "BEE", "CAT", 10, status="started")]
    )
    with pytest.raises(Unsupported, match="s6 is under way"):
        live.simulate(10, provider=Matrix(UNEVEN))
    held = live.simulate(exact=True, provider=Matrix(UNEVEN), live={"s6": 0.9})
    assert held.probability(held.team("BEE").reaches("final")) == pytest.approx(0.9)


def test_what_is_unclear_is_refused_until_someone_says():
    going = Listing(
        source="made", id="g5", home="BEE", away="CAT", starts=D - DAY / 24, status="started"
    )
    games = [
        Listing(source="made", id=f"g{i}", home=a, away=b, starts=D + (i + 1) * DAY)
        for i, (a, b) in enumerate(ROUND)
    ]
    season = freeze(toy(), [*games[:5], going], D)
    with pytest.raises(Unsupported, match="under way: g5. Give each a chance"):
        season.simulate(10, provider=FAIR)
    future = season.simulate(exact=True, provider=FAIR, live={"g5": 0.9})
    assert future.team("BEE").wins.mean() == pytest.approx(1.9)
    assert future.id != season.simulate(exact=True, provider=FAIR, live={"g5": 0.8}).id
    assert "1 games under way end by the chances supplied" in future.provenance()["assumptions"]
    with pytest.raises(ValueError, match="g0 is not under way"):
        season.simulate(10, provider=FAIR, live={"g5": 0.9, "g0": 0.2})
    stale = Listing(source="made", id="g5", home="BEE", away="CAT", starts=D - DAY)
    season = freeze(toy(), [*games[:5], stale], D)
    with pytest.raises(Unsupported, match="unresolved: g5. Name them in play"):
        season.simulate(10, provider=FAIR)
    assert season.simulate(exact=True, provider=FAIR, play=["g5"]).rows == 64
    with pytest.raises(ValueError, match="play is for fixtures that are unresolved"):
        season.simulate(10, provider=FAIR, play=["g0"])
    short = freeze(toy(), games[:5], D)
    with pytest.raises(Unsupported, match="2 team-games are owed and not listed"):
        short.simulate(10, provider=FAIR)
    part = short.simulate(exact=True, provider=FAIR, partial=True)
    assert part.rows == 32 and any("left out" in a for a in part.provenance()["assumptions"])
    over = freeze(
        toy(),
        [*games, Listing(source="made", id="g6", home="ANT", away="BEE", starts=D + 9 * DAY)],
        D,
    )
    with pytest.raises(Unsupported, match="more games than they owe"):
        over.simulate(10, provider=FAIR, partial=True)
    off = freeze(
        toy(),
        [*games[:5], Listing(source="made", id="g5", home="BEE", away="CAT", status="postponed")],
        D,
    )
    future = off.simulate(exact=True, provider=FAIR)
    assert (
        future.rows == 64
        and "1 postponed games are played" in future.provenance()["assumptions"][2]
    )
    ids = {season.simulate(10, provider=FAIR, play=["g5"]).id, off.simulate(10, provider=FAIR).id}
    assert len(ids) == 2
    with pytest.raises(Unsupported, match="pass a provider"):
        off.simulate(10)
    with pytest.raises(Unsupported, match="no chance is supplied for BEE at ANT"):
        off.simulate(10, provider=Matrix({("BEE", "ANT"): 0.5}))
    with pytest.raises(Unsupported, match="on neither floor"):
        league(rules=toy(bracket=semis()), done=DONE).simulate(10, provider=Matrix(UNEVEN))
    for wrong in (dict(draws=0), dict(draws=10, batch=-1), dict(draws=10, workers=0)):
        with pytest.raises(ValueError):
            off.simulate(provider=FAIR, **wrong)


def test_an_answer_says_how_sure_its_sampling_is():
    future = league().simulate(2000, seed=1, provider=FAIR)
    never = future.estimate(future.team("ANT").wins == 4)
    assert never.probability == 0 and never.standard_error == 0 and 0 < never.interval[1] < 0.003
    held = future.estimate(future.team("ANT").wins == 3)
    low, high = held.interval
    assert low < 1 / 8 < high and held.successes == round(held.probability * 2000)
    assert held.standard_error == pytest.approx(
        (held.probability * (1 - held.probability) / 2000) ** 0.5
    )
    with pytest.raises(TypeError, match="ask about an event"):
        future.estimate(future.team("ANT").wins)
    with pytest.raises(Unsupported, match="no bracket is declared"):
        future.team("ANT").champion  # noqa: B018
    with pytest.raises(Unsupported, match="no margins"):
        future.team("ANT").margin.mean()
    mean = future.mean(future.team("ANT").wins)
    assert abs(mean.value - 1.5) < Z * mean.standard_error < 0.1


def test_numbers_are_addressed_and_not_drawn_in_turn():
    where = ("basketball", "toy", "2027")
    whole = uniforms(7, where, "g0", "outcome", 0, 100)
    for start, count in ((0, 1), (3, 10), (4, 4), (97, 3)):
        assert np.array_equal(
            uniforms(7, where, "g0", "outcome", start, count), whole[start : start + count]
        )
    others = [
        uniforms(8, where, "g0", "outcome", 0, 100),
        uniforms(7, where, "g1", "outcome", 0, 100),
        uniforms(7, where, "g0", "strength", 0, 100),
        uniforms(7, (*where[:2], "2026"), "g0", "outcome", 0, 100),
    ]
    assert not any(np.intersect1d(whole, other).size for other in others)
    # Pinned: a change to how a number follows from its address is a new sampler.
    assert whole[:3].tolist() == [0.4806351543649815, 0.24002894386766405, 0.4724089355666644]
    stats = pytest.importorskip("scipy.stats")
    u = np.concatenate([np.linspace(1e-12, 1 - 1e-12, 5001), [1e-300, 2.0**-53, 1 - 2.0**-53]])
    assert np.allclose(normal(u[:-3]), stats.norm.ppf(u[:-3]), rtol=1e-11, atol=1e-13)
    assert np.isfinite(normal(np.array([0.0, 1.0]))).all()


@settings(max_examples=80, deadline=None)
@given(p=st.floats(0.001, 0.999), q=st.floats(0.001, 0.999), sd=st.floats(1, 20))
def test_a_better_chance_only_ever_turns_a_loss_into_a_win(p, q, sd):
    low, high = sorted((p, q))
    u = np.linspace(0, 1, 2001, endpoint=False)
    plain = [Law.of(x) for x in (low, high)]
    wide = [
        Margins(Matrix({("a", "b"): x}), sd=sd).law(Matchup("a", "b", "s")) for x in (low, high)
    ]
    for one, two in (plain, wide):
        a, b = one.winner[one.pick(u)], two.winner[two.pick(u)]
        assert (b >= a).all()
    for x, law in zip((low, high), wide, strict=True):
        assert law.wins() == pytest.approx(x, abs=1e-12) and 0 not in law.margin
        assert (law.winner[law.pick(u)] == np.where(u >= 1 - x, 1, -1)).mean() > 0.999
        # The bare winner and the winner with a margin agree on who won.
        assert (np.diff(law.margin) > 0).all()


def test_a_law_says_every_way_a_game_can_end():
    three = Law.of((0.5, 0.3, 0.2))
    assert three.winner.tolist() == [-1, 0, 1] and three.wins() == 0.5
    assert np.bincount(three.pick(np.linspace(0, 1, 1000, endpoint=False))).tolist() == [
        200,
        300,
        500,
    ]
    sure = Law.of(1.0)
    assert (sure.winner[sure.pick(np.array([0.0, 0.999]))] == 1).all()
    assert Law.of(Result(1, 5, 3)).margin.tolist() == [2] and three.given(0).chance.tolist() == [1]
    with pytest.raises(Unsupported, match="gives no chance"):
        sure.given(-1)
    for wrong in (1.2, (0.5, 0.5), (0.5, 0.6, 0.1), (1.5, -0.5, 0.0)):
        with pytest.raises(ValueError):
            Law.of(wrong)
    with pytest.raises(ValueError, match="from the away side"):
        Law([1, -1], [0.5, 0.5])
    with pytest.raises(ValueError, match="disagree"):
        Law([-1, 1], [0.5, 0.5], margin=np.array([3, 4]))


def test_strengths_drawn_for_a_season_give_each_game_the_chance_of_the_rating_itself():
    """Over many seasons, the chance with both doubts in it. Within one, games hang together."""
    rating, error = {"A": 3.0, "B": 0.0}, {"A": 6.0, "B": 5.0}
    rules = Competition("basketball", "duel", "1", "1", (Team("A"), Team("B")), games=6)
    listings = [
        Listing(source="m", id=f"g{i}", home="A", away="B", starts=D + (i + 1) * DAY)
        for i in range(6)
    ]
    season = freeze(rules, listings, D)
    drawn = Strengths(rating, home=2, sd=12, error=error)
    want = drawn.chance(Matchup("A", "B", "regular"))
    # Five points ahead, with 12 of the game and 6 and 5 of the two doubts around it.
    assert want == pytest.approx(0.5 * (1 + erf(5 / (144 + 36 + 25) ** 0.5 / 2**0.5)), abs=1e-12)
    future = season.simulate(40_000, seed=6, provider=drawn)
    wins = [future.wins_fixture(f"g{i}", "A") for i in range(6)]
    assert all(near(future.estimate(w), want) for w in wins)
    together = future.probability(wins[0] & wins[1]) - want**2
    assert together > 0.02
    fixed = season.simulate(40_000, seed=6, provider=Strengths(rating, home=2, sd=12))
    p = Strengths(rating, home=2, sd=12).chance(Matchup("A", "B", "regular"))
    alone = fixed.probability(wins[0] & wins[1]) - p**2
    assert abs(alone) < Z * 0.5 / 200
    with pytest.raises(Unsupported, match="cannot be listed in full"):
        season.simulate(exact=True, provider=drawn)
    # No doubt at all is the same as none stated.
    none = season.simulate(
        500, seed=6, provider=Strengths(rating, home=2, sd=12, error=dict.fromkeys(rating, 0))
    )
    held = season.simulate(500, seed=6, provider=Strengths(rating, home=2, sd=12))
    assert np.array_equal(none._held["outcome"], held._held["outcome"])
    assert np.array_equal(none._held["margin"], held._held["margin"])


def test_the_rating_filter_is_read_off_and_not_fitted():
    """Each game keeps the chance ``statseye.strength`` gives it, results up to the cutoff only."""
    from statseye import Scope
    from statseye.online import Key, Question
    from statseye.strength import Rules, Strength

    season = league(("ANT", "CAT", "ANT"))
    held = Strengths.learned(season, scale=13, home=2)
    assert "3 results" in held.note and len(set(held.rating.values())) == 3
    from statseye.online import Forecast, Resolution

    model = Strength(Rules(13, 2))
    scope = Scope("basketball", "toy", "2027")

    def ask(f):
        inputs = {"participants": [f.home, f.away], "neutral": False}
        return Question(Key(scope, f.id, "x"), f.starts, ("away", "home"), inputs)

    for f in season.settled:
        won = "home" if f.result.winner > 0 else "away"
        model.learn(
            Forecast(ask(f), {}, 0, "", ""),
            Resolution(ask(f).key, f.starts, won, 1, {"margin": f.result.margin}),
        )
    for f in season.remaining:
        assert held.chance(Matchup(f.home, f.away, "regular")) == pytest.approx(
            model.predict(ask(f))["filter"][1], abs=1e-12
        )
    after = Strengths.learned(league(("ANT", "CAT", "ANT", "DOG")), scale=13, home=2)
    assert after.id != held.id
    again = Strengths.learned(season, scale=13, home=2, before=[season])
    assert again.error["ANT"] < held.error["ANT"]


def test_providers_refuse_what_they_do_not_know():
    with pytest.raises(Unsupported, match="no strength is given for EEL"):
        PLAYED.chance(Matchup("ANT", "EEL", "regular"))
    with pytest.raises(Unsupported, match="does not say what a game is without jo"):
        FAIR.law(Matchup("ANT", "BEE", "regular", missing={"ANT": ("jo",)}))
    level = Matrix({("ANT", "BEE"): (0.4, 0.3, 0.3)})
    with pytest.raises(Unsupported, match="who goes through"):
        level.law(Matchup("ANT", "BEE", "cup"))
    cup = Matrix({("ANT", "BEE"): (0.4, 0.3, 0.3)}, decided={("ANT", "BEE"): 0.55})
    assert cup.law(Matchup("ANT", "BEE", "cup")).wins() == 0.55
    assert cup.law(Matchup("ANT", "BEE", "regular", level=True)).wins() == 0.4
    with pytest.raises(Unsupported, match="no room for a draw"):
        Margins(level, sd=3).law(Matchup("ANT", "BEE", "cup", level=True))
    drawish = {pair: (0.4, 0.2, 0.4) for pair in UNEVEN}
    with pytest.raises(ValueError, match="g0 cannot end level"):
        league().simulate(5, provider=Matrix(drawish, decided=drawish))
    for wrong in (
        dict(sd=0),
        dict(home=float("nan")),
        dict(error={"ANT": 1}),
        dict(error=dict.fromkeys(TEAMS, -1)),
    ):
        with pytest.raises(ValueError):
            Strengths(dict.fromkeys(TEAMS, 0.0), **{"home": 1, "sd": 2, **wrong})
    with pytest.raises(ValueError, match='"average"'):
        Matrix({}, neutral="half")
    assert Matrix({}, default=0.6).law(Matchup("x", "y", "s")).wins() == 0.6


DATA = Path(os.environ.get("STATSEYE_DATA", ".data")) / "nba"


@pytest.mark.skipif(not (DATA / "schedule-2026.parquet").exists(), reason="local NBA archive")
def test_a_real_postseason_goes_on_from_where_it_stood():
    """With the regular season over, the play-in and the rounds played so far are kept."""
    from statseye.engine.season.nba import PLAYOFFS, archive

    over = archive(DATA, 2026)
    final = over.after(PLAYOFFS)[-1]
    champion = over.competition.team(final.home if final.result.winner > 0 else final.away)
    provider = Strengths.learned(
        archive(DATA, 2026, as_of="2026-04-14T12:00:00Z"), scale=13, home=2
    )
    done = over.simulate(50, provider=provider)
    assert done.probability(done.team(champion.id).champion) == 1 and done.unresolved == 0
    # As of each day of it, every game played has a place in the bracket the rules make.
    for day in ("2026-04-18", "2026-04-28", "2026-05-12", "2026-05-27", "2026-06-07"):
        season = archive(DATA, 2026, as_of=f"{day}T16:00:00Z")
        future = season.simulate(400, provider=provider)
        assert future.probability(future.team(champion.id).champion) > 0
        out = [t for t, p in future.playoff_picture().items() if p["champion"] == 0]
        assert champion.id not in out
