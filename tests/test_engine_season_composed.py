"""Questions made of other questions: each part read from one set of simulated seasons, with how
many of them the answer rests on, checked against the seasons themselves."""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import product
from math import prod, sqrt

import numpy as np
import pytest

pytest.importorskip("numpy")

from test_engine_season_current import DRAWS, _opener, _watch, night
from test_engine_season_edition import _script, relied
from test_engine_season_simulation import UNEVEN, league, semis, toy
from test_engine_season_watched import noon

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import nba, published, synthetic
from statseye.engine.season.application import Application
from statseye.engine.season.ask import (
    Between,
    Call,
    Joined,
    Mistake,
    Name,
    Not,
    Number,
    Question,
    World,
    _shown,
    ask,
    demo,
    read,
)
from statseye.engine.season.centre import ask as centre
from statseye.engine.season.places import invented
from statseye.engine.season.providers import Matrix
from statseye.engine.season.published import latest, seasons
from statseye.engine.season.server import respond
from statseye.engine.season.workspace import Scenario

__all__ = ["night", "noon"]  # Used by name, as fixtures.

A, B, C, D = synthetic.four().competition.ids  # alder-bay, brinmouth, corran, dunmere
GAMES = {f.id: f for f in demo(draws=1).future.season.remaining}


@pytest.fixture(scope="module")
def world():
    return demo(draws=3000, seed=5)


@pytest.fixture(scope="module")
def every():
    """A small season, every way it can go."""
    return World(
        future=league(rules=toy(bracket=semis())).simulate(
            provider=Matrix(UNEVEN, neutral="average"), exact=True
        )
    )


def won(future, game, team):
    """Whether a team won a game, season by season, straight from what was drawn."""
    f, held = GAMES[game], future._held["outcome"]
    k = sorted(GAMES).index(game)
    home = ((held[:, k // 8] >> (7 - k % 8)) & 1) == 1
    return home if team == f.home else ~home


def champion(future, team):
    return future._held["winner"][:, -1] == future.plan.at[team]


def settled(future):
    """The seasons whose champion is known: a tie no rule settles leaves one open, and a chance
    of the championship is of the others."""
    return ~future._held["open"]


def row(world, question):
    (one,) = ask(world, question).rows
    return one


# Its next games.


def test_its_next_games_are_its_own_next_of_the_table_and_counted_alone(world):
    f = world.future
    for team in (A, B, C, D):
        mine = [g.id for g in sorted(GAMES.values(), key=lambda g: (g.starts, g.id))
                if team in g.sides]  # fmt: skip
        for n in (1, 3, 6):
            wins = sum(won(f, g, team).astype(int) for g in mine[:n])
            told = row(world, f"average of wins({team}, next({n}))")
            assert told["value"] == pytest.approx(wins.mean(), abs=1e-12)
            assert told["error"] == pytest.approx(wins.std() / sqrt(len(wins)), abs=1e-12)
            (read_,) = told["reads"]
            assert [g["game"] for g in read_["games"]] == mine[:n]
            assert read_["says"] == f"wins({team}, next({n}))"
            lost = row(world, f"chance of losses({team}, next({n})) = {n}")["value"]
            assert lost == pytest.approx((wins == 0).mean(), abs=1e-12)
        # With those it has already, the next six are the season.
        now = f.season.table()[team].won
        assert row(world, f"average of wins({team}, next(6))")["value"] + now == pytest.approx(
            row(world, f"average of wins({team})")["value"])  # fmt: skip


def test_points_and_draws_over_the_next_games_are_by_the_table_s_own_worth(tmp_path):
    app = Application(invented(tmp_path, ("soccer",)), patience=None)
    f = app.world(app.select({"draws": 500})).future
    id = f.season.remaining[0].home
    team, worth = f.team(id), f.competition.points
    wins, draws, losses, points = (
        getattr(team, f"{what}_next")(2).values(f.columns)
        for what in ("wins", "draws", "losses", "points"))  # fmt: skip
    assert (wins + draws + losses == 2).all() and draws.any()
    assert (points == wins * worth[0] + draws * worth[1] + losses * worth[2]).all()
    told = row(World(future=f), f"average of points({json.dumps(id)}, next(2))")
    assert told["value"] == pytest.approx(points.mean())
    with pytest.raises(Mistake, match="not ordered by points"):
        ask(demo(draws=20), "average of points(corran, next(2))")


def test_what_its_next_games_are_is_refused_where_it_is_not_known(world):
    with pytest.raises(Mistake, match="Corran has 6 games of the table left, not 7"):
        ask(world, "average of wins(corran, next(7))")
    with pytest.raises(Mistake, match=r"or next\(3\) for the next three games"):
        ask(world, "average of wins(corran, next(1.5))")
    with pytest.raises(Mistake, match="a time is a day"):
        ask(world, "average of wins(corran, last(3))")
    season = world.future.season
    fixtures = tuple(replace(f, starts=None) if f.id == "game-12-2" else f for f in season.fixtures)
    season = replace(season, fixtures=fixtures)
    future = season.simulate(50, seed=1, provider=world.future.provider)
    with pytest.raises(Mistake, match="game-12-2 has no start time, so which games of Corran"):
        ask(World(future=future), "average of wins(corran, next(2))")
    assert ask(World(future=future), "average of wins(brinmouth, next(2))").value > 0


def test_a_team_without_such_a_game_is_said_to_have_none_beside_those_with(world):
    """One game is called off, so two teams have five left."""
    after = World(future=world.changed(Scenario(cancel=("game-07-2",))))
    rows = ask(after, "average of wins(team, next(6)) for each team").rows
    told = {r["team"]: r for r in rows}
    assert told[B]["value"] is told[C]["value"] is None
    assert told[B]["why"] == "Brinmouth has 5 games of the table left, not 6"
    assert told[A]["value"] > 0 and told[A]["reads"][0]["says"] == f"wins({A}, next(6))"
    with pytest.raises(Mistake, match="5 games of the table left, not 6|6 games of the table"):
        ask(after, "average of wins(team, next(7)) for each team")


def test_a_game_is_named_by_its_two_teams_by_next_or_by_its_day(world):
    f = world.future
    both = [g for g in sorted(GAMES.values(), key=lambda g: g.starts) if set(g.sides) == {C, D}]
    assert [g.id for g in both] == ["game-09-2", "game-12-2"]
    for text, game, left in (
        (f"beats({C}, {D})", "game-09-2", 2),
        (f"beats({C}, next)", "game-07-2", None),
        (f"beats({C}, {D}, 2026-11-13)", "game-12-2", 2),
        (f"beats({C}, Dunmere)", "game-09-2", 2),
    ):
        told = row(world, f"chance of {text}")
        assert told["value"] == pytest.approx(won(f, game, C).mean(), abs=1e-12)
        (read_,) = told["reads"]
        assert ([g["game"] for g in read_["games"]], read_["left"]) == ([game], left)
        lost = row(world, f"chance of {text.replace('beats', 'loses')}")
        assert lost["value"] == pytest.approx(1 - told["value"], abs=1e-12)
    text = str(ask(world, f"chance of beats({C}, {D})"))
    assert f"beats({C}, {D}): Corran at Dunmere (game-09-2)" in text
    for text, why in (
        (f"beats({C}, {D}, 2026-11-14)", "have no game still to come on 2026-11-14"),
        (f"beats({C}, {D}, soon)", "'soon' is not a day"),
        (f"beats({C}, {C})", "a team does not play itself"),
        (f"beats({C}, nobody)", "no game still to come, or team is called 'nobody'"),
        (f"beats({C}, game-07-1)", "does not play in game-07-1"),
        (f"beats({C}, game-07-2, 2026-11-02)", "no game still to come, or team is called"),
    ):
        with pytest.raises(Mistake, match=why):
            ask(world, f"chance of {text}")


def test_a_day_is_the_competition_s_own(world):
    """Eight in the evening of the 7th there is the 8th already by the clock of the records."""
    season = world.future.season
    season = replace(season, competition=replace(season.competition, zone="America/New_York"))
    late = instant("2026-11-08T01:00:00Z")
    fixtures = tuple(replace(f, starts=late) if f.id == "game-09-2" else f for f in season.fixtures)
    future = replace(season, fixtures=fixtures).simulate(
        200, seed=1, provider=world.future.provider
    )
    asked = World(future=future)
    (read_,) = row(asked, f"chance of beats({C}, {D}, 2026-11-07)")["reads"]
    assert read_["games"][0]["game"] == "game-09-2"
    with pytest.raises(Mistake, match="no game still to come on 2026-11-08"):
        ask(asked, f"chance of beats({C}, {D}, 2026-11-08)")


def test_teams_known_by_bare_numbers_are_shown_by_name():
    rules = nba.nba(2027)
    one, two = rules.teams[0], rules.teams[1]
    assert one.id.isdigit() and one.name != one.id

    def asked(a, b):
        # Such an ID reads as a number, so a question by ID is only ever made, never typed.
        wins = Call("wins", (Name(a), Call("next", (Number(3.0),))))
        both = Joined("and", Not(Call("champion", (Name(a),))),
                      Between(wins, Number(1.0), Number(2.0)))  # fmt: skip
        return Question("chance", both, given=Call("beats", (Name(b), Name("next"))))

    assert _shown(asked(one.id, two.id), rules) == asked(one.name, two.name)
    assert read(str(asked(one.name, two.name))) == asked(one.name, two.name)
    # A number that is no team stays as it is.
    assert str(_shown(read("chance of wins(BOS) >= 50"), rules)) == "chance of wins(BOS) >= 50"


def test_one_question_asked_either_way_has_one_id(world):
    same = lambda *texts: len({ask(world, t).question.id for t in texts}) == 1  # noqa: E731
    assert same(f"chance of first({C})", f"chance of seed({C}) = 1", f"P(1 = seed({C}))")
    assert same(f"chance of loses({C}, game-07-2)", f"chance of beats({B}, game-07-2)")
    assert same(f"chance of champion({C}) given first({C})", f"P(champion({C}) | first({C}))",
                "P(Corran wins the title | Corran finishes first)")  # fmt: skip
    assert same(f"average of wins({C}) given first({C})", f"E(wins({C}) | first({C}))")
    for text in (f"stakes of champion({C}) given beats({C}, next) if game-08-1 = corran top 2",
                 f"path to champion({C}) at 60% if cancel(game-08-1)",
                 f"chance of beats({C}, {D}, 2026-11-13) or wins({C}, next(3)) >= 2"):  # fmt: skip
        q = read(text)
        assert read(str(q)) == q and type(q).from_dict(json.loads(json.dumps(q.to_dict()))) == q


# Joint and conditional, from one set of seasons.


def test_a_joint_chance_is_counted_in_the_same_seasons_and_not_multiplied(world):
    """Each part is as it is asked alone, of every season that answers it, and the two together
    of those that answer both."""
    f = world.future
    known, n = settled(f), world.future.draws
    assert 0 < (~known).sum() < 100
    wins, beat = champion(f, C) & known, won(f, "game-09-2", C)
    m, one, two = known.sum(), wins.sum() / known.sum(), beat.mean()
    pulls = np.where(known, wins - one, 0) / m, (beat - two) / n
    for op, joined in (("and", wins & beat), ("or", (wins | beat) & known)):
        told = row(world, f"chance of champion({C}) {op} beats({C}, {D})")
        both = joined.sum() / m
        assert told["value"] == pytest.approx(both, abs=1e-12)
        j = told["joint"]
        assert [p["says"] for p in j["parts"]] == [f"champion({C})", f"beats({C}, {D})"]
        assert [p["chance"] for p in j["parts"]] == pytest.approx([one, two], abs=1e-12)
        for p in j["parts"]:
            alone = row(world, f"chance of {p['says']}")
            assert (p["chance"], p["error"]) == (alone["value"], alone["error"])
        apart = one * two if op == "and" else 1 - (1 - one) * (1 - two)
        assert j["apart"] == pytest.approx(apart, abs=1e-12)
        assert j["by"] == pytest.approx(both - apart, abs=1e-12)
        # The error, from what each season adds to how far together is from apart.
        a, b = (two, one) if op == "and" else (1 - two, 1 - one)
        pull = np.where(known, joined - both, 0) / m - a * pulls[0] - b * pulls[1]
        assert j["error"] == pytest.approx(sqrt((pull**2).sum()), abs=1e-12)


def test_what_goes_together_is_told_from_what_may_not(world):
    joint = lambda text: row(world, f"chance of {text}")["joint"]  # noqa: E731
    near = joint(f"first({C}) and wins({C}, next(3)) = 3")
    assert near["clear"] and near["by"] > 0.01
    never = joint(f"champion({C}) and champion({D})")
    assert never["clear"] and never["by"] == -never["apart"] < 0
    # Two games of four different teams, with no more in common than the seasons drawn.
    far = joint(f"beats({A}, next) and beats({C}, next)")
    assert not far["clear"] and abs(far["by"]) < 3 * far["error"]
    text = str(ask(world, f"P(first({C}) and wins({C}, next(3)) = 3)"))
    assert f"were they unrelated {near['apart']:.4f}, so together {near['by']:+.4f}" in text
    assert "not clear" not in text
    assert "not clear" in str(ask(world, f"P(beats({A}, next) and beats({C}, next))"))
    text = str(ask(world, f"P(beats({A}, next) | beats({C}, next))"))
    r = row(world, f"P(beats({A}, next) | beats({C}, next))")["without"]
    assert (
        f"without it {r['value']:.4f}, so it moves {r['by']:+.4f} (error {r['error']:.4f}), "
        in text
    )


def test_the_parts_are_all_that_the_outermost_word_joins(world):
    text = f"chance of beats({C}, next) and (beats({A}, next) or champion({A})) and not first({D})"
    j = row(world, text)["joint"]
    assert [p["says"] for p in j["parts"]] == [
        f"beats({C}, next)",
        f"beats({A}, next) or champion({A})",
        f"not (seed({D}) = 1)",
    ]
    assert j["apart"] == pytest.approx(prod(p["chance"] for p in j["parts"]))
    for text in (f"chance of champion({C})", f"chance of not (champion({C}) and champion({D}))",
                 f"average of wins({C})"):  # fmt: skip
        assert "joint" not in row(world, text)


def test_given_something_each_part_is_of_the_seasons_that_have_it(world):
    given = f"losses({C}, next(2)) = 2"
    told = row(world, f"P(first({A}) and beats({C}, {D}) | {given})")
    for p in told["joint"]["parts"]:
        alone = row(world, f"P({p['says']} | {given})")
        assert (p["chance"], p["error"]) == (alone["value"], alone["error"])
        assert p["chance"] != row(world, f"P({p['says']})")["value"]


def test_the_error_of_a_joint_s_distance_is_what_it_varies_by():
    """Over many seasons drawn anew, the distance scatters as its error says, so that its word
    ``clear`` can be gone by."""
    season, provider = synthetic.four(), synthetic.four().provider
    told = [row(World(future=season.simulate(400, seed=s, provider=provider)),
                f"chance of champion({C}) and wins({C}, next(3)) >= 2")["joint"]
            for s in range(60)]  # fmt: skip
    spread = np.std([j["by"] for j in told], ddof=1)
    assert spread == pytest.approx(np.mean([j["error"] for j in told]), rel=0.3)


def test_a_conditional_chance_says_how_many_seasons_have_what_is_given(world):
    f = world.future
    lost = ~won(f, "game-07-2", C) & ~won(f, "game-08-1", C) & ~won(f, "game-09-2", C)
    known, wins = settled(f), champion(f, C)
    told = ask(world, f"P(champion({C}) | losses({C}, next(3)) = 3)")
    all_ = int(lost.sum())
    wins, lost, m = wins[known], lost[known], int(known.sum())
    r, n = told.rows[0], int(lost.sum())
    assert r["value"] == pytest.approx(wins[lost].mean(), abs=1e-12) and r["n"] == n
    s = r["support"]
    assert (s["seasons"], s["answered"], s["with"]) == (3000, n, int((wins & lost).sum()))
    assert s["given"] == {"says": f"losses({C}, next(3)) = 3", "chance": all_ / 3000,
                          "error": pytest.approx(sqrt(all_ / 3000 * (1 - all_ / 3000) / 3000)),
                          "seasons": all_, "unresolved": 0.0}  # fmt: skip
    w = r["without"]
    assert w["value"] == pytest.approx(wins.mean(), abs=1e-12)
    assert w["by"] == pytest.approx(r["value"] - wins.mean(), abs=1e-12)
    # The seasons are the same on both sides: the error is that of the difference, season by
    # season, worked out here from what each of them adds to it.
    pull = np.where(lost, (wins - r["value"]) / n, 0) - (wins - wins.mean()) / m
    assert w["error"] == pytest.approx(sqrt((pull**2).sum()), abs=1e-12)
    assert told.reasoning == ("probability", "conditional") and told.status == "supported"
    assert told.basis["simulation_id"] == f.id  # The whole simulation, whatever was given.


def test_a_mean_given_something_says_the_same_of_itself(world):
    f = world.future
    wins, champ = f._held["wins"][:, f.plan.at[C]], champion(f, C)
    r = row(world, f"E(wins({C}) | champion({C}))")
    assert r["value"] == pytest.approx(wins[champ].mean(), abs=1e-12)
    assert r["without"]["value"] == pytest.approx(wins.mean(), abs=1e-12)
    s = r["support"]
    assert (s["word"], s["answered"], s["with"]) == ("enough", int(champ.sum()), None)
    r = row(world, f"average of wins({C}) given wins({C}) >= 8")
    assert r["support"]["word"] == "thin" and r["support"]["answered"] < 100
    assert r["support"]["why"].startswith(f"only {r['n']} seasons answer it, fewer than 100")


def test_every_answer_names_its_simulation_support_and_error(world):
    """Of any form, whatever it joins, gives and puts in."""
    events = (f"champion({C})", f"champion({C}) and beats({A}, next)")
    for what, given, put in product(events, ("", f" given beats({C}, next)"),
                                    ("", " if game-09-2 = corran")):  # fmt: skip
        told = ask(world, f"chance of {what}{given}{put}")
        (r,) = told.rows
        assert {"simulation_id", "provider_id", "seed", "draws", "assumptions"} <= set(told.basis)
        assert ("joint" in r) == (" and " in what) and ("without" in r) == bool(given)
        assert ("change" in r) == bool(put) == ("before_id" in told.basis)
        assert r["error"] > 0 and r["low"] < r["value"] < r["high"]
        assert {"word", "why", "seasons", "answered", "with"} <= set(r["support"])
        assert told.reasoning == tuple(x for x, on in (
            ("probability", True), ("joint", " and " in what), ("conditional", given),
            ("intervention", put)) if on)  # fmt: skip
        assert (told.status, told.why is None) == (
            ("conditional", False) if put else ("supported", True))  # fmt: skip
        body = told.to_dict()
        assert json.loads(json.dumps(body)) == body
        assert body["status"] == told.status and body["reasoning"] == list(told.reasoning)


def test_where_every_way_is_counted_there_is_no_error_and_no_count(every):
    r = row(every, "chance of champion(ANT) and wins(BEE, next(1)) = 1 given not champion(DOG)")
    assert r["error"] == r["joint"]["error"] == r["without"]["error"] == 0.0
    assert r["support"]["answered"] is r["support"]["given"]["seasons"] is None
    assert (r["support"]["word"], r["n"]) == ("enough", None)
    assert r["joint"]["by"] == pytest.approx(r["value"] - r["joint"]["apart"])
    f = every.future
    ant, dog = (f.probability(f.team(t).champion) for t in ("ANT", "DOG"))
    told = ask(every, "chance of champion(ANT) given not champion(DOG)")
    assert told.value == pytest.approx(ant / (1 - dog))
    assert f"not champion(DOG): {1 - dog:.4f} of all there is" in str(told)


def test_what_is_given_and_put_in_is_asked_of_both_seasons(world):
    r = row(world, f"chance of champion({C}) given beats({C}, next) if game-09-2 = {C}")
    after = world.changed(Scenario(force={"game-09-2": {"winner": C}}))
    beat = won(world.future, "game-07-2", C)
    open_ = after._held["open"]
    assert r["value"] == pytest.approx(champion(after, C)[beat & ~open_].mean(), abs=1e-12)
    open_ = world.future._held["open"]
    assert r["now"] == pytest.approx(champion(world.future, C)[beat & ~open_].mean(), abs=1e-12)
    with pytest.raises(Unsupported, match="game-09-2 is not played once the changes are made"):
        ask(world, f"chance of beats({C}, {D}) if cancel(game-09-2)")
    with pytest.raises(Unsupported, match="game-07-2 is not played once"):
        ask(world, f"chance of champion({C}) given wins({C}, next(2)) = 2 if cancel(game-07-2)")


# The other questions as parts of one.


def test_the_stakes_are_the_games_by_how_far_learning_each_moves_the_chance(world):
    f = world.future
    known, rows = settled(f), []
    wins = champion(f, C)[known]
    for g in GAMES.values():
        home = won(f, g.id, g.home)[known]
        p = home.mean()
        rows.append((p * abs(wins[home].mean() - wins.mean())
                     + (1 - p) * abs(wins[~home].mean() - wins.mean()), g.id))  # fmt: skip
    rows.sort(key=lambda x: (-x[0], x[1]))
    told = ask(world, f"stakes of champion({C}) top 3")
    assert [(r["game"], r["value"]) for r in told.rows] == [
        (id, pytest.approx(moves)) for moves, id in rows[:3]]  # fmt: skip
    first = told.rows[0]
    home = won(f, first["game"], first["home"])[known]
    assert [(w["winner"], w["name"], w["seasons"]) for w in first["ways"]] == [
        (first["home"], f.team(first["home"]).name, int(home.sum())),
        (first["away"], f.team(first["away"]).name, int((~home).sum()))]  # fmt: skip
    assert first["ways"][0]["then"] == pytest.approx(wins[home].mean())
    assert (
        told.reasoning == ("conditional",) and len(ask(world, f"stakes of champion({C})").rows) == 5
    )
    assert first["label"] in str(told) and "ask with if" in told.notes[0]
    # Given something, it is asked of the seasons that have it, and the game itself says no more.
    given = ask(world, f"stakes of champion({C}) given beats({C}, next) top 12")
    mine = next(r for r in given.rows if r["game"] == "game-07-2")
    assert mine["value"] == pytest.approx(0, abs=1e-12)
    beat = won(f, "game-07-2", C)[known]
    assert sorted(w["seasons"] for w in mine["ways"]) == [0, int(beat.sum())]
    assert mine["support"]["word"] == "thin" and given.detail["reads"][0]["left"] is None
    # In few seasons one way a game can go may be rare, and that is said of that game.
    few = ask(demo(draws=150), f"stakes of beats({C}, {D}) top 12").rows
    for r in few:
        least = min(w["seasons"] for w in r["ways"])
        why = f"one way it can go comes about in only {least} seasons, fewer than 100"
        assert least < 100 and (r["support"]["word"], r["support"]["why"]) == ("thin", why)
    with pytest.raises(Mistake, match="'for' is not for 'stakes'"):
        ask(world, "stakes of champion(team) for each team")
    with pytest.raises(Mistake, match="'stakes of' needs something that happens"):
        ask(world, f"stakes of wins({C})")


def test_a_path_is_what_it_would_take_and_can_follow_a_change(world):
    from statseye.engine.season.takes import takes

    told = ask(world, f"path to champion({C}) at 30%")
    own = takes(world.future, world.future.team(C).champion, 0.3)
    assert [(r["game"], r["result"], r["chance"], r["then"]) for r in told.rows] == [
        (s["game"], s["result"], s["chance"], s["then"]) for s in own["steps"]]  # fmt: skip
    assert told.detail["after"] == own["after"] and told.detail["reached"] == own["reached"]
    assert told.status == "conditional" and told.reasoning == ("intervention",)
    assert f"{own['after']['chance']:.4f}" in str(told)
    after = world.changed(Scenario(force={"game-09-2": {"winner": C}}))
    put = ask(world, f"path to champion({C}) at 30% if game-09-2 = {C}")
    assert put.detail["now"] == takes(after, after.team(C).champion, 0.3)["now"]
    for text, why in ((f"path to champion({C})", "say the one chance to bring it to"),
                      (f"path to champion({C}) at 30%, 40%", "say the one chance"),
                      (f"path to champion({C}) at 30% given first({C})", "'given' is not for"),
                      (f"path of champion({C}) at 30%", "expected 'to'")):  # fmt: skip
        with pytest.raises(Mistake, match=why):
            ask(world, text)


def test_the_centre_and_the_language_give_one_answer_to_one_question(tmp_path):
    app = Application(invented(tmp_path, ("basketball",)), patience=None)
    s = app.select({"cutoff": "2026-11-05T01:10:00Z", "draws": 500})
    w = World(future=app.world(s).future)
    group = centre(app, s, "first")["answer"]["groups"][0]["teams"]
    said = {r["team"]: r["value"] for r in ask(w, "chance of first(team) for each team").rows}
    assert {t["team"]: t["chance"] for t in group} == said
    games = centre(app, s, "matters", team=C, what="champion", top=3)["answer"]["games"]
    assert [(g["fixture"], g["moves"], g["clear"]) for g in games] == [
        (r["game"], r["value"], r["clear"]) for r in ask(w, f"stakes of champion({C}) top 3").rows]  # fmt: skip
    path = centre(app, s, "path", team=C, what="champion", level="0.5")["answer"]
    told = ask(w, f"path to champion({C}) at 50%")
    assert [x["game"] for x in path["steps"]] == [r["game"] for r in told.rows]
    assert path["after"] == told.detail["after"]
    if_ = centre(app, s, "what-if", team=C, what="champion")["answer"]
    lost = next(t for t in (if_["home"], if_["away"]) if t != C)
    put = row(w, f"chance of champion({C}) if {if_['game']} = {lost}")
    assert if_["if"]["loses"]["chance"] if isinstance(if_["if"]["loses"], dict) else if_["if"][
        "loses"] == pytest.approx(put["value"])  # fmt: skip


def test_a_player_s_figures_are_joined_to_nothing_of_the_season(world):
    for text in (f"chance of champion({C}) and pts(corran-1) > 20",
                 f"chance of champion({C}) given plays(corran-1)",
                 f"average of wins({C}) + reb(corran-1)",
                 "chance of together(corran-1, corran-2) > 3"):  # fmt: skip
        with pytest.raises(Mistake, match="no joint or conditional chance"):
            ask(world, text)
    assert ask(world, "rate of pts(corran-1)").reasoning == ("description",)
    assert ask(world, f"chance of wins({C}) >= 6").reasoning == ("probability",)
    assert "support" not in ask(world, "rate of pts(corran-1)").rows[0]


# Asked of one published prediction.


@pytest.fixture(scope="module")
def opened(night, tmp_path_factory):
    folder = night["top"] / "watch"
    place = _opener(latest(folder, tmp_path_factory.mktemp("opened") / "pin"))
    return Application([place], patience=None, watch=folder, opener=_opener)


def _asked(app, **asked):
    return app.answer("ask", app.select({"draws": DRAWS}), **asked)["data"]


def test_any_question_is_asked_of_a_prediction_s_own_seasons(night, opened):
    made = [r for r in night["watch"].made() if r["answers"]["season"]["simulation"]]
    said = set()
    for r in (made[0], made[len(made) // 2], made[-1]):
        d = _asked(opened, question="chance of champion(team) for each team", at=r["available"])
        p, (a,) = d["prediction"], d["answers"]
        assert (p["name"], p["available"], p["latest"]) == (r["name"], r["available"], True)
        assert (
            p["simulation"] == a["basis"]["simulation_id"] == r["answers"]["season"]["simulation"]
        )
        e = night["watch"].store.read("basketball", "four", r["answers"]["season"]["edition"])
        kept = {x["team"]: x["chance"] for x in e["season"] if x["what"] == "champion"}
        assert {x["team"]: x["value"] for x in a["rows"]} == kept
        said.add(json.dumps(a["rows"]))
        assert a["of"] == f"as published by {r['available']}"
    # Few are kept open at once, and one opened again is the same.
    for r in made[: published.OPEN + 2]:
        _asked(opened, question="chance of champion(corran)", at=r["available"])
        assert len(vars(opened)["_asked_of"]) <= published.OPEN
    assert len(said) > 1  # What was believed changed over the night, and each time is its own.
    now = _asked(opened, question="P(Corran wins the title | Corran finishes first)", at="now")
    assert now["prediction"]["name"] == made[-1]["name"]
    assert now["answers"][0]["said"].startswith("P(Corran")
    assert _asked(opened, question="chance of champion(corran)")["prediction"] is None


def test_the_eight_questions_are_asked_of_it_too(night, opened):
    made = [r for r in night["watch"].made() if r["answers"]["season"]["simulation"]]
    ask_ = lambda **a: opened.answer("centre", opened.select({"draws": DRAWS}), **a)["data"]  # noqa: E731
    for r in (made[0], made[-1]):
        listed = ask_(at=r["available"])
        assert listed["cutoff"] == r["inputs"]["cutoff"]
        assert listed["prediction"]["name"] == r["name"]
        told = ask_(at=r["available"], question="first")
        assert told["from"]["simulation"] == r["answers"]["season"]["simulation"]
        d = _asked(opened, question="chance of first(team) for each team", at=r["available"])
        assert {t["team"]: t["chance"] for t in told["answer"]["groups"][0]["teams"]} == {
            x["team"]: x["value"] for x in d["answers"][0]["rows"]}  # fmt: skip
        assert ask_(at=r["available"], question="matters", team=C, top="2")["prediction"] == (
            told["prediction"])  # fmt: skip


def test_where_the_last_had_no_season_the_last_that_had_one_is_asked(night, opened):
    made = night["watch"].made()
    k = next(k for k, r in enumerate(made) if k and not r["answers"]["season"]["simulation"])
    before = next(r for r in reversed(made[:k]) if r["answers"]["season"]["simulation"])
    d = _asked(opened, question="chance of champion(corran)", at=made[k]["available"])
    assert (d["prediction"]["name"], d["prediction"]["latest"]) == (before["name"], False)


def test_other_seasons_never_stand_in_for_a_prediction_s_own(noon, tmp_path, monkeypatch):
    _, clock = noon
    w = _watch(tmp_path, clock)
    assert w.tick()["made"]
    place = _opener(latest(w.folder, tmp_path / "opened"))
    app = Application([place], watch=w, opener=_opener, patience=None)
    s = app.select({"draws": DRAWS})
    with pytest.raises(Unsupported, match="nothing had been predicted by"):
        seasons(app, s, at=stamp(clock.at - timedelta(days=1)))
    with pytest.raises(ValueError, match="has not come yet"):
        seasons(app, s, at=stamp(clock.at + timedelta(days=1)))
    first = seasons(app, s)
    folder = first.folder.path
    assert folder.exists() and first.source == "the watch's own copy"
    assert seasons(app, s).app is first.app  # Opened once.
    # Its records are others now: what they give is not what was published.
    vars(app).pop("_asked_of")
    real = published._records

    def changed(app, watch, r, folder):
        source, own = real(app, watch, r, folder)
        own.places[("basketball", "four")].__dict__["provider"] = None
        return source, own

    monkeypatch.setattr(published, "_records", changed)
    with pytest.raises(Unsupported):
        seasons(app, s)
    monkeypatch.setattr(published, "_records", real)
    kept = w._kept
    monkeypatch.setattr(w, "_kept", lambda: kept() | {"seed": 7})
    with pytest.raises(Unsupported, match="cannot be made again as they were published"):
        seasons(app, s)
    monkeypatch.setattr(w, "_kept", kept)
    # With its pin gone it is asked from the application's records, where they give the same.
    for pin in (w.folder / "pins").iterdir():
        (pin / "pinned.json").unlink()
    again = seasons(app, s)
    assert (again.source, again.future.id) == ("this application's records", first.future.id)
    del first, again
    import gc

    vars(app).pop("_asked_of")
    gc.collect()
    assert not folder.exists()


def test_past_games_and_players_are_no_part_of_a_prediction(opened):
    for text in ("rate of pts(corran-1)", "past share of home_win"):
        with pytest.raises(Unsupported, match="asked of its simulated seasons alone"):
            _asked(opened, question=text, at="now")
    with pytest.raises(Mistake, match="no joint or conditional chance"):
        _asked(opened, question="chance of champion(corran) and pts(corran-1) > 3", at="now")


def test_no_prediction_to_ask_is_said(tmp_path):
    app = Application(invented(tmp_path, ("basketball",)), patience=None)
    with pytest.raises(Unsupported, match="no prediction can be asked: no watch's folder"):
        app.answer("ask", app.select({"draws": 50}), question="chance of champion(corran)",
                   at="now")  # fmt: skip


def test_the_view_puts_a_question_together_and_the_server_gives_the_same(opened):
    d = _asked(opened, team="Corran", target="champion", given="first(corran)\nDunmere loses its next game",
               at="now")  # fmt: skip
    assert (
        d["question"] == "chance of champion(corran) given first(corran) and loses(dunmere, next)"
    )
    assert {t["key"] for t in d["targets"]} >= {"champion", "wins", "stakes"} and d["sentences"]
    for asked, why in (({"team": "corran", "target": "champion", "question": "x"}, "not both"),
                       ({"target": "champion"}, "give the team too")):  # fmt: skip
        with pytest.raises(ValueError, match=why):
            _asked(opened, **asked)
    s = json.dumps({"draws": DRAWS})
    code, _, text = respond(opened, "/api/ask", {
        "s": s, "team": "Corran", "target": "wins", "time": "next 1", "at": "now"})  # fmt: skip
    body = json.loads(text)["data"]
    assert (code, body["question"]) == (200, "average of wins(corran, next(1))")
    assert body == _asked(opened, team="Corran", target="wins", time="next 1", at="now")


# The page.


def _ask_page(folder, here, watched=True, **payloads):
    """What the Ask page shows, on stubs: its text, what it asked the server, and what each button
    or choice goes to."""
    from pathlib import Path

    html = (Path(published.__file__).parent / "application.html").read_text(encoding="utf-8")
    i = html.index("// One place to ask")
    code = relied(html) + html[i : html.index("// What it would take:", i)]
    blank = dict.fromkeys(("q", "as", "bt", "bg", "bw", "bc", "tk", "to", "ago", "cq", "team"))
    stubs = f"""
const here={json.dumps({"sel": {}} | blank | here)},history={{replaceState(){{}}}},address=()=>"";
const payloads={json.dumps(payloads)},asked=[],went=[],made=[];
const T={{"alder-bay":{{}},corran:{{}}}},SHELL={{watched:{json.dumps(watched)},games:{{}}}};
"""
    stubs += r"""
function el(tag,opts,...kids){const e={tag,opts:opts||{},kids:kids.flat(9),value:"",on:{},
 addEventListener(k,f){this.on[k]=f}};made.push(e);return e}
const text=n=>n==null||n===false?"":typeof n!=="object"?String(n):Array.isArray(n)?n.map(text).join(" "):n.hidden?"":(n.kids||[]).map(text).join(" ");
const section=(t,x,...k)=>({kids:["# "+t,x,...k].flat(9)}),card=(...k)=>({kids:k.flat(9)}),note=t=>({kids:[t].flat(9)});
const table=(h,r)=>({kids:[...h,...r]}),cells=x=>({kids:["\n|",...x.flatMap(c=>[c,"|"])]}),rows=l=>({kids:l.flat(9)});
const name=t=>({"alder-bay":"Alder Bay",corran:"Corran"})[t]||t,teams=()=>Object.keys(T),cap=t=>t&&t[0].toUpperCase()+t.slice(1);
const md=t=>t.slice(5,10),hm=t=>t.slice(11,16),full_=t=>t,code=t=>"`"+t+"`",gameLink=t=>t,teamPick=()=>"",link=t=>t;
const pct=p=>p==null?"none":(100*p).toFixed(1)+"%",num=(v,n=1)=>v.toFixed(n),moved=d=>(d>0?"+":"")+(100*d).toFixed(2)+" pts";
const pick=(t,v,l,set)=>{const e={pick:t,value:v,list:l,set,kids:[t,...l.map(x=>x[1])]};made.push(e);return e};
function go(x){went.push(x)}function load(){}function keep(){}function saidThen(){}function taking(){return "# What it would take"}
function view(name,more){asked.push([name,more||null]);const p=payloads[name];
 if(Array.isArray(p)){const x=p.length>1?p.shift():p[0];if(x.refused)throw x;return x}return p}
"""  # noqa: E501
    ends = """const k=await ask();
const press=t=>made.filter(e=>e.tag==="button"&&text(e)===t).forEach(e=>e.opts.on.click());
DO;return JSON.stringify({text:text({kids:k}),asked,went,picks:made.filter(e=>e.pick).map(e=>[e.pick,e.value,!!e.hidden])});"""  # noqa: E501
    do = here.get("do", "")
    return _script(stubs + code + ends.replace("DO", do), folder)


def test_the_page_asks_a_prediction_and_shows_what_each_number_rests_on(opened, tmp_path):
    q = "P(Corran wins the title and Dunmere loses its next game | Corran finishes first)"
    d = _asked(opened, question=q, at="now")
    listed = opened.answer("centre", opened.select({"draws": DRAWS}), at="now")["data"]
    got = _ask_page(tmp_path, {"q": q, "as": "now"}, ask=d, centre=listed)
    # The eight questions are of the prediction that answered, whatever is published meanwhile.
    me = d["prediction"]["name"]
    assert got["asked"] == [["ask", {"question": q, "at": "now"}], ["centre", {"at": me}]]
    text, r = got["text"], d["answers"][0]["rows"][0]
    for part in ("# Asked of", d["prediction"]["simulation"], "The watch's own copy",
                 "this prediction's own simulated seasons", "from the published prediction chosen",
                 f"{q} is read as", "Probability, joint, conditional. Supported.",
                 f"The answer | {100 * r['value']:.1f}% | ± {100 * r['error']:.2f} pts |",
                 f"{r['support']['answered']} of {DRAWS} seasons, {r['support']['with']} with it. "
                 "Thin: only", "Given `seed(corran) = 1`", "Were that not given", "Were these unrelated",
                 "`champion(corran)` alone", "`loses(dunmere, next)` alone"):  # fmt: skip
        assert part in " ".join(text.split(" ")).replace("  ", " "), part
    assert not r["without"]["clear"] and " pts, not clear | ± " in text
    assert "The prediction published" in text and "is left out of what it is asked" not in text
    # What is put in on the page is no part of it, and that is said beside it.
    got = _ask_page(tmp_path, {"q": q, "as": "now", "sel": {"scenario": {"cancel": ["9006"]}}},
                    ask=d, centre=listed)  # fmt: skip
    assert (
        "is no part of a published prediction, and is left out of what it is asked" in got["text"]
    )
    # A prediction has no past of its own to keep or to search, so neither is offered.
    assert "# What it would take" not in text and "Keep this question" not in text
    # Of the time selected, nothing is said of a prediction, and both are offered.
    here = _asked(opened, question="stakes of champion(corran) top 2")
    got = _ask_page(tmp_path, {"q": "x"}, ask=here, centre=listed)
    assert got["asked"] == [["ask", {"question": "x"}], ["centre", None]]
    first = here["answers"][0]["rows"][0]
    assert (
        f"{100 * first['value']:.2f} pts" in got["text"] and "# What it would take" in got["text"]
    )
    assert "Keep this question" in got["text"] and "Read from" not in got["text"]
    # With no watch there is nothing to choose.
    got = _ask_page(tmp_path, {"as": "now"}, watched=False, ask=here, centre=listed)
    assert "# Asked of" not in got["text"] and got["asked"][0] == ["ask", {"question": None}]


def test_the_page_puts_a_question_together(opened, tmp_path):
    put = {"bt": "corran", "bg": "wins", "bw": "next 2", "bc": "Corran wins its next game"}
    d = _asked(opened, team="corran", target="wins", time="next 2", at="now",
               given="Corran wins its next game")  # fmt: skip
    listed = opened.answer("centre", opened.select({"draws": DRAWS}), at="now")["data"]
    got = _ask_page(tmp_path, {**put, "as": "now", "do": 'press("Put it together and ask")'},
                    ask=d, centre=listed)  # fmt: skip
    assert got["asked"][0] == ["ask", {"team": "corran", "target": "wins", "time": "next 2",
                                       "given": put["bc"], "at": "now"}]  # fmt: skip
    assert got["went"] == [put | {"q": None}]
    assert got["picks"] == [["Over", "next 2", False], ["Team", "corran", False],
                            ["Asked", "wins", False]]  # fmt: skip
    r = d["answers"][0]["rows"][0]
    assert f"The answer | {r['value']:.2f} | ± {r['error']:.2f} |" in got["text"]
    assert "Points expected" not in got["text"] and "Next 2" in got["text"]
    # A target that is not counted over a time is asked without one.
    do = ('made.find(e=>e.pick==="Asked").set("champion");press("Put it together and ask");'
          'press("Ask")')  # fmt: skip
    got = _ask_page(tmp_path, {**put, "do": do}, ask=d, centre=listed)
    assert got["went"][0] == put | {"bg": "champion", "bw": None, "q": None}
    assert got["picks"][0] == ["Over", "next 2", True]
    assert got["went"][-1] == {"q": d["question"], "bg": None}


def test_the_page_says_why_and_keeps_the_question_to_be_mended(opened, tmp_path):
    blank = _asked(opened, at="now")
    listed = opened.answer("centre", opened.select({"draws": DRAWS}), at="now")["data"]
    no = {"refused": "no team is called 'Corren'. Did you mean corran"}
    got = _ask_page(tmp_path, {"q": "P(Corren wins the title)", "as": "now"}, ask=[no, blank],
                    centre=listed)  # fmt: skip
    assert "No team is called 'Corren'. Did you mean corran." in got["text"]
    assert [a for a in got["asked"] if a[0] == "ask"] == [
        ["ask", {"question": "P(Corren wins the title)", "at": "now"}], ["ask", {"at": "now"}]]  # fmt: skip
    assert "# Answer" not in got["text"] and "# Put a question together" in got["text"]
    # A prediction that cannot be opened is said so, and nothing of another is shown as its own.
    none = blank | {"prediction": None}
    got = _ask_page(tmp_path, {"q": "x", "as": "now"}, ask=[no, no, none], centre=listed)
    assert "centre" not in [a[0] for a in got["asked"]] and "# Eight questions" not in got["text"]
    assert "Read from" not in got["text"] and "No team is called" in got["text"]
