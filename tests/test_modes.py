"""Live, What if and Cup: three ways to ask the same model."""

import numpy as np
import pytest

from statseye.adapt import fit
from statseye.adaptive import Chances
from statseye.doubt import Wider
from statseye.gui import answer, samples
from statseye.gui.desk import Desk
from statseye.gui.read import read
from statseye.midgame import chances, from_here
from statseye.skill import Forecast
from statseye.table import knock_out, play_out, seeded

ROWS = read(samples.csv_of("season").encode()).rows
TOLD = Wider(1.0, 0.0, 0.0, 0)


@pytest.fixture(scope="module")
def rest():
    return answer.rest(ROWS)


@pytest.fixture(scope="module")
def who():
    return answer.who(ROWS)


@pytest.fixture(scope="module")
def cup():
    return answer.cup(ROWS)


def told(**more):
    return Forecast(**dict(event="", mean=0.6, spread=1.8, close=1.7, doubt=0.4, level=0.55, parts={"home": 0.6}) | more)


def test_live_begins_as_the_forecast_and_ends_as_the_score():
    f = told()
    start = from_here(f, 0, 0)
    assert (start.home, start.draw, start.away) == pytest.approx((f.home, f.draw, f.away))
    for lead, came in ((1, "home"), (0, "draw"), (-2, "away")):
        assert getattr(from_here(f, lead, 1), came) == pytest.approx(1)
    ahead = [from_here(told(mean=0, parts={}), 1, x / 10).home for x in range(11)]
    assert ahead == sorted(ahead) and ahead[0] > f.home - 0.1
    now = from_here(f, 1, 0.5)
    assert sum(now.parts.values()) == pytest.approx(now.mean)
    for lead, played in ((float("nan"), 0.5), (0, -0.1), (0, 1.1)):
        with pytest.raises(ValueError):
            from_here(f, lead, played)


def test_goals_to_come_are_counted_one_by_one():
    f = told()
    assert chances(f, 0, 0) == pytest.approx((f.home, f.draw, f.away))
    for lead, came in ((1, 0), (0, 1), (-2, 2)):
        assert chances(f, lead, 1)[came] == pytest.approx(1)
    for lead in range(-3, 4):
        some = [chances(f, lead, x / 60) for x in range(61)]
        assert all(sum(p) == pytest.approx(1) and min(p) >= 0 for p in some)
        assert max(abs(a - b) for p, q in zip(some[:-1], some[1:], strict=True) for a, b in zip(p, q, strict=True)) < 0.15
    # With little left the likeliest is that nothing more happens, as with real goals.
    draw = told(mean=0, parts={})
    seen = np.random.default_rng(1).poisson(draw.close**2 * 0.1**0.9 / 2, (2, 200_000))
    assert chances(draw, 0, 0.9)[1] == pytest.approx(float((seen[0] == seen[1]).mean()), abs=0.005)
    wide = told(mean=3, spread=13.0, close=11.0, level=0, parts={})
    assert chances(wide, 7, 0.75)[0] < from_here(wide, 7, 0.75).home  # More room for a comeback.


def test_the_page_gets_live_chances_for_every_share_and_the_next_score(who):
    a, b = who.ranked()["pair"]
    game, live = who.game(a, b), who.live(a, b, False, 0)
    assert [len(x) for x in live["lines"]] == [live["steps"] + 1] * 3
    assert live["lines"][1][0] == pytest.approx([game["win"], game["level"] or 0, game["lose"]])
    worse, same, better = (x[30][0] for x in live["lines"])
    assert worse < same < better
    with pytest.raises(SystemExit):
        who.live(a, a, False, 0)


def test_chosen_results_count_for_the_points_and_for_the_strength(rest):
    before = rest.end("3-1-0")
    n, game = next((i, g) for i, g in enumerate(before["games"]))
    after = rest.end("3-1-0", f"{n}:1")
    old, new = ({t["name"]: t for t in e["teams"]} for e in (before, after))
    chance = answer.who(ROWS).coming()["games"][0]
    gain = new[game["home"]]["mean"] - old[game["home"]]["mean"]
    points = 3 - 3 * chance["win"] - (chance["level"] or 0)
    assert gain > points - 0.05  # And a little more, as it is then likelier to be a good side.
    assert new[game["away"]]["mean"] < old[game["away"]]["mean"]
    assert after["chosen"] == 1 and 0.3 < after["worth"] <= 1 and before["worth"] == 1
    for wrong in ("999:1", "0:2", "x", "-1:1", "0:1:1"):
        with pytest.raises(SystemExit):
            rest.end("3-1-0", wrong)


def test_chosen_seasons_are_those_of_the_ones_played_in_which_it_came_so():
    """Weighing agrees with picking such seasons out of very many."""
    past = answer.rest(ROWS)
    games = past.fixtures()[:3]
    common = dict(points=(3, 1, 0), wider=Wider(1.5, 0.1, 0.0, 3))
    one = play_out(past.past, games, past.found, times=60_000, chosen={games[0].event: -1}, **common)
    # The away side of the first game plays it only, so that its points tell how it ended.
    free = play_out(past.past, games, past.found, times=200_000, seed=5, **common)
    i = free.teams.index(next(iter(games[0].away)).removeprefix("team:"))
    assert free.left[free.teams[i]] == 1
    won = free.totals[:, i] == free.now[free.teams[i]] + 3
    assert 0.05 < won.mean() < 0.9
    assert one.totals.mean(0) == pytest.approx(free.totals[won].mean(0), abs=0.04)
    with pytest.raises(ValueError, match="no such game"):
        play_out(past.past, games, past.found, chosen={"x": 1})


def test_a_draw_keeps_the_best_apart():
    assert seeded("abcd") == ["a", "d", "b", "c"] and seeded("abc") == ["a", None, "b", "c"]
    assert seeded(range(8)) == [0, 7, 3, 4, 1, 6, 2, 5]
    for n in range(2, 33):
        draw = seeded(list(range(n)))
        assert sorted(x for x in draw if x is not None) == list(range(n))
        assert not any(a is None and b is None for a, b in zip(draw[::2], draw[1::2], strict=True))
    with pytest.raises(ValueError):
        seeded("aa")


def test_a_cup_of_two_is_one_game_on_neutral_ground(cup, who):
    a, b = who.ranked()["pair"]
    told = cup.played(f"{a}\n{b}")["chances"]
    game = who.game(a, b, neutral=True)
    assert told[a][0] == pytest.approx(game["win"] + (game["level"] or 0) / 2, abs=0.03)
    assert told[a][0] + told[b][0] == pytest.approx(1)


def test_a_cup_shares_out_every_round(cup):
    for sides in ("", "\n".join(cup.played("")["best"][:5])):
        t = cup.played(sides)
        rounds = np.array(list(t["chances"].values()))
        assert rounds.sum(0) == pytest.approx([2 ** (rounds.shape[1] - 1 - i) for i in range(rounds.shape[1])])
        assert (np.diff(rounds, axis=1) <= 0).all()
    assert rounds[0, 0] == 1  # The first seed has a bye among five.
    for wrong in ("Nobody\nElse", cup.played("")["best"][0]):
        with pytest.raises(SystemExit):
            cup.played(wrong)


def test_level_cup_games_are_shared_evenly():
    """With nothing between two sides and every game level, a lot decides."""
    past = answer.cup(ROWS)
    names = past.played("")["best"][:2]
    parts = {n: {f"team:{n}": 1.0} for n in names}

    def level(contest, told):
        from statseye.starter import moved
        return moved(told, Chances(0.001, 0.998, 0.001))

    won = knock_out(past.past, past.found, names, parts, wider=TOLD, settle=level)
    assert won[names[0]][0] == pytest.approx(0.5, abs=0.02)


def test_small_leagues_can_ask_for_all_of_it():
    rows = [dict(date=f"2026-01-0{i + 1}", home=h, away=a, home_score=x, away_score=y)
            for i, (h, a, x, y) in enumerate([("A", "B", 2, 0), ("C", "A", 1, 1), ("B", "C", 0, 1)])]  # fmt: skip
    assert fit and sum(x[-1] for x in answer.cup(rows).played("A\nB\nC")["chances"].values()) == pytest.approx(1)
    assert answer.who(rows).live("A", "B", True, 1)["lines"][1][60][0] == pytest.approx(1)


def test_the_desk_refuses_a_lead_that_is_none():
    desk = Desk()
    file = desk.sample("season")
    from time import sleep

    file.learn("who")
    while file.jobs["who"].state == "running":
        sleep(0.05)
    a, b = file.ask("sides", {})["pair"]
    assert file.ask("live", dict(home=a, away=b, lead="2"))["lead"] == 2
    from statseye.gui.read import Refused
    for wrong in ("x", "1.5", "12345", "--1"):
        with pytest.raises(Refused):
            file.ask("live", dict(home=a, away=b, lead=wrong))


def cup_rows(*extra):
    """A league that gives strengths and a cup of eight, of which the quarter-finals are set."""
    sides = ["Ash", "Beech", "Cedar", "Elm", "Fir", "Gorse", "Hazel", "Ivy"]
    rows = [dict(date=f"2026-{9 + n // 28:02}-{n % 28 + 1:02}", season="2026", competition="League", home=a, away=b,
                 home_score=(7 - i) // 2 + n % 2, away_score=(7 - j) // 2)
            for n, (i, a, j, b) in enumerate((i, a, j, b) for i, a in enumerate(sides) for j, b in enumerate(sides) if i != j)]  # fmt: skip
    # The cup had seasons before, without which nothing would be learned of it.
    rows += [dict(r, date=f"{year}{r['date'][4:]}", season=str(year), competition="Cup") for year in (2024, 2025) for r in rows[:56]]
    first = [(s, f"Out {s}", 3, 0) for s in sides]
    quarter = [("Ivy", "Ash"), ("Beech", "Cedar"), ("Elm", "Fir"), ("Gorse", "Hazel")]
    played = {(a, b): (x, y) for a, b, x, y in extra}
    rows += [dict(date="2026-12-01", season="2026", competition="Cup", home=a, away=b, home_score=x, away_score=y) for a, b, x, y in first]
    return rows + [dict(date="2027-02-02", season="2026", competition="Cup", home=a, away=b,
                        **dict(zip(("home_score", "away_score"), map(str, played.get((a, b), ("", ""))), strict=True))) for a, b in quarter]


def test_a_real_cup_goes_on_from_the_round_that_is_set():
    cup = answer.cup(cup_rows(), "Cup")
    told = cup.played("", real=True)
    assert told["real"] and told["draw"] == ["Ivy", "Ash", "Beech", "Cedar", "Elm", "Fir", "Gorse", "Hazel"]
    rounds = np.array(list(told["chances"].values()))
    assert rounds.sum(0) == pytest.approx([4, 2, 1]) and (np.diff(rounds, axis=1) <= 0).all()
    who = answer.who(cup_rows(), "Cup")
    game = who.game("Ivy", "Ash")
    assert told["chances"]["Ivy"][0] == pytest.approx(game["win"] + (game["level"] or 0) / 2, abs=0.04)
    assert not cup.played("")["real"] and not cup.played("Ash\nElm", real=True)["real"]


def test_a_side_that_is_through_waits_and_a_level_game_leaves_it_open():
    half = answer.cup(cup_rows(("Ivy", "Ash", 0, 2), ("Beech", "Cedar", 1, 0)), "Cup").played("", real=True)
    assert half["draw"] == ["Elm", "Fir", "Gorse", "Hazel", "Ash", None, "Beech", None]
    assert half["chances"]["Ash"][0] == 1 and "Ivy" not in half["chances"] and "Cedar" not in half["chances"]
    assert not answer.cup(cup_rows(("Ivy", "Ash", 1, 1)), "Cup").played("", real=True)["real"]


def test_the_better_side_gains_from_half_an_hour_more():
    cup, who = answer.cup(cup_rows(), "Cup"), answer.who(cup_rows(), "Cup")
    lot, more = (cup.played("Ash\nElm", extra=x)["chances"]["Ash"][0] for x in (False, True))
    game = who.game("Ash", "Elm", neutral=True)
    assert 0.5 < lot < more < 1
    assert more - lot < (game["level"] or 0) / 2 + 0.02  # Only level games are decided in another way.
    for real in (False, True):
        rounds = np.array(list(cup.played("", real=real, extra=True)["chances"].values()))
        assert rounds.sum(0) == pytest.approx([4, 2, 1])


def test_a_tie_to_come_tells_who_goes_through():
    who, cup = answer.who(cup_rows(), "Cup"), answer.cup(cup_rows(), "Cup").played("", real=True, extra=True)
    for g in who.coming()["games"]:
        assert g["win"] <= g["through_home"] <= g["win"] + (g["level"] or 0)
        assert g["through_home"] == pytest.approx(cup["chances"][g["home"]][0], abs=0.04)


def phase_rows(lost=()):
    """Thirty-six sides, of which the first are the best, with six days of eight played."""
    sides, rows = [f"Side {n:02}" for n in range(36)], []
    for day in range(8):
        # On each day every side meets the one so far along a ring, in turns at home.
        gap, seen = 2 * day + 1, set()
        for i in range(36):
            j = (i + gap) % 36
            if i % 2 == 0 and i not in seen:
                seen |= {i, j}
                home, away = (i, j) if day % 2 else (j, i)
                margin = (away - home) // 9
                score = ("", "") if day > 5 else (str(1 + max(0, margin)), str(1 + max(0, -margin)))
                rows.append(dict(date=f"2026-{9 + day // 2:02}-{10 + day % 2 * 10}", season="2026", home=sides[home], away=sides[away],
                                 home_score=score[0], away_score=score[1]))  # fmt: skip
    return [r for n, r in enumerate(rows) if n not in lost]


def test_a_european_cup_is_played_out_from_its_league_phase():
    cup = answer.cup(phase_rows())
    told = cup.played("", real=True)
    assert told["phase"] and not told["missing"] and len(cup.phase) == 36
    rounds = np.array(list(told["chances"].values()))
    assert rounds.shape == (36, 5) and rounds.sum(0) == pytest.approx([16, 8, 4, 2, 1])
    assert (np.diff(rounds, axis=1) <= 1e-9).all()
    assert told["chances"]["Side 00"][4] > told["chances"]["Side 20"][4] and told["chances"]["Side 35"][0] < 0.02
    assert not cup.played("Side 00\nSide 01", real=True).get("phase")


def test_one_lost_game_of_a_league_phase_is_still_played_and_two_are_too_many():
    one = answer.cup(phase_rows({0}))
    assert len(one.phase) == 37 and one.played("", real=True)["missing"]
    assert answer.cup(phase_rows({0, 1})).phase is None
    assert answer.cup(ROWS).phase is None


def tied_rows(until):
    """The same cup after its league phase. The better placed of each tie wins both games, up to the round ``until``,
    of which only the first games are played."""
    rows = [r | ({} if r["home_score"] else dict(home_score="1", away_score="1")) for r in phase_rows()]
    order, _ = answer._phase_table(rows, "")
    rounds = [[(15, 16), (14, 17), (8, 23), (9, 22), (12, 19), (13, 18), (10, 21), (11, 20)],
              [(0, 15), (1, 14), (6, 8), (7, 9), (2, 12), (3, 13), (4, 10), (5, 11)], [(0, 6), (1, 7), (2, 4), (3, 5)], [(0, 2), (1, 3)]]  # fmt: skip
    for n, ties in enumerate(rounds[: until + 1]):
        for x, y in ties:
            last = n == until
            rows.append(dict(date=f"2027-0{n + 2}-10", season="2026", home=order[y], away=order[x], home_score="0", away_score="2"))
            rows.append(dict(date=f"2027-0{n + 2}-20", season="2026", home=order[x], away=order[y],
                             home_score="" if last else "2", away_score="" if last else "0"))  # fmt: skip
    return rows, order


@pytest.mark.parametrize("stage", range(4))
def test_a_european_cup_goes_on_through_its_ties(stage):
    rows, order = tied_rows(stage)
    told = answer.cup(rows).played("", real=True)
    assert told["phase"] and told["tied"]
    rounds = np.array([told["chances"][t] for t in order])
    assert rounds.sum(0) == pytest.approx([16, 8, 4, 2, 1]) and (np.diff(rounds, axis=1) <= 1e-9).all()
    assert (rounds[24:] == 0).all()
    if stage:
        assert (rounds[:16, 0] == 1).all() and (rounds[:16 >> stage, stage - 1] == 1).all()
    # Two goals ahead after the first game, most go through.
    ahead = {0: range(8, 16), 1: range(8), 2: range(4), 3: range(2)}[stage]
    assert min(rounds[i, stage] for i in ahead) > 0.75


def test_ties_that_no_bracket_has_are_not_told():
    rows, order = tied_rows(0)
    rows[-2:] = [r | dict(home=order[0] if r["home"] == order[11] else r["home"], away=order[0] if r["away"] == order[11] else r["away"]) for r in rows[-2:]]
    assert answer.cup(rows).phase is None
