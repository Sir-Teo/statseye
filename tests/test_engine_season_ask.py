"""Questions in words, against the engine asked in Python and against a separate reader of them."""

import json
import random

import numpy as np
import pytest

from statseye.engine import past
from statseye.engine.future import Unsupported
from statseye.engine.season import synthetic
from statseye.engine.season.__main__ import main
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
    ask,
    demo,
    read,
)
from statseye.engine.season.change import SeasonComparison
from statseye.engine.season.snapshot import Result
from statseye.engine.season.workspace import Clash, Workspace

A, B, C, D = synthetic.four().competition.ids


@pytest.fixture(scope="module")
def world():
    return demo(draws=1500, seed=11)


# The language.


def test_a_question_reads_as_its_tree():
    asked = read('chance of wins(corran) >= 7 and not playoffs("Alder Bay") or champion(dunmere)')
    wins = Joined(">=", Call("wins", (Name("corran"),)), Number(7))
    other = Not(Call("playoffs", (Name("Alder Bay"),)))
    assert asked.of == Joined(
        "or", Joined("and", wins, other), Call("champion", (Name("dunmere"),))
    )
    asked = read("average of 2 * wins(a) - wins(b) + 1 for each team if g-1 = b, cancel(g-2) top 5")
    product = Joined("*", Number(2), Call("wins", (Name("a"),)))
    assert asked.of == Joined("+", Joined("-", product, Call("wins", (Name("b"),))), Number(1))
    assert asked.each == ("team",) and asked.top == 5
    assert asked.changes == (Joined("=", Name("g-1"), Name("b")), Call("cancel", (Name("g-2"),)))
    asked = read(
        "past share of home_win where lead(halftime) between -5 and 5 and overtime by season"
    )
    assert asked.where == Joined(
        "and", Between(Call("lead", (Name("halftime"),)), Number(-5), Number(5)), Name("overtime")
    )


def rand(rng, deep, kind):
    """A tree of some type, its plain Python twin, and no help from the reader under test."""
    team = rng.choice([A, B, C, D])
    if kind == "number":
        if deep == 0 or rng.random() < 0.4:
            what = rng.choice(["wins", "losses", "margin"])
            return Call(what, (Name(team),)), lambda f: f._column(("team", team, what)).astype(
                float
            )
        op = rng.choice("+-*")
        one, f1 = rand(rng, deep - 1, "number")
        n = round(rng.uniform(-3, 3), 2)
        if op == "*" or rng.random() < 0.3:
            return Joined(op, one, Number(n)), lambda f: _math(op, f1(f), n)
        two, f2 = rand(rng, deep - 1, "number")
        return Joined(op, one, two), lambda f: _math(op, f1(f), f2(f))
    if deep == 0 or rng.random() < 0.2:
        if rng.random() < 0.5:
            game = rng.choice(GAMES)
            side = rng.choice(game[1:])
            way = 1 if side == game[1] else -1
            return (Call("beats", (Name(side), Name(game[0]))),
                    lambda f: f._column(("fixture", game[0])) == way)  # fmt: skip
        return Call("champion", (Name(team),)), lambda f: f._column(("team", team, "champion")) == 1
    pick = rng.random()
    if pick < 0.2:
        one, f1 = rand(rng, deep - 1, "event")
        return Not(one), lambda f: ~f1(f)
    if pick < 0.6:
        op = rng.choice(["and", "or"])
        (one, f1), (two, f2) = rand(rng, deep - 1, "event"), rand(rng, deep - 1, "event")
        return Joined(op, one, two), lambda f: f1(f) & f2(f) if op == "and" else f1(f) | f2(f)
    one, f1 = rand(rng, deep - 1, "number")
    if pick < 0.7:
        low = rng.randint(-3, 5)
        return (Between(one, Number(low), Number(low + 3)),
                lambda f: (f1(f) >= low) & (f1(f) <= low + 3))  # fmt: skip
    op = rng.choice(["<", "<=", ">", ">=", "=", "!="])
    two, f2 = rand(rng, deep - 1, "number")
    return Joined(op, one, two), lambda f: _compare(op, f1(f), f2(f))


def _math(op, a, b):
    return a + b if op == "+" else a - b if op == "-" else a * b


def _compare(op, a, b):
    return {"<": np.less, "<=": np.less_equal, ">": np.greater, ">=": np.greater_equal,
            "=": np.equal, "!=": np.not_equal}[op](a, b)  # fmt: skip


GAMES = [(f.id, f.home, f.away) for f in synthetic.four().remaining]


def test_random_questions_agree_with_a_separate_reading_of_them():
    future = synthetic.four().simulate(800, seed=5)
    world, rng, asked = World(future=future), random.Random(8), 0
    open_ = future._unknown({("team", A, "champion")})
    for n in range(250):
        kind = "event" if n % 3 else "number"
        tree, plain = rand(rng, rng.randint(1, 4), kind)
        question = Question("chance" if kind == "event" else "average", tree)
        assert read(str(question)) == question
        assert Question.from_dict(json.loads(json.dumps(question.to_dict()))) == question
        if open_.any() and "champion" in str(tree):
            continue
        told = ask(world, str(question)).value
        assert told == pytest.approx(float(plain(future).mean()), abs=1e-9), str(question)
        asked += 1
    assert asked > 100


def test_one_question_has_one_id_however_it_is_typed(world):
    ways = [
        "chance of wins(corran)>=6 and champion(dunmere)",
        'chance  of ( wins( "Corran" ) >= 6 ) and (champion(Dunmere))',
        "chance of 6 <= wins(corran) and champion(dunmere)",
    ]
    held = [ask(world, w) for w in ways]
    assert len({a.question.id for a in held}) == 1 and len({a.to_dict()["id"] for a in held}) == 1
    again = ask(world, held[0].to_dict()["asked"])
    assert again == held[0]
    assert ask(world, "chance of wins(corran) > 6 and champion(dunmere)").question.id != (
        held[0].question.id
    )


@pytest.mark.parametrize(
    "text, why, at",
    [
        ("", "ask something", 0),
        ("who wins", "begin with", 0),
        ("chance champion(corran)", "expected 'of'", 7),
        ("chance of champon(corran)", "Did you mean champion", 10),
        ("chance of champion(corren)", "Did you mean corran", 19),
        ("chance of champion", "say whose", 10),
        ("chance of wins(corran)", "this is a number", 10),
        ("average of champion(corran)", "happens or not", 11),
        ("chance of not wins(corran)", "'not' needs", 14),
        ("chance of wins(corran) and champion(corran)", "'and' needs", 10),
        ("chance of wins(corran) >= 3 >= 2", "two things at a time", 28),
        ("chance of 3 >= 2", "neither side", 12),
        ("chance of wins(corran) * wins(dunmere) > 3", "only a number multiplies", 23),
        ("chance of wins(corran) between 5 and 3", "lower number first", 31),
        ("chance of wins(corran) between wins(dunmere) and 3", "two numbers", 31),
        ("chance of champion(team)", "for each team", 19),
        ("chance of champion(corran) top 3", "'top' orders", 0),
        ("chance of champion(corran) given", "a name belongs here", 32),
        ("chance of champion(corran) given wins(corran)", "'given' needs", 33),
        ("chance of champion(corran) by season", "'by' is not for", 27),
        ("chance of champion(corran) if game-07-2 = corran if cancel(x)", "said twice", 49),
        ("chance of champion(corran) if game-99 = corran", "no game", 30),
        ("chance of champion(corran) if game-07-2 = alder-bay", "does not play", 42),
        ("chance of champion(corran) if out(jo)", "write it as", 30),
        ("chance of champion(corran) if scenario(x)", "no workspace", 30),
        ("chance of champion(corran) nonsense", "does not belong", 27),
        ("chance of (champion(corran)", "to close this", 27),
        ('chance of champion("corran)', "not closed", 19),
        ("chance of champion(corran) ; drop", "cannot be read", 27),
        ("chance of beats(corran, game-07-1)", "does not play", 24),
        ("chance of beats(corran)", "takes a team and a game", 10),
        ("chance of meets(corran, corran)", "does not meet itself", 10),
        ("chance of reaches(corran, finals)", "no round", 26),
        ("spread of wins(corran) at 0%", "between 0% and 100%", 26),
        ("average of wins(corran) for each player of corran", "for each team", 24),
        ("average of 3", "does not depend", 11),
        ("past chance of home_win", "share", 5),
        ("past share of final_margin", "this is a number", 14),
        ("past share of lead > 3", "say when", 14),
        ("past share of lead(sometime) > 3", "unrecognized moment", 19),
        ("past share of winner > home", "the same or not", 21),
        ("past share of home_win = 1", "happens or not", 23),
        ("past share of home_wins", "Did you mean home_win", 14),
        ("past average of points + ties", "does not belong", 23),
        ("past average of home_win", "happens or not", 16),
        ("rate of pts", "ask for a count", 8),
        ("rate of steals(corran-1)", "no count", 8),
        ("rate of pts(corran-99)", "no player", 12),
        ("rate of pts(corran-1) - lost(corran-2)", "same count", 22),
        ("rate of pts(corran-1) - pts(corran-1)", "two players", 22),
        ("rate of pts(player)", "for each player of", 12),
        ("rate of together(corran-1, dunmere-1)", "not on one team", 8),
    ],
)
def test_a_mistake_is_shown_where_it_is(world, text, why, at):
    if text.startswith("past average of points"):
        # The sum is read. It is the check that refuses it.
        why, at = "figure of a past game belongs", 16
    with pytest.raises(Mistake) as told:
        ask(world, text)
    assert why in told.value.why, told.value.why
    assert told.value.at == at, (told.value.at, str(told.value))
    if text:
        assert str(told.value).splitlines()[2] == " " * (at + 2) + "^"


def test_nothing_typed_can_run_or_run_away(world):
    with pytest.raises(Mistake, match="at most 2,000"):
        ask(world, "chance of champion(corran)" + " " * 5000 + "x")
    wins = {"call": "wins", "of": [{"name": "corran"}]}
    with pytest.raises(Mistake, match="does not write out"):
        ask(world, {"ask": "spread", "of": wins, "at": [0.9, 0.1]})
    for text in ("chance of " + "(" * 500, "chance of " + "not " * 400 + "champion(corran)",
                 "x" * 5000, "average of " + "+".join(["1"] * 900), "chance of __import__(os)",
                 "chance of champion(corran).holds(1)"):  # fmt: skip
        with pytest.raises(Mistake):
            ask(world, text)
    for body in ({}, [], {"ask": "chance"}, {"ask": "chance", "of": 3}, {"ask": "eval", "of": {"name": "x"}},
                 {"ask": "chance", "of": {"op": "; x", "left": {"name": "a"}, "right": {"name": "b"}}},
                 {"ask": "chance", "of": {"name": "x"}, "top": 3}):  # fmt: skip
        with pytest.raises(Mistake):
            ask(world, body)


# The answers.


def test_chances_are_the_engines_own(world):
    f = world.future
    c = f.team(C)
    told = ask(world, "chance of champion(corran)")
    right = f.estimate(c.champion)
    (row,) = told.rows
    assert (row["value"], row["error"], (row["low"], row["high"]), row["n"]) == (
        right.probability, right.standard_error, right.interval, right.draws,
    )  # fmt: skip
    assert told.basis["simulation_id"] == f.id and told.kind == "simulated"
    game = next(g for g in f.season.remaining if C in g.sides)
    wins = f.wins_fixture(game.id, C)
    told = ask(
        world, f"chance of playoffs(corran) and seed(corran) <= 2 given beats(corran, {game.id})"
    )
    assert told.value == f.given(wins).probability(c.makes_playoffs & (c.seed <= 2))
    told = ask(world, "chance of meets(corran, dunmere, semifinals) or reaches(corran, final)")
    assert told.value == f.probability(f.meets(C, D, round="semifinals") | c.reaches("final"))
    assert ask(world, "chance of meets(corran, dunmere)").value == f.probability(f.meets(C, D))
    held = c.wins.distribution()
    (row,) = ask(world, "spread of wins(corran) at 90%, 10%").rows
    assert row["levels"] == [[0.1, held.quantile(0.1)], [0.9, held.quantile(0.9)]]
    (row,) = ask(world, "distribution of wins(corran)").rows
    assert [v for v, _ in row["chances"]] == list(held.values)
    assert sum(p for _, p in row["chances"]) == pytest.approx(1)


def test_a_condition_alone_is_no_change(world):
    (row,) = ask(world, "average of wins(corran) given playoffs(corran)").rows
    assert "change" not in row and "now" not in row


def test_a_change_is_set_beside_the_season_as_it_is(world):
    f = world.future
    game = next(g for g in f.season.remaining if C in g.sides)
    changed = f.scenario(force={game.id: C})
    text = f"average of wins(team) for each team if {game.id} = Corran"
    told = ask(world, text)
    assert told.basis["simulation_id"] == changed.id and told.basis["before_id"] == f.id
    pair = SeasonComparison(f, changed)
    assert [r["team"] for r in told.rows] == list(f.competition.ids)
    for row in told.rows:
        right = pair.mean(f.team(row["team"]).wins)
        assert (row["now"], row["value"], row["change"], row["change_error"]) == tuple(right)[:4]
        assert row["clear"] == (abs(right.delta) > 3 * right.standard_error + 1e-12)
    top = ask(world, text + " top 2").rows
    assert [r["value"] for r in top] == sorted((r["value"] for r in told.rows), reverse=True)[:2]
    # With a score, two changes, and a condition on both sides.
    home, away = (101, 90) if game.home == C else (90, 101)
    other = next(g for g in f.season.remaining if g.id != game.id)
    words = f"chance of champion(corran) given playoffs(corran) if {game.id} = {home}-{away}, cancel({other.id})"
    after = f.scenario(force={game.id: Result.score(home, away)}, cancel=[other.id])
    (row,) = ask(world, words).rows
    event = f.team(C).makes_playoffs
    right = SeasonComparison(f.given(event), after.given(event)).probability(f.team(C).champion)
    assert (row["now"], row["value"], row["change_error"]) == (
        right.before, right.after, right.standard_error,
    )  # fmt: skip


def test_learning_of_a_win_is_not_putting_it_in(world):
    """Strengths are drawn, so a win is also news of who is strong."""
    game = next(g for g in world.future.season.remaining if C in g.sides).id
    given = ask(world, f"average of wins(corran) given beats(corran, {game})").value
    put = ask(world, f"average of wins(corran) if {game} = corran").value
    assert given > put


def test_what_cannot_be_answered_says_why(world):
    game = next(g for g in world.future.season.remaining if C in g.sides).id
    with pytest.raises(Unsupported, match="not played once"):
        ask(world, f"chance of beats(corran, {game}) if cancel({game})")
    with pytest.raises(Unsupported, match="does not show that it is impossible"):
        ask(world, "chance of champion(corran) given wins(corran) >= 99")
    with pytest.raises(Clash):
        ask(world, f"chance of champion(corran) if {game} = corran, cancel({game})")
    empty = World()
    for text, why in (("chance of champion(a)", "season"), ("past share of drawn", "past games"),
                      ("rate of pts(a)", "players")):  # fmt: skip
        with pytest.raises(Unsupported, match=why):
            ask(empty, text)
    # One side that cannot be answered for does not take the others with it.
    rows = ask(world, "chance of champion(team) for each team given wins(team) >= 11").rows
    assert any(r.get("why") for r in rows) and len(rows) == 4


def test_past_games_are_asked_of_as_in_python(world):
    h = world.history
    told = ask(
        world, 'past share of home_win where lead("q4 2:00") between -8 and 8 and not overtime'
    )
    test = past.lead("4Q 02:00").between(-8, 8) & ~past.overtime
    right = h.where(test).describe(past.rate(past.home_win, "x")).figure("x")
    (row,) = told.rows
    assert (row["value"], row["low"], row["high"], row["n"]) == (
        right.value, right.low, right.high, right.n,
    )  # fmt: skip
    assert "4Q 02:00" in str(told.question) and told.kind == "description"
    assert (
        told.question.id
        == read(
            'past share of home_win where (lead("4Q 02:00") between -8 and 8) and (not overtime)'
        ).id
    )
    told = ask(world, "past average of final_margin where points > 150 or home_win by winner")
    right = (
        h.where((past.points > 150) | past.home_win)
        .group_by(past.winner)
        .describe(past.final_margin)
    )
    assert [(tuple(r["key"]), r["value"], r["n"]) for r in told.rows] == [
        (r.key, r["final_margin"].value, r["final_margin"].n) for r in right.rows
    ]
    told = ask(world, "past share of winner = home by cut(lead(halftime), -5, 5)")
    right = h.group_by(past.lead("halftime").cut(-5, 5)).describe(
        past.rate(past.winner == "home", "x")
    )
    assert [r["value"] for r in told.rows] == [r["x"].value for r in right.rows]
    assert (
        ask(world, "past share of 150 < points").value
        == ask(world, "past share of points > 150").value
    )


def test_players_are_asked_of_as_in_python(world):
    book = world.book
    told = ask(world, 'rate of pts("Ada Calder")')
    right = book.profile("corran-1")["rates"]["pts"]["rate"]
    assert told.value == right["value"] and told.rows[0]["low"] == right["low"]
    assert str(told.question) == "rate of pts(corran-1)"
    told = ask(world, "rate of pts(corran-1) - pts(corran-2)")
    assert told.value == book.compare("corran-1", "corran-2", "pts").value
    group = book.combinations("corran", 2)[0]
    told = ask(world, f"rate of together({', '.join(group.players)})")
    assert told.value == group.margin.value
    told = ask(world, "rate of pts(player) for each player of Corran top 3")
    every = {w: book.profile(w)["rates"]["pts"]["rate"]["value"] for w in book.roster("corran")}
    assert [r["value"] for r in told.rows] == sorted(every.values(), reverse=True)[:3]
    assert "luckiest" in " ".join(told.notes)
    rows = ask(world, "rate of pts(player) - pts(corran-1) for each player of corran").rows
    assert next(r for r in rows if r["player"] == "corran-1")["why"] == "this is the same player"


def test_scenarios_are_looked_up_in_a_workspace(tmp_path):
    season = synthetic.four()
    work = Workspace.start(tmp_path / "w", season)
    work.save("Corran win", force={"game-06": C})
    world = World(future=work.future(draws=300, seed=1), workspace=work)
    one = ask(world, 'average of wins(corran) if scenario("Corran win")')
    two = ask(world, "average of wins(corran) if game-06 = corran")
    assert one.value == two.value and one.basis == two.basis
    with pytest.raises(Mistake, match="Did you mean"):
        ask(world, 'average of wins(corran) if scenario("Corran wins")')


def test_every_name_that_is_listed_can_be_asked(world):
    held = world.vocabulary()
    assert set(held["teams"]) == {A, B, C, D}
    for name in held["of past games"]:
        field = name.replace("moment", "halftime")
        kind = held["of past games"][name]
        ask(world, {"flag": f"past share of {field}", "number": f"past average of {field}",
                    "label": f"past share of home_win by {field}"}[kind])  # fmt: skip
    for name in ("wins", "losses", "margin", "seed"):
        assert f"{name}(team)" in held["of a season to come"]
        ask(world, f"average of {name}(corran)")


def test_the_command_answers_and_refuses(tmp_path, capsys):
    assert main(["ask", "chance of champion(corran)", "--draws", "300", "--json"]) == 0
    body = json.loads(capsys.readouterr().out)
    right = demo(draws=300, seed=42)
    assert body == ask(right, "chance of champion(corran)").to_dict()
    assert main(["ask", "chance of champion(corren)", "--draws", "300"]) == 2
    assert "Did you mean corran" in capsys.readouterr().err
    assert main(["ask"]) == 2 and main(["ask", "--names", "--size", "four", "--draws", "50"]) == 0
    assert "champion(team)" in capsys.readouterr().out
    assert main(["ask", "x", "--size", "four", "--nba", "2026"]) == 2
