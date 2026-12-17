"""Several sports in one document: each answer against the engine's own, and each refusal's reason."""

import json
import os
from dataclasses import replace
from pathlib import Path

import pytest

from statseye.engine.analytics import summarize
from statseye.engine.future import EventKey, Unsupported
from statseye.engine.grammar import Action, reduce
from statseye.engine.rules import FOOTBALL_RULES
from statseye.engine.season import explorer, synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.change import SeasonComparison
from statseye.engine.season.explore import _targets
from statseye.engine.season.explorer import Exhibit, Played, game, gather, gridiron, invented
from statseye.engine.units import units

DRAWS, SEED = 500, 5
PLACES = 1.1e-6
ROOT = Path(__file__).parents[1]
DATA = ROOT / ".data"
SOCCER, TENNIS = (os.environ.get(f"STATSEYE_{n}") for n in ("SOCCER_EVENTS", "TENNIS_POINTS"))


@pytest.fixture(scope="module")
def shown():
    held = invented(size="small", games=2)
    return held, gather(held, draws=DRAWS, seed=SEED)


def near(told, right):
    assert told == pytest.approx(right, abs=PLACES)


def test_every_sport_answers_as_the_engine_does(shown):
    held, body = shown
    checked = 0
    for key, one in held.items():
        if one.season is None:
            continue
        future = one.season.simulate(DRAWS, seed=SEED, provider=one.provider)
        look = body["sports"][key]["season"]["looks"][0]
        assert look["provenance"]["simulation_id"] == future.id
        for team in one.season.competition.ids:
            for what, event in _targets(future, future.team(team)).items():
                right = future.estimate(event)
                told = look["chances"][team].get(what)
                if told is not None:
                    near(told["p"], right.probability)
                    checked += 1
        for coming in body["sports"][key]["coming"]:
            for way, by in coming["then"].items():
                winner = None if way == "draw" else way
                other = future.scenario(force={coming["id"]: winner})
                both = SeasonComparison(future, other)
                for what, teams in by.items():
                    for team, (before, after, error) in teams.items():
                        c = both.probability(_targets(future, future.team(team))[what])
                        near([before, after, error], [c.before, c.after, c.standard_error])
                        checked += 1
                # Whoever is not listed did not move.
                for team in one.season.competition.ids:
                    for what, event in _targets(future, future.team(team)).items():
                        if team not in by.get(what, {}):
                            assert both.probability(event).delta == 0
    assert checked > 100


def test_the_season_and_its_games_agree(shown):
    held, body = shown
    for key, one in held.items():
        sport = body["sports"][key]
        assert len(sport["games"]) == 2
        for told in sport["games"]:
            right = one.games[told["id"]]
            state = reduce(right.rules, right.actions)
            assert told["finished"] and told["final"] == [state.home, state.away]
            assert told["unsound"] == [] and told["summary"]["skipped"] == 0
            if one.season is not None:
                result = one.season.fixture(told["id"]).result
                assert told["agrees"] and told["result"] == [result.home, result.away]
            assert len(told["rows"]) == len(right.actions)
            assert told["rows"][-1][8][:2] == told["final"]


def test_the_chance_after_every_action(shown):
    """Each is the policy's own, and the stretches' moves add up from the first to the last."""
    held, body = shown
    for key in ("basketball", "soccer", "tennis"):
        for id, right in held[key].games.items():
            told = next(g for g in body["sports"][key]["games"] if g["id"] == id)
            for row in told["rows"][:: max(1, len(told["rows"]) // 7)]:
                state = reduce(right.rules, [a for a in right.actions if a.sequence <= row[0]])
                law = right.policy.law(state, right.actions[row[0] - 1])
                near(row[9], [law.chance[law.winner == 1].sum(), law.chance[law.winner == 0].sum()])
            final = told["final"][0] - told["final"][1]
            assert told["rows"][-1][9] == [float(final > 0), float(final == 0)]
            many = explorer.SWINGS
            explorer.SWINGS = 10**6
            try:
                whole = game(id, right)
            finally:
                explorer.SWINGS = many
            total = sum(m for _, m in whole["swings"])
            assert total == pytest.approx(float(final > 0) - whole["opened"][0], abs=1e-3)
            sizes = [abs(m) for _, m in told["swings"]]
            assert sizes == sorted(sizes, reverse=True)
            assert sizes == [abs(m) for _, m in whole["swings"][: len(sizes)]]


def test_a_stretch_moves_the_chance_by_what_its_own_actions_did(shown, monkeypatch):
    held, _ = shown
    monkeypatch.setattr(explorer, "SWINGS", 10**6)
    for key in ("basketball", "soccer"):
        for id, right in held[key].games.items():
            told = game(id, right)
            chance = {row[0]: row[9][0] for row in told["rows"]}
            before, moved = told["opened"][0], dict(told["swings"])
            for n, u in enumerate(told["stretches"]):
                after = before if u[8] is None else chance[u[8]]
                near(moved.get(n, 0.0), after - before)
                before = after


def test_the_shared_measures_by_hand():
    rates = {
        "home": {"opportunities": 10, "points": 12, "scored in": 0.5},
        "away": {"opportunities": 8, "points": 6, "scored in": 0.25},
    }
    one = {"rates": rates, "summary": {"lead_changes": 3}, "opened": [0.3, 0.1, 0.6],
           "swings": [[4, -0.2], [1, 0.1]]}  # fmt: skip
    told = {k: v["mean"] for k, v in explorer.shared([one]).items()}
    assert told == pytest.approx(
        {"opportunities": 9, "each": 100, "scored_in": 7 / 18, "lead_changes": 3, "opened": 0.6,
         "biggest": 0.2}
    )  # fmt: skip


def test_stretches_cover_the_game_and_belong_to_their_part(shown):
    _, body = shown
    for sport in body["sports"].values():
        for told in sport["games"]:
            for n, part in enumerate(told["parts"]):
                own = [u for u in told["stretches"] if u[10] == n]
                assert own[0][2] == part[2] and own[-1][3] == part[3]
                for u in own:
                    assert (u[7] is None) == (u[8] is None)
                    assert u[7] is None or part[7] <= u[7] <= u[8] <= part[8]
                if sport["clock"]:
                    assert [sum(u[4] for u in own), sum(u[5] for u in own)] == part[4:6]


def test_nothing_unavailable_goes_without_a_reason(shown):
    _, body = shown
    for key, sport in body["sports"].items():
        assert [s["key"] for s in sport["supports"]] == list(explorer.QUESTIONS)
        for s in sport["supports"]:
            assert s["status"] in explorer.STATUS
            assert bool(s["why"]) == (s["status"] != "supported"), (key, s)
    said = {k: {s["key"]: s["status"] for s in v["supports"]} for k, v in body["sports"].items()}
    assert said["football"]["title"] == said["football"]["during"] == "unavailable"
    assert said["tennis"]["table"] == "unavailable" and said["tennis"]["title"] == "conditional"
    # A football game has no chance at all, rather than a chance of nothing.
    for told in body["sports"]["football"]["games"]:
        assert told["opened"] is None and told["swings"] == []
        assert all(row[9] is None for row in told["rows"])
    assert body["sports"]["football"]["shared"]["opened"] == {"mean": None, "games": 0}


def test_goals_alone_do_not_say_how_often_a_side_failed_to_score(shown):
    held, body = shown
    sport = body["sports"]["soccer"]
    assert all(g["rates"] is None for g in sport["games"])
    assert sport["shared"]["scored_in"]["mean"] is None
    rates = sport["supports"][-1]
    assert rates["key"] == "rates" and rates["status"] == "unavailable"
    # With one missed shot on record they can be told.
    id, right = next(iter(held["soccer"].games.items()))
    start = right.actions[0]
    shot = Action(right.actions[0].event, 1, "attempt", 1, start.clock or 2690, "home")
    moved = [replace(a, sequence=a.sequence + 1) for a in right.actions[1:]]
    told = game(id, replace(right, actions=(replace(start, sequence=0), shot, *moved)))
    assert told["rates"]["home"]["attempts"] >= 1


def test_without_chances_a_season_keeps_its_table_and_no_probability(shown):
    held, _ = shown
    one = replace(held["soccer"], provider=None, lacks={"chances": "none were given"})
    one = replace(one, games={k: replace(g, policy=None) for k, g in one.games.items()})
    sport = gather({"soccer": one}, draws=DRAWS)["sports"]["soccer"]
    assert sport["season"]["looks"] is None and sport["coming"] == []
    assert sport["season"]["now"]["records"]
    why = {s["key"]: (s["status"], s["why"]) for s in sport["supports"]}
    assert why["table"] == ("supported", "")
    for key in ("title", "coming", "before", "during"):
        assert why[key] == ("unavailable", "none were given")


def test_a_result_the_actions_do_not_reach_is_said(shown):
    held, _ = shown
    one = held["soccer"]
    id = next(iter(one.games))
    result = one.season.fixture(id).result
    told = game(id, one.games[id], replace(result, home=result.home + 1))
    assert told["agrees"] is False and told["final"] != told["result"]


def test_invented_football_is_lawful():
    drives = 0
    for n in range(40):
        actions = gridiron(f"g{n}", seed=n)
        state = reduce(FOOTBALL_RULES, actions)  # Strict: an illegal action raises.
        assert FOOTBALL_RULES.terminal(state) and state.home != state.away
        found = units(FOOTBALL_RULES, actions)
        assert found.check() == [] and not found.faults
        clocks = [(a.period, -a.clock) for a in actions]
        assert clocks == sorted(clocks)
        for a in actions:
            if "down" in a.detail:
                assert 1 <= a.detail["down"] <= 4 and 0 < a.detail["yardline"] < 100
                assert 0 < a.detail["distance"] <= max(a.detail["yardline"], 40)
        drives += len(found.level("drive"))
    assert 15 < drives / 40 < 30
    assert gridiron("g1") == gridiron("g1") != gridiron("g2")


def test_the_same_exhibits_give_the_same_document(shown, tmp_path):
    held, body = shown
    again = gather(invented(size="small", games=2), draws=DRAWS, seed=SEED)
    assert again == body and again["id"] == body["id"]
    other = gather(held, draws=DRAWS, seed=SEED + 1)
    assert other["id"] != body["id"]
    paths = explorer.save(body, tmp_path)
    assert json.loads(paths["explorer.json"].read_text()) == body
    page = paths["explorer.html"].read_text()
    data = page.partition('id="data">')[2].partition("</script>")[0]
    assert json.loads(data) == body
    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "")


def test_names_are_only_ever_text(tmp_path):
    bad = "</script><img src=x onerror=alert(1)>"
    told = Played(bad, "Other", gridiron("x"), FOOTBALL_RULES)
    one = Exhibit(bad, "", FOOTBALL_RULES.sport, {"x": told}, names={bad: bad, "Other": "Other"})
    page = explorer.save(gather({"football": one}), tmp_path)["explorer.html"].read_text()
    assert "<img" not in page and page.count("</script>") == 2


def test_what_cannot_be_shown_is_refused():
    with pytest.raises(ValueError, match="no invented cricket"):
        invented(["cricket"])
    with pytest.raises(ValueError, match="at least one sport"):
        gather({})
    with pytest.raises(Unsupported, match="only 5 games"):
        invented(["basketball"], size="small", games=6)
    with pytest.raises(FileNotFoundError):
        explorer.football("nowhere.parquet")


def test_a_walkover_is_not_a_game_that_was_played():
    season = synthetic.draw()
    made, games = explorer.played(season, season.provider, games=7)
    assert len(games) == 7
    for f in season.fixtures:
        if f.result is not None and f.result.how:
            assert f.id not in games and made.fixture(f.id).result == f.result
    with pytest.raises(Unsupported):
        explorer.played(season, season.provider, games=8)


def test_the_command_writes_the_page(tmp_path, capsys):
    how = ["explore", "--size", "small", "--games", "1", "--draws", "200", "--out"]
    assert main([*how, str(tmp_path / "a"), "--sports", "basketball", "football"]) == 0
    body = json.loads((tmp_path / "a" / "explorer.json").read_text())
    assert list(body["sports"]) == ["basketball", "football"]
    assert body["id"] in capsys.readouterr().out
    assert main([*how, str(tmp_path / "b"), "--sports", "chess"]) == 2
    assert "refused: no invented chess" in capsys.readouterr().err


@pytest.mark.skipif(
    not ((DATA / "nba" / "player_game_logs-2026.parquet").is_file()
         and (DATA / "realtime" / "plays").is_dir()),
    reason="needs the local NBA archive and its play lists",
)  # fmt: skip
def test_a_real_basketball_season():
    one = explorer.basketball(
        DATA / "nba", 2026, plays=DATA / "realtime" / "plays", as_of="2026-01-15T17:00:00Z",
        games=2,
    )  # fmt: skip
    assert len(one.games) == 2
    for id, told in one.games.items():
        f = one.season.fixture(id)
        assert f.starts < one.season.cutoff
        body = game(id, told, f.result)
        assert body["agrees"] and body["unsound"] == [] and body["opened"] is not None


@pytest.mark.skipif(not SOCCER, reason="set STATSEYE_SOCCER_EVENTS to the public soccer data set")
def test_real_soccer_has_no_chances_and_says_so():
    one = explorer.soccer(SOCCER, games=2)
    sport = gather({"soccer": one})["sports"]["soccer"]
    assert [g["agrees"] for g in sport["games"]] == [True, True]
    assert sport["season"]["now"] and sport["season"]["looks"] is None
    assert sport["shared"]["scored_in"]["mean"] < 0.1


@pytest.mark.skipif(not TENNIS, reason="set STATSEYE_TENNIS_POINTS to a point-by-point archive")
def test_real_tennis_is_read_whole():
    one = explorer.tennis(TENNIS, games=3)
    for id, told in one.games.items():
        assert summarize(told.rules, told.actions).finished
        assert game(id, told)["unsound"] == []


def test_a_file_of_nflverse_plays(tmp_path):
    """Two games in one file, of which the later is shown, in the order the file has them."""
    import duckdb

    from statseye.engine.translate import NFLVERSE

    def row(game, number, **said):
        base = dict.fromkeys(NFLVERSE) | {
            "game_id": game, "home_team": "AAA", "away_team": "BBB", "play_id": number, "qtr": 1,
            "quarter_end": 0, "touchdown": 0, "safety": 0, "defensive_two_point_conv": 0,
            "defensive_extra_point_conv": 0, "timeout": 0, "penalty": 0, "desc": "a play",
        }  # fmt: skip
        return base | said

    rows = [row("2026_01", 1, quarter_seconds_remaining=900, play_type="kickoff", posteam="BBB")]
    rows += [
        row("2026_02", 1, quarter_seconds_remaining=900, play_type="kickoff", posteam="BBB"),
        row("2026_02", 2, quarter_seconds_remaining=800, play_type="pass", posteam="BBB",
            touchdown=1, td_team="BBB", drive=1, down=1, ydstogo=10, yardline_100=75),
        row("2026_02", 3, quarter_seconds_remaining=0, quarter_end=1),
    ]  # fmt: skip
    path = tmp_path / "plays.parquet"
    (tmp_path / "rows.json").write_text(json.dumps(rows))
    with duckdb.connect() as db:
        db.execute(
            f"COPY (SELECT * FROM read_json('{tmp_path / 'rows.json'}')) TO '{path}' "
            "(FORMAT parquet)"
        )
    one = explorer.football(path, games=1)
    assert list(one.games) == ["2026_02"]
    told = game("2026_02", one.games["2026_02"])
    assert told["final"] == [0, 6] and not told["finished"]
    assert one.games["2026_02"].actions[0].event == EventKey(
        "american-football", "nfl", "2026", "2026_02"
    )
