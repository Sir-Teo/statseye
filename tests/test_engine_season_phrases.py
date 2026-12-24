"""Plain sentences, each read as one question of the language or refused, and never guessed at."""

import time
from dataclasses import replace

import pytest

from statseye.engine.season import competition, nba, soccer, synthetic
from statseye.engine.season.ask import LONGEST, Mistake, Question, ask, demo, read
from statseye.engine.season.phrases import (
    FORMS,
    NBA,
    PAST,
    SENTENCES,
    TARGETS,
    Unknown,
    compose,
    event,
    examples,
    past,
    targets,
)
from statseye.engine.season.phrases import read as said_

NBA_RULES = nba.nba(2027)
FOUR = synthetic.four().competition


@pytest.mark.parametrize(("sentence", "question"), [
    # The five of the review that asked for this.
    ("P(Boston wins championship | Boston finishes first)",
     "chance of champion(BOS) given seed(BOS) = 1"),
    ("P(Lakers beat Denver AND Dallas beats Chicago)",
     "chance of beats(LAL, DEN) and beats(DAL, CHI)"),
    ("P(Cleveland reaches conference finals | Cleveland loses its next three games)",
     "chance of reaches(CLE, conference_finals) given losses(CLE, next(3)) = 3"),
    ("Expected wins for Memphis over the next 10 games", "average of wins(MEM, next(10))"),
    ("Which three remaining games most affect San Antonio's championship probability?",
     "stakes of champion(SAS) top 3"),
    # The same things said otherwise.
    ("What is the chance that the Los Angeles Lakers make the playoffs given Denver misses the "
     "playoffs?", "chance of playoffs(LAL) given not playoffs(DEN)"),
    ("How likely is it that Golden State wins at least 50 games?", "chance of wins(GSW) >= 50"),
    ("Will the 76ers win the NBA title", "chance of champion(PHI)"),
    ("How many games will Memphis win over its next 10 games?", "average of wins(MEM, next(10))"),
    # "More" is of the games still to come. Without it, the count is of the whole season.
    ("How many more games does Utah lose?", "average of losses(UTA, left)"),
    ("How many more games will Utah win this season?", "average of wins(UTA, left)"),
    ("How many games does Utah lose?", "average of losses(UTA)"),
    ("How many games will Utah win this season?", "average of wins(UTA)"),
    ("How many more games will Utah win over its next 10 games?",
     "average of wins(UTA, next(10))"),
    ("P(Utah wins at least 3 more games)", "chance of wins(UTA, left) >= 3"),
    ("P(Utah loses exactly 2 more games)", "chance of losses(UTA, left) = 2"),
    ("Memphis’s expected wins over its next five games", "average of wins(MEM, next(5))"),
    ("Boston Celtics' expected wins", "average of wins(BOS)"),
    ("expected losses for the Knicks by 2027-01-31", "average of losses(NYK, 2027-01-31)"),
    ("E(wins for Miami | Miami beats Orlando)", "average of wins(MIA) given beats(MIA, ORL)"),
    ("Which game matters most to Denver's chances of winning the title?",
     "stakes of champion(DEN) top 1"),
    ("which 2 games decide the Celtics' title hopes", "stakes of champion(BOS) top 2"),
    ("which games matter most for Denver's playoff odds given Denver wins its next game",
     "stakes of playoffs(DEN) given beats(DEN, next)"),
    ("which games most affect Denver's conference finals chances",
     "stakes of reaches(DEN, conference_finals)"),
    ("Who wins the championship?", "chance of champion(team) for each team"),
    ("who finishes first", "chance of first(team) for each team"),
    ("P(champion(BOS) | Boston finishes first)", "chance of champion(BOS) given seed(BOS) = 1"),
    ("P(count(champion(BOS), champion(DEN)) = 1 and Utah finishes 15th)",
     "chance of (count(champion(BOS), champion(DEN)) = 1) and (seed(UTA) = 15)"),
    ("P(Boston finishes 3rd or not Cleveland finishes first)",
     "chance of (seed(BOS) = 3) or (not (seed(CLE) = 1))"),
    ("P(Boston finishes second in its conference)", "chance of seed(BOS) = 2"),
    ("P(Boston wins the finals)", "chance of champion(BOS)"),
    ("P(Boston meets Denver in the finals)", "chance of meets(BOS, DEN, finals)"),
    ("P(Boston loses to New York on 2026-12-25)", "chance of loses(BOS, NYK, 2026-12-25)"),
    ("P(Minnesota wins more than five of its next ten games)",
     "chance of wins(MIN, next(10)) > 5"),
    ("P(Minnesota loses 3 or fewer of its next ten games)",
     "chance of losses(MIN, next(10)) <= 3"),
    ("P(Minnesota wins exactly 41 games)", "chance of wins(MIN) = 41"),
    ("P(Minnesota wins fewer than 41 games)", "chance of wins(MIN) < 41"),
    ("P(Minnesota wins at most 41 games)", "chance of wins(MIN) <= 41"),
    # As people ask them.
    ("Who's going to win it all?", "chance of champion(team) for each team"),
    ("What are the chances Boston wins the title?", "chance of champion(BOS)"),
    ("How likely are the Lakers to miss the playoffs?", "chance of not playoffs(LAL)"),
    ("Is Boston going to beat Denver?", "chance of beats(BOS, DEN)"),
    ("Will Boston beat Denver in their next game?", "chance of beats(BOS, DEN)"),
    ("Will Boston beat Denver the next time they meet?", "chance of beats(BOS, DEN)"),
    ("What is Boston's expected number of wins?", "average of wins(BOS)"),
    ("Which team is most likely to finish last?", "chance of seed(team) = 15 for each team top 3"),
    ("Who will not make the playoffs?", "chance of not playoffs(team) for each team"),
    ("Who finishes first given Utah wins its next game?",
     "chance of first(team) for each team given beats(UTA, next)"),
    ("Will Boston finish in the top six?", "chance of seed(BOS) <= 6"),
    ("Will Boston finish in the bottom three?", "chance of seed(BOS) >= 13"),
    ("Where will Boston finish given Boston loses its next game?",
     "distribution of seed(BOS) given loses(BOS, next)"),
    ("What are Boston's chances of winning the title given Boston loses its next game?",
     "chance of champion(BOS) given loses(BOS, next)"),
    ("Will Boston and Denver meet in the finals?", "chance of meets(BOS, DEN, finals)"),
    ("Will Boston and Denver both make the playoffs?",
     "chance of playoffs(BOS) and playoffs(DEN)"),
    ("Will Boston win more games than Denver?", "chance of wins(BOS) > wins(DEN)"),
])  # fmt: skip
def test_a_sentence_is_one_question_of_the_language(sentence, question):
    got = said_(NBA_RULES, sentence)
    assert got == str(read(question))


@pytest.mark.parametrize(("sentence", "why"), [
    ("chance that Los Angeles wins the title", "'Los Angeles' is more than one team: LAC, LAL"),
    ("P(Boston wins the title if Cleveland loses its next game)", "'if' can mean two things here"),
    ("chance that Boston wins the title assuming Denver misses the playoffs", "'if' can mean two"),
    ("P(Boston wins 50 games)", "Say at least, at most or exactly how many"),
    ("P(Boston wins 3 of its next 5 games)", "Say at least, at most or exactly how many"),
    ("P(Boston wins 50 games and Denver misses the playoffs)", "Say at least, at most or exactly"),
    ("the probability of Portland winning", "this is not something a team does"),
    ("P(Boston flies)", "this is not something a team does: 'Boston flies'"),
    ("P(Seattle finishes first)", "this begins with no team known here: 'Seattle finishes first'"),
    ("P(Boston beats Seattle)", "no team is called 'seattle'"),
    # A title or a place of another group than the one the table is ordered by is another thing.
    ("P(Boston wins the division title)", "this is not something a team does"),
    ("P(Boston wins the conference championship)", "this is not something a team does"),
    ("P(Boston finishes first in its division)", "this is not something a team does"),
    ("P(Boston finishes first in the league)", "this is not something a team does"),
    ("P(Boston wins the first round)", "this is not something a team does"),
    ("P(Boston reaches the second round)", "this is not something a team does"),
    ("P(Boston meets Denver in the moon)", "this is not something a team does"),
    ("P(Boston beats Denver and Dallas)", "this is not something a team does: 'Dallas'"),
    ("P(Boston wins the title | Denver beats Utah | Utah beats Denver)", "say what is given once"),
    ("expected rebounds for Boston", "this is not something counted of a team"),
    ("expected wins for Boston in spring", "this is not a time: 'in spring'"),
    ("which games most affect Denver's happiness probability", "this is not a chance known here"),
    ("Who finishes first if Boston loses its next game?", "'if' can mean two things here"),
    ("What happens to Boston's title chances if they lose to Denver?", "'if' can mean two things"),
    ("Will Boston and Denver meet?", "Say in which round"),
    ("Will Boston and Denver win the title?", "this is not something a team does"),
    ("Will Boston beat Denver in its next two games?", "no team is called"),
    ("Will Boston win more games than last year?", "no team is called 'last year'"),
    ("Will Boston finish last in its division?", "this is not something a team does"),
    ("Will Boston finish in the bottom 15?", "is all of them"),
    ("Who will win the title next year?", "this is not something each team can be asked of"),
    ("Who won the championship?", "this is not something each team can be asked of"),
    ("Who will beat Denver?", "this is not something each team can be asked of"),
    ("Which team is least likely to win the title?", "this is not something each team can be"),
    ("What are Boston's chances?", "this is not a chance known here"),
])  # fmt: skip
def test_what_could_be_read_two_ways_or_none_is_refused_with_the_reason(sentence, why):
    with pytest.raises(Mistake) as told:
        said_(NBA_RULES, sentence)
    assert why in told.value.why, told.value.why
    assert told.value.at is None and not isinstance(told.value, Unknown)


def test_every_example_it_gives_is_one_it_reads():
    for sentence in SENTENCES:
        assert isinstance(read(said_(NBA_RULES, sentence)), Question)
    for form in FORMS:
        whole = event(NBA_RULES, "Boston " + form.replace("TEAM", "Denver"))
        assert read(f"chance of {whole}")
    assert {t.name for t in NBA_RULES.teams} == set(NBA)
    assert examples(NBA_RULES) == (list(FORMS), list(SENTENCES))


def test_the_examples_are_of_the_season_s_own_teams_and_what_it_has():
    said, sentences = examples(FOUR)
    assert "finishes first" in said and not any("conference" in x for x in said)
    # Its bracket has no round called the finals, so the one sentence about it is left out.
    assert len(sentences) == len(SENTENCES) - 1 and not any("finals" in x for x in sentences)
    for x in sentences:
        assert isinstance(read(said_(FOUR, x)), Question)
        assert not any(n in x for n in ("Boston", "Denver", "Cleveland", "Memphis", "Antonio"))
    league = soccer.premier_league(2027, [competition.Team(x) for x in "abcdefghijklmnopqrst"])
    said, sentences = examples(league)
    assert not any("playoffs" in x or "finals" in x for x in (*said, *sentences))
    assert "who wins the championship" in sentences and "beats TEAM" in said


def test_every_team_is_found_by_its_names_and_by_no_part_two_share():
    for short, name in NBA.items():
        for way in (short, short.lower(), name, f"the {name}", name.split()[-1]):
            assert event(NBA_RULES, f"{way} wins the title") == f"champion({short})"
    for shared in ("New", "Los Angeles"):
        with pytest.raises(Mistake, match="more than one team"):
            event(NBA_RULES, f"{shared} wins the title")
    # A whole name is its own team, though it is a part of another's.
    assert event(FOUR, "Alder Bay wins the title") == "champion(alder-bay)"
    assert event(FOUR, "alder-bay wins its next game") == "beats(alder-bay, next)"
    # A name may have "and" in it, and a season without a bracket has no round to reach.
    names = ["Ards", "Brent and Clay", *(f"Team {n}" for n in "ABCDEFGHIJKLMNOPQR")]
    league = soccer.premier_league(2027, [competition.Team(x.lower(), x) for x in names])
    assert event(league, "Ards beats Brent and Clay and Team C wins its next game") == (
        'beats(ards, "brent and clay") and beats("team c", next)')  # fmt: skip
    assert (
        event(league, "Brent and Clay finishes first in the table") == 'seed("brent and clay") = 1'
    )
    with pytest.raises(Mistake, match="this is not something a team does"):
        event(league, "Ards reaches the final")
    with pytest.raises(Mistake, match="at most 12 things"):
        event(league, " and ".join(["Ards wins its next game"] * 13))


def test_a_text_that_is_neither_says_how_to_begin_and_one_in_the_language_where_it_goes_wrong():
    world = demo(draws=200)
    with pytest.raises(Mistake) as told:
        ask(world, "what about the weather")
    assert "begin with chance" in told.value.why
    # Its example is of teams that play here.
    assert "P(Alder Bay wins championship | Alder Bay finishes first)" in told.value.why
    with pytest.raises(Mistake) as told:
        ask(world, "chance of champion(corran) give first(corran)")
    assert (told.value.why, told.value.at) == ("this does not belong here: 'give'", 27)
    with pytest.raises(Mistake) as told:
        ask(world, "P(Nobody wins the title)")
    assert str(told.value).splitlines()[1:] == ["  P(Nobody wins the title)"]  # All of it.
    with pytest.raises(Mistake, match="at most 2,000 characters"):
        ask(world, "P(" + "Corran and " * LONGEST + ")")
    told = ask(world, "P(Corran wins the title | Corran beats Dunmere)")
    assert told.said == "P(Corran wins the title | Corran beats Dunmere)"
    assert str(told.question) == "chance of champion(corran) given beats(corran, dunmere)"
    assert told.to_dict()["said"] == told.said
    assert "said" not in ask(world, str(told.question)).to_dict()
    assert ask(world, str(told.question)).question.id == told.question.id


def test_the_command_takes_sentences_too_and_prints_all_or_none(capsys):
    from statseye.engine.season.__main__ import main

    asked = ["P(Corran wins the title | Corran finishes first)", "chance of first(corran)"]
    assert main(["ask", *asked, "--draws", "300"]) == 0
    out = capsys.readouterr().out
    world = demo(draws=300)
    assert out == "".join(f"{ask(world, q)}\n\n" for q in asked)
    assert "chance of champion(corran) given seed(corran) = 1" in out
    for wrong, why in (("P(Corren wins the title)", "no team known here"),
                       ("chance of champon(corran)", "Did you mean champion"),
                       ("hello", "begin with chance"), ("", "ask something")):  # fmt: skip
        assert main(["ask", asked[0], wrong, "--draws", "300"]) == 2
        got = capsys.readouterr()
        assert got.out == "" and why in got.err
    # One wrong in the language's own words is refused before anything is loaded.
    assert main(["ask", "chance of champion(corran", "--nba", "1900", "--as-of", "x"]) == 2
    assert "expected ')'" in capsys.readouterr().err


def test_games_that_are_over_are_asked_of_in_words_with_no_season():
    from statseye.engine.season.ask import World, early

    whole = demo(draws=200)
    for sentence, (_, question) in PAST.items():
        assert past(f"{sentence.capitalize()}?") == str(read(question)) == str(early(sentence))
        told = ask(World(history=whole.history), sentence)
        assert told.said == sentence and told.rows == ask(whole, question).rows
    assert past("What was the average margin of victory in past games?") is not None
    for other in ("how often does Boston win", "how often does the home team win by 10",
                  "how often does the home team win if it trails at halftime",
                  "how often does the team that trails at halftime lose"):  # fmt: skip
        assert past(other) is None


def test_the_last_place_is_told_only_where_every_group_has_as_many():
    uneven = [replace(t, groups={"half": "a" if i else "b"}) for i, t in enumerate(FOUR.teams)]
    rules = replace(FOUR, teams=tuple(uneven), bracket=None,
                    ranking=replace(FOUR.ranking, level="half"))  # fmt: skip
    with pytest.raises(Mistake, match="not of one size"):
        event(rules, "Corran finishes last")


def test_no_text_takes_long_to_refuse():
    began = time.process_time()
    for text in ("which " + "games " * 300, "P(" + "Boston and " * 180 + ")",
                 "what is the chance that " + "a" * 1900, "P(" + "not " * 480 + "x)",
                 "how many games will " + "win " * 480, "which game matters " + "most " * 380):  # fmt: skip
        with pytest.raises(Mistake):
            said_(NBA_RULES, text)
    assert time.process_time() - began < 3


def test_a_question_is_put_together_from_a_team_a_target_a_time_and_what_is_given():
    c = lambda *a, **k: compose(NBA_RULES, *a, **k)  # noqa: E731
    assert c("Boston", "champion") == "chance of champion(BOS)"
    assert c("Boston", "champion", given=["Boston finishes first"]) == (
        "chance of champion(BOS) given seed(BOS) = 1")  # fmt: skip
    two = c("BOS", "champion", given=["first(BOS)", " ", "Denver misses the playoffs or Utah "
                                      "loses its next two games"])  # fmt: skip
    assert two == str(read("chance of champion(BOS) given first(BOS) and (not playoffs(DEN) or "
                           "losses(UTA, next(2)) = 2)"))  # fmt: skip
    assert c("Memphis", "wins", "next 10") == "average of wins(MEM, next(10))"
    assert c("Memphis", "wins", "Next ten games") == "average of wins(MEM, next(10))"
    assert c("Memphis", "losses", "2027-01-31") == "average of losses(MEM, 2027-01-31)"
    assert c("Memphis", "reaches the conference finals") == (
        "chance of reaches(MEM, conference_finals)")  # fmt: skip
    assert c("Memphis", "stakes", top=3) == "stakes of champion(MEM) top 3"
    for key, (words, _, timed) in TARGETS.items():
        assert read(c("Denver", key)) and words
        if timed:
            assert "next(4)" in c("Denver", key, "next 4")
        else:
            with pytest.raises(Mistake, match="is not counted over a time"):
                c("Denver", key, "next 4")
    has = lambda rules: {t["key"] for t in targets(rules)}  # noqa: E731
    assert has(NBA_RULES) == has(FOUR) == set(TARGETS) - {"points"}
    names = [competition.Team(x) for x in "abcdefghijklmnopqrst"]
    assert has(soccer.premier_league(2027, names)) == set(TARGETS) - {"playoffs"}
    assert has(replace(FOUR, bracket=None)) == set(TARGETS) - {"points", "playoffs", "champion",
                                                               "stakes"}  # fmt: skip
    with pytest.raises(Mistake, match="is nothing known to ask of a team"):
        c("Denver", "glory")
    with pytest.raises(Mistake, match="no team is called 'Seattle'"):
        c("Seattle", "champion")
