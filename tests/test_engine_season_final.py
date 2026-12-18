"""Where a season ends, from the same seasons as every other answer, and what is proved of it."""

import json
import os
import tempfile
from pathlib import Path

import pytest
from test_engine_season_horizons import _page

from statseye.engine.season import views
from statseye.engine.season.__main__ import main
from statseye.engine.season.application import Application
from statseye.engine.season.final import CERTAIN, IMPOSSIBLE, OPEN
from statseye.engine.season.horizons import future
from statseye.engine.season.places import invented, league
from statseye.engine.season.server import respond

DRAWS = 400
CUTOFFS = ["2026-10-24T12:00:00Z", "2026-11-03T18:00:00Z", "2026-11-08T12:00:00Z",
           "2026-11-11T12:00:00Z", "2026-11-12T12:00:00Z", "2026-11-17T12:00:00Z"]  # fmt: skip
"""From the first week of the invented league to its semifinals."""
BEFORE = "2026-11-17T12:00:00Z"
"""Each semifinal has had its first game."""
NIGHT = "2026-11-18T00:35:00Z"
"""Each semifinal's second game is under way."""
SHOW = "const out=ending(final);return JSON.stringify({all:SECTIONS,text:JSON.stringify(out)});"
"""The page's own drawing of the season's end, with the titles of its sections."""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return Application([league(tmp_path_factory.mktemp("final") / "four.sqlite")])


@pytest.fixture(scope="module")
def others(tmp_path_factory):
    return Application(invented(tmp_path_factory.mktemp("rest"), ("soccer", "tennis")))


def rows(t):
    return [r for g in t["groups"] for r in g["teams"]]


@pytest.mark.parametrize("cutoff", CUTOFFS)
def test_what_is_proved_never_disagrees_with_the_seasons(app, cutoff):
    """A place proved is one every season gives it, and one out of reach is one none does."""
    t = future(app, cutoff=cutoff, draws=DRAWS).table()
    assert t["status"] == "supported" and t["unit"] == "wins"
    seen = set()
    for r in rows(t):
        for name, o in r["outcomes"].items():
            seen.add(o["proof"])
            assert o["proof"] in (CERTAIN, IMPOSSIBLE, OPEN)
            if o["proof"] == CERTAIN:
                assert o["chance"] == 1, (r["team"], name)
            if o["proof"] == IMPOSSIBLE:
                assert o["chance"] == 0, (r["team"], name)
    if cutoff == CUTOFFS[0]:
        # In the first week nobody's first place is settled. All four are in the four.
        assert {r["outcomes"]["first"]["proof"] for r in rows(t)} == {OPEN}
        assert {r["outcomes"]["direct"]["proof"] for r in rows(t)} == {CERTAIN}
    if cutoff >= "2026-11-17":
        assert OPEN not in seen  # The table is over.


def test_wins_that_make_a_place_certain_give_it_in_every_season(app):
    """A guarantee is the fewest final wins that make a place certain, whatever else happens.
    Every simulated season in which the team gets them gives it that place."""
    f = future(app, cutoff="2026-11-08T12:00:00Z", draws=DRAWS)
    found = 0
    for r in rows(f.table()):
        look = f.future.team(r["team"])
        o = r["outcomes"]["first"]
        if o["proof"] != OPEN or o["guarantee"] is None:
            continue
        reached = look.wins >= o["guarantee"]
        if f.future.probability(reached) == 0:
            continue
        given = f.future.given(reached)
        assert given.probability(given.team(r["team"]).seed <= 1) == 1
        found += 1
        assert o["guarantee"] <= o["best"]
    assert found  # Someone could still make first place certain.


def test_each_place_is_somebody_s_and_each_team_has_one(app):
    f = future(app, cutoff="2026-11-03T18:00:00Z", draws=DRAWS)
    t = f.table()
    teams = rows(t)
    assert {r["team"] for r in teams} == set(f.world.season.competition.ids)
    for r in teams:
        assert sum(r["seed"]["chances"].values()) == pytest.approx(1)
        assert r["final"]["low"] <= r["final"]["mean"] <= r["final"]["high"]
        # The range holds the middle 90% of the seasons: no more than 5% are on either side.
        wins = f.future.team(r["team"]).wins
        assert f.future.probability(wins < r["final"]["low"]) <= 0.05
        assert f.future.probability(wins > r["final"]["high"]) <= 0.05
        assert (
            f.future.probability(wins <= r["final"]["low"]) > 0.05
            or r["final"]["low"] == r["final"]["high"]
        )
        assert r["now"]["won"] + r["left"] <= r["final"]["high"] + r["left"]
    for place in range(1, len(teams) + 1):
        assert sum(r["seed"]["chances"].get(place, 0) for r in teams) == pytest.approx(1)
    first = sum(r["outcomes"]["first"]["chance"] for r in teams)
    assert first == pytest.approx(1)
    # The chance of first place is the one every other answer of the same seasons gives.
    for r in teams:
        look = f.future.team(r["team"])
        assert r["outcomes"]["first"]["chance"] == f.future.probability(look.seed <= 1)
        assert r["final"]["mean"] == f.future.mean(look.wins).value


def test_games_left_are_counted_for_each_team(app):
    f = future(app, cutoff="2026-11-08T12:00:00Z", draws=DRAWS)
    left = {r["team"]: r["left"] for r in rows(f.table())}
    for team, n in left.items():
        assert n == sum(1 for x in f.season.remaining if team in x.sides)
    assert sum(left.values()) == 2 * len(f.season.remaining) > 0


def test_each_round_holds_its_teams_and_each_tie_its_pairs(app):
    f = future(app, cutoff="2026-11-08T12:00:00Z", draws=DRAWS)
    p = f.postseason()
    assert p["status"] == "supported" and p["simulation"] == f.future.id
    assert [r["round"] for r in p["rounds"]] == ["semifinals", "final"]
    assert [r["teams"] for r in p["rounds"]] == [pytest.approx(4), pytest.approx(2)]
    assert sum(c["chance"] for c in p["champion"]) == pytest.approx(1)
    for c in p["champion"]:
        assert c["chance"] == f.probability(f.team(c["team"]).champion)
    assert all(x["chance"] > 0 for r in p["rounds"] for x in r["reach"])
    # The final's pairs counted in the seasons one team wins the title are those seasons' own.
    # One pair may be listed either way round: the side that won one semifinal or the other.
    won = f.team(p["champion"][0]["team"]).champion
    given = f.future.given(won)
    (tie,) = given.pairings("final", most=99)
    for pair in {frozenset((q["a"], q["b"])) for q in tie["pairs"]}:
        met = given.matchup(*sorted(pair), round="final")
        chance = sum(q["chance"] for q in tie["pairs"] if {q["a"], q["b"]} == pair)
        assert chance == pytest.approx(met.chance.probability)
    for r in p["rounds"]:
        assert sum(r["lengths"].values()) == pytest.approx(1)
        for x in r["ties"]:
            # Each tie has more pairs than are listed, and those not listed are counted together.
            assert len(x["pairs"]) == 4 and x["other"] > 0
            assert sum(q["chance"] for q in x["pairs"]) + x["other"] == pytest.approx(1)
            assert [q["chance"] for q in x["pairs"]] == sorted(
                (q["chance"] for q in x["pairs"]), reverse=True)  # fmt: skip
            for q in x["pairs"]:
                assert q["games"] == pytest.approx(sum(k * v for k, v in q["lengths"].items()))
            # The likeliest are listed: none left out meets more often than the last listed.
            every = {(q["a"], q["b"]): q["chance"] for y in f.future.pairings(r["round"], 99)
                     if y["tie"] == x["tie"] for q in y["pairs"]}  # fmt: skip
            assert max(v for k, v in every.items() if k not in
                       {(q["a"], q["b"]) for q in x["pairs"]}) <= x["pairs"][-1]["chance"]  # fmt: skip
        # The same as the matchup the season itself tells, which looks at every tie of the
        # round: two teams meet in one tie of it or another, and never in two.
        every = f.future.pairings(r["round"], most=99)
        assert all(x["other"] == pytest.approx(0) for x in every)
        for pair in {frozenset((q["a"], q["b"])) for x in every for q in x["pairs"]}:
            one, two = sorted(pair)
            met = f.future.matchup(one, two, round=r["round"])
            here = [(q, q["a"] == one) for x in every for q in x["pairs"]
                    if {q["a"], q["b"]} == pair]  # fmt: skip
            chance = sum(q["chance"] for q, _ in here)
            assert chance == pytest.approx(met.chance.probability)
            first = sum(q["chance"] * (q["a_wins"] if mine else 1 - q["a_wins"])
                        for q, mine in here)  # fmt: skip
            assert first / chance == pytest.approx(met.first)
            games = sum(q["chance"] * q["games"] for q, _ in here) / chance
            assert games == pytest.approx(met.games)


class _Claim:
    """A proof's answer for one line, as ``season.certain`` gives it."""

    def __init__(self, status, guarantee=None, best=9):
        self.status, self.guarantee, self.best = status, guarantee, best


@pytest.mark.parametrize(
    ("top", "above", "lo", "hi", "proof"),
    [
        # Places 1 to 3 of 6: only the first three places count.
        ("clinched", None, 1, 3, CERTAIN),
        ("eliminated", None, 1, 3, IMPOSSIBLE),
        ("open", None, 1, 3, OPEN),
        # Places 4 to 6 of 6, the last three: in the first six always, so only being in the
        # first three matters, and the other way round.
        (None, "eliminated", 4, 6, CERTAIN),
        (None, "clinched", 4, 6, IMPOSSIBLE),
        (None, "open", 4, 6, OPEN),
        # Places 3 to 5 of 6: in the first five, and not in the first two.
        ("clinched", "eliminated", 3, 5, CERTAIN),
        ("clinched", "clinched", 3, 5, IMPOSSIBLE),
        ("eliminated", "eliminated", 3, 5, IMPOSSIBLE),
        ("clinched", "open", 3, 5, OPEN),
        ("open", "eliminated", 3, 5, OPEN),
    ],
)  # fmt: skip
def test_what_is_proved_of_a_run_of_places_follows_from_its_two_ends(top, above, lo, hi, proof):
    from statseye.engine.season.final import _proved

    said = _proved(top and _Claim(top, 7), above and _Claim(above), lo, hi, 6)
    assert said["proof"] == proof
    # Only a run from first place has a number of wins that makes it certain.
    assert (said["guarantee"] == 7) == (lo == 1)
    # A reason given instead of a claim is passed on, and nothing is proved.
    told = _proved("games are owed", _Claim("clinched"), lo, hi, 6)
    assert told["proof"] is None and told["proof_why"] == "games are owed"


def test_a_series_under_way_shows_its_games_so_far(app):
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    played = {x.id: x for x in f.season.fixtures if x.stage != "regular" and x.result}
    (semis, _) = f.postseason()["rounds"]
    for x in semis["ties"]:
        (pair,) = x["pairs"]
        assert pair["chance"] == 1
        games = [g for g in played.values() if set(g.sides) == {pair["a"], pair["b"]}]
        won = sum(1 for g in games if (g.home if g.result.winner == 1 else g.away) == pair["a"])
        assert x["so_far"] == {"a": won, "b": len(games) - won, "under_way": 0}
    # A result put in is a game played, in the tie as everywhere else.
    first = f.season.fixture("1-4-game-2")
    put = future(app, cutoff=BEFORE, draws=DRAWS,
                 scenario={"force": {first.id: {"winner": "corran"}}})  # fmt: skip
    tie = put.postseason()["rounds"][0]["ties"][0]
    assert tie["tie"] == "1-4"
    assert sum(tie["so_far"][k] for k in ("a", "b")) == 2
    assert tie["pairs"][0]["a_wins"] < semis["ties"][0]["pairs"][0]["a_wins"]


def test_a_table_by_points_says_why_nothing_is_proved_yet(others):
    f = future(others, others.select({"sport": "soccer", "draws": 200}))
    t, p = f.table(), f.postseason()
    assert t["unit"] == "points" and [o["name"] for o in t["outcomes"]["league-format"]] == [
        "champion", "relegated"]  # fmt: skip
    for r in rows(t):
        for o in r["outcomes"].values():
            assert o["proof"] is None and "at most 12" in o["proof_why"]
            assert o["chance"] is not None
        look = f.future.team(r["team"])
        assert r["outcomes"]["relegated"]["chance"] == f.future.probability(
            look.finishes("relegated"))  # fmt: skip
    assert sum(r["outcomes"]["relegated"]["chance"] for r in rows(t)) == pytest.approx(3)
    assert p["status"] == "unavailable" and "no knockout rounds" in p["why"]


def test_a_draw_has_rounds_and_no_table(others):
    f = future(others, others.select({"sport": "tennis", "draws": 200}))
    t, p = f.table(), f.postseason()
    assert (
        t["status"] == "unavailable"
        and t["why"] == "it has no table: the draw alone decides who goes on"
    )
    assert p["status"] == "supported" and sum(c["chance"] for c in p["champion"]) == pytest.approx(
        1
    )
    byes = [x for r in p["rounds"] for x in r["ties"] if x["bye"]]
    assert byes and all(len(x["pairs"]) == 1 and x["pairs"][0]["b"] is None for x in byes)
    # Every team listed in a round has some chance of it: those out are not listed.
    assert all(x["chance"] > 0 for r in p["rounds"] for x in r["reach"])
    out = {x.away if x.result.winner == 1 else x.home for x in f.season.fixtures if x.result}
    assert out and not out & {x["team"] for r in p["rounds"][1:] for x in r["reach"]}
    # Whoever has a bye goes through to play in the next round, in every season.
    after = p["rounds"][1]["reach"]
    for x in byes:
        assert next(r["chance"] for r in after if r["team"] == x["pairs"][0]["a"]) == 1


def test_nothing_simulated_says_why(app):
    f = future(
        app, cutoff=BEFORE, draws=DRAWS, scenario={"force": {"1-4-game-1": {"winner": "corran"}}}
    )
    for told in (f.table(), f.postseason()):
        assert told["status"] == "unavailable" and told["why"].startswith("no season was simulated")


def test_the_same_through_python_the_api_the_command_and_another_app(app, tmp_path, capsys):
    asked = {"cutoff": "2026-11-08T12:00:00Z", "draws": DRAWS}
    s = app.select(asked)
    told = views.final(app, s)
    f = future(app, s)
    assert told == {"selection": s.id, "table": f.table(), "postseason": f.postseason()}
    assert told["table"]["simulation"] == told["postseason"]["simulation"] == f.future.id
    status, _, body = respond(app, "/api/final", {"s": json.dumps(asked)})
    assert status == 200 and json.loads(body)["data"] == json.loads(json.dumps(told))
    other = Application([league(tmp_path / "again.sqlite")])
    assert views.final(other, other.select(asked)) == told
    args = ["app", "--sport", "basketball", "--view", "final", "--select", json.dumps(asked)]
    assert main(args) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == json.loads(json.dumps(app.answer("final", s)))
    assert printed["data"] == json.loads(json.dumps(told))


def test_the_horizons_name_where_the_season_and_postseason_are_read(app):
    f = future(app, cutoff=BEFORE, draws=DRAWS)
    how = {h.key: h for h in f.horizons()}
    assert "Forecast.table()" in how["season"].how and "proved" in how["season"].rests
    assert "Forecast.postseason()" in how["postseason"].how


def test_the_page_shows_the_table_with_its_proofs_and_each_round(app, tmp_path):
    said = set()
    for cutoff in ("2026-11-10T12:00:00Z", "2026-11-12T12:00:00Z"):  # Some of each.
        said |= _drawn_rows(app, cutoff, tmp_path)
    assert {o for o, _ in said} == {CERTAIN, IMPOSSIBLE, OPEN}
    assert (CERTAIN, True) in said and (OPEN, True) in said  # With wins that make it certain.


def _drawn_rows(app, cutoff, tmp_path) -> set:
    """Draw the season's end as the page does, and hold each team's row to what it says."""
    f = future(app, cutoff=cutoff, draws=DRAWS)
    final = json.loads(json.dumps({"table": f.table(), "postseason": f.postseason()}))
    shown = _page(SHOW, {}, tmp_path, final)
    assert shown["all"] == [
        "Where the season ends",
        "semifinals",
        "final",
        "The title",
    ]  # cap is a stub
    # Each team's row says, for each run of places, its chance and what is proved of it.
    wide = 4 + len(final["table"]["outcomes"]["four"])  # Team, now, left, final, each run.
    drawn = {row[0]: row for row in _lists(json.loads(shown["text"]))
             if len(row) == wide and isinstance(row[0], str) and row[0] in TEAMS}  # fmt: skip
    assert set(drawn) == TEAMS
    said = set()
    for r in rows(final["table"]):
        cells = drawn[r["team"]][4:]
        expected = [_said(r["outcomes"][o["name"]]) for o in final["table"]["outcomes"]["four"]]
        assert cells == expected
        said |= {(o["proof"], o["guarantee"] is not None) for o in r["outcomes"].values()}
    return said


def test_the_page_shows_a_series_with_its_games_so_far(app, tmp_path):
    for cutoff, under in ((BEFORE, ""), (NIGHT, ", a game under way")):
        f = future(app, cutoff=cutoff, draws=DRAWS)
        final = json.loads(json.dumps({"table": f.table(), "postseason": f.postseason()}))
        text = _page(SHOW, {}, tmp_path, final)["text"]
        for x in final["postseason"]["rounds"][0]["ties"]:
            so = x["so_far"]
            assert f"{x['tie']}, {so['a']}–{so['b']} so far{under}" in text
            assert so["under_way"] == (1 if under else 0)


TEAMS = {"alder-bay", "brinmouth", "corran", "dunmere"}


def _lists(x):
    """Every list in what the page drew."""
    if isinstance(x, list):
        yield x
        for y in x:
            yield from _lists(y)


def _js(n: float) -> str:
    """A number as JavaScript writes it, as the stub's pct does."""
    return str(int(n)) if n == int(n) else repr(n)


def _said(o: dict) -> str:
    """What the page says of one run of places, with the stub's pct."""
    text = _js(o["chance"] * 100) + "%"
    text += {CERTAIN: ", proved", IMPOSSIBLE: ", proved out of reach"}.get(o["proof"], "")
    if o["proof"] == OPEN and o["guarantee"] is not None:
        text += f". {o['guarantee']} wins make it certain"
    return text


def test_the_page_says_why_where_there_is_nothing(tmp_path):
    final = {"table": {"status": "unavailable", "why": "it has no table: the draw alone decides who goes on"},
             "postseason": {"status": "unavailable", "why": "this competition has no knockout rounds"}}  # fmt: skip
    shown = _page(SHOW, {}, tmp_path, final)
    assert shown["all"] == ["Where the season ends"]
    assert "it has no table: the draw alone decides who goes on." in shown["text"]


@pytest.mark.skipif(not Path(".data/nba").exists(), reason="the NBA archive is not here")
@pytest.mark.parametrize("cutoff", ["2026-01-15T17:00:00Z", "2026-04-01T17:00:00Z"])
def test_on_the_nba_season_the_proofs_and_the_seasons_agree(cutoff):
    """The archived 2025-26 season, as known in January and in April."""
    from statseye.engine.season import places

    cache = os.environ.get("STATSEYE_APP_CACHE")
    if cache:
        places.keep(cache)
    place = places.archived(Path(tempfile.mkdtemp()) / "year.sqlite", 2026,
                            data=Path(".data/nba"), plays=[Path(".data/realtime/plays")])  # fmt: skip
    f = future(Application([place]), cutoff=cutoff, draws=2_000, seed=42)
    t, p = f.table(), f.postseason()
    assert [g["group"] for g in t["groups"]] == ["East", "West"]
    assert [o["name"] for o in t["outcomes"]["East"]] == ["first", "direct", "postseason"]
    assert [o["places"] for o in t["outcomes"]["West"]] == [[1, 1], [1, 6], [1, 10]]
    decided = 0
    for r in rows(t):
        for o in r["outcomes"].values():
            decided += o["proof"] != OPEN
            assert o["proof"] != CERTAIN or o["chance"] == 1
            assert o["proof"] != IMPOSSIBLE or o["chance"] == 0
    assert decided > (50 if cutoff.startswith("2026-04") else -1)
    assert [r["teams"] for r in p["rounds"]] == [pytest.approx(n) for n in (8, 16, 8, 4, 2)]
    for r in p["rounds"]:
        assert all(x["chance"] > 0 for x in r["reach"])
        for x in r["ties"]:
            assert sum(q["chance"] for q in x["pairs"]) + x["other"] == pytest.approx(1)
    if cutoff.startswith("2026-04"):
        assert len(p["rounds"][1]["reach"]) < 30  # Some teams are out of it by April.
        assert any(x["other"] > 0 for r in p["rounds"] for x in r["ties"])
