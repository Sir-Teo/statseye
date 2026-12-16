"""What surrounds a game to come: worked out by hand, and blind to what came later."""

import os
import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from test_engine_season import DAY, HOUR, D, desk, event, furnish, person  # noqa: F401

from statseye.engine.context import Line, Place, Report, Said, context, lines
from statseye.engine.future import Unsupported
from statseye.engine.identity import Ref
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import Competition, Listing, Result, Team, freeze

ROOT = Path(__file__).parents[1]
NOON = datetime(2026, 11, 1, 12, tzinfo=UTC)
GAMES = (
    # Home, away, the day it is on, and the score.
    ("A", "B", 1, (100, 90)), ("C", "D", 1, (80, 85)), ("B", "C", 3, (95, 99)),
    ("D", "A", 4, (70, 71)), ("C", "A", 5, (88, 80)), ("B", "D", 6, (77, 70)),
    ("A", "D", 7, None), ("B", "A", 9, None), ("C", "B", 12, None),
)  # fmt: skip
PLACES = {
    "A": Place("a-floor", 0.0, 0.0, surface="wood"),
    "C": Place("c-floor", 0.0, 90.0),
    "D": Place("d-floor"),
}


def held(cutoff=6.5, games=GAMES, rosters=None, **more):
    rules = Competition(
        sport="basketball", key="toy", season="2027", version="toy.1",
        teams=tuple(Team(t) for t in "ABCD"), games=None, zone="America/New_York",
    )  # fmt: skip
    at = NOON + cutoff * DAY
    return freeze(
        rules,
        [
            Listing(
                source="toy", id=f"g{i}", home=home, away=away, starts=NOON + day * DAY,
                known_at=NOON if NOON + day * DAY + 3 * HOUR > at else NOON + day * DAY + 3 * HOUR,
                result=Result.score(*score) if score and NOON + day * DAY + 3 * HOUR <= at
                else None, **more.get(f"g{i}", {}),
            )
            for i, (home, away, day, score) in enumerate(games)
        ],
        at,
        rosters=rosters,
    )  # fmt: skip


def played(who, team, game, minutes, *, day, started=None, **counts):
    return Line(
        participant=who, team=team, event=game, seconds=60 * minutes, started=started,
        known_at=NOON + day * DAY + 3 * HOUR, source="box", counts=counts,
    )  # fmt: skip


LINES = [
    played("ann", "A", "g0", 30, day=1, started=True),
    played("abe", "A", "g0", 10, day=1, started=False),
    played("ann", "A", "g3", 20, day=4, started=True),
    played("abe", "A", "g3", 0, day=4, started=False),
    played("ann", "A", "g4", 40, day=5, started=False),
]


def said(status, day, *, who="ann", source="club", game="g6", team="A", reason=""):
    return Report(
        participant=who, team=team, event=game, status=status, known_at=NOON + day * DAY,
        source=source, reason=reason,
    )  # fmt: skip


def test_every_field_of_a_side_worked_out_by_hand():
    season = held(rosters={"A": ["ann", "abe"]})
    told = season.context("g6", places=PLACES, lines=LINES, reports=[said("doubtful", 6)], days=4)
    a = told.side("A")
    assert told.side("home") is a and a.home and a.opponent == "D" and told.surface.value == "wood"
    assert a.last_played.value == NOON + 5 * DAY and a.rest_hours.value == 48
    assert a.rest_days.value == 1 and a.games_window.value == 2
    # The last two were away, the first at home.
    assert a.away_run.value == 2 and told.side("D").away_run.value == 1
    # From C's floor, a quarter of the way round the equator.
    assert a.travel_km.value == pytest.approx(6371.0088 * 3.141592653589793 / 2)
    assert a.travel_km.basis == "supplied" and a.travel_km.known_at is None
    assert a.won_share.value == 2 / 3 and a.margin_each.value == pytest.approx((10 + 1 - 8) / 3)
    # B: lost to C, beat D. D: beat C, lost to B. C: lost to D, beat B.
    assert a.opponents_won_share.value == 0.5
    assert a.rest_hours.known_at == NOON + 5 * DAY + 3 * HOUR
    assert a.rest_hours.sources == ("toy",) and a.rest_hours.basis == "recorded"
    ann, abe = a.person("ann"), a.person("abe")
    assert ann.seconds_last.value == 2400 and abe.seconds_last.value == 0
    assert ann.seconds_window.value == 3600 and ann.seconds_each.value == 1800
    assert (ann.games_played.value, ann.starts.value) == (3, 2)
    # Abe sat out two games, so his mean is of the one.
    assert (abe.games_played.value, abe.seconds_each.value, abe.starts.value) == (1, 600, 0)
    assert ann.status.value == "doubtful" and ann.status.known_at == NOON + 6 * DAY
    assert a.listed.value == 2 and told.edge("rest_hours").value == 24
    assert told.edge("won_share").value == pytest.approx(2 / 3 - 1 / 3)
    with pytest.raises(TypeError, match="not a number"):
        told.edge("last_played")


def test_what_is_not_known_says_why_and_is_never_a_zero():
    told = held().context("g6", lines=LINES[:3], places={"A": Place("a-floor", 0, 0)})
    a, d = told.side("A"), told.side("D")
    assert a.listed.value is None and a.people == ()
    assert "no place" in a.travel_km.why and "surface" in told.surface.why
    assert told.edge("travel_km").why.startswith("the home side's is missing")
    told = held(rosters={"A": ["ann", "abe", "new"], "D": ["dee"]}).context(
        "g6", lines=LINES[:3], places=PLACES
    )
    ann, dee = told.side("A").person("ann"), told.side("D").person("dee")
    assert ann.status.why == "no report for this game had arrived"
    # Nobody's lines are held for the last game: that is a gap, not a rest.
    assert ann.seconds_last.why == "no lines are held for g4"
    assert ann.seconds_each.why == "no lines are held for g4"
    assert dee.games_played.why == "no lines are held for g1 and 2 more"
    assert set(ann.missing) >= {"role", "member_since", "status", "seconds_last"}
    # D's own floor has no coordinates, but the game is on A's and the last was on B's.
    assert "no place is given for g5" in told.side("D").travel_km.why
    with pytest.raises(TypeError, match="value"):
        bool(ann.status)
    with pytest.raises(AttributeError):
        ann.height  # noqa: B018
    with pytest.raises(KeyError, match="not on record"):
        told.side("A").person("dee")
    for wrong in (dict(), dict(value=1, why="x")):
        with pytest.raises(ValueError, match="say a value"):
            Said(**wrong)
    assert d.rest_hours.value == 24


def test_a_first_game_an_undated_game_and_games_still_to_be_played():
    opener = held(0.5).context("g0").side("A")
    assert opener.rest_hours.why == "no earlier game is listed this season"
    assert opener.games_window.value == 0 and opener.away_run.value == 0
    assert opener.won_share.why == "no game of its own is settled"
    assert opener.opponents_won_share.value is None
    # The ninth day's game, with the seventh's still to come.
    later = held(rosters={"A": ["ann"]}).context("g7", lines=LINES).side("A")
    assert later.rest_hours.value == 48 and later.rest_hours.note == "if g6 is played as listed"
    assert later.person("ann").seconds_last.value == 2400
    assert later.person("ann").seconds_last.note == "before g6, which is still to be played"
    games = [*GAMES, ("A", "C", 20, None)]
    season = held(games=games)
    loose = replace(season.fixture("g9"), starts=None)
    season = replace(season, fixtures=(*(f for f in season.fixtures if f.id != "g9"), loose))
    told = season.context("g7", lines=LINES, places=PLACES).side("A")
    assert told.rest_hours.why.startswith("g9 has no date") and told.travel_km.value is None
    with pytest.raises(Unsupported, match="no date"):
        season.context("g9")
    # The same for a game on a known floor, after one on a known floor.
    far = season.context("g6", places={**PLACES, "g6": Place("x", 0, 1), "g4": Place("y", 0, 2)})
    assert far.side("A").travel_km.why == "no earlier game is known to have come before"


def test_a_game_put_off_is_not_taken_to_have_been_played():
    season = held()
    off = replace(season.fixture("g6"), status="postponed")
    season = replace(season, fixtures=(*(f for f in season.fixtures if f.id != "g6"), off))
    side = season.context("g7").side("A")
    assert side.rest_hours.value == 96 and side.rest_hours.note == ""


def test_the_weakest_of_what_a_field_rests_on_is_what_it_is_worth():
    season = held()
    weak = replace(season.fixture("g4"), basis="archive")
    season = replace(season, fixtures=(*(f for f in season.fixtures if f.id != "g4"), weak))
    side = season.context("g6").side("A")
    assert side.rest_hours.basis == "archive" == side.won_share.basis
    assert season.context("g6").side("D").rest_hours.basis == "recorded"
    # A result with no score still has a winner.
    bare = replace(season.fixture("g4"), result=Result(1))
    season = replace(season, fixtures=(*(f for f in season.fixtures if f.id != "g4"), bare))
    side = season.context("g6").side("A")
    assert side.won_share.value == 2 / 3 and side.margin_each.why == "a settled game has no score"


def test_days_are_counted_where_the_competition_is():
    # Seven in the evening on the 2nd in New York is already the 3rd in London.
    games = [("A", "B", 1.5, None), ("A", "B", 3.25, None)]
    side = held(0.5, games).context("g1").side("A")
    assert side.rest_days.value == 1 and side.rest_hours.value == 42


def test_a_neutral_game_is_on_neither_floor():
    season = held(g6={"neutral": True})
    told = season.context("g6", places=PLACES)
    assert told.surface.value is None and "no place is given for g6" in told.side("A").travel_km.why
    there = season.context("g6", places={**PLACES, "g6": Place("hall", 0.0, 90.0, surface="clay")})
    assert there.side("A").travel_km.value == 0 and there.surface.value == "clay"
    # A neutral game breaks a run of games away.
    assert held(g4={"neutral": True}).context("g6").side("A").away_run.value == 0


def test_the_last_word_of_each_source_and_no_choosing_between_two():
    season = held(rosters={"A": ["ann"]})

    def status(*reports):
        return season.context("g6", reports=reports).side("A").person("ann").status

    assert status(said("out", 5), said("probable", 6, reason="knee")).value == "probable"
    assert status(said("probable", 6, reason="knee"), said("out", 5)).note == "knee"
    both = status(said("out", 5), said("probable", 6, source="press"))
    assert both.value is None and both.why == (
        "the sources differ: club says out, press says probable"
    )
    agreed = status(said("out", 5), said("out", 6, source="press"))
    assert agreed.value == "out" and agreed.sources == ("club", "press")
    assert agreed.known_at == NOON + 6 * DAY
    assert "two things of one time" in status(said("out", 6), said("probable", 6)).why
    # A report on another game says nothing of this one.
    assert status(said("out", 6, game="g7")).value is None
    # Someone reported on and on no roster is still listed.
    told = season.context("g6", reports=[said("out", 6, who="zed")]).side("A").person("zed")
    assert told.status.value == "out" and told.role.why == "no membership of it is on record"


def test_a_player_who_came_from_elsewhere_is_not_given_part_of_a_workload():
    season = held(rosters={"A": ["bob"]})
    moved = [*LINES, played("bob", "B", "g2", 33, day=3)]
    unsaid = [replace(x, seconds=None) if x.event == "g4" else x for x in LINES]
    ann = held(rosters={"A": ["ann"]}).context("g6", lines=unsaid).side("A").person("ann")
    assert ann.seconds_last.why == "a line does not say how long it played"
    bob = season.context("g6", lines=moved).side("A").person("bob")
    assert bob.seconds_last.why == "it also has lines for B, whose games are not counted here"
    assert bob.games_played.value is None


def test_nothing_that_arrived_later_can_be_seen():
    """Whatever is added after the cutoff, every field and the name of the whole stay put."""
    season = held(rosters={"A": ["ann", "abe"]})
    reports = [said("doubtful", 6)]
    first = season.context("g6", lines=LINES, reports=reports, places=PLACES)
    assert first.withheld == {"lines": 0, "reports": 0, "elsewhere": 0}
    rng = random.Random(3)
    for _ in range(40):
        late = [
            played(rng.choice(["ann", "abe", "new"]), "A", rng.choice(["g0", "g4", "g6"]),
                   rng.randrange(48), day=rng.uniform(6.4, 20))
            for _ in range(rng.randrange(1, 5))
        ]  # fmt: skip
        news = [said(rng.choice(["out", "available"]), rng.uniform(6.51, 20)) for _ in range(3)]
        told = season.context(
            "g6", lines=rng.sample([*LINES, *late], len(LINES) + len(late)),
            reports=rng.sample([*reports, *news], 4), places=PLACES,
        )  # fmt: skip
        assert told.id == first.id and told.withheld["lines"] == len(late)
        assert told.withheld["reports"] == 3
    # Everything used was known by the cutoff, and says so.
    for side in first.sides.values():
        for said_ in (*side.fields.values(), *(x for p in side.people for x in p.fields.values())):
            assert said_.known_at is None or said_.known_at <= season.cutoff
    away = season.context("g6", lines=[replace(LINES[0], event="other")])
    assert away.withheld["elsewhere"] == 1


def test_games_that_cannot_be_read_ahead_are_refused():
    with pytest.raises(Unsupported, match="had begun"):
        held().context("g0")
    with pytest.raises(Unsupported, match="had begun"):
        held(7.05).context("g6")
    season = held()
    unknown = replace(season.fixture("g8"), home=None)
    season = replace(season, fixtures=(*(f for f in season.fixtures if f.id != "g8"), unknown))
    with pytest.raises(Unsupported, match="who plays"):
        season.context("g8")
    off = held().scenario(cancel=["g8"])
    with pytest.raises(Unsupported, match="canceled"):
        off.context("g8")
    with pytest.raises(ValueError, match="above zero"):
        held().context("g6", days=0)
    with pytest.raises(ValueError, match="latitude"):
        Place("x", 91, 0)
    with pytest.raises(ValueError, match="both"):
        Place("x", 9)


def test_rosters_come_from_the_registry_as_it_was_known(desk):  # noqa: F811
    furnish(desk)
    engine, cut = desk.engine(), D + 3.5 * DAY
    season, reading = engine.season("toy", as_of=cut), desk.registry.at(cut)
    told = season.context("g5", reading=reading)
    sides = {side.team: side for side in told.sides.values()}
    later = next(f for f in season.remaining if "BEE" in f.sides and f.starts is not None)
    bee = season.context(later.id, reading=reading).side("BEE")
    assert [p.id for p in bee.people] == ["jo"]
    assert bee.person("jo").member_since.value == D + 2 * DAY
    assert bee.person("jo").role.why == "the source gives none"
    assert bee.listed.sources == ("registry",)
    for team in sides.keys() - {"BEE"}:
        assert sides[team].people == ()
    # Beta calls the player something else, and nobody has yet said who that is.
    line = Line(
        participant="j-1", team="BEE", event="g0", seconds=900, source="beta", known_at=D + 2 * DAY
    )
    before = season.context(later.id, reading=reading, lines=[line]).side("BEE").person("jo")
    assert before.games_played.value is None
    with desk.registry.write(received=D + 5 * DAY, by="test") as w:
        w.same(Ref("beta", "participant", "j-1"), "jo", evidence={"why": "said"})
    with pytest.raises(ValueError, match="later time"):
        season.context(later.id, reading=desk.registry.at(D + 6 * DAY))
    # What was known at the cutoff has not moved.
    again = season.context(later.id, reading=desk.registry.at(cut), lines=[line])
    assert again.side("BEE").person("jo").to_dict() == before.to_dict()


def test_lines_come_from_lineups_that_agree_with_their_play_list():
    from test_engine_lineups import STARTERS, told

    from statseye.engine.lineups import Fault, lineups

    game = lineups(BASKETBALL_RULES, told(), STARTERS)
    made = lines(game, {"home": "A", "away": "B"}, known_at=NOON, source="plays")
    assert {x.participant: x.seconds for x in made} == game.seconds()
    assert {x.participant for x in made if x.started} == {"h1", "h2", "a1", "a2"}
    assert {x.team for x in made if x.participant.startswith("a")} == {"B"}
    with pytest.raises(ValueError, match="gone"):
        lines(
            replace(game, faults=(Fault(0.0, 1, "home", "gone"),)),
            {},
            known_at=NOON,
            source="plays",
        )


NBA = Path(os.environ.get("STATSEYE_NBA_CACHE", ROOT / ".data" / "nba"))


@pytest.mark.skipif(not (NBA / "injury_report-2026.parquet").exists(), reason="NBA archive")
def test_a_real_game_is_read_from_the_archive_and_nothing_after():
    from statseye.engine.season import nba

    season = nba.archive(NBA, 2026, as_of="2026-01-15T22:00:00Z")
    box, reports = nba.player_lines(NBA, 2026), nba.injury_reports(NBA, 2026)
    fixture = next(f for f in season.remaining if f.starts > season.cutoff)
    told = season.context(fixture.id, lines=box, reports=reports)
    early = [x for x in box if x.known_at <= season.cutoff]
    news = [x for x in reports if x.known_at <= season.cutoff]
    assert 0 < len(early) < len(box) and 0 < len(news) < len(reports)
    assert season.context(fixture.id, lines=early, reports=news).id == told.id
    for side in told.sides.values():
        row = season.table()[side.team]
        assert side.won_share.value == pytest.approx(row.won / row.played)
        assert side.margin_each.value == pytest.approx(row.margin / row.played)
        assert side.listed.value is None and side.travel_km.value is None
        assert side.people and all(p.status.value for p in side.people)
        assert side.rest_hours.basis == "archive"
    # No membership is on record, so who else belongs to a team is not made up from box scores.
    assert all(p.role.value is None for side in told.sides.values() for p in side.people)


def test_a_context_is_the_same_however_its_inputs_are_ordered():
    season = held(rosters={"A": ["abe", "ann"]})
    one = season.context("g6", lines=LINES, places=PLACES)
    two = context(season, "g6", lines=LINES[::-1], places=dict(reversed(PLACES.items())))
    assert one.id == two.id and one.to_dict() == two.to_dict()
    assert one.id != context(season, "g6", lines=LINES, places=PLACES, days=3).id
    assert timedelta(days=one.days) == 7 * DAY
