"""What looks wrong in past games is told, and nothing is changed until it is asked for."""

import random
from dataclasses import replace

from statseye.adapt import Played
from statseye.check import doubts, rename
from statseye.skill import Contest

DAY = 86400.0
CLUBS = ["Colo-Colo", "Atlético Mineiro", "Atlético Nacional", "Bahia", "Cerro Porteño", "River Plate", "Peñarol", "Santos"]


def season(year, clubs, margin=1.0):
    """Rounds in which every club plays on the same day."""
    out, some = [], list(clubs)
    for r in range(len(some) - 1):
        for i in range(len(some) // 2):
            at = (year * 365 + r * 7) * DAY
            a, b = some[i], some[-1 - i]
            out.append(Played(Contest(f"{year}-{r}-{i}", at, str(year), {"team:" + a: 1.0}, {"team:" + b: 1.0}), margin, at + DAY))
        some = [some[0], some[-1], *some[1:-1]]
    return out


def test_a_club_spelled_otherwise_the_next_season_is_told_and_joined():
    later = {"Colo-Colo": "CSD Colo Colo", "Peñarol": "Penarol", "Santos": "Santos FC"}
    past = season(1, CLUBS) + season(2, [later.get(c, c) for c in CLUBS])
    said = doubts(past)
    assert {frozenset(d.about) for d in said} == {frozenset(("team:" + a, "team:" + b)) for a, b in later.items()}
    assert all(d.what == "name" for d in said)
    joined = rename(past, {d.about[1]: d.about[0] for d in said})
    assert len({p for g in joined for p in (*g.contest.home, *g.contest.away)}) == len(CLUBS)
    assert not doubts(joined)
    assert [g.margin for g in joined] == [g.margin for g in past]


def test_lines_that_are_the_wrong_way_round_are_told():
    past = season(1, CLUBS) + season(2, CLUBS)
    right = [g._replace(line=0.5) for g in past]
    assert not doubts(past) and not doubts(right)
    said, = doubts([g._replace(line=-0.5) for g in past])
    assert said.what == "line" and "0 of 56" in said.why


def test_sides_that_met_or_played_on_one_day_are_two():
    alike = ["Michigan", "Michigan St.", "Miami (FL)", "Miami (OH)", "Concordia (WI)", "Concordia (MN)", "Union", "Union City"]
    assert not doubts(season(1, alike) + season(2, alike))


def test_the_second_side_of_a_club_and_sides_known_by_number_are_let_be():
    past = season(1, CLUBS) + season(2, [c + " II" for c in CLUBS]) + season(3, [c + " U21" for c in CLUBS])
    # They are three groups that never met, and no names that may be one.
    assert [d.what for d in doubts(past)] == ["apart", "apart"]
    numbers = season(1, ["111946", "111926", "2737", "273"]) + season(2, ["111947", "111927", "2736", "274"])
    assert [d.what for d in doubts(numbers)] == ["apart"]


def test_names_said_to_be_one_can_all_be_one():
    others = [*CLUBS, "Ajax", "Benfica", "Celtic", "Dundee", "Everton", "Genoa", "Heerenveen", "Lazio", "Monaco", "Nantes", "Oviedo", "Porto"]
    past = season(1, [*others, "Parma", "Verona"]) + season(2, [*others, "Parma AC", "Parma FC"])
    said = [d for d in doubts(past) if any("Parma" in p for p in d.about)]
    assert len(said) == 1  # The two of the second season met, so only one can be the first.


def test_a_margin_that_cannot_be_true_is_told():
    past = season(1, CLUBS)
    past[3] = past[3]._replace(margin=-11108.0)
    (d,) = doubts(past)
    assert (d.what, d.about, d.size) == ("margin", (past[3].contest.event,), 11108.0)
    assert not doubts([]) and not doubts([g._replace(margin=0.0) for g in season(1, CLUBS)])


def test_the_order_of_games_does_not_matter_and_names_go_in_circles_safely():
    past = season(1, CLUBS[:4]) + season(2, ["CSD Colo-Colo", *CLUBS[1:4]])
    said = doubts(past)
    for seed in range(5):
        assert doubts(random.Random(seed).sample(past, len(past))) == said
    assert rename(past, {"team:Bahia": "team:Santos", "team:Santos": "team:Bahia"})


def test_two_numbers_that_contradict_each_other_in_a_few_games_are_told():
    rng, past = random.Random(2), []
    for g in [g for year in range(1, 9) for g in season(year, CLUBS)]:
        x = rng.gauss(0, 1)
        past.append(g._replace(contest=replace(g.contest, factors={"rank": x, "points": 3 * x + rng.gauss(0, 0.2)})))
    assert not doubts(past)
    wrong = {g.contest.event for g in past[::40]}
    said, = doubts([g._replace(contest=replace(g.contest, factors={"rank": 2.0, "points": -5.0})) if g.contest.event in wrong else g for g in past])
    assert said.what == "fact" and set(said.about) == wrong and "points and rank" in said.why


def test_an_event_whose_games_all_carry_its_first_day_is_told():
    past = season(1, CLUBS) + season(2, CLUBS)
    first = [g._replace(contest=replace(g.contest, at=int(g.contest.season) * 365 * DAY)) for g in past]
    said, = doubts(first)
    assert said.what == "time" and "100%" in said.why


def test_groups_that_never_met_are_told():
    one, two = ([f"{x}{i}" for i in range(5)] for x in ("Aa", "Zz"))
    some = [
        Played(Contest(f"{n}-{i}{j}", (n * 40 + i * 5 + j) * 86400.0, "1", {f"team:{names[i]}": 1.0}, {f"team:{names[j]}": 1.0}), 1.0 + i, (n * 40 + i * 5 + j) * 86400.0 + 9)
        for n, names in enumerate((one, two)) for i in range(5) for j in range(5) if i != j
    ]
    (told,) = [d for d in doubts(some) if d.what == "apart"]
    assert told.about == ("team:Aa0", "team:Zz0") and told.size == 0.5 and "5 sides" in told.why
    bridge = Played(Contest("b", 9e6, "1", {"team:Aa1": 1.0}, {"team:Zz3": 1.0}), 1.0, 9e6 + 9)
    assert not [d for d in doubts([*some, bridge]) if d.what == "apart"]
    assert not [d for d in doubts([]) if d.what == "apart"]
