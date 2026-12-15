"""Questions about past games: choose, group and describe, the same way in every sport."""

import json
from statistics import mean as average
from statistics import stdev

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import BOWL, QUARTERS, STEP, edit, game
from test_engine_state import GAP, Shop, T, cutoffs, facts, key, leagues, night, tables, unreadable

from statseye.engine import BASKETBALL, FOOTBALL, EventKey, Unsupported
from statseye.engine.analytics import history, join, summarize
from statseye.engine.grammar import current, reduce, scoreboard
from statseye.engine.past import (
    FIELDS,
    Condition,
    Description,
    Field,
    Figure,
    Groups,
    Query,
    _t,
    away_win_rate,
    came_back,
    comeback,
    comeback_rate,
    competition,
    draw_rate,
    drawn,
    field,
    final_margin,
    gap,
    home_points,
    home_win,
    largest_lead,
    lead,
    lead_changes,
    leader,
    longest_run,
    mean,
    overtime,
    points,
    rate,
    season,
    share_led,
    ties,
    trailed,
    wilson,
    win_rate,
    winner,
    winning_margin,
)
from statseye.engine.rules import BASKETBALL_RULES, FOOTBALL_RULES

GRIDIRON = (
    [("home", 6, 800), ("home", 1, 800), ("away", 3, 200)],
    [("away", 6, 500), ("away", 2, 500)],
    [("home", 3, 100)],
    [("home", 3, 10)],
)


def read(what: Field, actions, rules=BASKETBALL_RULES):
    return what.bind(rules.sport)(summarize(rules, actions))


def league():
    """Six finished basketball games in two seasons, one without clocks and one in overtime."""
    first, second, tonight, fixed, own = night()
    level = (*QUARTERS[:3], QUARTERS[3][:2])
    extra = game((*level, [("away", 2, 100)]), event=key("o1"), start=T + GAP)
    bare = [
        edit(a, clock=None) if a.kind == "score" else a
        for a in game(event=EventKey("basketball", "nba", "2026", "n1"))
    ]
    rout = game(
        [[("away", 3, 600), ("away", 3, 500)], [("away", 2, 400)], [], [("home", 1, 5)]],
        event=EventKey("basketball", "nba", "2026", "r1"),
    )
    return history(BASKETBALL_RULES, [first + [fixed], second, tonight + [own], extra, bare, rout])


def test_a_field_reads_one_value_from_one_game():
    actions = game()
    # 2-0, 2-3, 3-3 | 3-5, 6-5 | 8-5, 8-7 | 8-10, 10-10, 11-10.
    assert read(season, actions) == "2027" and read(competition, actions) == "nba"
    assert read(winner, actions) == "home" and read(home_win, actions) is True
    assert read(drawn, actions) is False and read(overtime, actions) is False
    assert (read(home_points, actions), read(points, actions)) == (11, 21)
    assert (read(final_margin, actions), read(winning_margin, actions)) == (1, 1)
    assert (read(lead_changes, actions), read(ties, actions)) == (4, 2)
    assert (read(largest_lead, actions), read(longest_run, actions)) == (3, 5)
    assert read(comeback, actions) == 2 and read(trailed, actions) is True
    assert read(share_led, actions) == pytest.approx(1394 / 2880)
    assert read(lead("halftime"), actions) == 1 and read(lead("end 3Q"), actions) == 1
    # A score timed exactly at the moment counts, as on the scoreboard.
    assert read(lead("4Q 01:59"), actions) == -2 and read(lead("4Q 02:00"), actions) == 1
    assert read(gap("4Q 01:59"), actions) == 2 and read(leader("4Q 01:59"), actions) == "away"
    assert read(came_back("4Q 01:59"), actions) is True
    assert read(came_back("halftime"), actions) is False
    assert read(leader("1Q 04:00"), actions) == "level"
    assert read(came_back("1Q 04:00"), actions) is None
    # The same fields read American football, with its own moments.
    bowl = game(GRIDIRON, event=BOWL)
    assert read(lead("halftime"), bowl, FOOTBALL_RULES) == -4
    assert read(came_back("halftime"), bowl, FOOTBALL_RULES) is True
    assert read(season, bowl, FOOTBALL_RULES) == "2026"
    level = game([[("home", 3, 500)], [], [], [("away", 3, 5)]], event=BOWL)
    assert read(winner, level, FOOTBALL_RULES) == "draw" and read(drawn, level, FOOTBALL_RULES)
    assert read(comeback, level, FOOTBALL_RULES) is None
    assert read(trailed, level, FOOTBALL_RULES) is None
    assert read(came_back("halftime"), level, FOOTBALL_RULES) is False
    # Without a clock on every score only a period boundary can be placed.
    bare = [edit(a, clock=None) if a.kind == "score" else a for a in actions]
    assert read(lead("halftime"), bare) == 1 and read(lead("4Q 02:00"), bare) is None
    assert read(share_led, bare) is None
    with pytest.raises(ValueError, match="lead needs a moment of play"):
        lead("pregame").bind(BASKETBALL)
    with pytest.raises(ValueError, match="no such moment|unrecognized moment"):
        lead("5Q 01:00").bind(BASKETBALL)
    assert set(FIELDS) >= {"lead", "gap", "leader", "came_back", "season", "final_margin"}
    assert FIELDS["lead"]("halftime").name == "lead(halftime)"


def test_conditions_choose_games_and_count_those_they_cannot_judge():
    past = league()
    assert len(past) == 6 and (past.filters, past.unknown, past.pool) == ((), 0, None)
    ahead = past.where(lead("halftime") >= 1)
    assert [g.event.event_id for g in ahead.games] == ["n1", "a0", "a1", "g1", "o1"]
    assert (ahead.pool, ahead.unknown) == (6, 0) and len(ahead.filters) == 1
    assert ahead.unfinished == past.unfinished and ahead.sport is past.sport
    # The game without clocks cannot say who led two minutes from the end.
    late = past.where(lead("4Q 02:00") >= 1)
    assert [g.event.event_id for g in late.games] == ["a0", "a1", "g1", "o1"]
    assert (late.pool, late.unknown) == (6, 1)
    # Conditions given together must all hold, and so must those given in turn.
    both = past.where(lead("halftime") >= 1, season == "2027")
    chained = past.where(lead("halftime") >= 1).where(season == "2027")
    assert both.games == chained.games and len(both) == 4
    assert chained.pool == 6 and [t.name for t in chained.filters] == [
        "lead(halftime) >= 1",
        "season == '2027'",
    ]
    # A flag is a condition by itself. And, or and not keep what cannot be judged apart.
    assert [g.event.event_id for g in past.where(overtime).games] == ["o1"]
    assert len(past.where(~overtime)) == 5
    either = past.where((lead("4Q 02:00") >= 1) | (season == "2026"))
    assert len(either) == 6 and either.unknown == 0
    neither = past.where((lead("4Q 02:00") >= 1) & (season == "2026"))
    assert len(neither) == 0 and neither.unknown == 1
    assert past.where(~(lead("4Q 02:00") >= 1)).unknown == 1
    assert len(past.where(overtime | home_win)) == 5 and len(past.where(overtime & home_win)) == 0
    # Ranges, lists and labels.
    assert len(past.where(lead("halftime").between(1, 1))) == 4
    assert len(past.where(final_margin.isin([1, 2]))) == 4
    assert len(past.where(winner != "home")) == 2 and len(past.where(leader("halftime") == "away"))
    assert past.values(final_margin) == [1, -7, 2, 1, 2, -2]
    assert past.values(lead("4Q 02:00"))[0] is None
    with pytest.raises(TypeError, match="Combine conditions with & and"):
        past.where(-5 <= lead("halftime") <= -1)
    with pytest.raises(ValueError, match="lower bound first"):
        lead("halftime").between(3, 1)
    with pytest.raises(ValueError, match="where needs at least one condition"):
        past.where()
    with pytest.raises(TypeError, match="expected a condition or a flag"):
        past.where(final_margin)
    with pytest.raises(ValueError, match="expected text, a number or a flag"):
        _ = lead("halftime") >= [1]
    # The earlier readings of a history still work on the chosen games.
    assert ahead.totals()["games"] == 5 and ahead.totals()["home_wins"] == 4
    assert sum(row["games"] for row in ahead.standing("halftime").values()) == 5
    assert ahead.to_dict()["where"] == ["lead(halftime) >= 1"]


def test_a_description_gives_each_figure_its_size_what_is_missing_and_an_interval():
    past = league()
    told = past.describe(win_rate, final_margin, overtime, lead("4Q 02:00"), comeback_rate)
    assert isinstance(told, Description) and told.groups == () and len(told.rows) == 1
    row = told.row()
    assert row.games == 6 and list(row.figures) == [
        "win_rate",
        "final_margin",
        "overtime",
        "lead(4Q 02:00)",
        "comeback_rate",
    ]
    wins = row["win_rate"]
    assert isinstance(wins, Figure) and (wins.kind, wins.held, wins.n, wins.missing) == (
        "rate",
        4,
        6,
        0,
    )
    assert wins.value == pytest.approx(4 / 6) and wins.method == "wilson"
    assert (wins.low, wins.high) == pytest.approx(wilson(4, 6)) and wins.sd is None
    margins = [1, -7, 2, 1, 2, -2]
    margin = told.figure("final_margin")
    assert (margin.kind, margin.n, margin.missing, margin.method) == ("mean", 6, 0, "t")
    assert margin.value == pytest.approx(average(margins)) and margin.sd == pytest.approx(
        stdev(margins)
    )
    half = 2.570582 * stdev(margins) / 6**0.5
    assert margin.low == pytest.approx(average(margins) - half, abs=1e-5)
    assert margin.high == pytest.approx(average(margins) + half, abs=1e-5)
    assert told.figure("overtime").held == 1
    late = told.figure("lead(4Q 02:00)")
    assert (late.n, late.missing) == (5, 1) and late.value == pytest.approx(-2 / 5)
    assert told.figure("comeback_rate").held == 5
    # Another level widens the interval and is part of the question.
    wide = past.describe(win_rate, level=0.99)
    assert wide.figure("win_rate").low < wins.low and wide.level == 0.99
    assert wide.id != past.describe(win_rate).id
    # One game has a mean and no interval. No game has neither.
    one = past.where(overtime).describe(final_margin, win_rate)
    assert one.figure("final_margin").value == -2 and one.figure("final_margin").low is None
    assert one.figure("final_margin").method is None and one.figure("win_rate").high < 1
    none = past.where(points > 1000).describe(final_margin, win_rate)
    assert none.row().games == 0 and none.figure("final_margin").value is None
    assert (none.figure("win_rate").value, none.figure("win_rate").n) == (None, 0)
    assert "no games to go on" in str(none)
    # Rates and means of your own, and what cannot be described.
    close = rate(winning_margin <= 2, "close")
    assert past.describe(close, mean(points, "scoring")).figure("close").held == 5
    assert past.describe(rate(came_back("halftime"))).figure("came_back(halftime)").n == 6
    assert past.describe(came_back("ht"), away_win_rate, draw_rate).row().games == 6
    assert "came_back(halftime)" in past.describe(came_back("ht")).row().figures
    with pytest.raises(TypeError, match="is a label"):
        past.describe(season)
    with pytest.raises(TypeError, match="a mean needs a number field"):
        mean(overtime)
    with pytest.raises(ValueError, match="two measures share a name"):
        past.describe(win_rate, rate(home_win, "win_rate"))
    with pytest.raises(ValueError, match="between 0 and 1"):
        past.describe(win_rate, level=95)
    shown = str(told)
    assert shown.startswith("basketball: 6 of 6 finished games · question " + told.id)
    assert "win_rate        0.667  95% 0.300 to 0.903  n=6" in shown
    assert "lead(4Q 02:00)  -0.40  95% -5.71 to 4.91  n=5  missing=1" in shown
    table = told.table()
    assert table[0]["measure"] == "win_rate" and table[0]["games"] == 6 and table[0]["held"] == 4
    assert table[1]["sd"] == pytest.approx(stdev(margins)) and "held" not in table[1]
    assert json.loads(json.dumps(told.to_dict()))["rows"][0]["figures"]["win_rate"]["n"] == 6


def test_the_intervals_are_the_textbook_ones():
    for df, value in (
        (1, 12.7062),
        (2, 4.3027),
        (4, 2.7764),
        (9, 2.2622),
        (29, 2.0452),
        (120, 1.9799),
        (200, 1.9719),
        (201, 1.9718),
        (1000, 1.9623),
    ):
        assert _t(df, 0.95) == pytest.approx(value, abs=6e-5), df
    assert _t(5, 0.99) == pytest.approx(4.0321, abs=6e-5)
    assert _t(3, 0.999) == pytest.approx(12.9240, abs=6e-5)
    assert wilson(8, 10) == pytest.approx((0.490162, 0.943318), abs=1e-6)
    assert wilson(0, 10) == pytest.approx((0.0, 0.277533), abs=1e-6)
    assert wilson(10, 10)[1] == 1.0 and wilson(1, 1, 0.99)[0] < wilson(1, 1)[0]
    values = [1, 2, 3, 4, 5]
    by_event = dict(zip(("a0", "a1", "g1", "n1", "o1"), values, strict=True))
    own = field("drawn_number", lambda g: by_event.get(g.event.event_id))
    told = league().describe(own).figure("drawn_number")
    assert (told.value, told.n, told.missing) == (3.0, 5, 1)
    assert (told.low, told.high) == pytest.approx((1.036757, 4.963243), abs=1e-5)


def test_games_are_grouped_by_any_fields_and_keep_an_order():
    past = league()
    seasons = past.group_by(season)
    assert isinstance(seasons, Groups) and seasons.sizes() == {("2026",): 2, ("2027",): 4}
    told = seasons.describe(win_rate, largest_lead)
    assert told.groups == ("season",) and [r.key for r in told.rows] == [("2026",), ("2027",)]
    assert (told.row("2026").games, told.figure("win_rate", "2026").held) == (2, 1)
    assert told.figure("largest_lead", "2027").n == 4
    with pytest.raises(KeyError, match="no group"):
        told.row("2025")
    # Bands keep their own order, and a game without the value comes last.
    bands = lead("4Q 02:00").cut(0, 2)
    by_lead = past.group_by(bands, winner).describe(points)
    assert [r.key for r in by_lead.rows] == [
        ("below 0", "away"),
        ("0 to below 2", "away"),
        ("0 to below 2", "home"),
        ("2 and above", "home"),
        (None, "home"),
    ]
    assert by_lead.row("2 and above", "home").games == 2
    assert by_lead.table()[0]["winner"] == "away"
    assert "lead(4Q 02:00) cut at 0, 2 = 2 and above, winner = home (2 games)" in str(by_lead)
    # A band is a label: it chooses games too.
    assert len(past.where(bands == "below 0")) == 1
    assert past.where(bands == "below 0").unknown == 1
    # Choosing first and grouping after is one question.
    chosen = past.where(season == "2027").group_by(leader("halftime")).describe(win_rate)
    assert [r.key for r in chosen.rows] == [("home",)] and chosen.source["selected"] == 4
    assert chosen.source["finished"] == 6 and chosen.source["where"] == ["season == '2027'"]
    with pytest.raises(ValueError, match="group by at least one field"):
        past.group_by()
    with pytest.raises(TypeError, match="group by a field"):
        past.group_by(win_rate)
    with pytest.raises(ValueError, match="Only a number is cut"):
        winner.cut(1)
    with pytest.raises(ValueError, match="increasing order"):
        final_margin.cut(2, 1)


def test_a_question_is_written_down_and_asked_again_from_its_definition():
    past = league()
    told = (
        past.where(lead("4q 2:00").between(-5, 5), ~overtime | (season == "2026"))
        .group_by(season, final_margin.cut(0))
        .describe(win_rate, points, rate(gap("halftime") <= 1, "tight"), level=0.9)
    )
    assert told.definition == {
        "sport": "basketball",
        "where": [
            {"field": "lead", "moment": "4Q 02:00", "op": "between", "value": [-5, 5]},
            {
                "any": [
                    {"not": {"field": "overtime", "op": "==", "value": True}},
                    {"field": "season", "op": "==", "value": "2026"},
                ]
            },
        ],
        "group_by": [
            {"field": "season"},
            {"field": "cut", "of": {"field": "final_margin"}, "edges": [0]},
        ],
        "describe": [
            {"name": "win_rate", "rate": {"field": "home_win", "op": "==", "value": True}},
            {"name": "points", "mean": {"field": "points"}},
            {
                "name": "tight",
                "rate": {"field": "gap", "moment": "halftime", "op": "<=", "value": 1},
            },
        ],
        "level": 0.9,
    }
    # The definition alone, after a trip through JSON, asks the same question.
    again = Query.of(json.loads(json.dumps(told.definition))).run(past)
    assert (again.rows, again.definition, again.id) == (told.rows, told.definition, told.id)
    assert again.source == told.source and len(told.id) == 16
    # A moment spelled another way is the same question. Another name for a measure too.
    spelled = past.where(lead("Q4 02:00").between(-5, 5)).describe(win_rate)
    plain = past.where(lead("4q 2:00").between(-5, 5)).describe(rate(home_win, "home"))
    assert spelled.id == plain.id and spelled.rows[0]["win_rate"] == plain.rows[0]["home"]
    assert spelled.id != past.where(lead("4Q 02:01").between(-5, 5)).describe(win_rate).id
    # The same question reads another sport, in that sport's moments.
    bowls = history(FOOTBALL_RULES, [game(GRIDIRON, event=BOWL)])
    query = Query(where=(lead("halftime") <= 0,), describe=(win_rate, final_margin))
    assert query.run(bowls).figure("win_rate").held == 1
    assert query.run(past).source["selected"] == 1
    assert query.definition(FOOTBALL)["sport"] == "american-football"
    assert query.run(bowls).id != query.run(past).id
    # A part built from a function is named, and must be passed again.
    odd = field("odd_total", lambda g: sum(g.final) % 2 == 1, "flag")
    custom = past.where(odd).describe(mean(field("double", lambda g: 2 * g.final[0])))
    assert custom.definition["where"] == [{"custom": "odd_total"}]
    assert custom.definition["describe"] == [{"name": "double", "mean": {"custom": "double"}}]
    with pytest.raises(ValueError, match="'odd_total' was built from a function"):
        Query.of(custom.definition)
    double = field("double", lambda g: 2 * g.final[0])
    rebuilt = Query.of(custom.definition, custom=[odd, double]).run(past)
    assert rebuilt.rows == custom.rows and rebuilt.id == custom.id
    for broken, message in (
        ({"where": [{"field": "nothing", "op": "==", "value": 1}]}, "unknown field"),
        ({"where": [{"field": "lead", "op": ">=", "value": 1}]}, "lead needs a moment"),
        ({"where": [{"field": "season", "op": "~", "value": 1}]}, "unknown comparison"),
        ({"where": [{"field": "season"}]}, "not a condition"),
        ({"where": [{"all": []}]}, "needs at least one condition"),
        ({"describe": [{"name": "x", "median": {"field": "points"}}]}, "not a measure"),
    ):
        with pytest.raises(ValueError, match=message):
            Query.of(broken)
    assert isinstance(lead("halftime") >= 1, Condition)
    assert "Condition(" in repr(lead("halftime") >= 1) and "Measure(win_rate)" == repr(win_rate)


def test_the_engine_answers_with_where_its_games_came_from():
    first, second, tonight, fixed, own = night()
    half, end = tonight[8].available_at, tonight[-1].available_at
    old = [
        edit(a, event=EventKey("basketball", "nba", "2026", "p1")) for a in game(start=T - 9 * GAP)
    ]
    with Shop() as shop:
        db = shop.ledger()
        db.append(facts(first, second, tonight, [fixed, own]))
        db.append([unreadable("zz", end + STEP)])
        db.append(facts(old))
        engine = shop.register(db, tables(), exclude=["a1"])
        past = engine.history("nba", until=end + GAP)
        told = past.where(lead("halftime") >= 1).describe(win_rate, final_margin)
        assert told.source["ledgers"] == [
            {
                "competition": "nba",
                "scope": ["basketball", "nba", "2027"],
                "source": "feed",
                "mode": "recorded",
                "watermark": 3,
                "until": told.source["until"],
                "action_versions": 40,
                "bases": {"recorded": 40},
                "excluded": ["a1"],
                "unread": ["zz"],
            }
        ]
        assert (told.source["finished"], told.source["selected"]) == (2, 2)
        assert told.figure("final_margin").value == 2.0
        # Bounded at halftime the same question sees one finished game.
        then = engine.history("nba", until=half).where(lead("halftime") >= 1).describe(win_rate)
        assert (then.source["finished"], then.source["unfinished"]) == (1, 1)
        assert then.source["ledgers"][0]["unread"] == [] and then.id != told.id
        assert then.id == past.where(lead("halftime") >= 1).describe(win_rate).id
        # Two seasons registered apart read as one history, and group by season.
        other = db.view(old[0].fact("feed").scope)
        engine.register(
            "nba-2026", BASKETBALL, [tables()], view=other, source="feed", rules=BASKETBALL_RULES
        )
        both = engine.history("nba-2026", "nba", until=end + GAP)
        assert [g.event.season for g in both.games] == ["2026", "2027", "2027"]
        assert [o["competition"] for o in both.origin] == ["nba-2026", "nba"]
        seasons = both.group_by(season).describe(win_rate)
        assert [(r.key, r.games) for r in seasons.rows] == [(("2026",), 1), (("2027",), 2)]
        assert len(seasons.source["ledgers"]) == 2
        with pytest.raises(ValueError, match="name at least one competition"):
            engine.history()
        with pytest.raises(ValueError, match="the same game appears"):
            engine.history("nba", "nba")
        with pytest.raises(ValueError, match="join whole histories"):
            join(past.where(overtime), both)
        with pytest.raises(ValueError, match="different sports"):
            join(past, history(FOOTBALL_RULES, [game(GRIDIRON, event=BOWL)]))
        with pytest.raises(ValueError, match="join at least one"):
            join()
    bare = history(BASKETBALL_RULES, [first])
    assert bare.describe(win_rate).source["ledgers"] == []
    assert join(bare).games == bare.games and join(bare).until is None
    from statseye.engine import Engine

    unruled = Engine()
    unruled.register("nba", BASKETBALL, [tables()])
    with pytest.raises(Unsupported, match="registered without event rules"):
        unruled.history("nba")


QUESTION = Query(
    where=(lead("end 3Q") >= 0,),
    group_by=(leader("halftime"),),
    describe=(win_rate, final_margin, rate(came_back("end 3Q"), "turned")),
)


@given(st.data())
@settings(max_examples=40, deadline=None)
def test_an_answer_bounded_at_a_time_ignores_later_actions_and_matches_the_reducer(data):
    games = data.draw(leagues())
    (cutoff,) = cutoffs(data.draw, games)
    stored = facts(*games)
    last = max(f.available_at for f in stored)
    with Shop() as shop:
        full = shop.build(stored)
        for bound in (cutoff, last):
            whole = QUESTION.run(full.history("nba", until=bound))
            cut = shop.build([f for f in stored if f.available_at <= bound])
            early = QUESTION.run(cut.history("nba", until=bound))
            assert (whole.rows, whole.definition, whole.id) == (
                early.rows,
                early.definition,
                early.id,
            )
            by_hand = history(BASKETBALL_RULES, games, until=bound)
            assert Query.of(whole.definition).run(by_hand).rows == whole.rows
            # The same answer worked out from each game's reduced state alone.
            expected: dict[tuple, list] = {}
            finished = 0
            for versions in games:
                held = current(a for a in versions if a.available_at <= bound)
                state = reduce(BASKETBALL_RULES, held, strict=False)
                if state.phase != "final":
                    continue
                finished += 1
                half = sum(home - away for home, away in state.periods[:2])
                three = sum(home - away for home, away in state.periods[:3])
                if not state.skipped:
                    shown = scoreboard(BASKETBALL_RULES, held, "end 3Q").state
                    assert shown.lead == three
                if three < 0:
                    continue
                side = ("level", "home", "away")[(half > 0) - (half < 0)]
                expected.setdefault((side,), []).append((state.lead, three))
            assert whole.source["finished"] == finished
            assert {row.key: row.games for row in whole.rows} == {
                k: len(v) for k, v in expected.items()
            }
            for row in whole.rows:
                rows = expected[row.key]
                assert row["win_rate"].held == sum(final > 0 for final, _ in rows)
                assert row["final_margin"].value == pytest.approx(
                    average(final for final, _ in rows)
                )
                turned = [final < 0 for final, three in rows if three > 0]
                assert (row["turned"].n, row["turned"].held) == (len(turned), sum(turned))
                assert row["turned"].missing == len(rows) - len(turned)
                assert row["win_rate"].low <= row["win_rate"].value <= row["win_rate"].high
