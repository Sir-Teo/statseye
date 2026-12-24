"""The strength filter behind the ledger protocol, the command and a season's simulation."""

import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")
from conftest import MIN, S, T, fact
from test_engine_season_simulation import BEST_OF_SEVEN, TEAMS, league, semis, toy

from statseye.cli import main
from statseye.core import stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import Result, synthetic
from statseye.engine.season.providers import Matchup, Strengths
from statseye.online import Key, Question, Resolution, evaluate
from statseye.presets import untuned
from statseye.skill import Contest, Kind, Skill
from statseye.skill_online import NAME, SkillModel

DAY = timedelta(days=1)


def ask(n, sides=("a", "b"), classes=("away", "home"), **data):
    return Question(Key(S, f"g{n}", "winner"), T + n * DAY, classes,
                    {"participants": list(sides), **data})  # fmt: skip


def came(q, margin, **data):
    return Resolution(q.key, q.at + 5 * 60 * MIN, "home" if margin > 0 else "away", 1,
                      {"margin": margin, **data})  # fmt: skip


def replay(rows, settings=None):
    settings = settings or untuned(12)
    return evaluate(sorted(rows, key=lambda r: r.at), lambda: SkillModel(settings),
                    models=[NAME], version="t")  # fmt: skip


def chances(run):
    return [f.probabilities[NAME] for f in run.forecasts.values()]


def test_a_ledger_replay_is_the_filter_itself():
    questions = [ask(n, neutral=n % 4 == 0) for n in range(8)]
    rows = [x for q in questions for x in (q, came(q, 7 if q.at.day % 3 else -4))]
    model, mine = Skill(untuned(12)), []
    for q in questions:
        g = Contest(q.key.event, q.at.timestamp(), S.season, {"team:a": 1.0}, {"team:b": 1.0},
                    q.data["neutral"])  # fmt: skip
        mine.append(model.forecast(g).chances)
        model.learn(g, 7 if q.at.day % 3 else -4)
    assert chances(replay(rows)) == [pytest.approx(x) for x in mine]


def test_people_change_a_forecast_and_what_took_place_is_what_is_learned():
    s = untuned(12, kinds={"team": Kind(0.4), "player": Kind(0.4)})
    side = lambda p: [{"team:a": 1.0, p: 1.0}, {"team:b": 1.0}]  # noqa: E731
    rows = []
    for n in range(10):
        q = ask(n, parts=side("player:star"))
        rows += [q, came(q, 15 if n % 2 else -9,
                         parts=side("player:star" if n % 2 else "player:sub"))]  # fmt: skip
    rows += [ask(20, parts=side("player:star")), ask(21, parts=side("player:sub"))]
    *_, star, sub = chances(replay(rows, s))
    assert star[1] > sub[1] + 0.1


def test_it_refuses_what_it_cannot_answer():
    with pytest.raises(ValueError, match="settings give"):
        replay([ask(1, classes=("away", "draw", "home"))])
    with pytest.raises(ValueError, match="distinct"):
        replay([ask(1, sides=("a", "a"))])
    q = ask(1)
    with pytest.raises(ValueError, match="disagree"):
        replay([q, Resolution(q.key, q.at + DAY, "home", 1, {"margin": -3}), ask(3)])


def test_the_command_adds_it_beside_the_others_and_changes_none_of_them(ledger, capsys):
    for n in range(6):
        ledger.append([
            fact(0, event_id=f"g{n}", kind="schedule",
                 value=dict(participants=["a", "b"], status="scheduled",
                            starts_at=stamp(T + DAY + n * DAY))),
            fact(1440 * (n + 1) + 200, event_id=f"g{n}", kind="result",
                 value={"points": {"a": 90 + n, "b": 92}}),
        ][: 1 if n == 2 else 2])  # fmt: skip
    path = str(ledger._db.execute("pragma database_list").fetchone()[2])
    args = ["--db", path, "duel-backtest", "--scope", S.sport, S.competition, S.season,
            "--source", "official", "--until", stamp(T + 30 * DAY), "--scale", "12",
            "--home", "2"]  # fmt: skip
    assert main(args) == 0
    old = json.loads(capsys.readouterr().out)
    assert main([*args, "--skill"]) == 0
    new = json.loads(capsys.readouterr().out)
    assert set(new["scores"]) - set(old["scores"]) == {NAME}
    assert all(new["scores"][k] == v for k, v in old["scores"].items())
    assert new["version"].startswith(old["version"] + "+skill")


def test_a_season_is_simulated_from_it_with_its_doubt():
    model = Skill(untuned(12, kinds={"team": Kind(0.5), "player": Kind(0.4)}))
    for n in range(40):
        h, a = TEAMS[n % 4], TEAMS[(n + 1 + n // 4 % 3) % 4]
        if h == a:
            continue
        star = {"player:star": 1.0} if h == TEAMS[0] else {}
        g = Contest(f"g{n}", n * 86400, "1", {f"team:{h}": 1.0, **star}, {f"team:{a}": 1.0})
        model.learn(g, 14 if star else 1)
    whole = {t: {f"team:{t}": 1.0} for t in TEAMS}
    hurt = {k: dict(v) for k, v in whole.items()}
    whole[TEAMS[0]]["player:star"] = 1.0
    with_star, without = Strengths.skilled(model, whole), Strengths.skilled(model, hurt)
    game = Matchup(TEAMS[0], TEAMS[1], "regular")
    assert with_star.chance(game) > without.chance(game) + 0.05
    assert sum(with_star.rating.values()) == pytest.approx(0)
    assert all(0 < e < 12 for e in with_star.error.values())
    assert Strengths.skilled(model, whole, doubt=False).error is None
    season = league(rules=toy(bracket=semis(final=BEST_OF_SEVEN)))
    first, second = (season.simulate(2000, seed=4, provider=p) for p in (with_star, without))
    title = [f.probability(f.team(TEAMS[0]).champion) for f in (first, second)]
    assert title[0] > title[1] + 0.05  # One player's absence reaches the title.
    with pytest.raises(Unsupported, match="draws"):
        Strengths.skilled(Skill(untuned(2, draws=0.2)), whole)


def test_scores_alone_are_enough_for_a_season():
    done = ["ANT", "ANT", "ANT"]
    fitted = Strengths.fitted(league(done), untuned(12))
    assert set(fitted.rating) == set(TEAMS) and "results" in fitted.note
    start = Strengths.fitted(league(), untuned(12))
    assert all(v == pytest.approx(0) for v in start.rating.values())
    assert sum(fitted.error.values()) < sum(start.error.values())
    again = Strengths.fitted(league(done), untuned(12), before=[league()], pace=0.5)
    assert again.pace == 0.5


def ended(results):
    """The six games, the first few of them over as given."""
    season = league(["ANT"] * len(results))
    held = {f"g{i}": r for i, r in enumerate(results)}
    fixtures = tuple(replace(f, result=held.get(f.id)) for f in season.fixtures)
    return replace(season, fixtures=fixtures)


LEARN = {
    "fitted": lambda season, **more: Strengths.fitted(season, untuned(12), **more),
    "learned": lambda season, **more: Strengths.learned(season, scale=12, home=2, **more),
}


@pytest.mark.parametrize("name", LEARN)
def test_a_walkover_is_left_out_of_what_is_learned_and_counted(name):
    learn, one, two = LEARN[name], Result.score(101, 90), Result.score(80, 99)
    whole = learn(ended([one, two]))
    assert "walkover" not in whole.note and whole.note.endswith("2 results")
    # Where it stands between them, the rest are learned as if it were not there.
    held = learn(ended([one, two, Result(1, how="walkover")]))
    assert held.note == whole.note + ", 1 walkover left out"
    assert (held.rating, held.error) == (whole.rating, whole.error) and held.id != whole.id
    before = ended([Result(-1, how="walkover")])
    both = learn(ended([Result(1, how="walkover"), two]), before=[before])
    assert both.note.endswith("1 results, 2 walkovers left out")
    # A game that was played and has no score is still refused.
    for bare in (Result(1), Result(1, how="retired")):
        with pytest.raises(Unsupported, match="g1 has no score to learn from"):
            learn(ended([one, bare]))
    drawn = synthetic.draw()
    assert learn(drawn).note.endswith("1 walkover left out")


@pytest.mark.parametrize("name", LEARN)
def test_a_side_that_gives_up_is_not_rated_up_for_its_lead(name):
    learn = LEARN[name]
    narrow = learn(ended([Result.score(0, 1)]))
    for home, away in ((1, 0), (30, 2), (7, 7)):
        held = learn(ended([Result(-1, home, away, how="retired")]))
        assert held.rating == narrow.rating and held.rating["ANT"] < held.rating["BEE"]
    ahead = learn(ended([Result(1, 9, 2, how="retired")]))
    assert ahead.id == learn(ended([Result.score(9, 2)])).id


def test_a_season_is_simulated_with_the_luck_the_filter_has_learned():
    """A game is told the same by the filter and by the seasons made from it."""
    model = Skill(replace(untuned(12, odds=False), ends=(0.4, 0.4, 0.02, 0.02)))
    for n in range(60):
        h, a = TEAMS[n % 4], TEAMS[(n + 1) % 4]
        model.learn(Contest(f"g{n}", n * 86400, "1", {f"team:{h}": 1.0}, {f"team:{a}": 1.0}), 9 - n % 4)
    whole = {t: {f"team:{t}": 1.0} for t in TEAMS}
    made = Strengths.skilled(model, whole, doubt=False)
    assert made.sd == model.luck != model.settings.out * model.settings.scale
    told = model.forecast(Contest("x", 60 * 86400, "1", whole[TEAMS[0]], whole[TEAMS[1]]))
    assert made.sd**2 == pytest.approx(told.close**2 - told.doubt**2)
