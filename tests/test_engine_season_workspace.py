"""Scenarios kept by name: the same changes give the same season however they were put together."""

import json
from dataclasses import replace
from itertools import permutations

import pytest

from statseye.engine.future import Unsupported
from statseye.engine.season import synthetic
from statseye.engine.season.__main__ import main
from statseye.engine.season.change import SeasonComparison
from statseye.engine.season.providers import Strengths
from statseye.engine.season.snapshot import Result
from statseye.engine.season.workspace import Clash, Scenario, Workspace, restore, save

HOW = dict(draws=600, seed=7)
A, B, C, D = synthetic.four().competition.ids


@pytest.fixture
def season():
    return synthetic.four()


@pytest.fixture
def work(tmp_path, season):
    return Workspace.start(tmp_path / "work", season)


def parts(season):
    return (
        Scenario.of(season, force={"game-06": C}),
        Scenario.of(season, force={"game-07": Result.score(90, 101)}, cancel=["game-10"]),
        Scenario.of(season, move={"game-12": "2026-12-01T20:00:00Z"}),
    )


def test_a_scenario_is_what_the_season_makes_of_the_same_words(season):
    words = dict(
        force={"game-06": "Corran", "game-08": Result.score(99, 90)}, cancel=["game-10"],
        move={"game-12": "2026-12-01T15:00:00-05:00"},
    )  # fmt: skip
    assert Scenario.of(season, **words).apply(season).id == season.scenario(**words).id
    again = dict(force={"game-01": B, "game-06": C}, counterfactual=True)
    assert Scenario.of(season, **again).apply(season).id == season.scenario(**again).id
    assert not Scenario() and Scenario().apply(season) is season


def test_the_same_changes_are_one_scenario_in_any_order(season):
    held = parts(season)
    every = {one.combined(*rest).id for one, *rest in permutations(held)}
    whole = Scenario.of(
        season, force={"game-07": Result.score(90, 101), "game-06": C}, cancel=["game-10"],
        move={"game-12": "2026-12-01T20:00:00Z"},
    )  # fmt: skip
    assert every == {whole.id}
    step = season
    for one in held:
        step = one.apply(step)
    assert {f.id: f for f in step.fixtures} == {f.id: f for f in whole.apply(season).fixtures}
    assert held[0].combined(held[0]) == held[0]
    assert Scenario.from_dict(json.loads(json.dumps(whole.to_dict()))) == whole


def test_every_clash_is_named_and_nothing_is_chosen(season):
    one = Scenario(
        force={"game-06": {"winner": C}, "game-08": {"winner": D}},
        out={"jo": {"team": A, "games": 2}}, move={"game-11": "2026-12-01T20:00:00Z"},
    )  # fmt: skip
    two = Scenario(
        force={"game-06": {"winner": B}}, out={"jo": {"team": A, "games": None}},
        move={"game-11": "2026-12-02T20:00:00Z"}, cancel=("game-08",),
    )  # fmt: skip
    with pytest.raises(Clash) as told:
        one.combined(two)
    reasons = told.value.reasons
    assert (
        len(reasons) == 4 and reasons == two.clashes(one) or set(reasons) == set(one.clashes(two))
    )
    assert [r.split()[0] for r in reasons] == ["game-06", "game-08", "game-11", "jo"]
    moved = Scenario(move={"game-06": "2026-12-01T20:00:00Z"})
    assert "moved" in moved.clashes(Scenario(cancel=("game-06",)))[0]
    # A score and a bare winner do not say the same, though the same side wins.
    score = Scenario(force={"game-06": {"home": 90, "away": 80}})
    assert one.clashes(score)
    assert score.clashes(Scenario(force={"game-06": {"home": 91, "away": 80}}))
    with pytest.raises(Clash, match="called off"):
        Scenario(force={"game-06": {"winner": C}}, cancel=("game-06",))
    # Three that agree two by two but for one pair.
    with pytest.raises(Clash):
        one.combined(Scenario(cancel=("game-07",)), Scenario(force={"game-06": {"winner": B}}))


def test_absences_keep_their_own_lengths_when_put_together(season):
    season = replace(season, rosters={A: ("al", "bo"), B: ("cy",)})
    worth = Strengths(dict.fromkeys(season.competition.ids, 0.0), home=2.0, sd=12,
                      players={"al": 4.0, "cy": 3.0}, note="invented")  # fmt: skip
    short = Scenario.of(season, unavailable=["al"], duration_games=2)
    long = Scenario.of(season, unavailable={"cy": B})
    both = short.combined(long).apply(season)
    said = {c["player"]: (len(c["fixtures"]), c["later_rounds"]) for c in both.changes}
    left = sum(B in f.sides for f in season.remaining)
    assert said == {"al": (2, False), "cy": (left, True)}
    assert short.apply(season).id == season.scenario(unavailable=["al"], duration_games=2).id
    assert both.simulate(50, provider=worth).draws == 50
    assert short.says(season) == (f"al of {season.competition.team(A).name} is out for 2 games",)


@pytest.mark.parametrize(
    "body",
    [
        {"force": {"g": {"winner": "a", "home": 1}}},
        {"force": {"g": {"home": 1}}},
        {"force": {"g": {"home": -1, "away": 2}}},
        {"force": {"g": {"winner": "a", "rewrite": "yes"}}},
        {"out": {"p": {"team": "a"}}},
        {"out": {"p": {"team": "a", "games": 0}}},
        {"move": {"g": "tomorrow"}},
        {"unknown": {}},
    ],
)
def test_what_is_not_a_scenario_is_refused(body):
    with pytest.raises(ValueError):
        Scenario.from_dict(body)


def test_what_the_season_refuses_is_refused_when_it_is_kept(work):
    for words, error in (
        (dict(force={"game-99": A}), KeyError), (dict(force={"game-06": A}), ValueError),
        (dict(force={"game-01": B}), Unsupported), (dict(force={"game-06": None}), ValueError),
        (dict(cancel=["game-01"]), Unsupported), (dict(), ValueError),
    ):  # fmt: skip
        with pytest.raises(error):
            work.save("no", **words)
    with pytest.raises(Unsupported):
        work.save("no", Scenario(force={"game-01": {"winner": B}}))
    assert work.names == ()


def test_a_game_played_since_is_not_rewritten_by_an_old_scenario(work):
    work.save("later", force={"game-06": C})
    work.save("past", force={"game-01": B}, counterfactual=True)
    work.combine("both", "later", "past")
    then = synthetic.four(days=60)
    held = [
        replace(f, status="settled", result=Result.score(99, 80)) if f.id == "game-06" else f
        for f in then.fixtures
    ]
    then = replace(then, fixtures=tuple(held))
    told = work.carry(then)
    assert "played since" in told["later"][0] and "played since" in told["both"][0]
    assert told["past"] == ()
    assert work.carry(work.season) == {"later": (), "past": (), "both": ()}


def test_a_name_holds_one_thing_until_it_is_replaced(work):
    first = work.save("Corran win", force={"game-06": C}, note="why")
    assert work.save("Corran win", force={"game-06": C}, note="why") == first
    with pytest.raises(ValueError, match="something else"):
        work.save("Corran win", force={"game-06": B})
    assert work.scenario("Corran win") == first
    with pytest.raises(ValueError, match="which 'Corran win' has"):
        work.save("corran-win", force={"game-06": C})
    ran = work.run("Corran win", **HOW)
    work.save("Corran win", force={"game-06": B}, replaced=True)
    assert work.scenario("Corran win") != first
    # What was run under the old meaning still says what it was.
    (kept,) = work.runs()
    assert kept == ran and kept["scenario"]["id"] == first.id
    (check,) = work.check()
    assert check.same and check.names == ()
    work.drop("Corran win")
    with pytest.raises(KeyError, match="none yet"):
        work.scenario("Corran win")
    with pytest.raises(ValueError, match="no letter"):
        work.save("···", force={"game-06": C})


def test_a_run_says_what_the_engine_says(work, season):
    work.save("one", force={"game-06": C})
    told = work.run("one", **HOW)
    before = season.simulate(**HOW)
    after = before.scenario(force={"game-06": C})
    assert (told["before"], told["after"]) == (before.id, after.id)
    pair = SeasonComparison(before, after)
    for team in season.competition.ids:
        held = told["teams"][team]
        for what, ask in (
            ("champion", before.team(team).champion),
            ("wins", before.team(team).wins),
        ):
            right = pair.probability(ask) if what == "champion" else pair.mean(ask)
            assert held[what]["now"] == right.before and held[what]["value"] == right.after
            assert held[what]["change"] == right.delta
            assert held[what]["error"] == right.standard_error
            assert held[what]["clear"] == (abs(right.delta) > 3 * right.standard_error + 1e-12)
    assert work.run("one", **HOW) == told and len(work.runs()) == 1


def test_the_folder_is_enough_to_make_every_run_again(work, season):
    work.save("one", force={"game-06": C})
    work.save("two", force={"game-07": A}, cancel=["game-10"])
    work.combine("both", "one", "two")
    for name in work.names:
        work.run(name, **HOW)
    other = Workspace.open(work.folder, season.competition, season.provider)
    assert other.season.id == season.id and other.season.audit() == season.audit()
    checks = other.check()
    assert len(checks) == 3 and all(c.same for c in checks)
    assert {n for c in checks for n in c.names} == {"one", "two", "both"}


def test_a_run_that_comes_out_otherwise_is_said_to(work, monkeypatch):
    work.save("one", force={"game-06": C})
    work.run("one", **HOW)
    path = next((work.folder / "runs").iterdir())
    body = json.loads(path.read_text())
    from statseye.core import canonical, digest

    def put(**more):
        held = {k: v for k, v in {**body, **more}.items() if k != "run_id"}
        path.write_text(json.dumps({**held, "run_id": digest(canonical(held))}))

    teams = json.loads(json.dumps(body["teams"]))
    teams[A]["champion"]["value"] += 0.001
    put(teams=teams)
    assert work.check()[0].reasons == ("its answers are others",)
    put(after="0" * 64)
    assert work.check()[0].reasons == ("its after has another ID",)
    put(provider_id="another", sampler="older")
    assert work.check()[0].reasons == ("its provider is another", "its sampler is another")
    # Altered without its name being made again.
    path.write_text(json.dumps({**body, "before": "0" * 64}))
    with pytest.raises(ValueError, match="not what was written"):
        work.check()
    # The check plays the season again and does not answer from what it remembers.
    put()
    calls = []
    simulate = type(work.season).simulate
    monkeypatch.setattr(
        type(work.season), "simulate", lambda *a, **k: calls.append(1) or simulate(*a, **k)
    )
    assert work.check()[0].same and len(calls) == 2


def test_a_folder_that_was_changed_or_is_another_seasons_is_refused(work, season):
    with pytest.raises(ValueError, match="already holds"):
        Workspace.start(work.folder, season)
    with pytest.raises(ValueError, match="not the provider"):
        Workspace.open(work.folder, season.competition, Strengths({A: 0.0}, home=0, sd=1))
    with pytest.raises(ValueError, match="not the rules"):
        restore(season.to_dict(), replace(season.competition, version="four.2"))
    record = json.loads(json.dumps(season.to_dict()))
    assert restore(record, season.competition).id == season.id
    record["fixtures"][0]["result"]["home"] += 1
    with pytest.raises(ValueError, match="not the one"):
        restore(record, season.competition)
    with pytest.raises(FileNotFoundError):
        Workspace.look(work.folder / "scenarios")
    work.save("one", force={"game-06": C})
    path = work.folder / "scenarios" / "one.json"
    path.write_text(path.read_text().replace('"corran"', '"brinmouth"'))
    with pytest.raises(ValueError, match="not what was written"):
        work.scenario("one")


def test_scenarios_beside_each_other_have_the_error_of_their_own_difference(work, season):
    work.save("one", force={"game-06": C})
    work.save("two", force={"game-06": B})
    told = work.compare("one", "two", **HOW)
    one, two = (season.simulate(**HOW).scenario(force={"game-06": t}) for t in (C, B))
    for team in season.competition.ids:
        (between,) = told["teams"][team]["champion"]["between"]
        right = SeasonComparison(one, two).probability(one.team(team).champion)
        assert (between["change"], between["error"]) == (right.delta, right.standard_error)
    assert told["scenarios"]["one"]["after"] == one.id
    with pytest.raises(ValueError, match="once"):
        work.compare("one", "one", **HOW)
    other = work.compare("one", "two", draws=600, seed=8)
    assert other["id"] != told["id"] and other["before"] != told["before"]


def test_what_two_do_beyond_each_alone(work, season):
    """Wins add up exactly. A title is worked out season by season."""
    work.save("one", force={"game-06": C})
    work.save("two", force={"game-08": C})
    told = work.together("one", "two", **HOW)
    base = season.simulate(**HOW)
    futures = [
        base, base.scenario(force={"game-06": C}), base.scenario(force={"game-08": C}),
        base.scenario(force={"game-06": C, "game-08": C}),
    ]  # fmt: skip
    for team in season.competition.ids:
        wins = told["teams"][team]["wins"]
        assert wins["beyond"] == pytest.approx(0, abs=1e-9) and not wins["clear"]
        p0, p1, p2, p3 = (f.probability(f.team(team).champion) for f in futures)
        held = told["teams"][team]["champion"]
        assert held["beyond"] == pytest.approx(p3 - p1 - p2 + p0)
        pulls = [f._pulls(f.team(team).champion) for f in futures]
        error = float(((pulls[3] - pulls[1] - pulls[2] + pulls[0]) ** 2).sum()) ** 0.5
        assert held["error"] == pytest.approx(error)
    assert told["after"] == futures[3].id
    work.save("not", force={"game-06": B})
    with pytest.raises(Clash):
        work.together("one", "not", **HOW)


def test_games_under_way_are_kept_with_a_run(tmp_path, season):
    held = [replace(f, status="in_progress") if f.id == "game-06" else f for f in season.fixtures]
    season = replace(season, fixtures=tuple(held))
    work = Workspace.start(tmp_path / "live", season)
    work.save("one", force={"game-07": A})
    told = work.run("one", live={"game-06": 0.9}, **HOW)
    right = season.simulate(live={"game-06": 0.9}, **HOW)
    assert told["before"] == right.id and told["how"]["live"] == {"game-06": 0.9}
    assert work.check()[0].same
    with pytest.raises(Unsupported, match="home side's chance"):
        work.run("one", live={"game-06": object()}, **HOW)


def test_the_page_holds_the_comparison(work, tmp_path):
    work.save("one", force={"game-06": C}, note="a note")
    body = work.gather("one", focus="Corran", **HOW)
    assert body["focus"] == C and body["scenarios"]["one"]["note"] == "a note"
    assert body["scenarios"]["one"]["says"] == ["Brinmouth at Corran on 2026-11-04 goes to Corran"]
    made = save(body, tmp_path / "out")
    assert json.loads(made["scenarios.json"].read_text()) == body
    assert body["id"] in made["scenarios.html"].read_text()


def test_the_command_from_start_to_check(tmp_path, capsys):
    folder, run = str(tmp_path / "w"), lambda *a: main(["scenarios", *a])
    assert run("new", folder) == 0
    assert run("save", folder, "one", "--force", "game-06=corran") == 0
    assert run("save", folder, "two", "--force", "game-07=90-101", "--cancel", "game-10") == 0
    assert run("combine", folder, "both", "one", "two") == 0
    assert run("run", folder, "both", "--draws", "300") == 0
    assert run("compare", folder, "--draws", "300", "--out", str(tmp_path / "out")) == 0
    assert (tmp_path / "out" / "scenarios.html").is_file()
    capsys.readouterr()
    assert run("check", folder) == 0 and "1 of 1 came out the same" in capsys.readouterr().out
    assert run("list", folder) == 0
    assert "Alder Bay at Brinmouth on 2026-11-07 ends 101–90" in capsys.readouterr().out
    assert run("save", folder, "bad", "--force", "game-06") == 2
    assert run("save", folder, "other", "--force", "game-06=brinmouth") == 0
    assert run("combine", folder, "bad", "one", "other") == 2
    assert "game-06 ends" in capsys.readouterr().err
