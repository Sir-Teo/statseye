"""Frozen player forecasts: shown once issued, only if intact, and never joined to the seasons."""

import json
from collections import namedtuple
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye.core import canonical, digest, instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season.application import Application
from statseye.engine.season.edition import edition
from statseye.engine.season.frozen import NOT_YET, PROJECTED, UNCOVERED, Frozen
from statseye.engine.season.horizons import future
from statseye.engine.season.places import league
from statseye.nba_features import VERSION
from statseye.predict import MODEL

DRAWS = 400
CUTOFF = "2026-11-17T12:00:00Z"
DAY = "2026-11-17"
GAME, OTHER = "1-4-game-2", "2-3-game-2"
Fixture = namedtuple("Fixture", "id home away")


def told(minutes, pts, play=0.99):
    stats = {"min": minutes, "pts": pts, "reb": 4.0, "ast": 3.0, "fg3m": 1.0, "pra": pts + 7}
    return {"play": play, "expected": {k: v * play for k, v in stats.items()},
            "if_playing": stats}  # fmt: skip


def made(f, starts, *, model="model-a", players=True, warnings=()):
    """A frozen forecast of a game, issued thirty minutes before it starts."""
    home, away = f.home, f.away
    body = {
        "event_id": f.id, "home": home, "away": away, "model_id": model,
        "cutoff": stamp(starts - timedelta(minutes=30)), "starts_at": stamp(starts),
        "trained_through": "2026-07-01T00:00:00.000000Z", "lead_seconds": 1800,
        "mode": "historical", "warnings": list(warnings),
        "games": {"prior_prices": {"home_win": 0.6}, "results": {"home_win": 0.55}},
        "players": {} if not players else {
            "h1": told(28.0, 12.0), "h2": told(34.0, 22.0), "h3": told(0.1, 0.0, play=0.0003),
            "a1": told(36.0, 25.0), "a2": told(20.0, 8.0),
        },
        "rotation": {
            home: {"minutes": {"h1": 28, "h2": 34, "h3": 0} if players else {}, "unassigned": 0.0},
            away: {"minutes": {"a1": 36, "a2": 20} if players else {}, "unassigned": 0.0},
        },
        "reported": {home: {"h3": "Out", "h9": "Out"}, away: {"a1": "Probable"}},
    }  # fmt: skip
    return {**body, "forecast_id": digest(canonical(body))}


class Book:
    """The few players on record, as a season's book names them."""

    names = {"h1": "Hal One", "h2": "Hal Two", "h3": "Hal Three", "h4": "Hal Four"}

    def name(self, who):
        return self.names.get(who, who)

    def roster(self, team):
        return ("h1", "h2", "h3", "h4", "h9") if team == "corran" else ("a1", "a2")


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    return league(tmp_path_factory.mktemp("frozen") / "four.sqlite")


@pytest.fixture(scope="module")
def plain(place):
    return Application([place])


@pytest.fixture(scope="module")
def season(plain):
    return future(plain, cutoff=CUTOFF, draws=DRAWS).season


@pytest.fixture(scope="module")
def frozen(season):
    return Frozen([made(season.fixture(GAME), season.fixture(GAME).starts)], source="made.jsonl")


@pytest.fixture(scope="module")
def app(place, frozen):
    return Application([place], frozen={place.key: frozen})


# One game.


def test_a_forecast_is_shown_only_once_it_was_issued(season, frozen):
    f = season.fixture(GAME)
    issued = f.starts - timedelta(minutes=30)
    before = frozen.game(f, issued - timedelta(microseconds=1))
    assert before["status"] == NOT_YET and before["teams"] == {} and before["game"] is None
    assert "30 minutes before the start" in before["why"] and stamp(issued) in before["why"]
    at = frozen.game(f, issued)
    assert at["status"] == PROJECTED and at["why"] is None
    assert at["origin"] == {
        "model": MODEL, "model_id": "model-a", "trained_through": "2026-07-01T00:00:00.000000Z",
        "issued": stamp(issued), "lead_seconds": 1800, "mode": "historical", "rebuilt": True,
        "forecast_id": frozen.rows[GAME]["forecast_id"], "source": "made.jsonl",
    }  # fmt: skip
    # The model's own chance, which is not the seasons'.
    assert at["game"] == {"home": 0.6, "model": "prior_prices"}


def test_every_player_projected_and_every_one_left_out_is_said(season, frozen):
    f = season.fixture(GAME)
    told = frozen.game(f, f.starts, Book())
    home, away = told["teams"][f.home], told["teams"][f.away]
    assert [p["id"] for p in home["players"]] == ["h2", "h1", "h3"]  # By minutes.
    assert [p["name"] for p in home["players"]] == ["Hal Two", "Hal One", "Hal Three"]
    h3 = home["players"][2]
    assert h3["reported"] == "Out" and h3["play"] == 0.0003
    assert home["reported"] == [
        {"id": "h3", "name": "Hal Three", "status": "Out", "projected": True},
        {"id": "h9", "name": "h9", "status": "Out", "projected": False},
    ]
    # On the roster, neither projected nor reported.
    assert home["not_projected"] == [{"id": "h4", "name": "Hal Four"}]
    assert away["not_projected"] == [] and [p["id"] for p in away["players"]] == ["a1", "a2"]
    # Without a book, nobody's roster is known, and that is not said to be nobody.
    assert frozen.game(f, f.starts)["teams"][f.home]["not_projected"] is None


def test_a_game_with_no_forecast_or_none_of_its_players_says_why(season):
    f, other = season.fixture(GAME), season.fixture(OTHER)
    empty = Frozen([made(f, f.starts, players=False, warnings=["corran: no listed team report"])])
    told = empty.game(f, f.starts)
    assert told["status"] == UNCOVERED and told["origin"] is not None
    assert (
        told["why"] == "the frozen model projected no player of it: corran: no listed team report"
    )
    assert (
        empty.game(other, other.starts)["why"]
        == "the frozen model made no forecast of this game by this time"
    )
    swapped = Frozen([made(Fixture(f.id, f.away, f.home), f.starts)])
    assert swapped.game(f, f.starts)["why"] == "its frozen forecast is of other sides"


def test_only_an_intact_forecast_of_the_bundle_s_own_model_is_read(season, tmp_path):
    f = season.fixture(GAME)
    row = made(f, f.starts)
    with pytest.raises(ValueError, match="not intact"):
        Frozen([{**row, "games": {"prior_prices": {"home_win": 0.9}}}])
    with pytest.raises(ValueError, match="more than one"):
        Frozen([row, row])
    body = {"version": MODEL, "features": VERSION, "target": 2027}
    bundle = {**body, "model_id": digest(canonical(body))}
    with pytest.raises(ValueError, match="another model"):
        Frozen([row], bundle=bundle)
    assert Frozen([made(f, f.starts, model=bundle["model_id"])], bundle=bundle).rows
    with pytest.raises(ValueError, match="integrity"):
        Frozen([row], bundle={**bundle, "target": 2028})
    # From a file, one forecast a line.
    path = tmp_path / "season.jsonl"
    path.write_text(json.dumps(row) + "\n\n")
    assert Frozen.read(path).rows == {GAME: row} and Frozen.read(path).source == "season.jsonl"


def test_before_it_is_due_nothing_said_comes_from_the_forecast_or_whether_there_is_one(
    place, season
):
    """Issued later, a forecast with a warning, one without, or none at all: an edition made
    before it is due is the same."""
    f = season.fixture(GAME)
    body = {"version": MODEL, "features": VERSION, "target": 2027, "lead_seconds": 1800,
            "mode": "historical", "trained_through": "2026-07-01T00:00:00.000000Z"}  # fmt: skip
    bundle = {**body, "model_id": digest(canonical(body))}
    m = bundle["model_id"]
    ways = [Frozen([], lead=1800), Frozen([made(f, f.starts)]),
            Frozen([made(f, f.starts, warnings=["told later"])]),
            Frozen([made(f, f.starts, players=False)])]  # fmt: skip
    told = []
    for v in ways:
        e = edition(Application([place], frozen={place.key: v}), cutoff=CUTOFF, draws=DRAWS,
                    day=DAY)  # fmt: skip
        told.append((e["id"], e["players"]))
    assert all(t == told[0] for t in told)
    row = next(g for g in told[0][1]["games"] if g["id"] == GAME)
    assert row["status"] == NOT_YET and row["origin"]["forecast_id"] is None
    assert row["origin"]["issued"] == stamp(f.starts - timedelta(minutes=30))
    # With a bundle, what it says of the model is the bundle's, and the same either way.
    with_bundle = [Frozen(rows, bundle=bundle) for rows in ([], [made(f, f.starts, model=m)])]
    early = [v.game(f, instant(CUTOFF)) for v in with_bundle]
    assert early[0] == early[1] and early[0]["origin"]["model_id"] == m
    assert early[0]["origin"]["trained_through"] == "2026-07-01T00:00:00.000000Z"
    # Once due, with none issued, it is said there is none by then.
    late = Frozen([], lead=1800).game(f, f.starts)
    assert late["status"] == UNCOVERED
    assert late["why"] == "the frozen model made no forecast of this game by this time"
    unknown = Frozen([]).game(f, instant(CUTOFF))
    assert unknown["status"] == UNCOVERED and "no bundle or lead time was given" in unknown["why"]


def test_every_forecast_is_issued_at_the_one_lead_time(season):
    f, other = season.fixture(GAME), season.fixture(OTHER)
    row = made(f, f.starts)
    with pytest.raises(ValueError, match="issued 30 minutes before the start, not 10 minutes"):
        Frozen([row], lead=600)
    body = {k: v for k, v in made(other, other.starts).items() if k != "forecast_id"}
    body |= {"lead_seconds": 600}
    with pytest.raises(ValueError, match="more than one time before the start"):
        Frozen([row, {**body, "forecast_id": digest(canonical(body))}])
    assert Frozen([row]).lead == 1800 and Frozen([]).lead is None


def test_what_is_read_cannot_be_changed_by_whoever_gave_it(season):
    f = season.fixture(GAME)
    row = made(f, f.starts)
    v = Frozen([row])
    before = v.game(f, f.starts)
    row["players"]["h1"]["expected"]["pts"] = 555
    v.rows[GAME]["players"]["h1"]["expected"]["pts"] = 555
    v.game(f, f.starts)["teams"][f.home]["players"][0]["expected"]["pts"] = 555
    assert v.game(f, f.starts) == before
    assert v.rows[GAME]["players"]["h1"]["expected"]["pts"] == 12.0 * 0.99


# Beside the seasons.


def test_the_player_horizon_is_answered_only_where_forecasts_were_given(plain, app):
    without = {h.key: h for h in future(plain, cutoff=CUTOFF, draws=DRAWS).horizons()}
    given = {h.key: h for h in future(app, cutoff=CUTOFF, draws=DRAWS).horizons()}
    assert without["player"].status == "unavailable" and given["player"].status == "conditional"
    assert "apart from the seasons" in given["player"].rests
    with pytest.raises(Unsupported, match="no frozen player forecasts"):
        future(plain, cutoff=CUTOFF, draws=DRAWS).players(GAME)
    assert future(app, cutoff=CUTOFF, draws=DRAWS).players(GAME)["status"] == NOT_YET
    with pytest.raises(ValueError, match="no competition here"):
        Application(list(plain.places.values()), frozen={("x", "y"): None})


def test_an_edition_shows_them_and_its_seasons_are_untouched(plain, app, season):
    f = season.fixture(GAME)
    late = stamp(f.starts - timedelta(minutes=10))
    one = edition(app, cutoff=late, draws=DRAWS, day=DAY)
    two = edition(plain, cutoff=late, draws=DRAWS, day=DAY)
    # The other game's forecast is due thirty minutes before it starts, at 23:00, which is after.
    assert one["players"]["accounted"] == {"projected": 1, "not yet": 1}
    shown = {g["id"]: g for g in one["players"]["games"]}
    assert shown[GAME]["status"] == PROJECTED and shown[OTHER]["status"] == NOT_YET
    other = season.fixture(OTHER)
    after = edition(app, cutoff=stamp(other.starts - timedelta(minutes=10)), draws=DRAWS, day=DAY)
    assert after["players"]["accounted"] == {"projected": 1, "uncovered": 1}
    assert two["players"]["games"] == [] and two["players"]["status"] == "unavailable"
    # Nothing of the seasons comes from them: every game and every chance is the same.
    for key in ("games", "upsets", "stakes", "teams", "season", "simulation"):
        assert one[key] == two[key]
    assert one["id"] != two["id"]
    early = edition(app, cutoff=CUTOFF, draws=DRAWS, day=DAY)
    assert {g["id"]: g["status"] for g in early["players"]["games"]} == {
        GAME: NOT_YET,
        OTHER: NOT_YET,
    }


def test_the_command_reads_them_only_with_an_archived_season(capsys):
    from statseye.engine.season.__main__ import main

    assert main(["app", "--sport", "basketball", "--view", "edition", "--frozen", "x"]) == 2
    assert "--frozen goes with --nba" in capsys.readouterr().err


def test_the_page_shows_each_game_s_players_and_says_whose_they_are(app, season, tmp_path):
    from test_engine_season_edition import _page

    f = season.fixture(OTHER)
    e = edition(app, cutoff=stamp(f.starts - timedelta(minutes=10)), draws=DRAWS, day=DAY)
    shown = _page("const k=await tomorrow();return JSON.stringify(text({kids:k}));", e, tmp_path)
    assert "From nba-linear-v1" in shown and "rebuilt after the season" in shown
    assert "Its own chance the home side wins is 60.0%" in shown
    assert "two models, neither joined to the other" in shown
    assert "Reported and not projected: h9 (out)." in shown
    assert "The frozen model made no forecast of this game by this time." in shown


# The real file, where it is here.


SAVED = Path(".data/models/season-2026.jsonl")
BUNDLE = Path(".data/models/nba-2026.json")


@pytest.mark.skipif(not SAVED.exists(), reason="the frozen forecasts of 2025-26 are not here")
def test_the_saved_forecasts_of_2025_26_are_intact_and_wait_for_their_time():
    frozen = Frozen.read(SAVED, bundle=BUNDLE)
    assert len(frozen.rows) == 1230
    for row in frozen.rows.values():
        f = Fixture(row["event_id"], row["home"], row["away"])
        issued = instant(row["cutoff"])
        assert issued == instant(row["starts_at"]) - timedelta(seconds=row["lead_seconds"])
        assert frozen.game(f, issued - timedelta(microseconds=1))["status"] == NOT_YET
        assert frozen.game(f, issued)["status"] in (PROJECTED, UNCOVERED)
    covered = [r for r in frozen.rows.values() if r["players"]]
    assert len(covered) == 1216
