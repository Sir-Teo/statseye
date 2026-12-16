"""A projection brought up to date is the one that would be made anew, and says what it rests on."""

import importlib.util
import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye import Ledger
from statseye.core import Fact, Scope, stamp
from statseye.engine.future import EventKey, Unsupported
from statseye.engine.grammar import Action
from statseye.engine.identity import Identity, Ref
from statseye.engine.intake import Intake
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.season import (
    Competition,
    Law,
    Matchup,
    Matrix,
    Ranking,
    Result,
    Strengths,
    Team,
    rank_many,
    synthetic,
)
from statseye.engine.season.refresh import Reuse, refresh
from statseye.engine.season.story import Attacks
from statseye.engine.season.timeline import (
    Limits,
    Projector,
    Records,
    Source,
    Store,
    _prefixes,
    replay,
)
from statseye.engine.trajectory import Attack, Possessions

ROOT = Path(__file__).resolve().parent.parent
MINUTE, HOUR = timedelta(minutes=1), timedelta(hours=1)


def same(one, two):
    """Two futures hold the same seasons, number for number."""
    assert one.id == two.id and one._held.keys() == two._held.keys()
    for name, held in one._held.items():
        other = two._held[name]
        if isinstance(held, np.ndarray):
            assert held.dtype == other.dtype and np.array_equal(held, other), name
        else:
            assert held == other, name


# Played again only where something moved.


def flat(season):
    p = season.provider
    return Strengths(p.rating, home=p.home, sd=p.sd)


SEASONS = {
    "strengths drawn anew": (synthetic.four(), None),
    "strengths known": (synthetic.four(), flat(synthetic.four())),
    "winners only": (synthetic.four(), Matrix({}, default=0.55, neutral="average")),
    "goals, with draws": (synthetic.league(35), None),
    "thirty teams": (synthetic.nba_format(140), None),
}


def put(season, ids, **how):
    return replace(
        season, fixtures=tuple(replace(f, **how) if f.id in ids else f for f in season.fixtures)
    )


def ending(season, f, rng):
    """Some law for a game under way, of what the season's other chances say."""
    if season.competition.draws:
        home, away = np.arange(4).repeat(4), np.tile(np.arange(4), 4)
        order = np.argsort(np.sign(home - away), kind="stable")
        return Law(np.sign(home - away)[order], rng.dirichlet(np.ones(16)),
                   home=home[order], away=away[order])  # fmt: skip
    margin = np.array([-21, -9, -4, -1, 2, 3, 8, 15])
    return Law(np.sign(margin), rng.dirichlet(np.ones(8)), margin=margin)


@settings(max_examples=60, deadline=None)
@given(
    name=st.sampled_from(list(SEASONS)), seed=st.integers(0, 2**32 - 1), batch=st.integers(40, 400)
)
def test_what_is_brought_up_to_date_is_what_would_be_made_anew(name, seed, batch):
    rng = np.random.default_rng(seed)
    season, provider = SEASONS[name]
    provider = provider or season.provider
    games = [f.id for f in season.remaining[:4]]
    if name == "winners only":
        law = lambda f: float(rng.random())  # noqa: E731
    else:
        law = lambda f: ending(season, f, rng)  # noqa: E731
    draws, how = 300, dict(provider=provider)
    now = put(season, games[:2], status="in_progress")
    future = now.simulate(draws, seed=seed % 97, batch=batch, live={g: law(g) for g in games[:2]},
                          **how)  # fmt: skip
    result = Result.score(2, 1) if season.competition.draws else Result.score(104, 101)
    steps = [
        (now, {g: law(g) for g in games[:2]}),
        (put(now, games[:1], status="settled", result=result), {games[1]: law(games[1])}),
        (put(now, games[:2], status="settled", result=result.turned()), {}),
    ]
    for after, live in steps:
        future, reuse = refresh(future, after, live=live, **how)
        same(future, after.simulate(draws, seed=seed % 97, live=live, **how))
        assert 0 <= reuse.seasons <= draws == reuse.draws


def test_little_is_played_again_when_little_changed():
    season, provider = synthetic.nba_format(140), flat(synthetic.nba_format(140))
    f = season.remaining[0]
    now, law = put(season, [f.id], status="in_progress"), provider.law(Matchup(*f.sides, "regular"))
    tilted = law.chance * np.exp(0.02 * law.winner)
    other = Law(law.winner, tilted / tilted.sum(), margin=law.margin)
    first = now.simulate(4_000, provider=provider, live={f.id: law})
    later, reuse = refresh(first, now, provider=provider, live={f.id: other})
    assert (reuse.games, reuse.why) == (1, "") and reuse.kept > 0.8
    # Nothing but the clock moved, so nothing is played again.
    clock = replace(now, cutoff=now.cutoff + MINUTE)
    still, reuse = refresh(later, clock, provider=provider, live={f.id: other})
    assert reuse == Reuse(0, 4_000, 0) and reuse.kept == 1 and still.id != later.id
    # It left what it came from alone.
    same(first, now.simulate(4_000, provider=provider, live={f.id: law}))


def test_everything_is_played_again_where_it_must_be_and_the_reason_given():
    season, provider = synthetic.four(), flat(synthetic.four())
    first = season.simulate(200, provider=provider)
    f, g = season.remaining[:2]
    over = put(season, [f.id], status="settled", result=Result.score(90, 80))
    done = over.simulate(200, provider=provider)
    stronger = Strengths({t: 2 * r for t, r in provider.rating.items()}, home=2, sd=12)
    cases = [
        (first, season, stronger, "later rounds"),
        (first, season, None, "strength is drawn"),
        (first, season, Matrix({}, default=0.5), "margins or scores"),
        (done, season, provider, "not there before"),
        (done, put(over, [f.id], result=Result.score(80, 90)), provider, "corrected"),
        (done, put(over, [f.id], result=Result.score(91, 80)), provider, "corrected"),
        (first, season.scenario(move={f.id: "2027-06-01T00:00:00Z"}), provider, ""),
        (first, put(season, [f.id], home=f.away, away=f.home), provider, "other sides"),
        (first, replace(season, fixtures=tuple(x for x in season.fixtures if x != g)), provider,
         "no longer played"),
        (first, season.scenario(cancel=[g.id]), provider, "no longer played"),
        (first, put(season, [g.id], home=g.away, away=g.home, status="settled",
                    result=Result.score(90, 80)), provider, "no longer played"),
        (first, season.scenario(force={f.id: f.home}), provider, ""),
        (first, synthetic.four(), provider, ""),
    ]  # fmt: skip
    for before, after, how, why in cases:
        later, reuse = refresh(before, after, provider=how, partial=True)
        assert why in reuse.why and bool(why) == bool(reuse.why), why
        assert reuse.seasons == 200 if why else reuse.seasons < 200
        same(later, after.simulate(200, provider=how or after.provider, partial=True))
    league = synthetic.league(37)
    assert "rules or the teams" in refresh(first, league)[1].why
    # Later rounds that have begun.
    last = synthetic.draw()
    held = last.simulate(200)
    match = next(f for f in last.fixtures if f.status == "upcoming")
    later, reuse = refresh(held, put(last, [match.id], status="settled", result=Result(1)))
    assert "bracket itself" in reuse.why
    gone = last.scenario(withdrawn=[match.home])
    assert "bracket itself" in refresh(held, gone)[1].why
    for whole in (season.simulate(exact=True, provider=Matrix({}, default=0.5)),
                  first.given(first.team("corran").champion)):  # fmt: skip
        with pytest.raises(Unsupported, match="whole sample"):
            refresh(whole, season, provider=provider)


def test_teams_whose_strength_is_drawn_otherwise_are_played_again():
    season, p = synthetic.four(), synthetic.four().provider
    first = season.simulate(200)
    # The chances of any one game are as they were, and what its teams' games share is not.
    error = {t: 2 * e for t, e in p.error.items()}
    sd = (p.sd**2 - 6 * p.error[season.competition.ids[0]] ** 2) ** 0.5
    other = Strengths(p.rating, home=p.home, sd=sd, error=error)
    later, reuse = refresh(first, season, provider=other)
    assert "strength is drawn" in reuse.why
    same(later, season.simulate(200, provider=other))


@pytest.mark.parametrize("provider", [flat(synthetic.four()), synthetic.four().provider])
def test_a_result_put_in_and_then_another_is_not_the_first(provider):
    season = synthetic.four()
    f = season.remaining[0]
    one, two = (season.scenario(force={f.id: side}) for side in f.sides)
    first = one.simulate(300, provider=provider)
    later, reuse = refresh(first, two, provider=provider)
    same(later, two.simulate(300, provider=provider))
    assert reuse.games == 1 and reuse.seasons > 0 and not reuse.why


@pytest.mark.parametrize("by", ["scored", "each_other_away", "margin"])
def test_goals_count_where_places_are_settled_by_them_alone(by):
    season = synthetic.league(35)
    rules = season.competition
    rules = replace(rules, ranking=replace(rules.ranking, two=(by,), many=(by,)), key=f"by-{by}")
    season, moved = replace(season, competition=rules, provider=season.provider), 0
    for f in season.remaining[:6]:
        now = put(season, [f.id], status="in_progress")
        few, many = Law([1], [1.0], home=[1], away=[0]), Law([1], [1.0], home=[9], away=[8])
        if by == "margin":
            many = Law([1], [1.0], home=[9], away=[0])
        first = now.simulate(400, live={f.id: few})
        later, reuse = refresh(first, now, live={f.id: many})
        same(later, now.simulate(400, live={f.id: many}))
        moved += reuse.seasons
        # Who won is the same in every season, so only those that asked for goals are played.
        assert not reuse.why and reuse.seasons < 400
    assert moved


def test_a_margin_asked_about_between_winners_of_two_groups_is_noted():
    teams = [
        Team(t, t, {"side": side}) for t, side in (("a", "X"), ("b", "X"), ("c", "Y"), ("d", "Y"))
    ]
    rules = Competition(sport="basketball", key="two", season="2027", version="1", teams=teams, games=2,
                        ranking=Ranking(two=("margin",), many=("margin",), level="side"))  # fmt: skip
    wins = np.zeros((2, 4, 4), np.int16)
    # In both tables a leads b and c leads d. Only in the second are a and c level.
    wins[:, 0, 1] = wins[:, 2, 3] = 1
    wins[0, 0, 2] = 1
    places = rank_many(rules, wins, margin=np.array([[3, -3, 5, -5]] * 2))
    assert places.fine.tolist() == [False, False]
    rows = np.arange(2)
    assert places.ahead(rows, np.zeros(2, int), np.full(2, 2)).tolist() == [1, -1]
    assert places.fine.tolist() == [False, True]


# A night.


def _example():
    path = ROOT / "examples" / "projection_timeline.py"
    spec = importlib.util.spec_from_file_location("projection_timeline", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


EXAMPLE = _example()
GAME = EXAMPLE.GAME
SCOPE = Scope("basketball", "nba", "2027")


class Night:
    """An invented season in one ledger, and a game's actions in another."""

    def __init__(self, folder, *, night=True, scope=SCOPE):
        self.folder, self.season = folder, synthetic.four()
        self.games = Ledger(folder / "season.sqlite")
        self.plays = Ledger(folder / "plays.sqlite")
        self.first = self.season.remaining[0]
        self.home, self.away = self.first.sides
        EXAMPLE.listed(self.games, self.season, scope, timedelta(0), {self.first.id: GAME})
        self.event = EventKey(scope.sport, scope.competition, scope.season, GAME)
        self.times = []
        if night:
            self.times = EXAMPLE.invented(self.plays, self.event, self.first.starts)
        ids = self.season.competition.ids
        self.provider = Attacks(
            {t: Attack(0.39 - 0.01 * i, 0.12, 0.13) for i, t in enumerate(ids)}, home=0.015
        )
        self.source = Source(self.games, scope, "espn", rules=BASKETBALL_RULES, plays=self.plays)
        self.records = Records(self.season.competition, [self.source])

    def projector(self, **how):
        return Projector(self.records, self.provider, **{"draws": 400, "seed": 5, **how})

    def result(self, home, away, at, revision=1, event=GAME, withdrawn=False):
        value = None if withdrawn else {"score": {self.home: home, self.away: away}}
        self.games.append(
            [
                Fact(scope=SCOPE, event_id=event, source="espn", kind="result", revision=revision,
                     basis="recorded", received_at=at, value=value, withdrawn=withdrawn)
            ]
        )  # fmt: skip

    def close(self):
        self.games.close()
        self.plays.close()


@pytest.fixture
def night(tmp_path):
    held = Night(tmp_path)
    yield held
    held.close()


def test_each_projection_goes_from_the_actions_to_the_title(night):
    projector, before = night.projector(), (night.games.watermark, night.plays.watermark)
    start = projector.at(night.times[0] - 3 * HOUR)
    assert start.complete and not start.record["live"] and start.reuse.why == "it is the first"
    assert {n["kind"] for n in start.record["news"]} == {"result"}
    for at in night.times:
        p = projector.at(at)
        game = p.record["live"][GAME]
        # The same by hand: what was received by then, where it leaves the game, and the season.
        known = [
            Action.of(f)
            for f in night.plays.view(SCOPE).changes(at, kind="action", event_id=GAME)
        ]  # fmt: skip
        from statseye.engine.grammar import current, reduce

        rows = current(known)
        state = reduce(BASKETBALL_RULES, rows)
        assert (game["home"], game["away"], game["period"]) == (
            state.home, state.away, state.period,
        )  # fmt: skip
        assert game["actions"] == len(rows)
        policy = night.provider.policy(Matchup(night.home, night.away, "regular"))
        law = policy.law(policy.begin(BASKETBALL_RULES, rows), rows[-1])
        assert game["chance"] == law.wins()
        season = night.records.read(at).season
        anew = season.simulate(400, seed=5, provider=night.provider, live={GAME: law})
        assert p.record["simulation"] == anew.id and p.record["season"] == season.id
        for team in season.competition.ids:
            told = anew.estimate(anew.team(team).champion)
            assert p.record["chances"][team]["champion"] == [told.probability, told.standard_error]
            assert p.chance(team) == told.probability
        assert {"read", "games", "simulate"} <= p.cost.keys() and p.record["simulated"] is True
        assert p.record["after"] == projector.projections[-2].id
    # It wrote to no ledger.
    assert (night.games.watermark, night.plays.watermark) == before


def test_a_night_can_be_stopped_anywhere_and_gone_on_with_or_replayed(night, tmp_path):
    whole = night.projector(store=Store(tmp_path / "whole"))
    replay(whole, night.times)
    ids = [p.id for p in whole.projections]
    for stop in (1, 4, 7):
        folder = tmp_path / f"stopped-{stop}"
        replay(night.projector(store=Store(folder)), night.times[:stop])
        again = night.projector(store=Store(folder))
        assert [p.id for p in again.projections] == ids[:stop]
        replay(again, night.times[stop:])
        assert [p.id for p in again.projections] == ids and again.corrected == whole.corrected
        assert again.history(night.home) == whole.history(night.home)
    for p in whole.projections:
        # Kept, or made again where it is not.
        same(
            night.projector(store=Store(tmp_path / "whole")).future(p), night.projector().future(p)
        )
    # What is learned later changes no answer about then, with the marks the ledgers had.
    marks = [p.record["watermarks"] for p in whole.projections]
    night.result(99, 90, night.times[-1] + HOUR)
    late = night.projector()
    for at, mark in zip(night.times, marks, strict=True):
        late.at(at, watermarks=mark)
    assert [p.id for p in late.projections] == ids
    with pytest.raises(ValueError, match="is as late"):
        late.at(night.times[0])


def test_a_correction_marks_what_rested_on_it_and_says_whether_it_matters(night):
    projector = night.projector()
    replay(projector, night.times[:5])
    assert projector.corrected == {}
    projector.at(night.times[5])  # A three counted from the start is a two now.
    early = {p.id for p in projector.projections[:5]}
    assert projector.corrected.keys() == early
    assert {c.matters for c in projector.corrected.values()} == {True}
    points = projector.history(night.home)
    assert [bool(p.corrected) for p in points] == [True] * 5 + [False]
    # A change in who did something leaves the game where it was.
    rows = [
        Action.of(f) for f in night.plays.view(SCOPE).at(night.times[5], kind="action")
    ]  # fmt: skip
    rows.sort(key=lambda a: a.sequence)
    named = [replace(rows[1], actors=("someone",)), *rows[2:]]
    shown = [replace(a, available_at=None, revision=1) for a in [rows[0], *named]]
    Intake(night.plays, SCOPE, "espn").take(GAME, shown, received=night.times[7] + MINUTE)
    p = projector.at(night.times[7] + 2 * MINUTE)
    told = projector.corrected[projector.projections[5].id]
    assert not told.matters and "stood as was said" in told.why
    assert projector.corrected.keys() == early | {projector.projections[5].id}
    assert projector.corrected[projector.projections[0].id].matters
    # One that matters is passed over, and one that does not is not.
    assert projector.explain(night.home).before == projector.projections[5].chance(night.home)
    assert projector.explain(night.home).after == p.chance(night.home)
    # Told once, and not at every projection after.
    held = dict(projector.corrected)
    projector.at(night.times[7] + 3 * MINUTE)
    assert projector.corrected == held
    # What was wrong then stays marked so, even if the source goes back to what it first said.
    three = [replace(a, points=3) if a.kind == "score" and a.points == 2 else a for a in shown]
    Intake(night.plays, SCOPE, "espn").take(GAME, three, received=night.times[7] + 4 * MINUTE)
    projector.at(night.times[7] + 5 * MINUTE)
    # One that did not matter does once the score is another.
    assert all(projector.corrected[p.id].matters for p in projector.projections[:-1])


def shown(night, at):
    """What the source shows of the game at a time, to be shown again with something changed."""
    rows = [Action.of(f) for f in night.plays.view(SCOPE).at(at, kind="action")]
    return [
        replace(a, available_at=None, revision=1) for a in sorted(rows, key=lambda a: a.sequence)
    ]


def _points(side):
    def change(rows):
        n = next(n for n, a in enumerate(rows) if a.kind == "score" and a.side == side)
        return [*rows[:n], replace(rows[n], points=1), *rows[n + 1 :]]

    return change


@pytest.mark.parametrize(
    ("change", "matters"),
    [
        (_points("home"), True),
        (_points("away"), True),
        (lambda rows: [*rows[:-1], replace(rows[-1], clock=rows[-1].clock - 1)], True),
        (lambda rows: rows[:-1], True),
        (lambda rows: [*rows[:-1], replace(rows[-1], actors=("someone",))], False),
    ],
    ids=["home points", "away points", "clock", "taken back", "who it was"],
)
def test_what_is_corrected_matters_if_the_game_stood_another_way(night, tmp_path, change, matters):
    projector = night.projector(store=Store(tmp_path / "held"), draws=50)
    at = night.times[-1]
    first = projector.at(at)
    Intake(night.plays, SCOPE, "espn").take(GAME, change(shown(night, at)), received=at + MINUTE)
    projector.at(at + 2 * MINUTE)
    assert projector.corrected[first.id].matters is matters
    if matters:
        with pytest.raises(Unsupported, match="no two projections"):
            projector.explain(night.home)
    else:
        assert projector.explain(night.home).before == first.chance(night.home)
    projector.at(at + 3 * MINUTE)
    told = [json.loads(x)["corrected"] for x in
            (tmp_path / "held" / "timeline.jsonl").read_text().splitlines()]  # fmt: skip
    assert [len(x) for x in told] == [0, 1, 0]


def test_what_was_once_wrong_stays_marked_so(night):
    projector, at = night.projector(draws=50), night.times[-1]
    first, rows = projector.at(at), shown(night, at)
    take = Intake(night.plays, SCOPE, "espn").take
    take(GAME, _points("home")(rows), received=at + MINUTE)
    projector.at(at + 2 * MINUTE)
    told = projector.corrected[first.id]
    assert told.matters
    # The points are put back, with another name on the last of them.
    take(GAME, [*rows[:-1], replace(rows[-1], actors=("someone",))], received=at + 3 * MINUTE)
    projector.at(at + 4 * MINUTE)
    assert projector.corrected[first.id] == told


def test_a_correction_of_long_ago_is_not_looked_for(night):
    projector = night.projector(limits=Limits(recheck=60), draws=50)
    at = night.times[-1]
    projector.at(at)
    change = _points("home")(shown(night, at))
    Intake(night.plays, SCOPE, "espn").take(GAME, change, received=at + MINUTE)
    projector.at(at + 2 * MINUTE)
    assert projector.corrected == {}


def test_the_worse_of_two_corrections_is_the_one_told(night):
    projector, at = night.projector(draws=50), night.times[-1]
    first, back = projector.at(at), synthetic.four().fixtures[0]
    # At once a result it counted is turned round, and a name in the game changes.
    value = {"score": {back.home: 1, back.away: 99}}
    night.games.append(
        [Fact(scope=SCOPE, event_id=back.id, source="espn", kind="result", revision=2,
              basis="recorded", received_at=at + MINUTE, value=value)]
    )  # fmt: skip
    rows = shown(night, at)
    rows[-1] = replace(rows[-1], actors=("someone",))
    Intake(night.plays, SCOPE, "espn").take(GAME, rows, received=at + MINUTE)
    projector.at(at + 2 * MINUTE)
    told = projector.corrected[first.id]
    assert told.matters and told.why == f"the result of {back.id} was corrected"


def test_a_place_in_the_sources_numbering_is_no_part_of_what_was_said(night):
    rows = shown(night, night.times[0])
    moved = [replace(a, sequence=a.sequence * 7) for a in rows]
    assert _prefixes(moved) == _prefixes(rows)
    assert _prefixes(rows[:5]) == _prefixes(rows)[:5]
    other = [*rows[:-1], replace(rows[-1], detail={"type": "something else"})]
    assert _prefixes(other)[-1] != _prefixes(rows)[-1]


def test_the_last_action_goes_to_the_policy_with_the_state(night, monkeypatch):
    real, given = Possessions.law, []
    monkeypatch.setattr(
        Possessions, "law", lambda self, *a: (given.append(a[1:]), real(self, *a))[1]
    )
    p = night.projector(draws=50).at(night.times[0])
    assert [a.id for (a,) in (g for g in given if g)] == [p.record["live"][GAME]["last"]]


def test_a_result_corrected_or_taken_back_is_news_and_marks_what_counted_it(night, tmp_path):
    projector = night.projector(store=Store(tmp_path / "held"))
    end = night.times[-1]
    projector.at(end)
    night.result(101, 99, end + MINUTE)
    over = projector.at(end + 2 * MINUTE)
    assert over.record["news"] == [
        {"kind": "result", "fixture": GAME, "result": Result.score(101, 99).to_dict()}
    ]
    assert not over.record["live"] and projector.corrected == {}
    night.result(101, 102, end + 3 * MINUTE, revision=2)
    again = projector.at(end + 4 * MINUTE)
    assert [n["kind"] for n in again.record["news"]] == ["corrected result"]
    assert projector.corrected.keys() == {over.id} and projector.corrected[over.id].matters
    assert "corrected" in again.reuse.why
    back = synthetic.four().fixtures[0]
    night.result(0, 0, end + 5 * MINUTE, revision=2, event=back.id, withdrawn=True)
    gone = projector.at(end + 6 * MINUTE)
    assert gone.refused and back.id in gone.refused and not gone.complete
    assert {"kind": "withdrawn result", "fixture": back.id, "result": None} in gone.record["news"]
    assert len(projector.corrected) == 3
    # A correction is in the line of the projection that found it, so a crash keeps both or none.
    lines = (tmp_path / "held" / "timeline.jsonl").read_text().splitlines()
    assert len(lines) == len(projector.projections) == 4
    # The log says the same when it is read again.
    assert night.projector(store=Store(tmp_path / "held")).corrected == projector.corrected


def test_silence_and_lateness_are_said(tmp_path):
    night = Night(tmp_path, night=False)
    starts = night.first.starts
    projector = night.projector(limits=Limits(quiet=60, late=1800, long=3600))
    assert projector.at(starts - MINUTE).complete
    late = projector.at(starts + 10 * MINUTE)
    (flag,) = late.flags
    assert (flag.kind, flag.fixture) == ("late", GAME) and "0:10:00 ago" in flag.why
    assert not late.refused and late.record["play"] == [GAME] and not late.complete
    # Played as if still to come, so the numbers are those of before.
    assert late.reuse.seasons == 0
    gone = projector.at(starts + 31 * MINUTE)
    assert gone.refused and gone.record["chances"] == {} and gone.chance(night.home) is None
    assert [f.kind for f in gone.flags] == ["blocked"] and "none: " in str(gone)
    last, age = projector.latest()
    assert last.id == late.id and age == 21 * 60
    assert projector.latest(starts + 40 * MINUTE)[1] == 30 * 60
    point = projector.history(night.home)[-1]
    assert point.chance is None and not point.complete
    with pytest.raises(Unsupported, match="no projection was made then"):
        projector.future(gone)
    # It is heard of at last, and then no more.
    start = Action(night.event, 1, "period_start", period=1, key="p1")
    Intake(night.plays, SCOPE, "espn").take(GAME, [start], received=starts + 32 * MINUTE)
    back = projector.at(starts + 32 * MINUTE)
    assert back.complete and back.record["live"][GAME]["actions"] == 1
    assert [f.kind for f in projector.at(starts + 34 * MINUTE).flags] == ["quiet"]
    # An answer with nothing new in it is something heard.
    Intake(night.plays, SCOPE, "espn").take(GAME, [start], received=starts + 35 * MINUTE)
    assert projector.at(starts + 35 * MINUTE + timedelta(seconds=30)).complete
    old = projector.at(starts + 61 * MINUTE)
    assert {f.kind for f in old.flags} == {"quiet", "overdue"}
    night.close()


def test_a_source_whose_scoreboard_and_actions_differ_is_said_to(tmp_path):
    night = Night(tmp_path, night=False)
    starts, take = night.first.starts, Intake(night.plays, SCOPE, "espn").take
    rows = [Action(night.event, 1, "period_start", period=1, key="a"),
            Action(night.event, 2, "score", period=1, clock=700, side="home", points=2, key="b")]  # fmt: skip
    projector = night.projector(draws=50)
    take(GAME, rows, received=starts + MINUTE)
    assert projector.at(starts + MINUTE).complete  # No scoreboard is kept, so none differs.
    for n, (board, differs) in enumerate(
        [({"home": 2, "away": 0}, False), ({"home": 2, "away": 3}, True), ({"home": 5, "away": 0}, True),
         ({"home": 2, "away": 0}, False)], 2,
    ):  # fmt: skip
        take(GAME, rows, received=starts + n * MINUTE, board=board)
        p = projector.at(starts + n * MINUTE)
        assert [f.kind for f in p.flags] == ["differs"] * differs and not p.refused
        # It is said and nothing more: the chances are of the actions.
        assert p.record["live"][GAME]["home"] == 2 and p.reuse.seasons == 0
        assert p.complete is not differs
    assert "0-2 by its actions, 0-5 on its own scoreboard" in projector.projections[3].flags[0].why
    night.close()


def test_a_game_that_cannot_be_read_is_not_guessed_at(tmp_path):
    night = Night(tmp_path, night=False)
    starts = night.first.starts
    rows = [
        Action(night.event, 1, "period_start", period=1, key="a"),
        Action(night.event, 2, "period_start", period=3, key="b"),
    ]
    Intake(night.plays, SCOPE, "espn").take(GAME, rows, received=starts + MINUTE)
    p = night.projector().at(starts + 2 * MINUTE)
    assert p.refused and [f.kind for f in p.flags] == ["unreadable", "blocked"]
    # Nor is one for which nobody says how it is played on.
    Intake(night.plays, SCOPE, "espn").take(GAME, rows[:1], received=starts + 3 * MINUTE)
    silent = Projector(night.records, night.season.provider, draws=50)
    p = silent.at(starts + 4 * MINUTE)
    assert "does not say how it is played on" in p.refused
    bare = Projector(
        Records(night.season.competition, [replace(night.source, rules=None)]), night.provider,
        draws=50,
    )  # fmt: skip
    assert bare.at(starts + 4 * MINUTE).flags[0].kind == "late"
    night.close()


def test_why_a_chance_moved_since_a_time(night):
    projector = night.projector(draws=2_000)
    with pytest.raises(Unsupported, match="no two projections"):
        projector.explain(night.home)
    start = night.times[0] - HOUR
    replay(projector, [start, *night.times])
    told = projector.explain(night.home, since=start, until=stamp(night.times[7]))
    assert dict(told.news) == {"live": 1} and told.residual == pytest.approx(0, abs=1e-12)
    assert told.before == projector.projections[0].chance(night.home)
    assert told.after == projector.projections[-1].chance(night.home)
    with pytest.raises(Unsupported, match="no two projections"):
        projector.explain(night.home, since=start - HOUR)
    with pytest.raises(Unsupported, match="Kept: "):
        projector.history(night.home, "second")
    assert projector.history(night.home, "reaches final")[0].chance > 0


def test_chances_that_are_learned_from_the_season_are_news(night):
    made = []

    def learned(season):
        made.append(season.id)
        lift = 0.001 * len(season.settled)
        return Attacks({t: replace(a, two=a.two + lift * (t == night.home))
                        for t, a in night.provider.attacks.items()})  # fmt: skip

    projector = Projector(night.records, learned, draws=100)
    end = night.times[-1]
    projector.at(end)
    night.result(101, 99, end + MINUTE)
    p = projector.at(end + 2 * MINUTE)
    assert "provider" in {n["kind"] for n in p.record["news"]} and "later rounds" in p.reuse.why
    assert made


# What is kept.


def test_a_store_holds_one_thing_and_notices_when_it_is_changed(night, tmp_path):
    folder = tmp_path / "kept"
    projector = night.projector(store=Store(folder))
    replay(projector, night.times[:3])
    about = json.loads((folder / "about.json").read_text())
    assert about["is"] == "statseye simulated projections" and about["draws"] == 400
    with pytest.raises(ValueError, match="made another way: draws"):
        night.projector(store=Store(folder), draws=500)
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "ledger.sqlite").write_text("something of somebody's")
    with pytest.raises(ValueError, match="holds something else"):
        Store(tmp_path / "other")
    log = folder / "timeline.jsonl"
    whole = log.read_bytes()
    # A line cut short as it was written is dropped, and the rest goes on.
    log.write_bytes(whole[:-40])
    again = night.projector(store=Store(folder))
    assert [p.id for p in again.projections] == [p.id for p in projector.projections[:2]]
    again.at(night.times[2])
    assert [p.id for p in again.projections] == [p.id for p in projector.projections]
    # What is written after that is whole, and bound to what was there.
    ids = [p.id for p in night.projector(store=Store(folder)).projections]
    assert ids == [p.id for p in projector.projections]
    lines = whole.splitlines(keepends=True)
    for bad in (
        whole.replace(b'"simulated":true', b'"simulated":false', 1),
        b"".join([lines[0], lines[2]]),
        b"".join([lines[1], lines[0], lines[2]]),
    ):
        log.write_bytes(bad)
        with pytest.raises(ValueError, match="not what was written"):
            night.projector(store=Store(folder))
    # Nor is a line believed that is bound as it should be and holds another projection.
    log.write_bytes(b"")
    store = Store(folder)
    store.lines()
    store.add({"id": ids[0], "record": {"at": "x"}, "cost": {}, "corrected": []})
    with pytest.raises(ValueError, match="is not what its ID says"):
        night.projector(store=Store(folder))


def test_only_so_much_is_kept_and_the_rest_is_made_again(night, tmp_path):
    folder = tmp_path / "kept"
    projector = night.projector(store=Store(folder, most=1), keep=1)
    replay(projector, night.times)
    files = list((folder / "seasons").glob("*.npz"))
    assert [f.stem for f in files] == [projector.projections[-1].record["simulation"]]
    assert len(list((folder / "seasons").iterdir())) == 2 and len(projector._futures) == 1
    assert all(p.future is None for p in projector.projections)
    first = projector.future(projector.projections[0])
    same(first, night.projector().future(projector.projections[0]))
    assert len(projector._futures) == 1
    # One that was damaged is not believed.
    files[0].write_bytes(files[0].read_bytes()[:-1] + b"x")
    again = night.projector(store=Store(folder))
    assert again.store.load(files[0].stem) is None
    same(again.future(again.projections[-1]), night.projector().future(projector.projections[-1]))
    with pytest.raises(ValueError, match="keep at least"):
        night.projector(keep=0)
    # Nor is one that cannot be made again as it was.
    other = replace(night.provider.attacks[night.home], two=0.5)
    changed = Attacks({**night.provider.attacks, night.home: other}, home=0.015)
    wrong = Projector(night.records, changed, draws=400, seed=5)
    with pytest.raises(ValueError, match="cannot be made again"):
        wrong.future(projector.projections[0])


@pytest.mark.parametrize("turned", [False, True])
def test_a_source_that_names_the_game_otherwise_is_still_followed(tmp_path, turned):
    night = Night(tmp_path, night=False)
    starts, why = night.first.starts, {"note": "stated in the test"}
    know = starts - 40 * 24 * HOUR
    with Ledger(tmp_path / "names.sqlite") as names, Ledger(tmp_path / "theirs.sqlite") as theirs:
        who = Identity(names)
        mine, other = (EventKey("basketball", "four", "2027", id) for id in (GAME, "X9"))
        with who.write(received=know, by="test") as w:
            for team in night.season.competition.ids:
                w.entity("participant", team, form="team")
                for source in ("espn", "rival"):
                    w.same(Ref(source, "participant", team), team, evidence=why)
            w.same(Ref.event("espn", mine), Ref.event("rival", other), evidence=why)
        sides = [night.home, night.away][:: -1 if turned else 1]
        theirs.append(
            [
                Fact(scope=SCOPE, event_id="X9", source="rival", kind="schedule", revision=1,
                     basis="recorded", received_at=know, value={
                         "participants": sides, "starts_at": stamp(starts), "status": "scheduled"})
            ]
        )  # fmt: skip
        begun = Action(EventKey(*night.event[:3], "X9"), 1, "period_start", period=1, key="z")
        Intake(night.plays, SCOPE, "rival").take("X9", [begun], received=starts + MINUTE)
        sources = [
            replace(night.source, rules=None),
            Source(theirs, SCOPE, "rival", rules=BASKETBALL_RULES, plays=night.plays),
        ]
        records = Records(night.season.competition, sources, identity=who)
        p = Projector(records, night.provider, draws=50).at(starts + 2 * MINUTE)
        if turned:
            # Its home side is the other one, so nothing is read from it.
            assert p.refused and "the other way round" in p.flags[0].why
        else:
            assert p.complete and p.record["live"][GAME]["actions"] == 1
        assert p.record["watermarks"][-1] == names.watermark and len(p.record["watermarks"]) == 3
    with pytest.raises(ValueError, match="at least one source"):
        Records(night.season.competition, [])
    with pytest.raises(ValueError, match="a watermark for each"):
        night.records.read(starts, [[1, 1], [1, 1], None])
    night.close()


def test_the_night_can_be_run_from_the_command_line(tmp_path, capsys):
    told = EXAMPLE.main(["--draws", "300", "--out", str(tmp_path / "night")])
    text = capsys.readouterr().out
    assert told["same"] and len(told["ids"]) == 9 and len(told["corrected"]) == 5
    assert "quiet: nothing was heard for 900 seconds" in text
    assert (tmp_path / "night" / "projections" / "timeline.jsonl").exists()
