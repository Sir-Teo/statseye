"""How somebody has done over many rounds, and what is not said of it."""

import json
import random
from dataclasses import replace
from datetime import timedelta
from itertools import product

import pytest

pytest.importorskip("numpy")

from test_engine_season_challenge import all_of, week
from test_engine_season_travel import (
    Wall,
    ahead,
    four,
    instant,
    noons,
    refused,
    say,
    seen,
    soccer,
    stamp,
    travel,
)

from statseye.engine.season import record as module
from statseye.engine.season import server
from statseye.engine.season.application import Application
from statseye.engine.season.travel import Traveller

assert four and soccer


# The numbers.


def test_the_chance_of_each_number_is_the_one_every_way_comes_to():
    chances = [0.1, 0.5, 0.7, 0.7, 0.95]
    by = [0.0] * 6
    for way in product((0, 1), repeat=5):
        p = 1.0
        for x, w in zip(chances, way, strict=True):
            p *= x if w else 1 - x
        by[sum(way)] += p
    held = module.ways(chances)
    assert held == pytest.approx(by) and sum(held) == pytest.approx(1)
    for doubt in (0.01, 0.05, 0.3):
        low, high = module.likely(chances, doubt)
        assert sum(by[:low]) <= doubt / 2 < sum(by[: low + 1])
        assert sum(by[high + 1 :]) <= doubt / 2 < sum(by[high:])
    for k in range(6):
        assert module.odd(chances, k) == pytest.approx(
            min(1, 2 * min(sum(by[: k + 1]), sum(by[k:])))
        )
    assert module.ways([]) == [1.0] and module.likely([]) == (0, 0)
    assert module.likely([1.0, 1.0, 0.0]) == (2, 2)


def test_somebody_whose_chances_are_right_is_seldom_called_odd():
    """With every habit looked at together, one time in twenty at most."""
    rng, called = random.Random(7), 0
    for _ in range(300):
        rows = []
        for _ in range(60):
            p = rng.choice((0.2, 0.35, 0.5, 0.65, 0.8, 0.92))
            rows.append(row(p, rng.random() < p, rule=rng.choice(("own", "even", "apart")),
                            home=rng.random() < 0.5, basis=[rng.choice(("form", "feeling"))]))  # fmt: skip
        called += any(h.get("off") for h in module.habits(rows))
    assert called <= 0.05 * 300


def row(p, came, *, rule="even", home=True, basis=("form",), kind="games", low=None, high=None):
    return {"chance": p, "low": low, "high": high, "came": came, "home": home, "basis": list(basis),
            "ask": {"rule": rule, "kind": kind}}  # fmt: skip


def habit(rows, key):
    return next(h for h in module.habits(rows) if h["key"] == key)


def test_a_habit_is_told_by_what_the_persons_own_chances_come_to():
    rows = [row(0.8, k < 2, rule="own", home=k % 2 == 0) for k in range(12)]
    own = habit(rows, "own")
    assert own["answers"] == 12 and own["expected"] == pytest.approx(9.6) and own["came"] == 2
    assert own["off"] == "fewer" and own["odd"] < 0.001 and own["low"] > 2
    # It is told of the side at home, whichever side the question was about.
    home = habit([row(0.8, True, home=False) for _ in range(12)], "home")
    assert home["expected"] == pytest.approx(0.2 * 12) and home["came"] == 0
    away = habit([row(0.2, True, home=False) for _ in range(12)], "home")
    assert away["expected"] == pytest.approx(0.8 * 12) and away["came"] == 0
    assert away["off"] == "fewer"
    # Being right is of the side somebody was on, and of neither at 50%.
    both = [*(row(0.05, False) for _ in range(6)), *(row(0.95, True) for _ in range(6)),
            *(row(0.5, True) for _ in range(5)), row(0.8, True)]  # fmt: skip
    sure = habit(both, "sure")
    assert habit(both, "all")["answers"] == 13 and habit(both, "by form")["answers"] == 13
    assert sure["answers"] == 12 and sure["came"] == 12 and sure["off"] is None
    more = habit([row(0.55, True, basis=["venue", "people"]) for _ in range(12)], "by venue")
    assert more["off"] == "more" and more["came"] == 12
    better = habit([row(0.9, False, rule="apart") for _ in range(10)], "better")
    assert better["off"] == "fewer"


def test_nothing_is_said_of_a_habit_with_few_answers():
    rows = [row(0.9, False, rule="own") for _ in range(module.FEW - 1)]
    assert all("came" not in h for h in module.habits(rows))
    assert habit(rows, "own")["answers"] == module.FEW - 1
    rows += [row(0.9, False, rule="own")]
    assert habit(rows, "own")["off"] == "fewer" and "came" not in habit(rows, "all")
    # A season's questions and ranges are no trials of this kind.
    other = [row(0.9, False, kind="season") for _ in range(40)] + [
        row(None, False, low=0.5, high=0.9) for _ in range(40)]  # fmt: skip
    assert all(h["answers"] == 0 for h in module.habits(other))
    assert all(s["answers"] == 0 for s in module.steps(other))


def test_the_more_is_looked_at_the_more_each_has_to_stand_out():
    one = [row(0.5, k < 9, rule="own", home=None, basis=[]) for k in range(12)]
    alone = habit(one, "own")
    many = habit([*one, *(row(0.6, k < 6, basis=["form", "venue", "people"]) for k in range(10))],
                 "own")  # fmt: skip
    assert (many["low"], many["high"]) != (alone["low"], alone["high"])
    assert many["low"] <= alone["low"] and alone["high"] <= many["high"]


def test_answers_are_told_by_the_chance_that_was_given():
    rows = [
        row(p, c) for p, c in ((0.0, False), (0.2, False), (0.39, True), (0.8, True), (1.0, True))
    ]
    told = module.steps(rows)
    assert [x["answers"] for x in told] == [1, 2, 0, 0, 2]
    assert told[1]["said"] == pytest.approx(0.295) and told[1]["came"] == 1
    assert (told[4]["low"], told[4]["high"]) == module.likely([0.8, 1.0])


# What counts.


def test_only_first_answers_that_knew_nothing_count_once_all_is_over(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran", wall=Wall())
    asked = list(app.round.asks)
    all_of(app, 0.8)
    told = seen(app, "record")
    assert told["answers"] == 0 and told["left"]["open"] == 1 + len(asked)
    app.act({"do": "advance", "by": "week"})
    told = seen(app, "record")
    games = [a for a in asked if a["kind"] == "games"]
    assert told["answers"] == told["points"] == len(games) and told["season"] == 0
    assert told["games"] == len({id for a in games for id in a["games"]})
    tally = seen(app)["challenge"]["tally"]
    assert tally["counted"] == len(games)
    assert told["score"]["mean"] == pytest.approx(tally["score"]["low"])
    assert told["score"]["due"] == pytest.approx(0.16)
    assert '"value"' not in json.dumps(told)  # No chance of a forecast.
    # The second answers to the question do not count, nor do those of another go.
    all_of(app, 0.1)
    app.act({"do": "reset"})
    all_of(app, 0.1)
    app.act({"do": "advance", "by": "week"})
    told = seen(app, "record")
    assert told["answers"] == len(games) and told["left"]["aided"] >= len(asked)


def test_either_kind_of_knowing_keeps_an_answer_out(four):
    """The forecast of that day alone, and having been further on alone."""
    early, late = noons(four, 4, 6)
    app = week(four, early, team="corran")
    asked = len(app.round.asks)
    app.act({"do": "skip"})  # Now the forecast is shown, and nothing later is known.
    also = [{"ask": a["id"], "chance": 0.7, "basis": ["form"]} for a in app.round.asks]
    app.act({"do": "estimate", "chance": 0.5, "change": "x", "also": also})
    said = app.round.said[-1]
    assert (said["before_forecast"], said["before_results"]) == (False, True)
    app.act({"do": "advance", "by": "week"})
    told = seen(app, "record")
    assert told["answers"] == 0 and told["left"]["aided"] == 1 + asked
    # A later day was looked at and left, with no forecast of any day shown.
    app = travel(four, late)
    app.act({"do": "leave"})
    app.act({"do": "begin", "at": early})
    app.act({"do": "choose", "team": "corran", "remembers": "no", "week": True, "what": "champion"})
    all_of(app, 0.7)
    said = app.round.said[-1]
    assert (said["before_forecast"], said["before_results"]) == (True, False)
    app.act({"do": "advance", "by": "week"})
    told = seen(app, "record")
    assert told["answers"] == 0 and told["left"]["aided"] == 1 + asked


def test_going_back_takes_what_came_of_it_out_again(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    all_of(app, 0.8)
    app.act({"do": "advance", "by": "week"})
    after = seen(app, "record")
    assert after["answers"] > 0
    app.act({"do": "rewind"})
    back = seen(app, "record")
    assert back["answers"] == 0 and back["worst"] == [] and back["left"]["open"] >= after["answers"]
    app.act({"do": "advance", "by": "week"})
    assert seen(app, "record")["answers"] == after["answers"]


def test_what_is_settled_early_counts_no_sooner_than_it_would_the_other_way(four):
    """Two defeats settle a week of three before its last game. It counts when that is over."""
    season = four.read(four.start).season
    for team in season.competition.ids:
        for day in noons(four, *range(2, 22)):
            own = [f for f in ahead(four.read(instant(day)).season, team, 7)]
            if len(own) < 2:
                continue
            app = week(four, day, team=team)
            all_of(app)
            mine = app.round.asks[0]
            last = max(f.starts for f in own)
            app.act({"do": "advance", "to": stamp(last - timedelta(hours=1))})
            if app.rounds[-1].now >= last:
                continue
            stands = next(
                x["stands"] for x in seen(app)["challenge"]["rows"] if x["id"] == mine["id"]
            )
            if stands == "open":
                continue
            rows, left = module.counted(app)
            assert mine["games"] not in [x["ask"]["games"] for x in rows] and left["open"] >= 1
            app.act({"do": "skip"})
            app.act({"do": "advance", "to": stamp(last + timedelta(days=1))})
            rows, _ = module.counted(app)
            assert mine["games"] in [x["ask"]["games"] for x in rows]
            return
    raise AssertionError("no week was settled before its last game")


def test_a_season_counts_when_it_is_settled_for_everybody(four):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran", what="champion")
    say(app, 0.3)
    late = four.start + (four.end - four.start) * 0.97
    app.act({"do": "advance", "to": stamp(late)})
    season = app.at(app.clock.now)
    stands = [module.came_about(season, t, "champion") for t in season.competition.ids]
    assert "open" in stands and "no" in stands  # Some are out, and that is not all there is.
    out = season.competition.ids[stands.index("no")]
    app = travel(four, at, team=out, what="champion")
    say(app, 0.3)
    app.act({"do": "advance", "to": stamp(late)})
    assert seen(app)["challenge"]["rows"][0]["stands"] == "no"
    assert seen(app, "record")["answers"] == 0
    say(app)
    app.act({"do": "advance", "to": stamp(four.end)})
    told = seen(app, "record")
    assert told["answers"] == told["season"] == 1 and told["score"]["mean"] == pytest.approx(0.09)


def test_a_forecast_of_that_day_seen_in_an_earlier_round_was_seen(four):
    at, later = noons(four, 4, 5)
    app = travel(four, at, team="corran")
    say(app)
    assert app.round.answers[0]["before_forecast"]
    app.act({"do": "leave"})
    for day, fresh in ((at, False), (later, True)):
        app.act({"do": "begin", "at": day})
        app.act({"do": "choose", "team": "corran", "remembers": "no", "what": "champion"})
        say(app)
        assert app.round.answers[0]["before_forecast"] is fresh
        app.act({"do": "leave"})


def test_a_round_that_went_further_is_left_out_while_the_clock_is_behind_it(four, soccer):
    at, earlier = noons(four, 11, 3)
    app = Traveller([four, soccer], warm=False)
    for team in ("corran", "dunmere"):
        app.act({"do": "begin", "at": at})
        app.act({"do": "choose", "team": team, "remembers": "no", "week": True, "what": "champion"})
        all_of(app, 0.7)
        app.act({"do": "advance", "by": "week"})
        app.act({"do": "leave"})
        at = stamp(instant(at) + timedelta(days=8))
    whole = seen(app, "record")
    assert whole["left"]["ahead"] == 0 and whole["answers"] >= 2
    app.act({"do": "begin", "at": earlier})
    told = seen(app, "record")
    assert told["left"]["ahead"] == 2 and told["answers"] == 0 and told["worst"] == []
    app.act({"do": "leave"})
    assert seen(app, "record")["answers"] == whole["answers"]
    # In another competition nothing of it is told before its time.
    (day,) = noons(soccer, 5)
    app.act({"do": "begin", "at": day, "sport": "soccer"})
    assert seen(app, "record")["left"]["ahead"] == 0
    assert seen(app, "record")["answers"] == whole["answers"]


def test_one_game_is_one_trial(four, monkeypatch):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    all_of(app)
    app.act({"do": "advance", "by": "week"})
    rows, left = module.counted(app)
    twice = [replace(r) for r in app.rounds] * 2
    monkeypatch.setattr(type(app), "rounds", property(lambda self: twice))
    again, more = module.counted(app)
    assert again == rows and more["again"] == len([x for x in rows if x["ask"]["games"]])


def test_ranges_are_told_apart_and_enter_no_table(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    also = [{"ask": a["id"], "low": 0.4, "high": 0.8, "basis": ["form"]} for a in app.round.pending]
    app.act({"do": "estimate", "chance": 0.5, "change": "x", "also": also})
    app.act({"do": "advance", "by": "week"})
    told = seen(app, "record")
    n = told["answers"]
    assert n >= 2 and told["points"] == 0 and told["score"] is None
    assert told["ranges"]["answers"] == n and told["ranges"]["wide"] == pytest.approx(0.4)
    assert (told["ranges"]["low"], told["ranges"]["high"]) == pytest.approx((0.4 * n, 0.8 * n))
    assert all(x["answers"] == 0 for x in told["steps"])


def test_where_somebody_was_furthest_off_is_told_with_their_reason(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    asked = [a for a in app.round.pending]
    also = [{"ask": a["id"], "chance": p, "why": f"reason {a['id']}"}
            for a, p in zip(asked, (0.97, 0.9, 0.99, 0.5), strict=False)]  # fmt: skip
    app.act({"do": "estimate", "chance": 0.5, "change": "x", "also": also})
    app.act({"do": "advance", "by": "week"})
    stands = {x["id"]: x["stands"] for x in seen(app)["challenge"]["rows"]}
    for a in asked:
        if stands[a["id"]] in ("yes", "no"):
            app.act({"do": "mark", "ask": a["id"], "held": "partly"})
    told = seen(app, "record")
    missed = [a for a in asked if stands[a["id"]] == "no"]
    assert [x["why"] for x in told["worst"]] and {x["why"] for x in told["worst"]} <= {
        f"reason {a['id']}" for a in missed}  # fmt: skip
    scores = [x["score"]["low"] for x in told["worst"]]
    assert scores == sorted(scores, reverse=True) and min(scores) > 0.25
    assert all(x["words"].split()[0] and not x["came"] for x in told["worst"])
    over = [s for k, s in stands.items() if k != "main" and s in ("yes", "no")]
    assert told["marks"]["right"]["partly"] == over.count("yes")
    assert told["marks"]["wrong"]["partly"] == over.count("no")
    assert told["marks"]["right"]["yes"] == 0


def test_being_right_is_told_by_the_side_somebody_was_on(four):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    all_of(app, 0.1)
    app.act({"do": "advance", "by": "week"})
    over = {x["id"]: x["stands"] for x in seen(app)["challenge"]["rows"]
            if x["id"] != "main" and x["stands"] in ("yes", "no")}  # fmt: skip
    for id in over:
        app.act({"do": "mark", "ask": id, "held": "yes"})
    marks = seen(app, "record")["marks"]
    assert set(over.values()) == {"yes", "no"}
    assert marks["right"]["yes"] == list(over.values()).count("no")
    assert marks["wrong"]["yes"] == list(over.values()).count("yes")


def test_what_moved_somebody_later_on_is_not_told_before_then(four):
    at, earlier = noons(four, 11, 3)
    app = travel(four, at, team="corran")
    say(app, 0.3)
    app.act({"do": "advance", "by": "day"})
    say(app, 0.4)
    assert seen(app, "record")["moves"]["things"] == 1
    app.act({"do": "leave"})
    app.act({"do": "begin", "at": earlier})
    assert seen(app, "record")["moves"]["things"] == 0


def test_going_back_takes_a_later_answer_out_again(four):
    (at,) = noons(four, 4)
    app = travel(four, at, team="corran")
    app.act({"do": "skip"})
    app.act({"do": "advance", "by": "day"})
    say(app, 0.4)
    assert [s["passed"] for s in seen(app)["challenge"]["rows"][0]["said"]] == [True, False]
    app.act({"do": "rewind"})
    assert [s["passed"] for s in seen(app)["challenge"]["rows"][0]["said"]] == [True]


def test_a_round_of_what_is_not_here_is_counted_as_left_out(four, soccer, tmp_path):
    app = Traveller([four, soccer], folder=tmp_path, warm=False)
    for place, sport in ((four, "basketball"), (soccer, "soccer")):
        (at,) = noons(place, 5)
        app.act({"do": "begin", "at": at, "sport": sport})
        team = place.records.competition.ids[0]
        app.act({"do": "choose", "team": team, "remembers": "no", "what": "champion"})
        say(app)
        app.act({"do": "leave"})
    alone = Traveller([soccer], folder=tmp_path, warm=False)
    told = seen(alone, "record")
    assert told["left"]["elsewhere"] == 1 and told["left"]["open"] == 1


def test_what_was_called_off_is_no_trial(four, monkeypatch):
    (at,) = noons(four, 4)
    app = week(four, at, team="corran")
    all_of(app)
    app.act({"do": "advance", "by": "week"})
    rows, left = module.counted(app)
    assert rows and left["void"] == 0
    real, gone = module.challenge.stands, rows[0]["ask"]["games"]
    monkeypatch.setattr(module.challenge, "stands", lambda ask, season: "void"
                        if ask["games"] == gone else real(ask, season))  # fmt: skip
    app.came.clear()
    again, left = module.counted(app)
    assert left["void"] == 1 and len(again) == len(rows) - 1 and left["open"] >= 1


# How far news moves somebody.


class Told:
    """A round with one thing answered over and over."""

    place, asks, said, players = ("basketball", "x"), [], [], []
    team, what, opening = "a", "champion", instant("2026-01-01T12:00:00Z")

    def sealed(self, answer):
        return False

    def __init__(self, line):
        days = [self.opening + timedelta(days=k) for k in range(len(line))]
        self.stops = days
        self.answers = [{"player": None, "at": stamp(d), "skipped": p is None, "chance": p} for d, p in
                        zip(days, line, strict=True)]  # fmt: skip


def test_somebody_who_weighs_the_news_right_moves_as_far_as_doubt_goes_down():
    """Drawn from coins of a known kind, so each chance is the right one."""
    rng, made = random.Random(3), []
    for _ in range(400):
        # The best of five, by somebody who knows that each game is even.
        line, won, lost = [], 0, 0
        while True:
            left = module.ways([0.5] * (5 - won - lost))
            line.append(sum(p for k, p in enumerate(left) if won + k >= 3))
            if max(won, lost) == 3:
                break
            won, lost = (won + 1, lost) if rng.random() < 0.5 else (won, lost + 1)
        made.append(Told(line))
    fair = module.moves(made, {Told.place})
    assert fair["things"] == 400 and fair["off"] is None
    assert fair["moved"] == pytest.approx(fair["doubt"], abs=0.02)

    def late(x):  # Somebody who goes a part of the way each time, and is behind the news.
        line = [x.answers[0]["chance"]]
        for p in x.answers[1:]:
            line.append(line[-1] + 0.4 * (p["chance"] - line[-1]))
        return line

    assert module.moves([Told(late(x)) for x in made], {Told.place})["off"] == "fewer"
    # Somebody who is less sure of everything, and as much at all times, is not behind it.
    shy = [Told([0.5 + 0.3 * (p["chance"] - 0.5) for p in x.answers]) for x in made]
    assert module.moves(shy, {Told.place})["off"] is None
    back = [Told([0.5, 0.9, 0.5, 0.1, 0.5]) for _ in range(12)]
    back[0] = Told([0.5, 0.8, 0.5, 0.1, 0.5])
    assert module.moves(back, {Told.place})["off"] == "more"


def test_little_is_said_of_moving_with_few_things_answered_again():
    told = module.moves([Told([0.5, 0.9]) for _ in range(module.FEW - 1)], {Told.place})
    assert told == {"things": module.FEW - 1, "needs": module.FEW}
    assert module.moves([Told([0.5, None]), Told([0.4])], {Told.place})["things"] == 0
    assert module.moves([Told([0.5, 0.9])] * 20, set())["things"] == 0


# As it is served and shown.


def test_there_is_a_record_only_where_seasons_are_travelled(four):
    app = Application([four])
    refused("no season is being travelled here", app.answer, "record", app.select())
    fresh = Traveller([four], warm=False)
    told = seen(fresh, "record")
    assert told["answers"] == 0 and told["score"] is None and told["ranges"] is None


def test_the_page_says_how_little_few_answers_show():
    page = server.shell()
    assert "That is too few to say how good your chances are." in page
    assert "With few answers the bar is wide, and a dot inside it shows little." in page
    assert "Nothing stands out." in page
