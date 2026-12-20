"""Events played on to a legal end, and seasons told action by action and put together again."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import numpy as np
import pytest
from test_engine_grammar import game

from statseye.engine.future import EventKey, Unsupported
from statseye.engine.grammar import SIMULATED, Action, Illegal, reduce
from statseye.engine.rules import (
    BASKETBALL_RULES,
    FOOTBALL_RULES,
    SOCCER_RULES,
    TENNIS_RULES,
    ClockRules,
)
from statseye.engine.season import Law, Matchup, Matrix, Result, synthetic
from statseye.engine.season.story import Attacks, Nobody, stakes, tell
from statseye.engine.season.tennis import Match
from statseye.engine.soccer import soccer
from statseye.engine.sports import BASKETBALL
from statseye.engine.tennis import tennis
from statseye.engine.trajectory import (
    BLOCK,
    Attack,
    Choice,
    Minutes,
    Points,
    Policy,
    Possessions,
    _numbers,
    mix,
    play,
    play_to,
    prospects,
)
from statseye.engine.units import units

T = datetime(2026, 11, 1, 0, tzinfo=UTC)
CUP = soccer(extra=(900, 900), shootout=True)
HOME, AWAY = Attack(0.38, 0.12, 0.13), Attack(0.36, 0.12, 0.14, again=0.3)


def key(sport, id="g"):
    return EventKey(sport, "toy", "2027", id)


class Anything(Policy):
    """Whatever the rules allow next, each as likely, with ends and starts among the rest."""

    name = "anything"

    def __init__(self, rules):
        self.rules, self.sport = rules, rules.sport.key

    def choices(self, state, last):
        here = state.period
        clock = None if not state.clock else max(0.0, state.clock - 97)
        tries = [
            *(dict(kind="score", side=s, points=p) for s in ("home", "away") for p in (1, 2, 3, 6)),
            *(dict(kind="attempt", side=s, detail={"scored": made})
              for s in ("home", "away") for made in (True, False)),
            dict(kind="turnover", side="home"), dict(kind="foul", side="away"),
            dict(kind="period_start"), dict(kind="period_end"), dict(kind="end"),
        ]  # fmt: skip
        if self.sport == "tennis":
            server = [state.possession] if state.possession else ["home", "away"]
            tries = [
                dict(kind="score", side=s, points=1, detail={"possession": v})
                for s in ("home", "away")
                for v in server
            ]
        found = []
        for body in tries:
            for period in (here, here + 1):
                fields = {**body, "period": period}
                if body["kind"] not in ("period_start", "end") and self.sport != "tennis":
                    fields["clock"] = clock
                action = Action(key(self.sport), state.sequence + 1, **fields)
                if self.rules.legal(state, action) is None:
                    found.append(fields)
                    break
        return [Choice(1 / len(found), f["kind"], f) for f in found]

    def to_dict(self):
        return {"policy": self.name}


@pytest.mark.parametrize(
    "rules",
    [BASKETBALL_RULES, FOOTBALL_RULES, SOCCER_RULES, CUP, TENNIS_RULES,
     tennis(best_of=5, no_ad=True)],
    ids=["basketball", "football", "soccer", "cup", "tennis", "no-ad"],
)  # fmt: skip
def test_whatever_is_chosen_an_event_ends_legally_and_its_actions_say_how(rules):
    policy, ended = Anything(rules), set()
    for draw in range(25):
        told = play(rules, policy, key(rules.sport.key), draw=draw, seed=3)
        assert rules.terminal(told.state) and told.replay() == told.state
        assert told.state.skipped == 0 and told.state.applied == len(told.simulated)
        again = units(rules, told.actions)
        assert again.check() == [] and again.game.closed
        assert (again.game.home, again.game.away) == (told.state.home, told.state.away) or (
            rules.sport.key == "tennis"
        )
        assert rules.valid_final(None, told.state.home, told.state.away)
        ended.add((told.state.home, told.state.away, len(told.simulated)))
    assert len(ended) > 3


PLAYED = [
    (BASKETBALL_RULES, Possessions(HOME, AWAY)),
    (SOCCER_RULES, Minutes(1.6, 1.1)),
    (TENNIS_RULES, Points(Match(0.66, 0.62))),
]


@pytest.mark.parametrize(("rules", "policy"), PLAYED, ids=lambda x: getattr(x, "name", ""))
def test_the_chance_before_an_action_is_the_mean_of_those_after(rules, policy):
    """At every step of a game, weighting what may come next gives back the law before it."""
    event = key(rules.sport.key)
    for draw in range(2):
        told = play(rules, policy, event, draw=draw)
        state, last = told.begun, None
        for n, action in enumerate(told.simulated):
            if n % 7 == draw or action.kind.startswith("period") or n < 4:
                before, after = policy.law(state, last), prospects(rules, policy, state, last)
                assert sum(p.chance for p in after) == pytest.approx(1)
                whole = mix((p.chance, p.law) for p in after)
                assert whole.wins() == pytest.approx(before.wins(), abs=1e-12)
                if before.margin is not None:
                    assert _spread(whole) == pytest.approx(_spread(before), abs=1e-12)
            state, last = rules.apply(state, action), action
        assert policy.law(state, last).wins() == float(told.winner > 0)


def _spread(law):
    found = np.zeros(1201)
    np.add.at(found, law.margin + 600, law.chance)
    return found


@pytest.mark.parametrize(("rules", "policy"), PLAYED, ids=lambda x: getattr(x, "name", ""))
def test_many_trajectories_end_as_the_exact_law_says(rules, policy):
    n, law = 3000, policy.law()
    told = [play(rules, policy, key(rules.sport.key), draw=d, seed=8) for d in range(n)]
    won = sum(t.winner > 0 for t in told) / n
    p = law.wins()
    assert abs(won - p) < 4 * (p * (1 - p) / n) ** 0.5
    if law.margin is not None:
        mean = float(law.margin @ law.chance)
        sd = float((law.margin - mean) ** 2 @ law.chance) ** 0.5
        assert abs(np.mean([t.state.lead for t in told]) - mean) < 4 * sd / n**0.5


def short(periods=(30.0,), overtime=15.0):
    return ClockRules(replace(BASKETBALL, periods=periods), frozenset({1, 2, 3}), overtime=overtime)


def test_a_game_of_two_tries_worked_out_by_hand():
    """Half a minute, fourteen seconds a try: two tries, the second at two seconds left."""
    sure, half = Attack(1.0, 0.0, 0.0), Attack(0.5, 0.0, 0.5)
    policy = Possessions(sure, half, times={14: 1.0}, rules=short())
    # Each side has one try whoever opens. Home always scores two, away half the time.
    # Level at two each, an extra quarter of a minute holds one try, by whoever opens it:
    # home win it when they open, away with half of theirs, and otherwise it goes on.
    law = policy.law()
    extra = 0.5 / (0.5 + 0.25)
    assert law.wins() == pytest.approx(0.5 + 0.5 * extra)
    assert sorted(set(law.margin.tolist())) == [-2, 2]
    told = play(short(), policy, key("basketball"), seed=1)
    # The first try leaves sixteen seconds, the second two, and a third does not fit.
    clocks = [a.clock for a in told.simulated if a.kind in ("score", "turnover")]
    assert clocks[:2] == [16, 2]
    # With one point to make up and the ball, two seconds are too few.
    state = replace(short().initial(), phase="live", period=1, clock=14.0, home=5, away=6,
                    periods=((5, 6),), possession="home")  # fmt: skip
    assert policy.law(state).wins() == 0
    assert policy.law(replace(state, clock=14.5)).wins() == 1
    assert policy.law(replace(state, clock=14.5, possession=None)).wins() == 0.5
    # A miss that its own side gets back.
    wild = Attack(0.5, 0.0, 0.0, again=1.0)
    policy = Possessions(wild, sure, times={14: 1.0}, rules=short())
    state = replace(state, clock=30.0, home=0, away=0, periods=((0, 0),))
    # Home miss, keep it and miss or score, or score and let away level it.
    assert _spread(policy.law(state))[[600 - 2, 600, 600 + 2]].tolist() == pytest.approx(
        _spread(_after_level(policy, {0: 0.5 + 0.25, 2: 0.25}))[[598, 600, 602]].tolist()
    )


def _after_level(policy, chance):
    """The law once a level ending is settled by the chances of an extra period."""
    start = replace(short().initial(), phase="break", period=1, periods=((2, 2),), home=2, away=2)
    extra = policy.law(start)
    return mix([(chance[0], extra), (chance[2], Law([1], [1.0], margin=np.array([2])))])


def test_the_same_numbers_give_the_same_game_and_others_another():
    policy, event = Possessions(HOME, AWAY), key("basketball")
    one = play(BASKETBALL_RULES, policy, event, seed=4, draw=9)
    assert play(BASKETBALL_RULES, policy, event, seed=4, draw=9).id == one.id
    others = [dict(seed=5, draw=9), dict(seed=4, draw=10), dict(seed=4, draw=9, attempt=1),
              dict(seed=4, draw=9, slot="other")]  # fmt: skip
    ids = {play(BASKETBALL_RULES, policy, event, **how).id for how in others}
    assert len(ids | {one.id}) == 5
    assert play(BASKETBALL_RULES, policy, key("basketball", "h"), seed=4, draw=9).id not in ids
    # Better shooters with the same luck: a match of more than one block of numbers still ends.
    long = play(tennis(best_of=5), Points(Match(0.72, 0.72, tennis(best_of=5))), key("tennis"))
    assert len(long.simulated) > 60
    numbers = _numbers(4, event, "", 9, 0)
    assert len({next(numbers) for _ in range(3 * BLOCK)}) == 3 * BLOCK
    body = json.loads(json.dumps(one.to_dict()))
    assert body["simulated"] and len(body["actions"]) == len(one.actions)


def test_a_recorded_game_is_gone_on_from_where_it_stands():
    quarter = [("home", 2, 700), ("away", 3, 650), ("home", 2, 600)]
    recorded = game([quarter, quarter, []], end=False)[:-1]
    event, policy = recorded[0].event, Possessions(HOME, AWAY)
    told = play(BASKETBALL_RULES, policy, event, actions=recorded)
    assert told.actions[: len(recorded)] == tuple(recorded) and told.recorded == tuple(recorded)
    assert (told.begun.home, told.begun.away, told.begun.period) == (8, 6, 3)
    assert told.replay().home == told.state.home >= 8
    assert told.units().check() == []
    assert all(SIMULATED in a.groups for a in told.simulated)
    assert not any(SIMULATED in a.groups for a in told.recorded)
    # A correction is taken in place of what it corrects.
    fixed = replace(recorded[1], points=3, revision=2)
    again = play(BASKETBALL_RULES, policy, event, actions=[*recorded, fixed])
    assert again.begun.home == 9 and len(again.recorded) == len(recorded)
    # Home's last basket leaves the ball with away, and a period that has opened with nobody.
    assert policy.begin(BASKETBALL_RULES, recorded[:4]).possession == "away"
    assert policy.begin(BASKETBALL_RULES, recorded).possession is None
    # A change of players in between does not hide whose ball it is.
    between = Action(event, recorded[3].sequence + 1, "substitution", period=1, clock=600,
                     side="home", available_at=recorded[3].available_at)  # fmt: skip
    assert policy.begin(BASKETBALL_RULES, [*recorded[:4], between]).possession == "away"
    # A shot that missed leaves it with neither.
    missed = Action(event, recorded[3].sequence + 1, "attempt", period=1, clock=600,
                    side="away", available_at=recorded[3].available_at)  # fmt: skip
    assert policy.begin(BASKETBALL_RULES, [*recorded[:4], missed]).possession is None
    # Read along the way, each state is the one that beginning there gives.
    for told in (recorded, [*recorded[:4], between], [*recorded[:4], missed]):
        for k, (reading, state) in enumerate(policy.along(BASKETBALL_RULES, told)):
            assert reading.action == told[k]
            assert state == policy.begin(BASKETBALL_RULES, told[: k + 1])
    with pytest.raises(ValueError, match="another event"):
        play(BASKETBALL_RULES, policy, key("basketball"), actions=recorded)
    with pytest.raises(Illegal):
        play(BASKETBALL_RULES, policy, event, actions=recorded[1:])
    over = play(BASKETBALL_RULES, policy, event, actions=game([quarter] * 4))
    assert over.simulated == () and over.state.home == 16


def test_nothing_made_up_can_be_stored_as_observed():
    told = play(BASKETBALL_RULES, Possessions(HOME, AWAY), key("basketball"))
    for action in told.simulated[:5]:
        assert action.available_at is None
        with pytest.raises(ValueError, match="not something that was observed"):
            replace(action, available_at=T).fact("espn")


class Odd(Policy):
    name = "odd"

    def __init__(self, *choices):
        self.held = choices

    def choices(self, state, last):
        return self.held

    def to_dict(self):
        return {}


def test_a_policy_that_breaks_the_rules_or_never_ends_is_stopped(monkeypatch):
    event = key("basketball")
    start = Choice(1.0, "starts", dict(kind="period_start", period=1))
    with pytest.raises(Illegal, match="odd offers starts: period 1 has not ended"):
        play(BASKETBALL_RULES, Odd(start), event)
    for wrong, why in (
        ((), "nothing"),
        ((start._replace(chance=0.5),), "do not add up"),
        ((start._replace(chance=float("nan")),), "below zero"),
    ):
        with pytest.raises(ValueError, match=why):
            play(BASKETBALL_RULES, Odd(*wrong), event)
    monkeypatch.setattr("statseye.engine.trajectory.MOST", 50)

    class Endless(Possessions):
        def choices(self, state, last):
            if state.phase != "live":
                return super().choices(state, last)
            return [Choice(1.0, "nothing", dict(kind="play", period=state.period))]

    with pytest.raises(RuntimeError, match="has not ended g in 50"):
        play(BASKETBALL_RULES, Endless(HOME, AWAY), event)
    with pytest.raises(ValueError, match="no more"):
        Attack(0.6, 0.3, 0.2)
    with pytest.raises(ValueError, match="for ever"):
        Possessions(HOME, Attack(0, 0, 0.5))
    with pytest.raises(ValueError, match="whole seconds"):
        Possessions(HOME, AWAY, times={10: 0.5})
    with pytest.raises(Unsupported, match="extra time"):
        Minutes(1, 1, rules=CUP)
    with pytest.raises(ValueError, match="hold"):
        Minutes(60, 60)
    with pytest.raises(Unsupported, match="exact law"):
        Odd(start).law()


def test_part_of_a_minute_has_part_of_its_chance():
    policy = Minutes(9.0, 0.0)
    state = replace(SOCCER_RULES.initial(), phase="live", period=2, clock=90.0,
                    periods=((0, 0), (0, 0)))  # fmt: skip
    # A tenth a minute, for a minute and then half of one.
    assert policy.law(state).wins() == pytest.approx(1 - 0.9 * 0.95)
    assert [c.action["clock"] for c in policy.choices(state, None)] == [30, 0, 0]


def test_home_helps_only_at_home():
    _, provider = four()
    home, away, *_ = provider.attacks
    here = provider.policy(Matchup(home, away, "x"))
    neither = provider.policy(Matchup(home, away, "x", neutral=True))
    assert here.attacks["home"].two == pytest.approx(neither.attacks["home"].two + 0.015)
    assert here.attacks["away"] == neither.attacks["away"] == provider.attacks[away]
    assert here.law().wins() > neither.law().wins()
    with pytest.raises(Unsupported, match="nothing is given"):
        provider.law(Matchup(home, "zed", "x"))


def test_a_game_told_to_an_ending_is_one_that_could_have_been():
    policy, event = Minutes(1.5, 1.2), key("soccer")
    told = play_to(SOCCER_RULES, policy, event, 1, 2, 3, seed=2)
    assert (told.state.home, told.state.away) == (3, 1) and told.result == Result(1, 3, 1)
    # Given the ending, the minutes are the policy's: goals in the first half as often as not.
    first = [
        play_to(SOCCER_RULES, policy, event, 1, 1, 1, seed=2, draw=d).state.periods[0][0]
        for d in range(600)
    ]
    assert abs(np.mean(first) - 0.5) < 4 * 0.5 / 600**0.5
    assert told.tries > 1
    with pytest.raises(Unsupported, match="no chance"):
        play_to(SOCCER_RULES, policy, event, 1, 200)
    policy.law = Odd().law
    with pytest.raises(Unsupported, match="none of 1 "):
        play_to(SOCCER_RULES, policy, event, 1, 6, most=1)


def test_a_rare_ending_is_drawn_from_the_same_chances_step_by_step():
    # Nine goals, six to three: about one match in forty thousand.
    policy, event = Minutes(1.4, 1.0), key("soccer")
    rare = play_to(SOCCER_RULES, policy, event, 1, 3, 6, most=3)
    assert rare.guided and (rare.state.home, rare.state.away) == (6, 3)
    assert rare.replay() == rare.state
    # What a step is recorded to have had is the policy's own chance, not the one given the end.
    goals = [
        chance for action, chance in zip(rare.simulated, rare.chances, strict=True)
        if action.kind == "score"
    ]  # fmt: skip
    assert len(goals) == 9 and max(goals) < 1.5 / 90
    assert rare.to_dict()["guided"] is True
    # Where both ways can be had they agree: when the first goal comes in a match that ends 2-0.
    tiny = Possessions(Attack(0.5, 0.2, 0.1), Attack(0.4, 0.3, 0.2), times={9: 0.5, 14: 0.5},
                       rules=short((40.0,)))  # fmt: skip
    ball = key("basketball")
    law = tiny.law()
    margin = int(law.margin[law.chance.argmax()])
    way = int(np.sign(margin))
    counts = []
    for most in (2_000, 0):
        games = [
            play_to(short((40.0,)), tiny, ball, way, margin, most=most, draw=d) for d in range(900)
        ]
        assert {g.guided for g in games} == {most == 0}
        counts.append(
            [np.mean([g.state.periods[0][0] for g in games]),
             np.mean([len(g.simulated) for g in games]),
             np.mean([g.simulated[1].side == "home" for g in games])]
        )  # fmt: skip
        spread = [np.std([g.state.periods[0][0] for g in games]),
                  np.std([len(g.simulated) for g in games]), 0.5]  # fmt: skip
    for one, two, sd in zip(*counts, spread, strict=True):
        assert abs(one - two) < 4 * sd * (2 / 900) ** 0.5


def test_laws_put_together_keep_what_they_share():
    one = Law([-1, 1], [0.5, 0.5], margin=np.array([-2, 3]))
    two = Law([1], [1.0], margin=np.array([3]))
    both = mix([(0.5, one), (0.5, two)])
    assert both.margin.tolist() == [-2, 3] and both.chance.tolist() == [0.25, 0.75]
    bare = mix([(0.5, one), (0.5, Law.of(0.2))])
    assert bare.margin is None and bare.wins() == pytest.approx(0.35)
    goals = Law([0, 1], [0.5, 0.5], np.array([1, 2]), np.array([1, 0]))
    assert mix([(1.0, goals)]).home.tolist() == [1, 2]
    part = mix([(0.5, goals), (0.5, two)])
    assert part.home is None and part.margin.tolist() == [0, 2, 3]


def four():
    season = synthetic.four()
    attacks = {t: Attack(0.38 - 0.01 * i, 0.12, 0.13) for i, t in enumerate(season.competition.ids)}
    return season, Attacks(attacks, home=0.015, note="invented")


def test_a_season_told_action_by_action_makes_its_own_table_bracket_and_champion():
    season, provider = four()
    future = season.simulate(400, provider=provider, seed=6)
    for draw in (0, 1):
        path = future.path(draw)
        story = tell(path)
        assert story.check() == [] and story.coherent
        again = story.replay()
        assert again.champion == path.champion
        assert again.standings.orders == path.standings.orders
        assert [s.winner for s in again.series] == [s.winner for s in path.series]
        assert len(story.games) == len(path.games) + sum(len(s.games) for s in path.series)
        assert {t.slot for t in story.games} >= {f.id for f in season.remaining}
        # What had been settled before is untouched, and nothing is left to play.
        assert story.season.fixture("game-01") == season.fixture("game-01")
        assert story.season.remaining == () and story.season.changes[-1]["change"] == "told"
        assert all(t.trajectory.units().check() == [] for t in story.games)
        assert tell(path).id == story.id
        assert {t.trajectory.seed for t in story.games} == {6}
        for told in story.games:
            assert story.season.fixture(told.slot).basis == "hypothetical"
    json.dumps(story.to_dict())
    with pytest.raises(KeyError, match="nothing made up"):
        story.game("game-01")


def test_a_story_that_was_tampered_with_says_where():
    season, provider = four()
    path = season.simulate(50, provider=provider, seed=6).path(0)
    story = tell(path)
    flipped = []
    for n, told in enumerate(story.games):
        if n in (0, len(story.games) - 1):
            t = told.trajectory
            turned = tuple(
                replace(a, side={"home": "away", "away": "home"}[a.side]) if a.side else a
                for a in t.simulated
            )
            told = replace(told, trajectory=replace(t, simulated=turned))
        flipped.append(told)
    wrong = replace(story, games=tuple(flipped)).check()
    assert any(w.startswith(f"{story.games[0].slot}: its actions") for w in wrong)
    assert any(w.startswith(f"{story.games[0].slot}: Result") for w in wrong)
    assert len(wrong) > 2
    # Only the last game: the table stands, and another side has the title or plays on for it.
    last = replace(story, games=(*story.games[:-1], flipped[-1])).check()
    assert last and not any("table" in w for w in last)
    assert any("final" in w or "champion" in w for w in last)


class Instead:
    """A path that says something else of one thing."""

    def __init__(self, path, **said):
        self.path, self.said = path, said

    def __getattr__(self, name):
        return self.said[name] if name in self.said else getattr(self.path, name)


def test_each_thing_a_story_is_checked_against_is_checked_alone():
    season, provider = four()
    future = season.simulate(50, provider=provider, seed=6)
    path = future.path(0)
    story = tell(path)

    def wrong(**said):
        return replace(story, path=Instead(path, **said)).check()

    assert wrong() == []
    (one,) = wrong(_margin=lambda f: 99 if f.id == story.games[0].slot else None)
    assert one.startswith(story.games[0].slot)
    other = next(p for p in map(future.path, range(50))
                 if p.standings.orders != path.standings.orders)  # fmt: skip
    assert wrong(standings=other.standings) == ["the table comes out in another order"]
    assert wrong(champion="nobody")[0].startswith("the champion is")
    last = path.series[-1]
    longer = replace(last, length=last.length + 1)
    assert wrong(series=(*path.series[:-1], longer)) == [
        f"final: {last.winner} in {last.length}, not {last.winner}"
    ]


def test_a_league_and_a_draw_are_told_by_their_own_rules():
    league = synthetic.league().simulate(20, seed=1)
    story = tell(league.path(4))
    assert story.check() == [] and len(story.games) == len(league.path(4).games)
    # A Poisson count and a minute at a time are near and not the same, and it says so.
    assert not story.coherent
    for told, (_, result) in zip(story.games, league.path(4).games, strict=True):
        assert (told.trajectory.state.home, told.trajectory.state.away) == (
            result.home, result.away
        )  # fmt: skip
    draw = synthetic.draw().simulate(20, seed=1)
    path = draw.path(2)
    story = tell(path)
    assert story.check() == [] and story.coherent
    played = [s for s in path.series if s.how not in ("bye", "walkover")]
    assert len(story.games) == sum(s.length - s.observed for s in played) > 10
    away = synthetic.draw().scenario(withdrawn=["seed-2"]).simulate(20, seed=1)
    story = tell(away.path(2))
    assert story.check() == [] and all(t.neutral for t in story.games)
    assert not any("seed-2" in (t.home, t.away) for t in story.games)


def test_a_story_needs_someone_to_say_how():
    season, provider = four()
    ids = season.competition.ids
    plain = Matrix({(a, b): 0.5 for a in ids for b in ids if a != b})
    future = season.simulate(40, provider=plain)
    path = next(p for p in map(future.path, range(40)) if p.champion)
    with pytest.raises(Unsupported, match="Give a policy"):
        tell(path)
    story = tell(path, provider.policy)
    assert story.check() == [] and not story.coherent
    # A tie that winners alone leave open, and that the points of the games then settle.
    open_ = next(p for p in map(future.path, range(40)) if p.champion is None)
    (why,) = tell(open_, provider.policy).check()
    assert "a game the path did not have" in why
    with pytest.raises(Unsupported, match="not settled by any action"):
        Nobody().law(Matchup("a", "b", "x"))


def test_a_game_under_way_is_told_from_where_it_stands():
    season, provider = four()
    first = season.remaining[0]
    quarter = [("home", 2, 700), ("away", 3, 650), ("home", 2, 600)]
    event = EventKey("basketball", "four", "2027", first.id)
    recorded = game([quarter, quarter], event=event, end=False)
    live = replace(first, status="in_progress")
    season = replace(
        season, fixtures=tuple(live if f.id == first.id else f for f in season.fixtures)
    )
    policy = provider.policy(Matchup(*first.sides, first.stage))
    law = policy.law(policy.begin(BASKETBALL_RULES, recorded))
    future = season.simulate(100, provider=provider, live={first.id: law})
    story = tell(future.path(1), recorded={first.id: recorded})
    assert story.check() == [] and story.coherent
    assert story.game(first.id).recorded == tuple(recorded)
    with pytest.raises(Unsupported, match="under way"):
        tell(future.path(1))


def last_game():
    """The four-team season with every game but the last settled, and that one under way."""
    season, provider = four()
    final = season.remaining[-1]
    settled = {
        f.id: replace(f, status="settled", result=Result.score(100 + n % 3, 99 - n))
        for n, f in enumerate(season.remaining[:-1])
    }
    settled[final.id] = replace(final, status="in_progress")
    fixtures = tuple(settled.get(f.id, f) for f in season.fixtures)
    return replace(season, fixtures=fixtures, cutoff=final.starts + timedelta(hours=1)), provider


def test_what_one_possession_does_to_the_title_adds_up_to_what_it_was():
    season, provider = last_game()
    (live,) = season.remaining
    policy = provider.policy(Matchup(*live.sides, live.stage))
    late = replace(
        BASKETBALL_RULES.initial(), phase="live", period=4, clock=41.0, home=100, away=101,
        periods=((25, 25), (25, 25), (25, 25), (25, 26)), possession="home",
    )  # fmt: skip
    after = prospects(BASKETBALL_RULES, policy, late)
    labels = {p.label for p in after}
    assert {"home two", "home three", "home miss", "home turnover"} == labels
    endings = {"now": policy.law(late), **{p.label: p.law for p in after}}

    def title(future):
        return future.team(live.home).champion

    told = {s.name: s for s in stakes(season, live.id, endings, title, provider=provider,
                                      exact=True)}  # fmt: skip
    whole = sum(p.chance * told[p.label].probability for p in after)
    assert whole == pytest.approx(told["now"].probability, abs=1e-12)
    order = ["home three", "home two", "now", "home turnover"]
    wins = [told[name].wins for name in order]
    assert all(a > b for a, b in pairwise(wins))
    titles = [told[name].probability for name in order]
    assert all(a >= b for a, b in pairwise(titles)) and titles[0] > titles[-1]
    assert told["now"].change.delta == 0
    assert {s.change.before for s in told.values()} == {told["now"].probability}
    # Drawn and not listed in full, the same comparison is paired and close.
    drawn = stakes(season, live.id, endings, title, provider=provider, draws=4000, seed=2)
    for s in drawn[1:]:
        exact = told[s.name].change.delta
        assert s.change.paired
        assert abs(s.change.delta - exact) < 5 * max(s.change.standard_error, 1e-3)
    json.dumps([s.to_dict() for s in drawn])
    with pytest.raises(Unsupported, match="not under way"):
        stakes(season, "game-01", endings, title, provider=provider)
    with pytest.raises(ValueError, match="at least one"):
        stakes(season, live.id, {}, title, provider=provider)


def test_the_steps_of_a_game_show_what_moved_it():
    policy = Points(Match(0.64, 0.6))
    told = play(TENNIS_RULES, policy, key("tennis"))
    steps = told.steps()
    assert len(steps) == len(told.simulated)
    assert steps[-1].after == float(told.winner > 0)
    assert steps[0].before == pytest.approx(policy.law().wins())
    assert sum(s.moved for s in steps) == pytest.approx(steps[-1].after - steps[0].before)
    assert reduce(TENNIS_RULES, told.actions) == told.state


def _one_second_at_a_time(policy, clock, opens):
    """The lead's change as it was worked out before seconds were taken together."""
    most = 3 * (int(clock) // min(policy.times) + 1)
    size = 2 * most + 1
    held = np.zeros((int(clock) + 2, 2, size))
    held[0, :, most] = opens
    done = np.zeros(size)
    sides = [
        (a.lost + a.missed * (1 - a.again), a.missed * a.again, a.two, a.three)
        for a in (policy.attacks[side] for side in ("home", "away"))
    ]
    for played in range(int(clock) + 1):
        far = 3 * (played // min(policy.times) + 1)
        low, high = max(most - far, 0), min(most + far + 1, size)
        for i, (passed, kept, two, three) in enumerate(sides):
            here = held[played, i, low:high]
            if not here.any():
                continue
            for t, often in policy.times.items():
                part = often * here
                if t >= clock - played:
                    done[low:high] += part
                    continue
                theirs = held[played + t, 1 - i]
                theirs[low:high] += passed * part
                held[played + t, i, low:high] += kept * part
                for points, chance in ((2, two), (3, three)):
                    by = points if i == 0 else -points
                    first, last = max(low + by, 0), min(high + by, size)
                    theirs[first:last] += chance * part[first - by - low : last - by - low]
    return done


def test_seconds_taken_together_give_the_lead_to_the_last_bit():
    rng = np.random.default_rng(11)
    shapes = [
        None,
        {8: 0.3, 14: 0.4, 20: 0.3},
        {5: 0.2, 9: 0.5, 24: 0.3},
        {3: 1.0},
        {1: 0.5, 2: 0.5},
    ]
    for n in range(25):
        attacks = [
            Attack(*rng.uniform([0.2, 0.05, 0.08], [0.45, 0.2, 0.2]), again=rng.uniform(0.1, 0.4))
            for _ in "ha"
        ]
        policy = Possessions(*attacks, times=shapes[n % len(shapes)])
        for clock in (720, 300, 431.5, 720.25, 25, 24, 21, 20, 19, 7, 1, 0):
            for opens in ((0.5, 0.5), (1.0, 0.0), (0.0, 1.0), (0.3, 0.7)):
                policy._held.clear()
                found = policy._lead(clock, opens)
                assert np.array_equal(found, _one_second_at_a_time(policy, clock, opens))
