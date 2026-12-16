"""What must hold of any season played out, and the faults an independent review found that did not.

The first ten tests are one for each finding of the review of 604895d.
"""

import importlib.util
from dataclasses import fields, replace
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye.engine.future import EventKey, Unsupported
from statseye.engine.query import Event
from statseye.engine.rules import BASKETBALL_RULES, SOCCER_RULES, TENNIS_RULES, described
from statseye.engine.season import Law, Matchup, Matrix, Result, Strengths, integrity, synthetic
from statseye.engine.season.change import SeasonComparison, explain_change, replay
from statseye.engine.season.integrity import alike, problems
from statseye.engine.season.providers import Goals, mix
from statseye.engine.season.story import Attacks, tell
from statseye.engine.season.tennis import Match, Serves
from statseye.engine.sports import TENNIS
from statseye.engine.tennis import TennisRules
from statseye.engine.trajectory import Attack, Minutes, Points, Possessions, play, play_to

ROOT = Path(__file__).resolve().parent.parent
SHORT = replace(BASKETBALL_RULES, sport=replace(BASKETBALL_RULES.sport, periods=(60, 60)))


def _invented():
    path = ROOT / "examples" / "possession_to_title.py"
    spec = importlib.util.spec_from_file_location("possession_to_title", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.invented()


@pytest.fixture(scope="module")
def under_way():
    """A season with a game under way: the season, its ID, actions, provider and law from there."""
    season, slot, actions, provider, policy, _ = _invented()
    f = season.fixture(slot)
    plays = policy(Matchup(*f.sides, f.stage))
    return season, slot, actions, provider, plays.law(plays.begin(BASKETBALL_RULES, actions))


def running(season, n=0):
    f = season.remaining[n]
    return replace(
        season,
        fixtures=tuple(replace(g, status="in_progress") if g == f else g for g in season.fixtures),
    ), f


# The review's ten findings.


def test_a_game_that_cannot_end_level_is_given_no_chance_to():
    season, f = running(synthetic.four())
    for law in ((0.0, 1.0, 0.0), (0.5, 0.1, 0.4), Law([1], [1.0], margin=[0])):
        with pytest.raises(ValueError, match="level"):
            season.simulate(100, live={f.id: law})
    # No chance of it is as good as not naming it, and a league may have draws.
    a, b = (season.simulate(50, live={f.id: law}) for law in ((0.6, 0.0, 0.4), 0.6))
    assert a.id == b.id
    league, g = running(synthetic.league(32))
    assert league.simulate(20, live={g.id: (0.2, 0.6, 0.2)}).draws == 20
    with pytest.raises(ValueError, match="winner at a level score"):
        league.simulate(20, live={g.id: Law([1], [1.0], [2], [2])})


def test_a_live_score_is_part_of_the_name():
    season, f = running(synthetic.league(32))
    a, b = (season.simulate(200, live={f.id: Law.of(Result.score(i, i))}) for i in (0, 5))
    assert a.path(0).games[0] != b.path(0).games[0] and a.id != b.id


def unlike():
    """Two futures whose ties are settled in different seasons, for want of margins in one."""
    season = synthetic.four()
    return [
        season.simulate(4_000, provider=Matrix({}, default=Law([-1, 1], [0.5, 0.5], margin=margin)))
        for margin in (None, [-1, 1])
    ]


def test_a_margin_is_part_of_a_providers_name():
    a, b = unlike()
    assert a.id != b.id and a.provider.id != b.provider.id


def test_the_error_of_a_difference_is_of_the_difference_reported():
    a, b = unlike()
    event = a.team("alder-bay").champion
    change = a.compare(b).probability(event)
    assert change.delta == b.probability(event) - a.probability(event)
    assert a.estimate(event).draws != b.estimate(event).draws
    delta, error = integrity._left_out((a, b), event, 200)
    assert delta == pytest.approx(change.delta) and error > 0
    assert change.standard_error == pytest.approx(error, rel=0.2)
    # How far the difference really strays from run to run.
    season, told, errors = a.season, [], []
    for seed in range(150):
        one, two = (season.simulate(400, seed=seed, provider=f.provider) for f in (a, b))
        c = one.compare(two).probability(event)
        told.append(c.delta)
        errors.append(c.standard_error)
    assert np.std(told) == pytest.approx(np.mean(errors), rel=0.2)


def test_putting_in_a_winner_keeps_what_was_known_of_the_margin():
    season, f = running(synthetic.four())
    future = season.simulate(100, live={f.id: Law([-1, 1], [0.5, 0.5], margin=[-1, 1])})
    after = replay(future, season.scenario(force={f.id: f.home}))
    assert [after.path(i)._margin(f) for i in range(10)] == [1] * 10
    # Without it the margin is one from before the game began, and the answer says so.
    bare = season.scenario(force={f.id: f.home}).simulate(100)
    assert any("as before they began" in a for a in bare.provenance()["assumptions"])
    assert not any("as before they began" in a for a in after.provenance()["assumptions"])
    with pytest.raises(Unsupported, match="no chance"):
        season.scenario(force={f.id: f.home}).simulate(10, live={f.id: 0.0})


def test_actions_that_can_be_read_once_are_gone_on_from_all_the_same(under_way):
    season, slot, actions, provider, _ = under_way
    policy = provider.policy(Matchup(*season.fixture(slot).sides, "regular"))
    for run in (
        lambda rows: play_to(BASKETBALL_RULES, policy, actions[0].event, 1, actions=rows),
        lambda rows: play(BASKETBALL_RULES, policy, actions[0].event, actions=rows),
    ):
        a, b = run(actions), run(iter(actions))
        assert len(b.recorded) == len(actions) and a.id == b.id


def test_a_story_goes_on_only_from_the_game_it_names(under_way):
    season, slot, actions, provider, law = under_way
    path = season.simulate(50, provider=provider, live={slot: law}).path()
    wrong = [replace(a, event=a.event._replace(event_id="wrong")) for a in actions]
    with pytest.raises(ValueError, match="are of"):
        tell(path, recorded={slot: wrong})
    with pytest.raises(ValueError, match="are of"):
        tell(path, recorded={slot: [*actions[:-1], wrong[-1]]})
    other = next(f.id for f in season.remaining if f.id != slot)
    with pytest.raises(Unsupported, match="only a game under way"):
        tell(path, recorded={slot: actions, other: actions})
    with pytest.raises(KeyError):
        tell(path, recorded={slot: actions, "nothing": actions})


def test_a_story_is_coherent_only_with_the_chances_from_where_the_game_stood(under_way):
    season, slot, actions, provider, law = under_way
    tale = lambda live: tell(  # noqa: E731
        season.simulate(50, provider=provider, live={slot: live}).path(), recorded={slot: actions}
    )
    assert tale(law).coherent
    assert not tale(1.0).coherent
    # One with the same chance of a win and another of each margin is not the same.
    apart = Law(law.winner, law.chance, margin=law.margin + 2 * law.winner)
    assert apart.wins() == law.wins() and not tale(apart).coherent


def test_one_season_can_be_added_to():
    season = synthetic.four()
    one = season.simulate(1)
    assert not {"gap", "goals", "place"} & one._held.keys()
    assert one.extend(10).championship_odds() == season.simulate(10).championship_odds()
    assert integrity._differ(season.simulate(7, batch=1), season.simulate(7)) == []


def test_a_path_is_one_of_the_seasons_a_condition_kept():
    future = synthetic.four().simulate(200)
    event = future.team("corran").champion
    given_ = future.given(event)
    assert given_.path().champion == "corran"
    assert given_.path().draw == future.first_draw(event) == given_.first_draw(event)
    with pytest.raises(ValueError, match="is not one in which Corran is champion"):
        given_.path(0)
    assert future.path().draw == 0
    with pytest.raises(IndexError):
        given_.path(200)


# What else was wrong in the same ways.


def test_a_condition_is_named_by_what_it_keeps_and_not_by_what_it_is_called():
    future = synthetic.four().simulate(200)
    key = ("team", "corran", "wins")
    few, many = (
        future.given(Event("enough wins", {key}, lambda c, n=n: c[key] >= n)) for n in (2, 3)
    )
    assert few.conditions == many.conditions and few.id != many.id


@pytest.mark.parametrize(
    "make",
    [
        lambda rules: Possessions(Attack(0.4, 0.1, 0.1), Attack(0.4, 0.1, 0.1), rules=rules),
        lambda rules: Attacks({"a": Attack(0.4, 0.1, 0.1)}, rules=rules),
    ],
)
def test_the_rules_played_by_are_part_of_the_name(make):
    assert make(BASKETBALL_RULES).id != make(SHORT).id


def test_every_figure_of_a_sets_of_rules_is_part_of_its_name():
    decider = replace(TENNIS_RULES, decider=10)
    assert Points(Match(0.6, 0.6)).id != Points(Match(0.6, 0.6, decider)).id
    short = replace(SOCCER_RULES, sport=replace(SOCCER_RULES.sport, periods=(1800, 1800)))
    assert Minutes(1, 1).id != Minutes(1, 1, rules=short).id
    for rules in (BASKETBALL_RULES, SOCCER_RULES, TENNIS_RULES, decider):
        assert {f.name for f in fields(rules)} < described(rules).keys()
    five = TennisRules(replace(TENNIS, periods=(1,) * 5))
    assert described(five) != described(TENNIS_RULES)

    class Odd:
        pass

    with pytest.raises(TypeError, match="no plain form"):
        described(replace(BASKETBALL_RULES, tracked=Odd()))


def test_futures_of_one_seed_are_compared_as_one_set_of_random_numbers():
    season, f = synthetic.four(), synthetic.four().remaining[0]
    event = lambda future: future.team("corran").champion  # noqa: E731
    told, reported, apart = [], [], []
    for seed in range(200):
        whole = season.simulate(600, seed=seed)
        # Part of the same seasons, and the same seasons under a condition.
        some = season.simulate(300, seed=seed)
        won = whole.given(whole.wins_fixture(f.id, f.home))
        row = [whole.compare(x).probability(event(whole)) for x in (some, won)]
        assert all(c.paired for c in row)
        told.append([c.delta for c in row])
        reported.append([c.standard_error for c in row])
        apart.append(
            [np.hypot(*(x.estimate(event(whole)).standard_error for x in (whole, y)))
             for y in (some, won)]
        )  # fmt: skip
    strayed = np.std(told, axis=0)
    assert strayed == pytest.approx(np.mean(reported, axis=0), rel=0.15)
    # Taken for strangers they would have seemed far less certain than they are.
    assert (np.mean(apart, axis=0) > 1.2 * strayed).all()
    other = season.simulate(300, seed=9_999)
    loose = whole.compare(other).probability(event(whole))
    assert not loose.paired and loose.standard_error == pytest.approx(
        np.hypot(*(x.estimate(event(x)).standard_error for x in (whole, other)))
    )


def test_a_game_that_stands_another_way_is_news_of_its_own():
    season, f = running(synthetic.four())
    target = lambda future: future.team(f.home).champion  # noqa: E731
    one, two = (season.simulate(2_000, live={f.id: p}) for p in (0.2, 0.9))
    told = explain_change(one, two, target(one))
    assert dict(told.news) == {"live": 1} and told.residual == pytest.approx(0, abs=1e-12)
    assert told.forward["live"] == pytest.approx(told.after - told.before) and told.after != (
        told.before
    )
    assert explain_change(one, one, target(one)).news == {}
    with pytest.raises(Unsupported, match="one seed and as many draws"):
        explain_change(season.simulate(1_000, live={f.id: 0.2}), two, target(one))


def test_the_mean_of_two_floors_keeps_the_margins():
    laws = {
        ("a", "b"): Law([-1, 1], [0.3, 0.7], margin=[-4, 6]),
        ("b", "a"): Law([-1, 1, 1], [0.5, 0.2, 0.3], margin=[-6, 1, 2]),
    }
    law = Matrix(laws, neutral="average").law(Matchup("a", "b", "late", neutral=True))
    assert dict(zip(law.margin.tolist(), law.chance.tolist(), strict=True)) == pytest.approx(
        {-4: 0.15, -2: 0.15, -1: 0.1, 6: 0.6}
    )


def test_a_made_up_action_is_not_taken_for_a_recorded_one(under_way):
    season, slot, actions, provider, _ = under_way
    policy = provider.policy(Matchup(*season.fixture(slot).sides, "regular"))
    told = play(BASKETBALL_RULES, policy, actions[0].event, actions=actions)
    with pytest.raises(ValueError, match="made up"):
        play(BASKETBALL_RULES, policy, told.event, actions=told.actions[:-1])
    with pytest.raises(ValueError, match="rules are"):
        play(SOCCER_RULES, Minutes(1, 1), told.event)


# Laws.


@pytest.mark.parametrize(
    ("bad", "why"),
    [
        (dict(winner=[-1, 1], chance=[0.5, 0.5], margin=[-1.5, 2]), "whole number"),
        (dict(winner=[-1, 1], chance=[0.5, 0.5], margin=[-1, np.nan]), "whole number"),
        (dict(winner=[-1, 1], chance=[0.5, 0.5], margin=[1]), "for each outcome"),
        (dict(winner=[1], chance=[1.0], margin=[40_000]), "no more than"),
        (dict(winner=[1], chance=[1.0], home=[3]), "both scores or neither"),
        (dict(winner=[1], chance=[1.0], home=[1], away=[-2]), "below zero"),
        (dict(winner=[1], chance=[1.0], home=[3], away=[1], margin=[1]), "less the away"),
        (dict(winner=[2], chance=[1.0]), "a winner is"),
        (dict(winner=[-1], chance=[1.0], margin=[3]), "disagree"),
    ],
)
def test_a_law_that_means_nothing_is_refused(bad, why):
    with pytest.raises(ValueError, match=why):
        Law(**bad)


def test_a_law_cannot_be_changed_after_it_was_made():
    winner, chance = np.array([-1, 1]), np.array([0.5, 0.5])
    law = Law(winner, chance, margin=np.array([-3, 3]))
    winner[0], chance[0] = 1, 0.9
    assert law.winner.tolist() == [-1, 1] and law.chance.tolist() == [0.5, 0.5]
    with pytest.raises(ValueError, match="read-only"):
        law.chance[0] = 1


laws = st.lists(
    st.tuples(st.integers(0, 4), st.integers(0, 4), st.integers(0, 5)), min_size=1, max_size=8
).filter(lambda rows: sum(r[2] for r in rows))


def _law(rows, scores=True):
    rows = sorted(rows, key=lambda r: (r[0] > r[1]) - (r[0] < r[1]))
    home, away, chance = np.array(rows).T
    law = dict(winner=np.sign(home - away), chance=chance / chance.sum())
    return Law(**law, home=home, away=away) if scores else Law(**law, margin=home - away)


@settings(max_examples=200, deadline=None)
@given(laws, st.booleans())
def test_laws_keep_their_meaning_turned_mixed_and_named(rows, scores):
    law = _law(rows, scores)
    assert (law.chance > 0).all() and law.chance.sum() == pytest.approx(1)
    back = law.turned().turned()
    assert law.apart(back) < 1e-12 and back.winner.tolist() == law.winner.tolist()
    assert (back.margin == law.margin).all()
    assert law.turned().wins() == pytest.approx(law.chance[law.winner < 0].sum())
    assert mix([(0.5, law), (0.5, law)]).apart(law) < 1e-12
    # It is drawn from at both ends of the range without an ending that has no chance.
    at = law.pick(np.array([0.0, 0.5, np.nextafter(1, 0)]))
    assert law.winner[at].tolist() == sorted(law.winner[at].tolist())
    bare = Law.of(1.0)
    assert law.apart(bare) == 1.0


# Every sport, competition and provider.


def seasons():
    four, league = synthetic.four(), synthetic.league(30)
    ids = four.competition.ids
    chances = {(a, b): 0.35 + 0.1 * i for i, a in enumerate(ids) for b in ids if a != b}
    attacks = Attacks({t: Attack(0.38 - 0.01 * i, 0.12, 0.13) for i, t in enumerate(ids)},
                      home=0.01)  # fmt: skip
    flat = Strengths({t: float(i) for i, t in enumerate(ids)}, home=2, sd=11)
    return {
        "strengths, drawn anew": (four, None),
        "strengths, known": (four, flat),
        "winners only": (four, Matrix(chances, neutral="average")),
        "possessions": (four, attacks),
        "goals": (league, None),
        "a knockout, point by point": (synthetic.draw(), None),
        "thirty teams": (synthetic.nba_format(), None),
    }


@pytest.mark.parametrize("name", list(seasons()))
def test_nothing_is_wrong_with_any_kind_of_season(name):
    season, provider = seasons()[name]
    assert problems(season, provider, draws=240) == []


def test_nothing_is_wrong_with_a_season_around_a_game_under_way(under_way):
    season, slot, actions, provider, law = under_way
    assert problems(season, provider, live={slot: law}, recorded={slot: actions}) == []
    league, f = running(synthetic.league(32))
    score = Law([-1, 0, 1], [0.2, 0.3, 0.5], [0, 1, 2], [1, 1, 1])
    assert problems(league, live={f.id: score}, draws=200) == []


@pytest.mark.parametrize(
    ("fault", "what"),
    [
        (("change.SeasonComparison", "_change",
          lambda self, asked, a, b, e1, e2: SeasonComparison._real(self, asked, a, b, e1, e2)
          ._replace(standard_error=0.0)), "an error of"),
        (("outlook.SeasonFuture", "path",
          lambda self, draw=None: __import__("statseye.engine.season.path", fromlist=["Path"])
          .Path.of(self, draw or 0)), "is shown as one given it"),
        (("simulate.Plan", "id", property(lambda self: "one name")), "leaves the name"),
        (("providers.Law", "given",
          lambda self, way: Law([way], [1.0], margin=[way * 5_000])), "could not once put in"),
        (("story", "_agrees", lambda *_: True), "called coherent"),
    ],
)  # fmt: skip
def test_the_check_sees_each_kind_of_fault(fault, what, monkeypatch, under_way):
    _seen(fault, what, monkeypatch, under_way)


def _seen(fault, what, monkeypatch, under_way):
    import statseye.engine.season as package

    where, name, new = fault
    module, _, kind = where.partition(".")
    target = getattr(package, module)
    target = getattr(target, kind) if kind else target
    if kind == "SeasonComparison":
        monkeypatch.setattr(target, "_real", target._change, raising=False)
    monkeypatch.setattr(target, name, new)
    season, slot, actions, provider, law = under_way
    if module == "story":
        law = Law.of(0.95)
    found = problems(season, provider, live={slot: law}, recorded={slot: actions})
    assert any(what in w for w in found), found


def test_parts_that_do_not_join_are_seen(monkeypatch):
    from statseye.engine.season import simulate

    def lumpy(real):
        return lambda self, slot, purpose: real(self, slot, purpose)[::-1]

    for name in ("uniform", "normal"):
        monkeypatch.setattr(simulate._Run, name, lumpy(getattr(simulate._Run, name)))
    assert any("came out" in w for w in problems(synthetic.four(), draws=240))


def test_an_intervention_that_stirs_other_games_is_seen(monkeypatch):
    from statseye.engine.season import simulate

    def stirred(real):
        return lambda self, slot, purpose: real(self, slot + str(len(self.plan.forced)), purpose)

    for name in ("uniform", "normal"):
        monkeypatch.setattr(simulate._Run, name, stirred(getattr(simulate._Run, name)))
    assert any(w.startswith("putting in") for w in problems(synthetic.four(), draws=240))


def test_providers_that_differ_have_names_that_differ():
    at = [Matchup("a", "b", "regular", level=True), Matchup("b", "a", "regular", level=True)]
    pair = {("a", "b"), ("b", "a")}
    ones = dict.fromkeys("ab", 1.0)
    margin = lambda m: Law([-1, 1], [0.5, 0.5], margin=[-m, m])  # noqa: E731
    score = lambda h: Law([0], [1.0], [h], [h])  # noqa: E731
    flat = dict.fromkeys("ab", 0.0)
    attack = dict.fromkeys("ab", Attack(0.4, 0.1, 0.1))
    many = [
        *(Matrix(dict.fromkeys(pair, margin(m))) for m in (1, 2)),
        *(Matrix(dict.fromkeys(pair, score(h))) for h in (0, 5)),
        Matrix(dict.fromkeys(pair, 0.5)),
        *(Strengths(flat, home=h, sd=s) for h in (0, 1) for s in (10, 11)),
        Strengths(flat, home=0, sd=10, margins=False),
        *(Goals(ones, ones, base=b, home=h) for b in (1.0, 1.1) for h in (1.0, 1.2)),
        *(Attacks(attack, home=h, rules=r) for h in (0, 0.01) for r in (BASKETBALL_RULES, SHORT)),
        *(Serves(flat, flat, base=b, rules=r) for b in (0.6, 0.62)
          for r in (TENNIS_RULES, replace(TENNIS_RULES, decider=10))),
    ]  # fmt: skip
    assert alike(many, at) == [] and len({p.id for p in many}) == len(many)

    class Forgetful(Matrix):
        def to_dict(self):
            return {"provider": "forgetful"}

    found = alike([Forgetful(dict.fromkeys(pair, p)) for p in (0.4, 0.5)], at)
    assert len(found) == 1 and "differ on b at a" in found[0]


def test_every_part_of_a_competition_is_part_of_its_name():
    c = synthetic.league().competition
    changed = {
        "season": "2031", "version": "x.1", "games": 37, "points": (2, 1, 0), "draws": False,
        "zone": "Europe/Paris", "places": {"champion": (1, 2)},
        "ranking": replace(c.ranking, many=c.ranking.many[:-1]),
    }  # fmt: skip
    for name, value in changed.items():
        assert replace(c, **{name: value}).id != c.id, name


def test_a_season_of_a_game_under_way_is_played_on_from_any_moment(under_way):
    """However much was recorded, what is told begins with exactly that."""
    season, slot, actions, provider, _ = under_way
    policy = provider.policy(Matchup(*season.fixture(slot).sides, "regular"))
    event = EventKey("basketball", "four", season.competition.season, slot)
    for n in (0, 1, 24, 25, 60, len(actions)):
        told = play(BASKETBALL_RULES, policy, event, actions=iter(actions[:n]), seed=n)
        assert list(told.recorded) == actions[:n] and told.replay() == told.state
        assert told.begun.home == sum(a.points for a in actions[:n] if a.side == "home")


# Each of the guards above, one at a time.


def test_endings_are_held_to_the_stage_and_the_sport():
    draw = synthetic.draw()
    f = next(f for f in draw.fixtures if f.status == "upcoming")
    held = tuple(replace(g, status="in_progress") if g == f else g for g in draw.fixtures)
    season = replace(draw, fixtures=held)
    with pytest.raises(ValueError, match="cannot end level"):
        season.simulate(10, live={f.id: (0.3, 0.4, 0.3)})
    assert season.simulate(10, live={f.id: 0.3}).draws == 10
    # A league that has draws has none in a later round.
    plan = synthetic.league().simulate(1).plan
    level = Law.of((0.3, 0.4, 0.3))
    assert plan._legal(level, "regular", "a game") is level
    with pytest.raises(ValueError, match="cannot end level"):
        plan._legal(level, "final", "a game")
    kicks = Law([1], [1.0], [1], [1])
    assert plan._legal(kicks, "final", "a game") is kicks
    with pytest.raises(ValueError, match="winner at a level score"):
        plan._legal(kicks, "regular", "a game")
    # What a provider says is held to the same, and tennis to its sets.
    four = synthetic.four()
    with pytest.raises(ValueError, match="winner at a level score"):
        four.simulate(10, provider=Matrix({}, default=Law([1], [1.0], margin=[0])))
    sets = replace(four, competition=replace(four.competition, sport="tennis"))
    for law in (Law([1], [1.0], [3], [1]), Law([1], [1.0], [1], [1])):
        assert sets.simulate(10, provider=Matrix({}, default=law)).draws == 10


def test_only_a_game_under_way_is_said_to_lack_its_standing():
    season = synthetic.four()
    f = season.remaining[0]
    after = season.scenario(force={f.id: f.home}).simulate(10)
    assert not any("as before they began" in a for a in after.provenance()["assumptions"])


def test_each_kind_of_news_is_given_only_its_own_part():
    season, f = running(synthetic.four())
    other = season.remaining[1]
    result = Result.score(101, 99)
    later = tuple(
        replace(g, status="settled", result=result) if g.id == other.id else g
        for g in season.fixtures
    )
    target = lambda future: future.team(f.home).champion  # noqa: E731
    before = season.simulate(3_000, live={f.id: 0.1})
    after = replace(season, fixtures=later).simulate(3_000, live={f.id: 0.95})
    told = explain_change(before, after, target(before))
    assert dict(told.news) == {"results": 1, "live": 1}
    results = replace(season, fixtures=later).simulate(3_000, live={f.id: 0.1})
    live = season.simulate(3_000, live={f.id: 0.95})
    start = before.probability(target(before))
    assert told.forward["results"] == pytest.approx(results.probability(target(results)) - start)
    assert told.backward["live"] == pytest.approx(live.probability(target(live)) - start)


def test_a_difference_counts_every_season_either_side_could_use():
    future = synthetic.four().simulate(500)
    f = future.season.remaining[0]
    won, lost = (future.given(future.wins_fixture(f.id, team)) for team in f.sides)
    for one, two in ((won, lost), (lost, won)):
        assert one.compare(two).mean(future.team("corran").wins).draws == 500


def test_a_story_is_not_coherent_where_strengths_are_drawn_or_a_later_round_differs():
    season, ids = synthetic.four(), synthetic.four().competition.ids
    attacks = Attacks({t: Attack(0.38, 0.12, 0.13) for t in ids}, home=0.015)

    class Drawn(Strengths):
        policy = staticmethod(attacks.policy)

        def law(self, matchup):
            return attacks.law(matchup)

    flat = dict.fromkeys(ids, 0.0)
    drawn = Drawn(flat, home=2, sd=12, error=dict.fromkeys(ids, 3.0), margins=False)
    assert not tell(season.simulate(5, provider=drawn).path()).coherent
    path = season.simulate(5, provider=attacks).path()
    other = Possessions(Attack(0.5, 0.12, 0.13), Attack(0.3, 0.12, 0.13))
    late = lambda m: attacks.policy(m) if m.stage == "regular" else other  # noqa: E731
    assert tell(path).coherent and not tell(path, late).coherent


@pytest.mark.parametrize(
    ("fault", "what"),
    [
        (("outlook.SeasonFuture", "id", property(lambda self: f"{self._batch}")), "another name"),
        (("outlook.SeasonFuture", "id", property(lambda self: "one")), "does not change the name"),
        (("change.SeasonComparison", "_change",
          lambda self, *given: (c := SeasonComparison._real(self, *given))
          ._replace(delta=c.delta + 0.01)), "and not"),
        (("integrity", "current", lambda actions: actions[:-1]), "does not go on from"),
    ],
)  # fmt: skip
def test_the_check_sees_each_smaller_fault(fault, what, monkeypatch, under_way):
    _seen(fault, what, monkeypatch, under_way)
