"""What else can be measured in a season to come: a record by a day, a team's games in a round,
and how many of some things happen. Each is checked against the seasons read one by one."""

import json
from dataclasses import replace
from datetime import date, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from statseye.engine.future import Unsupported
from statseye.engine.season import synthetic, views
from statseye.engine.season.application import Application
from statseye.engine.season.ask import Mistake, Question, ask, demo, read
from statseye.engine.season.horizons import future
from statseye.engine.season.places import invented, league
from statseye.engine.season.server import respond

DRAWS = 400
EARLY = "2026-11-03T18:00:00Z"
"""Ten games of the table left, at 23:00 UTC every evening, which is 18:00 in New York."""
NIGHT = "2026-11-18T00:35:00Z"
"""Each semifinal's first game is over and its second under way: 19:35 on 17 November there."""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return Application([league(tmp_path_factory.mktemp("measures") / "four.sqlite")])


@pytest.fixture(scope="module")
def early(app):
    return future(app, cutoff=EARLY, draws=DRAWS).future


@pytest.fixture(scope="module")
def night(app):
    return future(app, cutoff=NIGHT, draws=DRAWS).future


def local(future, game) -> date:
    return game.starts.astimezone(ZoneInfo(future.competition.zone)).date()


def by_hand(future, team, day) -> list[tuple[int, int, int]]:
    """Each season's wins, draws and losses by the end of a day, from its path."""
    now, found = future._now[team], []
    for d in range(future.rows):
        won, drew, lost = now.won, now.drew, now.lost
        for game, result in future.path(d).games:
            if team in game.sides and local(future, game) <= day:
                side = result.winner * (1 if team == game.home else -1)
                won, drew, lost = won + (side == 1), drew + (side == 0), lost + (side == -1)
        found.append((won, drew, lost))
    return found


# A record by a day.


def test_a_record_by_a_day_is_what_each_season_had_by_then(early):
    days = sorted({local(early, g) for g in early.plan.games})
    for team in ("corran", "dunmere"):
        outlook = early.team(team)
        for day in (days[0] - timedelta(days=1), days[0], days[3], days[-1]):
            wins = early.columns[outlook.wins_by(day).key]
            draws = early.columns[outlook.draws_by(day).key]
            losses = early.columns[outlook.losses_by(day).key]
            assert [tuple(x) for x in zip(wins, draws, losses, strict=True)] == by_hand(
                early, team, day
            )


def test_by_the_last_day_it_is_the_season_and_it_never_goes_back(early):
    days = sorted({local(early, g) for g in early.plan.games})
    for team in ("alder-bay", "brinmouth", "corran", "dunmere"):
        outlook = early.team(team)
        for what in ("wins", "losses", "draws"):
            last = early.columns[getattr(outlook, f"{what}_by")(days[-1]).key]
            assert np.array_equal(last, early.columns[getattr(outlook, what).key])
            later = early.columns[getattr(outlook, f"{what}_by")(days[-1] + timedelta(30)).key]
            assert np.array_equal(later, last)
        steps = [early.columns[outlook.wins_by(d).key] for d in days]
        assert all(
            (b >= a).all() and (b - a <= 1).all() for a, b in zip(steps, steps[1:], strict=False)
        )
        first = early.columns[outlook.wins_by(days[0] - timedelta(days=1)).key]
        assert (first == early._now[team].won).all()


def test_a_day_is_the_competitions_own(app):
    """A game moved to 03:00 UTC on 10 November is played on the 9th in New York."""
    put = {"move": {"game-10-2": "2026-11-10T03:00:00Z"}}
    f = future(app, cutoff=EARLY, draws=DRAWS, scenario=put).future
    corran = f.team("corran")
    game = f.plan.games[[g.id for g in f.plan.games].index("game-10-2")]
    assert game.starts.date() == date(2026, 11, 10) and local(f, game) == date(2026, 11, 9)
    k = [g.id for g in f.plan.games].index("game-10-2")
    won = f._outcome(k) == -1  # Corran are away.
    before = f.columns[corran.wins_by("2026-11-08").key]
    on = f.columns[corran.wins_by("2026-11-09").key]
    assert np.array_equal(on - before, won.astype(int))


def test_points_by_a_day_where_the_table_is_by_points(tmp_path):
    app = Application(invented(tmp_path, ("soccer",)))
    f = future(app, app.select({"sport": "soccer", "draws": 200})).future
    team = f.competition.teams[0].id
    outlook, days = f.team(team), sorted({local(f, g) for g in f.plan.games})
    worth = f.competition.points
    for day in (days[0], days[len(days) // 2], days[-1]):
        made = f.columns[outlook.points_by(day).key]
        hand = [w * worth[0] + d * worth[1] + n * worth[2] for w, d, n in by_hand(f, team, day)]
        assert list(made) == hand
    assert np.array_equal(f.columns[outlook.points_by(days[-1]).key],
                          f.columns[outlook.points.key])  # fmt: skip
    assert f.columns[outlook.draws_by(days[-1]).key].any()


def test_what_a_record_by_a_day_cannot_be(early, night, tmp_path):
    corran = early.team("corran")
    with pytest.raises(Unsupported, match="2026-11-02 is before 2026-11-03, the day of the cutoff"):
        corran.wins_by("2026-11-02")
    corran.wins_by("2026-11-03")
    # 00:35 UTC on the 18th is still the 17th in New York, so the 17th can be asked of the night.
    night.team("corran").wins_by("2026-11-17")
    with pytest.raises(Unsupported, match="2026-11-16 is before 2026-11-17"):
        night.team("corran").wins_by("2026-11-16")
    with pytest.raises(Unsupported, match="'soon' is not a day: write one as 2026-11-12"):
        corran.wins_by("soon")
    with pytest.raises(Unsupported, match="not ordered by points"):
        corran.points_by("2026-11-12")
    # A game with no start time may or may not be played by then. Its own application, since
    # this one is broken.
    own = Application([league(tmp_path / "four.sqlite")])
    f = future(own, cutoff=EARLY, draws=DRAWS).future
    games = list(f.plan.games)
    k = [g.id for g in games].index("game-11-1")
    games[k] = replace(games[k], starts=None)
    object.__setattr__(f.plan, "games", tuple(games))  # A plan is frozen: broken on purpose.
    with pytest.raises(Unsupported, match="game-11-1 has no start time"):
        f.team("corran").wins_by("2026-11-12")
    f.team("brinmouth").wins_by("2026-11-12")


# A team's games in a round.


@pytest.mark.parametrize("when", ["early", "night"])
def test_a_teams_games_in_a_round_are_those_of_its_tie_in_each_season(when, request):
    f = request.getfixturevalue(when)
    shut = f._held["open"]
    for team in ("alder-bay", "corran"):
        outlook = f.team(team)
        for round in f.bracket.rounds:
            games = f.columns[outlook.games_in(round).key]
            won = f.columns[outlook.games_won_in(round).key]
            for d in range(f.rows):
                if shut[d]:
                    continue
                ties = [s for s in f.path(d).series if s.round == round and team in (s.a, s.b)]
                assert games[d] == sum(s.length for s in ties)
                assert won[d] == sum(1 for s in ties for *_, w in s.games if w == team)
            reached = outlook.reaches(round).holds(f.columns)
            assert (games[~reached & ~shut] == 0).all() and (won <= games).all()


def test_the_games_already_played_count(night):
    """By the night, each semifinal's first game is over and its second under way: every side has
    two games in every season, and whoever won the first has at least that one."""
    shut = night._held["open"]
    for team in ("alder-bay", "brinmouth", "corran", "dunmere"):
        games = night.columns[night.team(team).games_in("semifinals").key]
        assert (games[~shut] >= 2).all()
    first: dict[str, set] = {}
    for d in range(night.rows):
        for s in night.path(d).series:
            if s.round == "semifinals":
                assert s.observed >= 1
                first.setdefault(s.tie, set()).add(s.games[0][2])
    assert len(first) == 2 and all(len(w) == 1 for w in first.values())
    for (winner,) in first.values():
        won = night.columns[night.team(winner).games_won_in("semifinals").key]
        assert (won[~shut] >= 1).all()


def test_the_mean_leaves_out_seasons_whose_bracket_is_open(app):
    f = future(app, cutoff="2026-11-08T12:00:00Z", draws=DRAWS).future
    shut = f._held["open"]
    assert 0 < shut.sum() < f.rows
    for round in f.bracket.rounds:
        quantity = f.team("corran").games_in(round)
        assert f.mean(quantity).value == pytest.approx(f.columns[quantity.key][~shut].mean())
    # A game is known in every season, a title not where the bracket is open: a count of both is
    # asked of the seasons where both are known.
    both = f.count(f.wins_fixture("game-10-2", "corran"), f.team("corran").champion)
    assert f.mean(both).value == pytest.approx(both.values(f.columns)[~shut].mean())


def test_a_round_that_is_not_there_is_refused(early):
    with pytest.raises(Unsupported, match="no round 'last'. Known: \\['semifinals', 'final'\\]"):
        early.team("corran").games_in("last")
    with pytest.raises(Unsupported, match="no round 'last'"):
        early.team("corran").games_won_in("last")


def test_a_bye_is_no_game(tmp_path):
    app = Application(invented(tmp_path, ("tennis",)))
    f = future(app, app.select({"sport": "tennis", "draws": 200})).future
    byes = [
        (t, side) for t in f.bracket.ties for side in (t.a, t.b) if type(side).__name__ == "Bye"
    ]
    assert byes
    tie, _ = byes[0]
    other = tie.b if type(tie.a).__name__ == "Bye" else tie.a
    outlook = f.team(other.team)
    assert f.probability(outlook.reaches(tie.round)) == 1
    assert (f.columns[outlook.games_in(tie.round).key] == 0).all()


# How many of some things happen.


def test_how_many_happen_is_counted_in_each_season(early):
    corran, dunmere = early.team("corran"), early.team("dunmere")
    events = [corran.champion, dunmere.champion, early.wins_fixture("game-08-1", "corran"),
              corran.reaches("final")]  # fmt: skip
    count = early.count(*events)
    made = count.values(early.columns)
    assert np.array_equal(made, sum(e.holds(early.columns).astype(int) for e in events))
    assert early.mean(count).value == pytest.approx(sum(early.probability(e) for e in events))
    # One side or the other wins a game that cannot be drawn.
    both = early.count(early.wins_fixture("game-08-1", "corran"),
                       early.wins_fixture("game-08-1", "alder-bay"))  # fmt: skip
    assert (both.values(early.columns) == 1).all()
    # Three of the four: Corran reach the final and win game-08-1, and one of the two is champion.
    three = (corran.reaches("final") & early.wins_fixture("game-08-1", "corran")
             & (corran.champion | dunmere.champion))  # fmt: skip
    assert early.probability(count >= 3) == early.probability(three) > 0
    with pytest.raises(ValueError, match="count what"):
        early.count()


# In words.


@pytest.fixture(scope="module")
def world():
    return demo(draws=2_000)


def test_the_words_give_the_engines_answers(world):
    f = world.future
    corran, dunmere = f.team("corran"), f.team("dunmere")
    found = ask(world, 'average of wins(corran, "2026-11-12")').to_dict()["rows"][0]["value"]
    assert found == f.mean(corran.wins_by("2026-11-12")).value
    found = ask(world, "chance of games(corran, final) >= 2").to_dict()["rows"][0]["value"]
    assert found == f.probability(corran.games_in("final") >= 2)
    found = ask(world, "average of games_won(dunmere, semifinals)").to_dict()["rows"][0]["value"]
    assert found == f.mean(dunmere.games_won_in("semifinals")).value
    asked = "distribution of count(champion(corran), champion(dunmere), beats(corran, game-07-2))"
    rows = ask(world, asked).to_dict()["rows"][0]["chances"]
    held = f.distribution(f.count(f.wins_fixture("game-07-2", "corran"), corran.champion,
                                  dunmere.champion))  # fmt: skip
    assert rows == [[float(v), float(p)] for v, p in zip(held.values, held.probabilities,
                                                         strict=True)]  # fmt: skip


@pytest.mark.parametrize(
    "one, two",
    [
        ('average of wins(corran, "2026-11-12")', "average of wins(corran, 2026-11-12)"),
        ("chance of count(champion(corran), beats(corran, game-07-2)) = 1",
         "chance of count(beats(corran, game-07-2), champion(corran)) = 1"),
        ("average of count(playoffs(team), champion(team)) for each team",
         "average of count(champion(team), playoffs(team)) for each team"),
    ],
)  # fmt: skip
def test_one_question_one_id(world, one, two):
    a, b = ask(world, one), ask(world, two)
    assert a.question.id == b.question.id and a.to_dict()["rows"] == b.to_dict()["rows"]
    settled = str(a.question)
    assert str(read(settled)) == settled and ask(world, settled).question.id == a.question.id
    back = Question.from_dict(json.loads(json.dumps(a.question.to_dict())))
    assert ask(world, str(back)).question.id == a.question.id


@pytest.mark.parametrize(
    "question, said, at",
    [
        ('average of wins(corran, "2026-01-01")', "is before 2026-11-01, the day of the cutoff",
         '"2026-01-01"'),
        ('average of wins(corran, "soon")', "'soon' is not a day", '"soon"'),
        ('average of points(corran, "2026-11-12")', "not ordered by points", '"2026-11-12"'),
        ('average of wins(corran, "2026-11-12", 3)', "wins takes a team, or that and a time",
         "wins("),
        ("average of games(corran)", "games takes a team and a round", "games("),
        ("average of games(corran, last)", "no round is called 'last'", "last"),
        ("average of count(champion(corran))", "count takes two things", "count("),
        ("average of count(champion(corran), champion(corran))",
         "count takes each thing once, and champion(corran) is here twice", "count("),
        ("average of count(wins(corran), champion(corran))",
         "'count' needs something that happens or not, and this is a number", "wins("),
        ("chance of games(corran, final)", None, "games("),
    ],
)  # fmt: skip
def test_a_mistake_is_shown_at_its_place(world, question, said, at):
    with pytest.raises(Mistake) as caught:
        ask(world, question)
    if said:
        assert said in caught.value.why
    assert caught.value.at == question.index(at.strip('"')) - (at.startswith('"'))


def test_the_names_list_them(world):
    names = world.vocabulary()["of a season to come"]
    assert names["games(team, round)"].startswith("games it plays in this round")
    assert names["games_won(team, round)"].startswith("games it wins in this round")
    assert names["wins(team)"] == (
        "games it wins, with those so far. By the end of a day: wins(team, day). Over its next "
        "games: wins(team, next(3)). Over all it has left: wins(team, left)")  # fmt: skip
    assert names["count(event, event, ...)"] == "how many of them happen"
    for name in ("seed(team)", "meets(team, team)", "games(team, round)"):
        assert "y the end of a day" not in names[name]
    for name in ("losses(team)", "draws(team)", "points(team)"):
        assert f"By the end of a day: {name[:-1]}, day). " in names[name]
        assert f"Over all it has left: {name[:-1]}, left)" in names[name]


def test_the_same_through_python_the_api_and_another_app(app, tmp_path):
    asked = {"cutoff": EARLY, "draws": DRAWS}
    question = 'average of wins(corran, "2026-11-09") - wins(dunmere, "2026-11-09")'
    s = app.select(asked)
    told = views.ask(app, s, question)
    f = future(app, s).future
    expected = f.mean(f.team("corran").wins_by("2026-11-09") - f.team("dunmere").wins_by(
        "2026-11-09")).value  # fmt: skip
    [answer] = told["answers"]
    assert answer["rows"][0]["value"] == pytest.approx(expected, abs=1e-12)
    status, _, body = respond(app, "/api/ask", {"s": json.dumps(asked), "question": question})
    assert status == 200 and json.loads(body)["data"] == json.loads(json.dumps(told))
    other = Application([league(tmp_path / "again.sqlite")])
    assert views.ask(other, other.select(asked), question) == told


def test_synthetic_seasons_too():
    f = synthetic.nba_format().simulate(300, seed=4)
    team = f.competition.teams[0].id
    rounds = list(f.bracket.rounds)
    total = sum(f.columns[f.team(team).games_in(r).key] for r in rounds)
    won = sum(f.columns[f.team(team).games_won_in(r).key] for r in rounds)
    assert (won <= total).all() and total.max() > 0
