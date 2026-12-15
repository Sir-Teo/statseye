"""Past games from one participant's side, whichever side they had."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import islice

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import EVERY, GAPS, QUARTERS, ROOT, game
from test_engine_identity import (
    BASKETBALL_RULES,
    CLOSER,
    DAY,
    JO,
    JO_BETA,
    SAM,
    TURNED,
    D,
    alpha,
    club,
    histories,
    numbers_of,
    person,
    season,
    told,
)
from test_engine_tennis import BREAK, HOLD

from statseye import Ledger, Scope
from statseye.engine import BASKETBALL, Engine, EventKey, FinishLive
from statseye.engine.analytics import history
from statseye.engine.grammar import Action
from statseye.engine.identity import Identity, Ref
from statseye.engine.past import (
    Query,
    away_points,
    field,
    final_margin,
    home_points,
    home_win,
    largest_lead,
    lead,
    mean,
    rate,
    share_led,
)
from statseye.engine.relative import NAMES, Perspective
from statseye.engine.tennis import TENNIS_RULES
from statseye.engine.translate import espn_basketball, espn_cast, tennis_points
from statseye.finish import Finish

HOUR = timedelta(hours=1)


def at(registry, day):
    cutoff = D + day * DAY
    return registry.at(cutoff).merged(histories(cutoff))


def by_game(history, field):
    return {g.event.event_id: v for g, v in zip(history.games, history.values(field), strict=True)}


def test_a_team_s_games_face_the_team_whichever_side_it_had(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        merged = at(season(db), 7.5)
        ids = {name: merged.reading.identity(club("alpha", name)) for name in ("BOS", "NYK", "LAL")}
        boston = merged.of(club("beta", "BOS"))
        assert isinstance(boston, Perspective) and boston.who == ids["BOS"]
        assert boston.name == f"{ids['BOS']} (identity {merged.reading.id})"
        assert merged.participants() == tuple(sorted(ids.values()))
        # Two at home and two away, each won by the home side 11-10.
        assert numbers_of(boston.games) == ["a1", "a2", "a3", "a5"]
        whole = merged.history
        assert by_game(whole, boston.took_part) == {
            "a1": True,
            "a2": True,
            "a3": True,
            "a4": False,
            "a5": True,
            "b6": False,
        }
        assert by_game(whole, boston.side) == {
            "a1": "home",
            "a2": "home",
            "a3": "away",
            "a4": None,
            "a5": "away",
            "b6": None,
        }
        games = boston.games
        assert by_game(games, boston.result) == dict(a1="won", a2="won", a3="lost", a5="lost")
        assert by_game(games, boston.margin) == dict(a1=1, a2=1, a3=-1, a5=-1)
        assert by_game(games, boston.points_for) == dict(a1=11, a2=11, a3=10, a5=10)
        assert by_game(games, boston.points_against) == dict(a1=10, a2=10, a3=11, a5=11)
        assert by_game(games, boston.opponent) == {
            "a1": ids["NYK"],
            "a2": ids["LAL"],
            "a3": ids["NYK"],
            "a5": ids["LAL"],
        }
        assert set(games.values(boston.team)) == {ids["BOS"]}
        # The home side led 6-5 at the half of every one of these games.
        assert by_game(games, boston.lead("halftime")) == dict(a1=1, a2=1, a3=-1, a5=-1)
        assert games.values(boston.standing("halftime")) == ["ahead", "ahead", "behind", "behind"]
        told = boston.describe(boston.win_rate, boston.margin, boston.at_home)
        won = told.figure(boston.win_rate.name)
        assert (won.held, won.n, won.missing) == (2, 4, 0)
        assert told.figure(boston.margin.name).value == 0
        assert told.figure(boston.at_home.name).value == 0.5
        # One question for home and away games alike, then split by the side they had.
        split = boston.group_by(boston.side).describe(boston.win_rate)
        assert [row.key for row in split.rows] == [("home",), ("away",)]
        assert [row[boston.win_rate.name].value for row in split.rows] == [1.0, 0.0]
        behind = boston.where(boston.lead("halftime") < 0).describe(boston.win_rate)
        assert behind.figure(boston.win_rate.name).n == 2
        assert numbers_of(boston.where(boston.against(club("alpha", "NYK")))) == ["a1", "a3"]
        assert numbers_of(boston.where(boston.won & boston.at_home)) == ["a1", "a2"]
        # Every side's record in one table, best first.
        table = merged.records()
        assert [(r.won, r.lost, r.scored, r.conceded) for r in table] == [(2, 2, 42, 42)] * 3
        assert all(r.drew == r.no_result == 0 and r.games == 4 for r in table)
        assert [r.participant for r in table] == sorted(ids.values())
        assert sum(r.scored for r in table) == sum(r.conceded for r in table) == 6 * 21
        assert table[0].to_dict()["games"] == 4
        # Each label has its own order in a grouped answer.
        results = boston.group_by(boston.result, boston.standing("halftime")).sizes()
        assert list(results) == [("won", "ahead"), ("lost", "behind")]
        # A view's fields choose from the whole history too: a game they took no part in
        # has no value, so it is left out and counted.
        chosen = whole.where(boston.won)
        assert numbers_of(chosen) == ["a1", "a2"] and chosen.unknown == 2
        with pytest.raises(ValueError, match="unknown field 'goals'"):
            boston.field("goals")
        with pytest.raises(ValueError, match="lead needs a moment"):
            boston.field("lead")
        with pytest.raises(ValueError, match="margin takes no moment"):
            boston.field("margin", "halftime")
        with pytest.raises(AttributeError):
            boston.goals  # noqa: B018
        # Every field has a name of its own, and is found again by it.
        made = [boston.field(f, "halftime" if f in ("lead", "standing") else None) for f in NAMES]
        assert len({f.name for f in made}) == len(NAMES)
        assert all(f.name.endswith(f" for {boston.who}") and f.views == (boston,) for f in made)
        other = EventKey("basketball", "nba", "2027", "elsewhere")
        with pytest.raises(ValueError, match="not one of this merged history's games"):
            merged.side(JO, other)


def test_every_field_is_the_home_field_of_the_game_turned_round(tmp_path):
    # The same game told from the other end: what the away side sees in one is what the
    # home side sees in the other.
    shapes = {"q": QUARTERS, "c": CLOSER, "t": TURNED}
    keys = {name: EventKey("basketball", "nba", "2027", name) for name in shapes}
    turned = {
        name: tuple([({"home": "away", "away": "home"}[s], p, c) for s, p, c in q] for q in shape)
        for name, shape in shapes.items()
    }
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="feed") as w:
            for key in keys.values():
                w.schedule("alpha", key, home="H", away="A")
        merged = registry.at(D).merged(
            {
                "alpha": history(
                    BASKETBALL_RULES, [game(shapes[n], event=keys[n], start=D) for n in shapes]
                )
            }
        )
        mirror = history(
            BASKETBALL_RULES, [game(turned[n], event=keys[n], start=D) for n in shapes]
        )
        home, away = merged.of(person("alpha", "H")), merged.of(person("alpha", "A"))
        own = history(BASKETBALL_RULES, [game(shapes[n], event=keys[n], start=D) for n in shapes])
        pairs = [
            ("margin", final_margin),
            ("points_for", home_points),
            ("points_against", away_points),
            ("won", home_win),
            ("share_led", share_led),
        ]
        for name, base in pairs:
            assert merged.history.values(home.field(name)) == own.values(base), name
            assert merged.history.values(away.field(name)) == mirror.values(base), name
        for moment in ("end 1Q", "halftime", "4Q 02:00"):
            assert merged.history.values(home.lead(moment)) == own.values(lead(moment))
            assert merged.history.values(away.lead(moment)) == mirror.values(lead(moment))
        # The larger of the two sides' largest leads is the larger of what one side led
        # and trailed by.
        for view in (home, away):
            led = merged.history.values(view.largest_lead)
            trailed = merged.history.values(view.largest_deficit)
            assert [max(pair) for pair in zip(led, trailed, strict=True)] == own.values(
                largest_lead
            )
            assert merged.history.values(view.trailed) == [t > 0 for t in trailed]
        assert merged.history.values(home.longest_run) == [g.longest_run[0] for g in own.games]
        assert merged.history.values(away.longest_run) == [g.longest_run[1] for g in own.games]
        # The table puts the side with more wins first: two of three, 34 points to 31.
        first, second = merged.records()
        assert (first.participant, first.won, first.lost) == (home.who, 2, 1)
        assert (first.scored, first.conceded) == (34, 31) == (second.conceded, second.scored)
        assert (second.participant, second.games) == (away.who, 3)
        # A game led from the first score to the last: one side never trailed, and the
        # two sides' longest runs differ.
        wire = EventKey("basketball", "nba", "2027", "w")
        shape = ([("home", 3, 600), ("home", 2, 500)], [("away", 2, 300)], [("home", 2, 9)], [])
        with registry.write(received=D + DAY, by="feed") as w:
            w.schedule("alpha", wire, home="H", away="A")
        one_sided = registry.at(D + DAY).merged(
            {"alpha": history(BASKETBALL_RULES, [game(shape, event=wire, start=D)])}
        )
        ahead, behind = one_sided.of(person("alpha", "H")), one_sided.of(person("alpha", "A"))
        read = one_sided.history.values
        assert (read(ahead.trailed), read(behind.trailed)) == ([False], [True])
        assert (read(ahead.longest_run), read(behind.longest_run)) == ([5], [2])
        assert (read(ahead.largest_lead), read(behind.largest_deficit)) == ([5], [5])
        assert (read(ahead.largest_deficit), read(behind.largest_lead)) == ([0], [0])
        # A drawn game is drawn for both, and neither won it.
        level = replace(one_sided.history.games[0], final=(7, 7), won=0)
        drawn = replace(one_sided, history=replace(one_sided.history, games=(level,)))
        for view in (drawn.of(person("alpha", "H")), drawn.of(person("alpha", "A"))):
            values = [
                drawn.history.values(view.field(f)) for f in ("result", "won", "lost", "drew")
            ]
            assert values == [["drew"], [False], [False], [True]]
            assert drawn.history.values(view.margin) == [0]
        assert [(r.won, r.drew, r.lost, r.scored) for r in drawn.records()] == [(0, 1, 0, 7)] * 2
        # However a moment is typed, the field is the same one.
        first, second = home.lead("4q 2:00"), home.lead("Q4 02:00")
        assert first.name == second.name == f"lead(4Q 02:00) for {home.who}"
        one = merged.history.where(first > 0).describe(home.win_rate)
        two = merged.history.where(second > 0).describe(home.win_rate)
        assert one.id == two.id and one.source["where"] == two.source["where"]


def test_a_player_s_games_follow_them_through_a_trade(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = season(db)
        known = at(registry, 7.5)
        ids = {name: known.reading.identity(club("alpha", name)) for name in ("BOS", "NYK", "LAL")}
        jo = known.of(JO)
        assert numbers_of(jo.games) == ["a1", "a2", "a3", "a4", "a5", "b6"]
        games = jo.games
        # Boston for three games and the Lakers for three, on whichever side that team had.
        assert by_game(games, jo.team) == {
            "a1": ids["BOS"],
            "a2": ids["BOS"],
            "a3": ids["BOS"],
            "a4": ids["LAL"],
            "a5": ids["LAL"],
            "b6": ids["LAL"],
        }
        assert games.values(jo.side) == ["home", "home", "away", "home", "home", "away"]
        assert games.values(jo.result) == ["won", "won", "lost", "won", "won", "lost"]
        assert by_game(games, jo.opponent)["a5"] == ids["BOS"]
        told = jo.group_by(jo.team).describe(jo.win_rate, jo.margin)
        rows = {row.key[0]: row for row in told.rows}
        assert {team: rows[ids[team]][jo.win_rate.name].held for team in ("BOS", "LAL")} == {
            "BOS": 2,
            "LAL": 2,
        }
        # Looking back from each game over the ones before it, by start time: which game it
        # was, the days since the last, how that one went and the run they were on.
        assert games.values(jo.game_number) == [1, 2, 3, 4, 5, 6]
        assert games.values(jo.days_since_last) == [None, 1.0, 1.0, 1.0, 1.0, 1.0]
        assert games.values(jo.previous) == [None, "won", "won", "lost", "won", "won"]
        assert games.values(jo.streak) == [0, 1, 2, -1, 1, 2]
        boston = known.of(club("alpha", "BOS"))
        assert boston.games.values(boston.days_since_last) == [None, 1.0, 1.0, 2.0]
        assert boston.games.values(boston.streak) == [0, 1, 2, -1]
        assert boston.games.values(boston.game_number) == [1, 2, 3, 4]
        # A game they took no part in has no place in their run.
        assert by_game(known.history, boston.game_number)["a4"] is None
        after_a_loss = jo.where(jo.previous == "lost").describe(jo.win_rate)
        assert after_a_loss.figure(jo.win_rate.name).held == 1
        split = jo.group_by(jo.previous).sizes()
        assert split == {("won",): 4, ("lost",): 1, (None,): 1}
        # Against the club they left.
        assert numbers_of(jo.where(jo.against(club("beta", "BOS")))) == ["a5"]
        # Either source's name for the player gives the same view.
        assert known.of(JO_BETA).name == jo.name
        assert known.of(JO_BETA).describe(jo.win_rate).id == jo.describe(jo.win_rate).id
        # Before the two sources' players were known to be one, the sixth game was
        # someone else's, and the view says what was known then.
        before = at(registry, 6.5)
        assert numbers_of(before.of(JO).games) == ["a1", "a2", "a3", "a4", "a5"]
        assert before.of(JO).name != jo.name
        sam = known.of(SAM)
        assert (numbers_of(sam.games), sam.games.values(sam.result)) == (["a1"], ["lost"])


def test_a_side_not_on_record_is_missing_and_never_a_loss(tmp_path):
    with Ledger(tmp_path / "bare.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="feed") as w:
            # One game with its sides, one with a player and no sides, one with a player
            # who appeared for no team on record, and one where both teams are theirs.
            w.schedule("alpha", alpha(1), home="BOS", away="NYK")
            w.appear(told("alpha", 1), JO, team=club("alpha", "BOS"), source="alpha")
            w.appear(told("alpha", 2), JO, team=club("alpha", "BOS"), source="alpha")
            w.schedule("alpha", alpha(3), home="BOS", away="NYK")
            w.appear(told("alpha", 3), JO, role="player", source="alpha")
            w.schedule("alpha", alpha(4), home="BOS", away="NYK")
            w.appear(told("alpha", 4), JO, team=club("alpha", "BOS"), source="alpha")
            w.appear(told("alpha", 4), JO, team=club("alpha", "NYK"), role="loan", source="beta")
        merged = registry.at(D).merged(
            {
                "alpha": history(
                    BASKETBALL_RULES, [game(event=alpha(n), start=D) for n in range(1, 5)]
                )
            }
        )
        jo = merged.of(JO)
        assert numbers_of(jo.games) == ["a1", "a2", "a3", "a4"]
        assert jo.games.values(jo.side) == ["home", None, None, None]
        assert jo.games.values(jo.won) == [True, None, None, None]
        assert jo.games.values(jo.opponent)[1:] == [None, None, None]
        told_ = jo.describe(jo.win_rate, jo.loss_rate, jo.margin)
        for measure in (jo.win_rate, jo.loss_rate, jo.margin):
            figure = told_.figure(measure.name)
            assert (figure.n, figure.missing) == (1, 3)
        assert told_.figure(jo.loss_rate.name).value == 0
        split = jo.group_by(jo.side).sizes()
        assert split == {("home",): 1, (None,): 3}
        # None of these games has a start time on record, so none can be placed in order.
        for name in ("game_number", "days_since_last", "previous", "streak"):
            assert jo.games.values(jo.field(name)) == [None] * 4
        assert merged.starts(alpha(1)) is None
        assert merged.side(JO, alpha(2)) is None and merged.took_part(JO, alpha(2))
        assert not merged.took_part(SAM, alpha(2)) and merged.side(SAM, alpha(2)) is None


def test_a_run_of_results_stops_at_a_draw_and_is_unknown_past_an_unknown_result(tmp_path):
    keys = [EventKey("basketball", "nba", "2027", f"r{n}") for n in range(8)]
    # Started in another order than their names: the start times decide.
    days = [5, 0, 1, 2, 3, 4, 6, 7]
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="feed") as w:
            for key, day in zip(keys, days, strict=True):
                if key.event_id == "r3":
                    # No sides on record: the player took part and their result is not known.
                    w.record(Ref.event("alpha", key), starts=(D + day * DAY).isoformat())
                    w.appear(Ref.event("alpha", key), JO, role="player", source="alpha")
                    continue
                home = key.event_id in ("r1", "r2", "r5", "r7")
                sides = ("H", "A") if home else ("A", "H")
                # The first game is first listed for the wrong day, and put right later.
                day = 9 if key.event_id == "r0" else day
                w.schedule("alpha", key, home=sides[0], away=sides[1], starts=D + day * DAY)
        told_ = history(BASKETBALL_RULES, [game(event=key, start=D) for key in keys])
        level = replace(told_.games[4], final=(9, 9), won=0)
        told_ = replace(told_, games=(*told_.games[:4], level, *told_.games[5:]))
        early = registry.at(D).merged({"alpha": told_})
        with registry.write(received=D + DAY, by="feed") as w:
            w.appear(Ref.event("alpha", keys[3]), person("alpha", "H"), role="guest", source="x")
            w.schedule("alpha", keys[0], home="A", away="H", starts=D + 5 * DAY)
        # Until the new day was received the game stood last, and a reading from then says so.
        was = early.of(person("alpha", "H"))
        assert by_game(early.history, was.game_number)["r0"] == 7
        assert early.starts(keys[0]) == D + 9 * DAY
        merged = registry.at(D + DAY).merged({"alpha": told_})
        view = merged.of(person("alpha", "H"))
        rows = sorted(
            zip(
                merged.history.values(view.game_number),
                (g.event.event_id for g in merged.history.games),
                merged.history.values(view.result),
                merged.history.values(view.streak),
                merged.history.values(view.previous),
                merged.history.values(view.days_since_last),
                strict=True,
            )
        )
        # Home sides win these games, and r4 is drawn.
        assert rows == [
            (1, "r1", "won", 0, None, None),
            (2, "r2", "won", 1, "won", 1.0),
            (3, "r3", None, 2, "won", 1.0),
            # After a game whose result for them is not known, the run is not known.
            (4, "r4", "drew", None, None, 1.0),
            # After a draw it starts again from nothing.
            (5, "r5", "won", 0, "drew", 1.0),
            (6, "r0", "lost", 1, "won", 1.0),
            (7, "r6", "lost", -1, "lost", 1.0),
            (8, "r7", "won", -2, "lost", 1.0),
        ]


def test_a_match_that_ended_early_keeps_its_winner_and_has_no_margin(tmp_path):
    key = EventKey("tennis", "atp", "2027", "m1")
    played = tennis_points((HOLD + BREAK) * 3 + "SS", key, first="home")
    retired = Action(
        event=key, sequence=5000, kind="end", period=2, side="home", detail={"reason": "retired"}
    )
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="feed") as w:
            w.schedule("tour", key, home="first", away="second")
        merged = registry.at(D).merged({"tour": history(TENNIS_RULES, [[*played, retired]])})
        first, second = merged.of(person("tour", "first")), merged.of(person("tour", "second"))
        # The first player won the only set played and retired. The other won the match.
        assert first.games.values(first.result) == ["lost"]
        assert second.games.values(second.result) == ["won"]
        for view in (first, second):
            assert view.games.values(view.margin) == [None]
            assert view.games.values(view.points_for) == [None]
            assert view.games.values(view.largest_lead) == [None]
        assert first.games.values(first.lead("end 1S")) == [1]
        assert second.games.values(second.standing("end 1S")) == ["behind"]
        assert first.games.values(first.lead("end 2S")) == [None]
        # In the table the match counts for its winner, and adds no score that stopped part way.
        won, lost = merged.records()
        assert (won.participant, won.won, won.scored, won.conceded) == (second.who, 1, 0, 0)
        assert (lost.participant, lost.lost, lost.no_result) == (first.who, 1, 0)
        gone = replace(merged.history.games[0], won=0)
        unplayed = replace(merged, history=replace(merged.history, games=(gone,)))
        assert [(r.games, r.won, r.lost, r.no_result) for r in unplayed.records()] == [
            (1, 0, 0, 1)
        ] * 2


def test_a_stored_question_about_a_participant_s_games_is_asked_again(tmp_path):
    with Ledger(tmp_path / "identity.sqlite") as db:
        registry = season(db)
        cutoff = D + 7.5 * DAY
        merged = registry.at(cutoff).merged(histories(cutoff))
        jo, boston = merged.of(JO), merged.of(club("alpha", "BOS"))
        # Conditions keep the views they read, however they are combined.
        assert (~jo.won).views == (jo,) and (jo.won & boston.took_part & jo.lost).views == (
            jo,
            boston,
        )
        assert numbers_of(merged.history.where(~jo.won)) == ["a3", "b6"]
        assert numbers_of(merged.history.where(jo.won & boston.lost)) == ["a5"]
        question = Query(
            where=(jo.took_part, ~jo.against(club("alpha", "NYK")) | (jo.lead("halftime") > 0)),
            group_by=(jo.team, jo.standing("end 3q"), jo.margin.cut(0)),
            describe=(jo.win_rate, mean(jo.points_for, "scored"), rate(boston.took_part, "boston")),
        )
        told_then = question.run(merged.history)
        stored = json.loads(json.dumps(told_then.to_dict()))
        # The definition names each view, and each moment in the sport's own words.
        views = {jo.name, boston.name}
        text = json.dumps(stored["definition"])
        assert all(name in text for name in views) and "end 3Q" in text
        assert stored["definition"]["group_by"][0] == {"view": jo.name, "field": "team"}
        pin = db.watermark
        with registry.write(received=D + 2 * DAY, by="backfill") as w:
            w.appear(told("beta", 6), JO, team=club("alpha", "NYK"), role="player", source="alpha")

        def again(reading, *who):
            once_more = reading.merged(histories(cutoff))
            views = [once_more.of(w) for w in who]
            return Query.of(stored["definition"], custom=views).run(once_more.history)

        # Read as the registry stood then, it rebuilds and answers the same to the last figure.
        same = again(registry.at(cutoff, watermark=pin), JO, club("beta", "BOS"))
        assert json.loads(json.dumps(same.to_dict())) == stored and same.id == told_then.id
        # It needs every view it reads, and only views of what was known then will do.
        with pytest.raises(ValueError, match="one participant's view of the games"):
            again(registry.at(cutoff, watermark=pin), JO)
        with pytest.raises(ValueError, match="one participant's view of the games"):
            Query.of(stored["definition"])
        # A field of your own under a view's name does not pass for the view.
        mine = [field(name, lambda game: 1) for name in (jo.name, boston.name)]
        with pytest.raises(ValueError, match="one participant's view of the games"):
            Query.of(stored["definition"], custom=mine)
        with pytest.raises(ValueError, match="knew the same"):
            again(registry.at(cutoff), JO, club("beta", "BOS"))
        # A question asked of another history's games is refused, not answered with nothing.
        elsewhere = history(BASKETBALL_RULES, [game(event=alpha(9), start=D)])
        with pytest.raises(ValueError, match="not one of this merged history's games"):
            Query(describe=(jo.win_rate,)).run(elsewhere)


TEAMS = ["T0", "T1", "T2", "T3"]
PLAYERS = ["p0", "p1", "p2"]
SCORES = st.lists(
    st.lists(
        st.tuples(st.sampled_from(["home", "away"]), st.integers(1, 3)), min_size=1, max_size=4
    ),
    min_size=4,
    max_size=4,
)
FIXTURES = st.lists(
    st.tuples(
        st.permutations(TEAMS).map(lambda t: (t[0], t[1])),
        SCORES,
        st.lists(st.tuples(st.sampled_from(PLAYERS), st.integers(0, 2)), max_size=3),
        st.booleans(),
    ),
    min_size=1,
    max_size=7,
)


@settings(max_examples=40, deadline=None)
@given(fixtures=FIXTURES)
def test_a_view_agrees_with_a_tally_kept_by_hand(tmp_path_factory, fixtures):
    folder = tmp_path_factory.mktemp("relative")
    tally: dict[str, list] = {}
    games = []
    with Ledger(folder / "identity.sqlite") as db:
        registry = Identity(db)
        with registry.write(received=D, by="feed") as w:
            for n, ((home, away), periods, cast, listed) in enumerate(fixtures):
                key = EventKey("basketball", "nba", "2027", f"g{n:02d}")
                shape = [
                    [(side, points, 700 - 100 * i) for i, (side, points) in enumerate(scores)]
                    for scores in periods
                ]
                points = {
                    "home": sum(p for q in periods for s, p in q if s == "home"),
                    "away": sum(p for q in periods for s, p in q if s == "away"),
                }
                if points["home"] == points["away"]:
                    # Basketball has no draws: settle it in the last period.
                    shape[-1].append(("home", 1, 1))
                    points["home"] += 1
                games.append(game(tuple(shape), event=key, start=D))
                ref = Ref.event("alpha", key)
                if listed:
                    w.schedule("alpha", key, home=home, away=away)
                sides = {home: "home", away: "away"}
                for team, side in sides.items():
                    if listed:
                        other = {"home": "away", "away": "home"}[side]
                        row = (
                            key.event_id,
                            side,
                            points[side],
                            points[other],
                            away if side == "home" else home,
                        )
                        tally.setdefault(team, []).append(row)
                seen = set()
                for player, slot in cast:
                    if player in seen:
                        continue
                    seen.add(player)
                    # A player appears for the home team, the away team or a team not playing.
                    team = (home, away, next(t for t in TEAMS if t not in (home, away)))[slot]
                    w.appear(
                        ref, person("alpha", player), team=person("alpha", team), source="alpha"
                    )
                    if listed and slot < 2:
                        side = sides[team]
                        other = {"home": "away", "away": "home"}[side]
                        row = (
                            key.event_id,
                            side,
                            points[side],
                            points[other],
                            away if side == "home" else home,
                        )
                        tally.setdefault(player, []).append(row)
                    else:
                        tally.setdefault(player, []).append((key.event_id, None, None, None, None))
        merged = registry.at(D).merged({"alpha": history(BASKETBALL_RULES, games)})
        for who in [*TEAMS, *PLAYERS]:
            view = merged.of(person("alpha", who))
            rows = tally.get(who, [])
            assert numbers_of(view.games) == sorted(r[0] for r in rows)
            mine = {r[0]: r for r in rows}
            took = view.games
            assert by_game(took, view.side) == {e: r[1] for e, r in mine.items()}
            assert by_game(took, view.points_for) == {e: r[2] for e, r in mine.items()}
            assert by_game(took, view.points_against) == {e: r[3] for e, r in mine.items()}
            assert by_game(took, view.opponent) == {
                e: None if r[4] is None else person("alpha", r[4]).key for e, r in mine.items()
            }
            known = [r for r in rows if r[1] is not None]
            figure = view.describe(view.win_rate).figure(view.win_rate.name)
            assert (figure.held, figure.n, figure.missing) == (
                sum(r[2] > r[3] for r in known),
                len(known),
                len(rows) - len(known),
            )
        # Every game with its sides on record has one winner and one loser among its sides.
        views = [merged.of(person("alpha", team)) for team in TEAMS]
        won = sum(v is True for view in views for v in merged.history.values(view.won))
        lost = sum(v is True for view in views for v in merged.history.values(view.lost))
        assert won == lost == sum(listed for *_, listed in fixtures)


SLICE = 160
"""Games read from the real archive by default. Every game with STATSEYE_FULL_ARCHIVE=1."""


def team(id):
    return Ref("espn", "participant", f"team:{id}")


def athlete(id):
    return Ref("espn", "participant", f"athlete:{id}")


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_real_nba_games_seen_from_each_team_and_player_match_their_box_scores(
    tmp_path, monkeypatch
):
    from research.intermission.archive import summaries

    monkeypatch.chdir(ROOT)
    stored, casts, finals, halves = [], {}, {}, {}
    for prefix in ("previous_", "") if EVERY else ("previous_",):
        found = summaries(prefix)
        for event, _, body in found if EVERY else islice(found, SLICE):
            if event in GAPS:
                continue
            key = EventKey("basketball", "nba", "all", event)
            stored += [a.fact("espn") for a in espn_basketball(body, key)]
            casts[key] = espn_cast(body)
            sides = {t["homeAway"]: t for t in body["header"]["competitions"][0]["competitors"]}
            finals[key] = tuple(int(sides[s]["score"]) for s in ("home", "away"))
            halves[key] = tuple(
                sum(int(float(v["displayValue"])) for v in sides[s]["linescores"][:2])
                for s in ("home", "away")
            )
    assert len(casts) >= (1500 if EVERY else SLICE - len(GAPS))
    # Seventeen box-score rows in the archive give no minutes and do not say the player
    # sat out. Whether they played is not known, and they are not counted as appearing.
    unsaid = sum(p["played"] is None for cast in casts.values() for p in cast["players"])
    assert unsaid == (17 if EVERY else 0)
    # The archive does not say when each game's cast was first known. It is recorded as
    # received now, when it is read, so no earlier cutoff claims to have known it.
    now = datetime.now(UTC)
    with Ledger(tmp_path / "plays.sqlite") as db, Ledger(tmp_path / "identity.sqlite") as names:
        db.append(stored)
        view = db.view(Scope("basketball", "nba", "all"), mode="historical")
        engine = Engine()
        live = FinishLive(BASKETBALL, {"halftime": Finish(110, 30)}, tie_break=0.5)
        engine.register("nba", BASKETBALL, [live], view=view, source="espn", rules=BASKETBALL_RULES)
        registry = Identity(names)
        with registry.write(received=now, by="espn archive", whole=True) as w:
            named = set()
            for key, cast in casts.items():
                game_ref = w.record(Ref.event("espn", key), starts=cast["starts"].isoformat())
                for side, id in cast["sides"].items():
                    w.appear(game_ref, team(id), side=side, source="espn")
                    if id not in named:
                        named.add(id)
                        w.record(team(id), name=cast["teams"][id]["name"])
                for player in cast["players"]:
                    if player["played"]:
                        w.appear(
                            game_ref,
                            athlete(player["id"]),
                            team=team(player["team"]),
                            role="starter" if player["starter"] else "reserve",
                            source="espn",
                        )
        merged = engine.merged(registry.at(now), "nba")
        assert set(merged.events) == set(casts) and not merged.history.unfinished
        assert not merged.shared and not merged.disagreements
        # A tally kept straight from each summary's header and box score.
        teams: dict[str, dict[str, int]] = {}
        players: dict[tuple[str, str], dict[str, int]] = {}
        for key, cast in casts.items():
            for side, id in cast["sides"].items():
                mine, theirs = finals[key] if side == "home" else finals[key][::-1]
                half = halves[key][0] - halves[key][1]
                half = half if side == "home" else -half
                row = {
                    "games": 1,
                    "won": mine > theirs,
                    "home": side == "home",
                    "home_won": side == "home" and mine > theirs,
                    "for": mine,
                    "against": theirs,
                    "led_at_half": half > 0,
                    "led_and_won": half > 0 and mine > theirs,
                }
                held = teams.setdefault(id, dict.fromkeys(row, 0))
                for name, value in row.items():
                    held[name] += value
                for player in cast["players"]:
                    if player["team"] == id and player["played"]:
                        record = players.setdefault((player["id"], id), {"games": 0, "won": 0})
                        record["games"] += 1
                        record["won"] += mine > theirs
        assert merged.participants() == tuple(sorted(team(id).key for id in teams))
        assert len(teams) == 30
        table = {r.participant: r for r in merged.records()}
        assert {
            who: (r.games, r.won, r.lost, r.scored, r.conceded, r.drew, r.no_result)
            for who, r in table.items()
        } == {
            team(id).key: (
                h["games"],
                h["won"],
                h["games"] - h["won"],
                h["for"],
                h["against"],
                0,
                0,
            )
            for id, h in teams.items()
        }
        order = [(r.lost - r.won, r.conceded - r.scored, r.participant) for r in merged.records()]
        assert order == sorted(order)
        for id, held in teams.items():
            view_ = merged.of(team(id))
            told_ = view_.describe(
                view_.win_rate, view_.at_home, view_.points_for, view_.points_against
            )
            won = told_.figure(view_.win_rate.name)
            assert (won.held, won.n, won.missing) == (held["won"], held["games"], 0)
            assert told_.figure(view_.at_home.name).held == held["home"]
            assert round(told_.figure(view_.points_for.name).value * held["games"]) == held["for"]
            against = told_.figure(view_.points_against.name).value
            assert round(against * held["games"]) == held["against"]
            at_home = view_.where(view_.at_home).describe(view_.win_rate)
            assert at_home.figure(view_.win_rate.name).held == held["home_won"]
            ahead = view_.where(view_.lead("halftime") > 0).describe(view_.win_rate)
            led = ahead.figure(view_.win_rate.name)
            assert (led.n, led.held) == (held["led_at_half"], held["led_and_won"])
        # Looking back: each team's games in order of tip-off, the gap to the one before
        # and the run coming in, against the same worked out from the headers alone.
        nights = 0
        for id in teams:
            mine = sorted(
                (cast["starts"], key) for key, cast in casts.items() if id in cast["sides"].values()
            )
            expected, run, before = {}, 0, None
            for number, (start, key) in enumerate(mine, 1):
                side = "home" if casts[key]["sides"]["home"] == id else "away"
                scored, conceded = finals[key] if side == "home" else finals[key][::-1]
                gap = None if before is None else (start - before).total_seconds() / 86400
                expected[key.event_id] = (number, gap, run)
                won = scored > conceded
                run = (run + 1 if run > 0 else 1) if won else (run - 1 if run < 0 else -1)
                before = start
            view_ = merged.of(team(id))
            found = zip(
                (g.event.event_id for g in view_.games.games),
                view_.games.values(view_.game_number),
                view_.games.values(view_.days_since_last),
                view_.games.values(view_.streak),
                strict=True,
            )
            assert {event: row for event, *row in found} == {
                event: list(row) for event, row in expected.items()
            }
            quick = view_.where(view_.days_since_last < 1.5)
            assert len(quick) == sum(g is not None and g < 1.5 for _, g, _ in expected.values())
            nights += len(quick)
        # The second night of two in a row: 546 of the archive's 3,158 team-games.
        assert nights == 546 if EVERY else nights >= 20
        # Every player's games, by the team they appeared for. Some changed teams.
        by_player: dict[str, dict[str, dict[str, int]]] = {}
        for (who, id), record in players.items():
            by_player.setdefault(who, {})[team(id).key] = record
        moved = [who for who, held in by_player.items() if len(held) > 1]
        assert len(moved) >= (20 if EVERY else 0)
        for who in sorted(by_player) if EVERY else sorted(by_player)[:60] + moved:
            view_ = merged.of(athlete(who))
            split = view_.group_by(view_.team).describe(view_.win_rate)
            assert {
                row.key[0]: {
                    "games": row.games,
                    "won": row[view_.win_rate.name].held,
                }
                for row in split.rows
            } == by_player[who]
            assert all(row[view_.win_rate.name].missing == 0 for row in split.rows)


def test_a_summary_s_cast_is_read_as_the_source_gives_it():
    def row(id, starter=False, sat_out=False, stats=("12", "4")):
        return {
            "athlete": {"id": id, "displayName": f"Player {id}"},
            "starter": starter,
            "didNotPlay": sat_out,
            "stats": list(stats),
        }

    summary = {
        "header": {
            "competitions": [
                {
                    "date": "2025-10-21T23:30Z",
                    "neutralSite": True,
                    # The away side is listed first here. Its label says which it is.
                    "competitors": [
                        {"homeAway": "away", "team": {"id": "10", "abbreviation": "HOU"}},
                        {"homeAway": "home", "team": {"id": "25", "displayName": "Thunder"}},
                    ],
                }
            ]
        },
        "boxscore": {
            "players": [
                {
                    "team": {"id": "10"},
                    "statistics": [
                        {
                            "names": ["MIN", "PTS"],
                            "athletes": [
                                row("1", starter=True),
                                row("2", sat_out=True, stats=()),
                                row("3", sat_out=True, stats=("0", "0")),
                                row("4", stats=("--", "0")),
                            ],
                        }
                    ],
                }
            ]
        },
    }
    cast = espn_cast(summary)
    assert cast["sides"] == {"home": "25", "away": "10"} and cast["neutral"]
    assert cast["starts"] == datetime(2025, 10, 21, 23, 30, tzinfo=UTC)
    assert cast["teams"]["10"] == {"short": "HOU", "name": None}
    assert [(p["id"], p["starter"], p["played"], p["minutes"]) for p in cast["players"]] == [
        ("1", True, True, 12),
        ("2", False, False, None),
        ("3", False, False, None),
        ("4", False, None, None),
    ]
    assert {p["team"] for p in cast["players"]} == {"10"}
    summary["boxscore"]["players"][0]["team"]["id"] = "99"
    with pytest.raises(ValueError, match="team 99, which is not a side"):
        espn_cast(summary)
    summary["header"]["competitions"][0]["competitors"][0]["homeAway"] = "home"
    with pytest.raises(ValueError, match="one home and one away side"):
        espn_cast(summary)
