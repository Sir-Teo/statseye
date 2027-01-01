"""The study's guards, and that what ships is what was frozen."""

import dataclasses
import json
from pathlib import Path

import pytest

pytest.importorskip("duckdb")
pytest.importorskip("sklearn")
from research.climb import (
    blend,
    blind,
    books,
    data,
    decades,
    diamond,
    faceoff,
    gridiron,
    lower,
    news,
    pool,
    rink,
    starters,
    totals,
)
from research.climb.model import settings
from statseye.baseball import Form
from statseye.football import Form as Passers
from statseye.hockey import Form as Skaters
from statseye.presets import TUNED, WITHOUT_ODDS, untuned
from statseye.refresh import NBA, SOCCER, refresh
from statseye_lab.totals import Totals, preset

HERE = Path(__file__).parent / "climb"


def test_sealed_games_do_not_open_without_the_key():
    for load in (data.nba, data.nfl):
        with pytest.raises(PermissionError, match="sealed"):
            load(sealed=True)


def test_totals_that_ship_are_the_ones_the_study_scored():
    frozen = json.loads((HERE / "frozen2.json").read_text())["totals"]
    for sport, v in frozen.items():
        mine = totals.settings(sport, v)
        model = Totals(**preset(sport) | {"out": v["out"]})
        assert model.model.settings == mine and model.typical == totals.TYPICAL[sport]


def test_what_ships_is_what_was_frozen_and_scored():
    # NBA and NFL additions of the second round did not repeat on fresh games. Tennis did.
    first, second, third = (json.loads((HERE / f"{n}.json").read_text())["settings"]
                            for n in ("frozen", "frozen2", "frozen3"))
    frozen = first | {"tennis": second["tennis"], "soccer-lineups": third["soccer"]}
    assert set(frozen) | {"mlb", "nhl", "nfl-passer"} == set(TUNED)  # These have tests of their own.
    for sport, flat in frozen.items():
        want, have = settings(flat).to_dict(), TUNED[sport].to_dict()
        kinds, kept = want.pop("kinds"), have.pop("kinds")
        assert want == have
        assert all(kinds[k] == v for k, v in kept.items())
        assert not any(v["sd"] or v["drift"] for k, v in kinds.items() if k not in kept)


def test_a_rating_that_holds_a_matchs_own_result_is_caught():
    day, ids = 86400, {"a": "1", "b": "2"}

    def match(tip, margin=1.0):
        return data.Match(f"m{tip}", "atp", 2025, tip * day, tip * day + day / 2,
                          [("a", "team", 1.0)], [("b", "team", 1.0)], True, margin, 0.0, None)

    rows = [match(100), match(110)]
    kept = [(100.5 * day, 98 * day, 1, "1", "2", "hard"),
            (110.5 * day, 108 * day, 1, "1", "2", "hard")]
    assert lower.leaks(rows, ids, kept) == 0
    early = [kept[0], (109 * day, 108 * day, 1, "1", "2", "hard")]
    assert lower.leaks(rows, ids, early) == 1
    assert lower.leaks([match(100, -1.0)], ids, [(99 * day, 98 * day, 1, "2", "1", "hard")]) == 1


def test_later_seasons_and_unseen_leagues_are_sealed():
    for open_it in (lambda: decades.load("atp", sealed=True), lambda: data.soccer("N1")):
        with pytest.raises(PermissionError, match="sealed"):
            open_it()


def test_the_margin_is_taken_out_of_two_odds():
    p = decades.fair(1.25, 4.0)
    assert p + decades.fair(4.0, 1.25) == pytest.approx(1)
    assert decades.fair(1.25, 4.0, 1.0) < p < 1 / 1.25  # The outsider pays more of it.
    assert decades.fair(1.9, 1.9) == pytest.approx(0.5)
    assert decades.games("6-4 3-6 7-6") == (16, 16)


def test_a_blend_runs_from_the_price_to_the_filter():
    two, three = ((0.3, 0.7), (0.45, 0.55)), ((0.2, 0.25, 0.55), (0.4, 0.3, 0.3))
    assert blend.moved(*two, 0) == pytest.approx(two[0])
    assert blend.moved(*two, 1) == pytest.approx(two[1])
    assert blend.moved(*three, 0) == pytest.approx(three[0])
    some = blend.moved(*three, 0.3)
    assert sum(some) == pytest.approx(1) and three[1][2] < some[2] < three[0][2]


def test_the_control_uses_the_price_alone():
    tiny = (1e-9, 0.25, 0.75 - 1e-9)
    assert blend.moved(tiny, (0.8, 0.1, 0.1), 0) == tiny
    assert blend.both((0.3, 0.7), (0.9, 0.1), 0.1, 0) == blend.stretched((0.3, 0.7), 0.1)
    assert blend.stretched((0.3, 0.7), 0.1)[1] > 0.7 > blend.stretched((0.3, 0.7), -0.1)[1]


def test_a_late_report_is_read_only_when_asked_for(monkeypatch):
    from research.climb import rotation

    tip, seen = 40 * 86400.0, []

    def match():
        return data.Match("002", "nba", 2026, tip, tip + 43200, [("1", "team", 1.0)],
                          [("2", "team", 1.0)], False, 3.0, 2.0, (0.4, 0.6))

    class Book:
        def join(self, *_): pass
        def expected(self, side, status):
            seen.append(dict(status))
            return {}
        def factors(self, *_): return {}

    news = [("002", tip - 3600, "9", "1", "Questionable"), ("002", tip - 900, "9", "1", "Out")]
    monkeypatch.setattr(rotation, "nba", lambda *_: [match()])
    monkeypatch.setattr(rotation, "squad", lambda **_: Book())
    monkeypatch.setattr(rotation, "_read", lambda _, y: ([], news if y == 2026 else []))
    monkeypatch.setattr(rotation, "_finish", lambda *_: None)
    rotation.attach()
    rotation.attach(late=600)
    assert [s["9"] for s in seen] == [0.57, 0.57, 0.0, 0.0]


def test_the_refresh_that_ships_is_the_one_scored():
    v = json.loads((HERE / "frozen9.json").read_text())
    assert (SOCCER.news, SOCCER.gap) == (v["news"], v["gap"])
    assert SOCCER.lean == pytest.approx(v["k"])
    late = json.loads((HERE / "frozen10.json").read_text())
    assert (NBA.news, NBA.gap, NBA.lean) == (late["news"], late["gap"], 0)
    price, model, before, after = ((0.3, 0.27, 0.43), (0.25, 0.27, 0.48), (0.26, 0.28, 0.46),
                                   (0.35, 0.28, 0.37))
    step = (v["news"] * (news.middle(after) - news.middle(before))
            + v["gap"] * (news.middle(model) - news.middle(price)))
    want = news.shifted(news.stretched(price, v["k"]), step)
    assert refresh(price, model, before, after, shares=SOCCER) == pytest.approx(want, abs=1e-12)


def test_a_starter_is_judged_only_by_games_already_out():
    day, v = 86400.0, json.loads((HERE / "frozen11.json").read_text())["mlb-with"]
    def game(i, good):
        return dict(event=str(i), at=i * day, season="1", home="a", away="b", margin=1.0,
                    starts=(1, 2), shots=None, did=[(1, 25, good)])
    one = starters.run([game(i, 1.0) for i in range(4)], v, "mlb")
    two = starters.run([*(game(i, 1.0) for i in range(3)), game(3, -99.0)], v, "mlb")
    assert [f.home for f in one] == [f.home for f in two]


def test_the_baseball_that_ships_is_the_one_scored():
    v = json.loads((HERE / "frozen18.json").read_text())["again"]
    assert TUNED["mlb"] == diamond.settings(v)
    form = Form()
    assert [(r.half / 86400, r.prior) for r in (form.starter, form.relief, form.batter)] == [
        pytest.approx((v[a + "half"], v[a + "prior"])) for a in ("", "relief_", "bat_")]


def test_a_day_is_forecast_from_earlier_days_only():
    v = json.loads((HERE / "frozen12.json").read_text())["all"]
    def game(i, day, good):
        return dict(event=str(i), at=day * 86400.0 + 43200, season="1", home="a", away="b",
                    margin=1.0 if good < 1 else 9.0, starts=(1, 2), nine=[[3] * 9, [4] * 9],
                    threw=[(1, 0, True, 25, good), (2, 1, True, 25, 0.0)], batted=[(3, 0, 4, good)])
    one = diamond.run([game(0, 1, 0.5), game(1, 1, 0.5), game(2, 2, 0.5)], v)
    two = diamond.run([game(0, 1, 5.0), game(1, 1, 0.5), game(2, 2, 0.5)], v)
    assert [f.home for f in one[:2]] == [f.home for f in two[:2]] and one[2].home != two[2].home


def test_the_hockey_that_ships_is_the_one_scored():
    v = json.loads((HERE / "frozen13.json").read_text())["skaters"]
    assert TUNED["nhl"] == rink.settings(v)
    form = Skaters()
    assert (form.skater.half / 86400, form.skater.prior) == pytest.approx(
        (v["skate_half"], v["skate_prior"]))
    assert form.worth == (v["w_goal"], v["w_assist"], v["w_block"], v["w_foul"])


def test_the_quarterbacks_that_ship_are_the_ones_scored():
    v = json.loads((HERE / "frozen14.json").read_text())["passer"]
    want, has = gridiron.settings(v), TUNED["nfl-passer"]
    # The study also names kinds that no NFL game has.
    assert has.kinds == {k: want.kinds[k] for k in ("team", "qb")}
    assert dataclasses.replace(want, kinds=has.kinds) == has
    form = Passers()
    assert (form.passer.half / 86400, form.passer.prior) == pytest.approx((v["half"], v["prior"]))


def test_old_prices_are_paired_again_and_checked(monkeypatch):
    def row(team, runs, first, last):
        return dict(final=runs, team=team, open_ml=first, close_ml=last)
    rows = [row("Braves", 2, 110, 115), row("Nationals", 0, -120, -125),
            row("Brewers", 6, 130, 125), row("Reds", 7, -140, -135),
            row("Mets", 1, 105, 105), row("Marlins", 9, -115, -115)]
    # As published: the home side of one game beside the visitors of the next.
    turned = [None, *rows, None]
    records = [{"season": 2012, "date": 20120405.0} | {
        f"{side}_{k}": v for side, r in (("away", a), ("home", h)) for k, v in (r or {}).items()}
        for a, h in zip(turned[::2], turned[1::2], strict=True)]
    monkeypatch.setattr(books, "raw", lambda: records)
    at = 1333627200.0  # April 5, 2012, noon
    def game(home, away, margin):
        return dict(event=home, at=at, home=home, away=away, margin=margin)
    played = [game("WAS", "ATL", -2.0), game("CIN", "MIL", 1.0), game("MIA", "NYN", 7.0)]
    found = books.match(played)
    assert set(found) == {"WAS", "CIN"}  # The Marlins won by eight in the archive.
    first, last = found["CIN"]
    assert 0.5 < last < first < 0.6
    assert books.match(played, late=False) == {}


def test_handicap_and_goals_prices_give_back_the_chances_behind_them():
    grid = pool.scores(1.7, 1.1)
    over = grid[pool.SUM > 2].sum() / grid.sum()
    want = [grid[pool.GAP < 0].sum(), grid[pool.GAP == 0].sum(), grid[pool.GAP > 0].sum()]
    for line in (-0.5, -0.75, -1.0, 0.0):
        found = pool.implied(over, line, pool.covered(grid, line))
        assert found == pytest.approx([w / sum(want) for w in want], abs=2e-3)


def test_a_wider_interval_holds_the_usual_one():
    week = [(None, None, None, ("nhl", 2020, i // 5)) for i in range(200)]
    gap = [((7 * i) % 11 - 5) / 100 for i in range(200)]
    (a, b), (c, d) = faceoff.interval(week, gap), faceoff.interval(week, gap, level=0.975)
    assert c < a < b < d


def test_what_ships_without_odds_is_what_was_scored():
    frozen = json.loads((HERE / "frozen19.json").read_text())
    for sport, has in WITHOUT_ODDS.items():
        want, have = settings(frozen[sport]).to_dict(), has.to_dict()
        want["kinds"] = {k: x for k, x in want["kinds"].items() if x["sd"]}
        if sport == "soccer":  # Learning draws came later, and nothing else changed with it.
            later = json.loads((HERE / "frozen29.json").read_text())
            assert later["settings"] == want
            want["ends"] = later["ends"]
        assert want == have
    assert untuned(4.4, odds=False) == blind.start(4.4, frozen["untuned"])
    from statseye.football import Form as Passers

    v, form = frozen["nfl-passer"], Passers(odds=False)
    assert (form.passer.half / 86400, form.passer.prior) == pytest.approx((v["half"], v["prior"]))
    assert blind.without([data.Match("g", "nba", 1, 0, 1, [], [], False, 1.0, 2.0, None)])[0].line is None


def test_what_a_new_sport_starts_from_is_what_was_frozen():
    import numpy as np

    from statseye import adapt

    held = json.loads((Path(__file__).parent / "climb/frozen23.json").read_text())
    ours, theirs = np.array(adapt.WAYS), np.array(held["ways"])
    assert tuple(held["names"]) == adapt.NAMES and held["weight"] == adapt.CARE
    # A direction and its opposite are the same one.
    assert np.allclose(ours.T @ ours, theirs.T @ theirs, atol=1e-9)
    draws = json.loads((Path(__file__).parent / "climb/frozen28.json").read_text())
    assert tuple(draws["ends"]) == adapt.ENDS
    assert json.loads((Path(__file__).parent / "climb/frozen31.json").read_text())["pull"] == adapt.NEWCOMER
    assert json.loads((Path(__file__).parent / "climb/frozen32.json").read_text())["meet"] == adapt.MEET
    assert json.loads((Path(__file__).parent / "climb/frozen34.json").read_text())["need"] == adapt.NEED
    assert json.loads((Path(__file__).parent / "climb/frozen33.json").read_text())["edge"] == adapt.EDGES
    assert json.loads((Path(__file__).parent / "climb/frozen36.json").read_text())["freak"] == adapt.FREAK
    box = json.loads((Path(__file__).parent / "climb/frozen39.json").read_text())
    assert (box["hold"], box["clear"]) == (adapt.HOLD, adapt.CLEAR)
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen43.json").read_text())["bold"]) == adapt.BOLD
    assert json.loads((Path(__file__).parent / "climb/frozen44.json").read_text())["grow"] == adapt.GROW
    begun = json.loads((Path(__file__).parent / "climb/frozen45.json").read_text())
    assert (begun["least"], begun["seen"]) == (adapt.LEAST, adapt.SEEN)
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen47.json").read_text())["people"]) == adapt.PEOPLE
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen48.json").read_text())["sides"]) == adapt.SIDES
    assert json.loads((Path(__file__).parent / "climb/frozen49.json").read_text())["did"] == adapt.DID
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen51.json").read_text())["elsewhere"]) == adapt.ELSEWHERE
    assert json.loads((Path(__file__).parent / "climb/frozen53.json").read_text())["lined"] == adapt.LINED
    under = json.loads((Path(__file__).parent / "climb/frozen54.json").read_text())
    assert (under["under"], tuple(under["shares"])) == (adapt.UNDER, adapt.SHARES)
    facts = json.loads((Path(__file__).parent / "climb/frozen55.json").read_text())
    assert (tuple(facts["worths"]), facts["tells"]) == (adapt.WORTHS, adapt.TELLS)
    longer = json.loads((Path(__file__).parent / "climb/frozen56.json").read_text())
    assert (tuple(longer["lengths"]), longer["longer"], longer["spread"]) == (adapt.LENGTHS, adapt.LONGER, adapt.SPREAD)
    from statseye import check, exact, scores

    both = json.loads((Path(__file__).parent / "climb/frozen57.json").read_text())
    assert (tuple(both["usual"]), tuple(both["stray"]), both["uneven"]) == (scores.USUAL, scores.STRAY, scores.UNEVEN)
    assert [both[k] for k in ("smooth", "normal", "shy", "rounds", "warm")] == [scores.SMOOTH, scores.NORMAL, scores.SHY, scores.ROUNDS, scores.WARM]
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen58.json").read_text())["place"]) == scores.PLACE
    counted = json.loads((Path(__file__).parent / "climb/frozen60.json").read_text())
    assert (counted["many"], tuple(counted["quiet"]), counted["hold"], counted["clear"]) == (scores.MANY, scores.QUIET, adapt.HOLD, adapt.CLEAR)
    assert tuple(json.loads((Path(__file__).parent / "climb/frozen61.json").read_text())["steady"]) == scores.STEADY
    echo = json.loads((Path(__file__).parent / "climb/frozen62.json").read_text())
    assert (tuple(echo["echo"]), tuple(echo["echoes"])) == (scores.ECHO, scores.ECHOES)
    margins = json.loads((Path(__file__).parent / "climb/frozen64.json").read_text())
    assert (margins["grows"], tuple(margins["shares"])) == (scores.GROWS, scores.SHARES)
    table = json.loads((Path(__file__).parent / "climb/frozen65.json").read_text())
    assert (table["sure"], table["sweeps"], table["most"]) == (exact.SURE, exact.SWEEPS, exact.MOST)
    names = json.loads((Path(__file__).parent / "climb/frozen37.json").read_text())
    assert (names["bar"], names["apart"], names["long"]) == (check.BAR, check.APART, check.LONG)
