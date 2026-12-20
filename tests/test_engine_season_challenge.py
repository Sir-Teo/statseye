"""A few predictions at a time: how they are picked, when they are settled, and what they score."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_travel import (
    DATA,
    DRAWS,
    WARRIORS,
    Wall,
    ahead,
    bare,
    canonical,
    four,
    instant,
    noons,
    real,
    refused,
    say,
    seen,
    soccer,
    stamp,
    travel,
    until,
)

from statseye.engine.season import challenge, settle
from statseye.engine.season.places import exhibit
from statseye.engine.season.predictions import _Asker
from statseye.engine.season.snapshot import Result
from statseye.engine.season.travel import Traveller, questions

assert four and soccer and real  # The seasons of the travelled ones, as fixtures here too.


@pytest.fixture(scope="module")
def tennis(tmp_path_factory):
    return exhibit(tmp_path_factory.mktemp("tennis") / "tennis.sqlite", "tennis")


def week(place, at, **how):
    """Somebody on a season with a few more predictions each week."""
    how.setdefault("warm", False)
    team = how.pop("team", None) or place.records.competition.ids[0]
    app = Traveller([place], **how)
    app.act({"do": "begin", "at": at})
    app.act({"do": "choose", "team": team, "remembers": "no", "week": True,
             "what": questions(place.records.competition)[0]["what"]})  # fmt: skip
    return app


def all_of(app, chance=0.6, **more):
    """An answer to the question and to all that was asked with it."""
    also = [
        {"ask": a["id"], "chance": chance, "basis": ["feeling"], **more} for a in app.round.pending
    ]
    return app.act({"do": "estimate", "chance": chance, "change": "a defeat", "also": also})["data"]


def rows(told):
    return {x["id"]: x for x in told["challenge"]["rows"]}


# Whether it came about, by the results alone.


@pytest.mark.parametrize("sport", ["four", "soccer", "tennis"])
def test_what_is_settled_is_so_in_every_season_that_can_still_be(sport, request):
    """Nothing is called settled that a simulated season has otherwise, and at the end of a
    season that is all there, everything is."""
    from statseye.engine.season.application import Application

    place = request.getfixturevalue(sport)
    app, rules = Application([place]), place.records.competition
    asked = [q["what"] for q in questions(rules)]
    counts, steps = [], 32 if sport == "four" else 8
    for k in range(1, steps + 1):
        at = place.start + (place.end - place.start) * k / steps
        world = app.world(app.select({"cutoff": stamp(at), "draws": DRAWS}))
        if world.refused:
            continue
        ask, n = _Asker(world.future), 0
        for team in rules.ids:
            for what in asked:
                came = settle.came_about(world.future.season, team, what)
                chance = ask("chance", ask.outcome(team, what))["value"]
                assert came == "open" or chance == (came == "yes"), (at, team, what, came, chance)
                n += came != "open"
        counts.append(n)
    assert counts == sorted(counts) and counts[-1] > 0
    if sport == "four":
        assert counts[-1] == len(rules.ids) * len(asked)


def test_a_real_season_settles_as_it_went(real):
    at = lambda day: real.read(instant(f"{day}T16:00:00Z")).season  # noqa: E731
    came = lambda day, what: settle.came_about(at(day), WARRIORS, what)  # noqa: E731
    assert [came(d, "reaches first_round") for d in ("2026-02-01", "2026-04-13", "2026-04-19")] == [
        "open", "open", "no"]  # fmt: skip
    assert [came(d, "reaches play_in") for d in ("2026-02-01", "2026-04-13")] == ["open", "yes"]
    assert came("2026-04-19", "champion") == "no"
    # One defeat in a series is not the end of it.
    april = at("2026-04-24")
    lost = {t: sum((f.result.winner > 0) != (f.home == t) for f in april.after("playoffs")
                   if t in f.sides and f.result) for t in april.competition.ids}  # fmt: skip
    some = [t for t, n in lost.items() if 0 < n < 4]
    assert len(some) >= 8
    for t in some:
        assert settle.came_about(april, t, "reaches conference_semifinals") in ("open", "yes")
    last = real.read(real.end).season
    won = [t for t in last.competition.ids if settle.came_about(last, t, "champion") == "yes"]
    field = [t for t in last.competition.ids
             if settle.came_about(last, t, "reaches first_round") == "yes"]  # fmt: skip
    assert len(won) == 1 and len(field) == 16 and won[0] in field
    # While games are owed and not listed nobody has a place for sure.
    november = real.read(instant("2025-11-30T17:00:00Z")).season
    listed = replace(november, fixtures=tuple(f for f in november.fixtures if f.id < "0022501201"))
    assert listed.audit().short and settle.places(listed, WARRIORS) == (1, 15)


def _ways(season, team, worth):
    """The best and the worst place a team has in any way the games left can go, a tie for it
    falling the better way and the worse."""
    from itertools import product

    ids, left = season.competition.ids, season.remaining
    has = {t: row.won * worth[0] + row.drew * worth[1] for t, row in season.table().items()}
    best, worst = len(ids), 1
    for way in product((1, 0, -1) if worth[1] else (1, -1), repeat=len(left)):
        got = dict(has)
        for f, w in zip(left, way, strict=True):
            for side, sign in ((f.home, 1), (f.away, -1)):
                got[side] += worth[1] if w == 0 else worth[0] if w == sign else 0
        best = min(best, 1 + sum(got[t] > got[team] for t in ids if t != team))
        worst = max(worst, 1 + sum(got[t] >= got[team] for t in ids if t != team))
    return best, worst


def _played(season, keep, rng):
    """A season with every game but a few of them over, however they went."""
    left = {f.id for f in rng.sample(list(season.regular), keep)}
    return replace(season, fixtures=tuple(
        f if f.id in left or f.stage != "regular" else
        replace(f, status="settled", result=Result(rng.choice((1, 1, 0, -1) if
                season.competition.draws else (1, -1))))
        for f in season.fixtures))  # fmt: skip


def test_the_places_left_are_those_some_way_gives(four, soccer):
    """Counted by going through every way, with the last games of invented tables."""
    import random

    rng, narrowed = random.Random(5), 0
    start = four.read(four.start).season
    for _ in range(12):
        season = _played(start, 5, rng)
        for t in season.competition.ids:
            assert settle.places(season, t) == _ways(season, t, (1, 0)), t
    long = soccer.read(soccer.start).season
    for _ in range(6):
        season = _played(long, 4, rng)
        for t in season.competition.ids:
            exact = _ways(season, t, (3, 1))
            assert settle.places(season, t) == exact
            loose = settle._by_count(season, t, season.competition.ids)
            assert loose[0] <= exact[0] <= exact[1] <= loose[1]
            narrowed += loose != (1, 20)
        # Where games are owed that nobody lists there is no telling.
        gone = season.remaining[0].id
        short = replace(season, fixtures=tuple(f for f in season.fixtures if f.id != gone))
        assert settle.places(short, season.competition.ids[0]) == (1, 20)
    assert narrowed > 60


def test_what_no_team_can_do_is_refused(four, soccer):
    season = four.read(four.start).season
    with pytest.raises(KeyError, match="nothing a team here can do"):
        settle.came_about(season, "corran", "reaches the moon")
    refused("", settle.came_about, soccer.read(soccer.start).season, "brinmouth", "reaches final")


def test_a_place_in_a_long_table_by_points_is_bounded_by_what_each_can_get(soccer):
    """There are too many ways to look at each, so it is each team's own most and least."""
    ids = soccer.records.competition.ids
    span, found, before = soccer.end - soccer.start, [], {t: (1, len(ids)) for t in ids}
    for k in (2, 20, 22, 24):
        season = soccer.read(soccer.start + span * k / 24).season
        assert len(season.remaining) > 12
        now = {t: settle.places(season, t) for t in ids}
        # Less is open the later it is, and where somebody stands is always one of the places left.
        assert all(before[t][0] <= now[t][0] <= now[t][1] <= before[t][1] for t in ids)
        at = 1
        for order in season.standings().orders.values():
            for held in order:
                assert all(now[t][0] <= at + len(held) - 1 and at <= now[t][1] for t in held)
                at += len(held)
        found.append(sum(worst - best for best, worst in now.values()))
        before = now
    assert found[0] == len(ids) * (len(ids) - 1) and found[-1] < found[0]


# What is asked.


def test_what_is_asked_goes_by_the_table_and_the_schedule_of_that_day(four, soccer, tmp_path):
    for n, place in enumerate((four, soccer)):
        at = instant(noons(place, 9)[0])
        season, team = place.read(at).season, place.records.competition.ids[1]
        what = questions(season.competition)[0]["what"]
        less = until(place, at, tmp_path / f"{n}.sqlite").read(at).season
        asked = challenge.asks(season, team, what, opening=True)
        assert asked == challenge.asks(less, team, what, opening=True)
        by = {a["rule"]: a for a in asked}
        assert list(by) == [r for r in challenge.RULES if r in by] and "own" in by
        own = [f.id for f in ahead(season, team, 7)]
        assert by["own"]["games"] == own and by["own"]["least"] == len(own) // 2 + 1
        shares = {t: challenge.share(r) for t, r in season.table().items()}
        assert by["rival"]["team"] != team and by["rival"]["what"] == what
        nearest = min(abs(shares[t] - shares[team]) for t in shares if t != team)
        assert abs(shares[by["rival"]["team"]] - shares[team]) == pytest.approx(nearest)
        games = [f for f in season.fixtures if f.starts and at < f.starts <= at + timedelta(days=7)
                 and f.remaining and team not in f.sides]  # fmt: skip
        gap = lambda f: abs(shares[f.home] - shares[f.away])  # noqa: B023, E731
        if games:
            even = season.fixture(by["even"]["games"][0])
            assert even in games and gap(even) == pytest.approx(min(map(gap, games)))
        if "apart" in by:
            apart = season.fixture(by["apart"]["games"][0])
            rest = [f for f in games if f.id != even.id]
            assert apart in rest and gap(apart) == pytest.approx(max(map(gap, rest)))
            assert shares[by["apart"]["team"]] == max(shares[t] for t in apart.sides)
        # No game is asked about twice.
        ids = [id for a in asked for id in a["games"]]
        assert len(ids) == len(set(ids))
        assert "rival" not in [a["rule"] for a in challenge.asks(season, team, what)]


def test_no_game_is_asked_about_twice_also_when_there_are_few(four):
    """Towards the end there is one other game in a week, or none."""
    rules, numbers = four.records.competition, set()
    for at in noons(four, *range(0, 33)):
        asked = challenge.asks(four.read(min(instant(at), four.end)).season, "corran", "champion")
        ids = [id for a in asked for id in a["games"]]
        assert len(ids) == len(set(ids))
        numbers.add(tuple(a["rule"] for a in asked))
    assert ("own", "even") in numbers and ("own", "even", "apart") in numbers and () in numbers
    assert rules


def test_nothing_is_asked_where_no_game_is_to_come(four):
    assert challenge.asks(four.read(four.end).season, "corran", "champion") == []


def test_a_game_that_is_called_off_settles_nothing_by_itself(four):
    season = four.read(four.start).season
    one, two, three = ahead(season, "corran")[:3]
    won = lambda f, t="corran": replace(f, status="settled",  # noqa: E731
                                        result=Result(1 if f.home == t else -1))  # fmt: skip
    lost = lambda f: won(f, f.away if f.home == "corran" else f.home)  # noqa: E731
    off = lambda f: replace(f, status="canceled", result=None)  # noqa: E731
    ask = {"kind": "games", "team": "corran", "games": [one.id, two.id, three.id], "least": 2}

    def stands(*games, **more):
        put = {f.id: f for f in games}
        held = replace(season, fixtures=tuple(put.get(f.id, f) for f in season.fixtures))
        return challenge.stands(ask | more, held)

    assert stands() == "open" and stands(won(one), won(two)) == "yes"
    assert stands(lost(one), lost(two)) == "no"
    assert stands(won(one), won(two), off(three)) == "yes"
    assert stands(lost(one), lost(two), off(three)) == "no"
    assert stands(won(one), lost(two), off(three)) == "void"  # The third would have settled it.
    assert stands(won(one), off(three)) == "open"
    assert stands(off(one), games=[one.id], least=1) == "void"


# What an answer scores.


def test_an_answer_is_scored_by_how_far_it_was_from_what_came():
    assert challenge.score({"chance": 0.7}, True) == pytest.approx({"low": 0.09, "high": 0.09})
    assert challenge.score({"chance": 0.7}, False) == pytest.approx({"low": 0.49, "high": 0.49})
    assert challenge.score({"chance": 0.0}, False) == {"low": 0, "high": 0}
    # A range gets what its ends would, and no point in it is picked for somebody.
    told = challenge.score({"chance": None, "low": 0.5, "high": 0.8}, True)
    assert told == pytest.approx({"low": 0.04, "high": 0.25})
    told = challenge.score({"low": 0.5, "high": 0.8}, False)
    assert told == pytest.approx({"low": 0.25, "high": 0.64})


def test_only_answers_that_knew_nothing_count_and_games_are_not_counted_twice():
    said = lambda chance, **more: {"chance": chance, "passed": False, "before_forecast": True,  # noqa: E731
                                   "before_results": True, **more}  # fmt: skip
    games = lambda *ids: {"kind": "games", "games": list(ids)}  # noqa: E731
    told = challenge.tally([
        {"ask": games("a", "b"), "said": said(0.5), "stands": "yes"},
        {"ask": games("b"), "said": said(1.0), "stands": "yes"},
        {"ask": {"kind": "season", "games": []}, "said": said(0.5), "stands": "no"},
        {"ask": games("c"), "said": said(1.0, before_forecast=False), "stands": "no"},
        {"ask": games("d"), "said": said(1.0, before_results=False), "stands": "no"},
        {"ask": games("e"), "said": said(1.0), "stands": "open"},
        {"ask": games("f"), "said": said(1.0), "stands": "void"},
        {"ask": games("g"), "said": said(None, passed=True), "stands": "no"},
        {"ask": games("h"), "said": None, "stands": "no"},
    ])  # fmt: skip
    assert told == {"settled": 5, "counted": 3, "aided": 2, "games": 2, "season": 1, "came": 2,
                    "score": pytest.approx({"low": 0.5 / 3, "high": 0.5 / 3})}  # fmt: skip
    nothing = challenge.tally([])
    assert nothing["counted"] == 0 and nothing["score"] is None


# The steps.


def test_all_that_is_asked_is_answered_or_passed_before_the_forecast(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    asked = app.round.pending
    assert [a["rule"] for a in asked][0] == "own" and len(asked) >= 3
    good = [{"ask": a["id"], "chance": 0.4, "basis": ["form", "strength"]} for a in asked]
    for also, why in (
        ((), f"{len(asked)} more are asked"),
        (good[1:], "1 more is asked"),
        ([*good, good[0]], "answered twice"),
        ([*good, {"ask": "9.9", "chance": 0.5, "basis": ["form"]}], "is not asked here"),
        ([{**good[0], "chance": 1.2}, *good[1:]], "from 0 to 100%"),
        ([{**good[0], "basis": []}, *good[1:]], "what each answer rests on"),
        ([{**good[0], "basis": ["luck"]}, *good[1:]], "rests on some of"),
        ([{**good[0], "basis": "form"}, *good[1:]], "rests on some of"),
        ([{**good[0], "odds": 2}, *good[1:]], "takes no odds"),
        (["x"], "a list of them"), ("x", "a list of them"),
    ):  # fmt: skip
        refused(why, app.act, {"do": "estimate", "chance": 0.5, "change": "a defeat", "also": also})
    assert app.round.locked and len(app.journal.steps) == 2
    also = [{"ask": asked[0]["id"], "low": 0.4, "high": 0.7, "why": " two at home "},
            {"ask": asked[1]["id"], "passed": True}, *good[2:]]  # fmt: skip
    app.act(
        {"do": "estimate", "chance": 0.5, "change": "a defeat", "basis": ["people"], "also": also}
    )
    said = {s["ask"]: s for s in app.round.said}
    assert len(said) == len(asked) and not app.round.locked and not app.round.pending
    assert (said[asked[0]["id"]]["why"], said[asked[0]["id"]]["basis"]) == ("two at home", [])
    assert said[asked[1]["id"]]["passed"] and app.round.answers[0]["basis"] == ["people"]
    assert said[asked[2]["id"]]["basis"] == ["strength", "form"]  # In the order they are listed.
    assert all(s["before_forecast"] and s["before_results"] for s in said.values())
    # The forecast of each is of the moment it was asked at.
    told = seen(app, "reveal")["challenge"]
    assert [x["id"] for x in told] == [a["id"] for a in asked]
    assert all([y["at"] for y in x["stops"]] == [at] for x in told)
    made = _Asker(app.world(app.select({"draws": DRAWS})).future)
    (game,) = (a for a in asked if a["rule"] == "even")
    chance = made("chance", f"beats({made.called(game['team'])}, {json.dumps(game['games'][0])})")
    assert next(x for x in told if x["id"] == game["id"])["stops"][0]["value"] == chance["value"]


def test_to_look_without_an_answer_passes_all_of_it(four):
    (at,) = noons(four, 4)
    app = week(four, at)
    n = len(app.round.pending)
    app.act({"do": "skip"})
    assert n and [s["passed"] for s in app.round.said] == [True] * n and not app.round.pending
    told = seen(app)["challenge"]
    assert told["tally"]["counted"] == 0 and all(x["score"] is None for x in told["rows"])


def test_more_is_asked_once_the_last_games_are_over_and_not_before(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    first = list(app.round.asks)
    all_of(app)
    app.act({"do": "advance", "by": "day"})
    season = app.at(app.clock.now)
    left = [a for a in first if a["kind"] == "games" and challenge.stands(a, season) == "open"]
    assert left and app.round.asks == first  # One of them is still to be played.
    app.act({"do": "estimate", "chance": 0.5})
    app.act({"do": "advance", "by": "week"})
    more = app.round.asks[len(first) :]
    assert more and all(a["at"] == stamp(app.clock.now) for a in more)
    assert "rival" not in [a["rule"] for a in more]
    assert len({a["id"] for a in app.round.asks}) == len(app.round.asks)
    all_of(app)
    # Where the clock has been nothing is asked anew.
    n, there = len(app.round.asks), stamp(app.clock.now)
    app.act({"do": "rewind", "to": at})
    assert not app.round.pending and len(seen(app)["challenge"]["rows"]) == 1 + len(first)
    app.act({"do": "advance", "to": there})
    assert len(app.round.asks) == n
    # Going back before they are answered leaves them to be answered there, and nowhere else.
    app.act({"do": "skip"}) if app.round.locked else None
    app.act({"do": "advance", "by": "week"})
    assert app.round.pending
    app.act({"do": "rewind", "to": at})
    assert not app.round.pending
    say(app, 0.3)
    # Nobody who asked for one question gets more.
    plain = travel(four, at)
    say(plain)
    plain.act({"do": "advance", "by": "week"})
    assert plain.round.asks == [] and len(seen(plain)["challenge"]["rows"]) == 1


def test_what_came_is_told_with_its_score_and_by_the_clock_alone(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran", wall=Wall())
    asked = list(app.round.asks)
    all_of(app, 0.8)
    told = rows(seen(app))
    assert all(x["stands"] == "open" and x["score"] is None for x in told.values())
    app.act({"do": "advance", "by": "week"})
    whole = seen(app)
    told, season = rows(whole), app.at(app.clock.now)
    over = 0
    for a in asked:
        x = told[a["id"]]
        assert x["stands"] == challenge.stands(a, season)
        if a["kind"] == "games":
            over += x["stands"] in ("yes", "no")
            assert instant(at) < instant(x["settled"]) <= app.clock.now
            assert x["score"]["low"] == pytest.approx(0.04 if x["stands"] == "yes" else 0.64)
    assert over == whole["challenge"]["tally"]["counted"] >= 2
    mean = sum(told[a["id"]]["score"]["low"] for a in asked if a["kind"] == "games") / over
    assert whole["challenge"]["tally"]["score"]["low"] == pytest.approx(mean)
    # It is told while the new question is still open, and no chance of a forecast is in it.
    assert app.round.locked and '"value"' not in json.dumps(whole)
    # Back where it was asked, it is open again.
    all_of(app)
    app.act({"do": "rewind", "to": at})
    back = rows(seen(app))
    assert set(back) == {"main", *(a["id"] for a in asked)}
    assert {x["stands"] for x in back.values()} == {"open"}


def test_a_prediction_half_way_is_forecast_by_what_it_still_needs(four):
    (at,) = noons(four, 4)
    wins = []
    for team in four.records.competition.ids:
        app = week(four, at, team=team)
        own = app.round.asks[0]
        all_of(app)
        left = own["games"]
        for _ in range(7):
            app.act({"do": "advance", "by": "day"})
            season = app.at(app.clock.now)
            left = [id for id in own["games"] if season.fixture(id).remaining]
            app.act({"do": "skip"})
            if len(left) < len(own["games"]):
                break
        if challenge.stands(own, season) != "open":
            continue
        won = sum((season.fixture(id).result.winner > 0) == (season.fixture(id).home == team)
                  for id in own["games"] if id not in left)  # fmt: skip
        stops = next(x for x in seen(app, "reveal")["challenge"] if x["id"] == own["id"])["stops"]
        made = _Asker(app.world(app.select({"draws": DRAWS})).future)
        game = [f"beats({made.called(team)}, {json.dumps(x)})" for x in left]
        words = " and ".join(game) if own["least"] - won == len(game) else " or ".join(game)
        assert stops[-1]["at"] == stamp(app.clock.now)
        assert stops[-1]["value"] == made("chance", words)["value"]
        # Once it is settled there is no forecast of it, and no answer to it is taken.
        app.act({"do": "advance", "by": "week"})
        late = [{"ask": own["id"], "chance": 0.9, "basis": ["form"]}]
        refused("settled already", app.act, {"do": "estimate", "chance": 0.5, "also": late})
        all_of(app)
        later = next(x for x in seen(app, "reveal")["challenge"] if x["id"] == own["id"])["stops"]
        assert later == stops
        wins.append(won)
    assert 0 in wins and 1 in wins


def test_the_question_itself_is_settled_and_scored_like_the_rest(four):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran", what="champion")
    say(app, 0.9)
    app.act({"do": "advance", "to": stamp(four.end)})
    say(app, 0.5)
    x = rows(seen(app))["main"]
    won = settle.came_about(app.at(app.clock.now), "corran", "champion")
    assert x["stands"] == won in ("yes", "no")
    # By the first answer. The last was given with the season over.
    assert x["score"]["low"] == pytest.approx(0.01 if won == "yes" else 0.81)
    assert [s["chance"] for s in x["said"]] == [0.9, 0.5]


def test_whether_it_went_as_reasoned_is_said_once_it_is_settled(four, tmp_path):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran", folder=tmp_path)
    own, even, *_ = app.round.asks
    also = [{"ask": a["id"], "passed": True} if a["id"] == even["id"] else
            {"ask": a["id"], "chance": 0.5, "basis": ["form"]} for a in app.round.asks]  # fmt: skip
    app.act({"do": "estimate", "chance": 0.5, "change": "x", "also": also})
    refused("not settled yet", app.act, {"do": "mark", "ask": own["id"], "held": "yes"})
    app.act({"do": "advance", "by": "week"})
    for step, why in (
        ({"ask": own["id"], "held": "maybe"}, "whether it went as you reasoned"),
        ({"ask": "7.7", "held": "yes"}, "is not asked here"),
        ({"ask": even["id"], "held": "yes"}, "you gave no answer"),
        ({"ask": "main", "held": "yes"}, "not settled yet"),
    ):
        refused(why, app.act, {"do": "mark", **step})
    app.act({"do": "mark", "ask": own["id"], "held": "yes"})
    app.act({"do": "mark", "ask": own["id"], "held": "no"})  # Somebody thinks again.
    assert rows(seen(app))[own["id"]]["mark"] == "no"
    again = Traveller([four], folder=tmp_path, warm=False)
    assert again.rounds == app.rounds and seen(again) == seen(app)
    all_of(app)
    app.act({"do": "rewind", "to": at})
    assert rows(seen(app))[own["id"]]["mark"] is None  # Then nobody knew.


def test_another_go_asks_the_same_again(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    first = [{k: v for k, v in a.items() if k != "id"} for a in app.round.asks]
    all_of(app)
    app.act({"do": "advance", "by": "week"})
    app.act({"do": "reset"})
    assert [{k: v for k, v in a.items() if k != "id"} for a in app.round.asks] == first
    assert app.round.week and app.round.locked and len(app.round.pending) == len(first)
    all_of(app)
    assert not any(s["before_results"] for s in app.round.said)
    app.act({"do": "advance", "by": "week"})
    tally = seen(app)["challenge"]["tally"]
    assert tally["counted"] == 0 and tally["aided"] >= 2 and tally["score"] is None


@pytest.mark.parametrize("sport", ["four", "soccer"])
def test_a_challenge_holds_nothing_of_what_came_later(sport, request, tmp_path):
    place = request.getfixturevalue(sport)
    at, later = noons(place, 11, 18)
    less = until(place, instant(later), tmp_path / "less.sqlite")
    team = place.records.competition.ids[1]
    wall = Wall()
    both = [week(p, at, team=team, wall=wall) for p in (place, less)]
    for step in (None, {"do": "advance", "to": later}, None):
        one, two = (bare(all_of(a) if step is None else a.act(step)["data"]) for a in both)
        assert canonical(one) == canonical(two)
    one, two = (bare(seen(a, "reveal")) for a in both)
    assert canonical(one) == canonical(two) and len(one["challenge"]) == len(both[0].round.asks)


def test_the_page_says_what_a_score_is_and_is_not():
    from statseye.engine.season import server

    page = server.shell()
    assert "0 is best, 1 is worst, and always saying 50% gets 0.25." in page
    assert "That is far too few to say how good you are at it." in page
    assert "It is not scored here. A chance that was right can come out wrong." in page


assert DATA
