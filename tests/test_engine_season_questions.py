"""Each question asked of a season, against the seasons read one by one and every way counted."""

import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from itertools import product

import pytest

pytest.importorskip("numpy")
import numpy as np
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_season_changes import race

from statseye.engine.future import Unsupported
from statseye.engine.season import (
    Competition,
    Listing,
    Matrix,
    Ranking,
    Result,
    Strengths,
    Team,
    brief,
    freeze,
    synthetic,
)
from statseye.engine.season.__main__ import main
from statseye.engine.season.questions import KINDS, next_games
from statseye.engine.season.synthetic import START


@pytest.fixture(scope="module")
def four():
    return synthetic.four().simulate(400, seed=3)


@pytest.fixture(scope="module")
def last_day():
    """A league before its last round: ten games at once, and nothing after."""
    return synthetic.league(37).simulate(4_000)


def walked(future, team):
    """A team's ties in every season, read from each path in turn."""
    for d in range(future.draws):
        path = future.path(d)
        if any(s.winner is None for s in path.series):
            continue
        yield tuple(
            (s.round, s.b if s.a == team else s.a, s.winner == team)
            for s in path.series
            if team in (s.a, s.b) and s.how != "bye"
        )


@pytest.mark.parametrize("make", [synthetic.four, synthetic.draw, synthetic.nba_format])
def test_ways_and_ends_are_those_of_the_seasons_read_one_by_one(make):
    future = make().simulate(150, seed=5)
    # One that meets others in every season, and one that does not always get there.
    odds = {t: future.exits(t).misses for t in future.competition.ids}
    teams = {min(odds, key=odds.get), min(odds, key=lambda t: abs(odds[t] - 0.5))}
    if make is synthetic.nba_format:
        # And one that loses a play-in game and goes on all the same.
        first = list(future.bracket.rounds)[2]
        again = {
            t: sum(w.chance for w in future.routes(t, first, least=0) if not w.steps[0].won)
            for t in future.competition.ids
            if odds[t] < 1 and all(w.steps for w in future.routes(t, first, least=0))
        }
        teams.add(max(again, key=again.get))
        assert max(again.values()) > 0
    for team in teams:
        runs = list(walked(future, team))
        last = list(future.bracket.rounds)[-1]
        ends, n = future.exits(team), len(runs)
        assert ends.misses == pytest.approx(sum(not r for r in runs) / n)
        out = Counter(r[-1][1] for r in runs if r and not r[-1][2])
        assert {e.opponent: e.chance for e in ends.by} == pytest.approx(
            {t: c / n for t, c in out.items()}
        )
        for e in ends.by:
            meets = sum(any(s[1] == e.opponent for s in r) for r in runs) / n
            assert e.meets == pytest.approx(meets) and e.then == pytest.approx(e.chance / meets)
            assert e.meets == pytest.approx(future.matchup(team, e.opponent).chance.probability)
            assert e.standard_error == pytest.approx(np.sqrt(e.chance * (1 - e.chance) / n))
        assert ends.champion + ends.misses + sum(e.chance for e in ends.by) == pytest.approx(1)
        assert ends.champion == pytest.approx(future.probability(future.team(team).champion))
        assert [e.chance for e in ends.by] == sorted((e.chance for e in ends.by), reverse=True)
        for round, there in (
            (None, [r for r in runs if r and r[-1][0] == last and r[-1][2]]),
            (last, [r[:-1] for r in runs if r and r[-1][0] == last]),
        ):
            ways = future.routes(team, round, least=0)
            assert {tuple((s.round, s.opponent, s.won) for s in w.steps): w.chance for w in ways} == (
                pytest.approx({k: c / n for k, c in Counter(there).items()})
            )  # fmt: skip
            assert [w.chance for w in ways] == sorted((w.chance for w in ways), reverse=True)
            for w in ways:
                # Step by step: of the seasons that came this far and met this one, those that won.
                through, inverse, fewest = 1.0, 0.0, []
                steps = tuple((s.round, s.opponent, s.won) for s in w.steps)
                for k in range(len(steps)):
                    met = [r for r in runs if r[:k] == steps[:k] and r[k : k + 1] and
                           r[k][:2] == steps[k][:2]]  # fmt: skip
                    p = sum(r[k] == steps[k] for r in met) / len(met)
                    through *= p
                    inverse += (1 - p) / (p * len(met))
                    fewest.append(len(met))
                assert w.through == pytest.approx(through)
                assert w.offered == pytest.approx(w.chance / through)
                assert w.standard_error == pytest.approx(through * np.sqrt(inverse))
                assert w.draws == min(fewest, default=future.draws)


def test_the_easiest_way_is_not_the_likeliest_one():
    """Two rivals for a final: the weak one is rarely there, and is the one to hope for."""
    four = synthetic.four()
    names = ("alder-bay", "brinmouth", "corran", "dunmere")
    strong = dict(zip(names, (6.0, 5.0, 0.0, -9.0), strict=True))
    future = four.simulate(6_000, provider=Strengths(strong, home=0, sd=12))
    likely = future.routes("corran")
    easy = future.routes("corran", by="through", plausible=0.005, least=20)
    assert likely[0].chance == max(w.chance for w in easy)
    assert easy[0].through > likely[0].through and "dunmere" in easy[0].opponents
    assert all(w.offered >= 0.005 and w.draws >= 20 for w in easy)
    assert len(future.routes("corran", least=10**6)) == 0
    every = future.routes("corran", least=0)
    for share in (0.01, 0.1, 0.5):
        assert set(future.routes("corran", plausible=share, least=0)) == {
            w for w in every if w.offered >= share
        }
    assert json.dumps([w.to_dict() for w in easy])
    with pytest.raises(ValueError, match="by is"):
        future.routes("corran", by="luck")
    with pytest.raises(Unsupported, match="no round"):
        future.routes("corran", "moon")


def test_every_way_counted_has_no_sampling_error():
    season = synthetic.four()
    exact = season.simulate(exact=True, provider=Matrix({}, default=0.5, neutral="average"))
    team = exact.competition.ids[0]
    ways, ends = exact.routes(team), exact.exits(team)
    assert all(w.standard_error == 0 and w.draws is None for w in ways)
    assert all(e.standard_error == 0 for e in ends.by)
    assert sum(w.chance for w in ways) == pytest.approx(ends.champion)
    assert ends.champion == pytest.approx(exact.probability(exact.team(team).champion))


# Whom to want to win.


def test_wanting_a_result_is_asked_by_putting_it_in(last_day):
    f = last_day
    target = f.team("redfield").champion
    found = f.rooting("redfield", target)
    assert {r.fixture for r in found} == {
        g.id for g in f.season.remaining if "redfield" not in g.sides
    }
    assert [r.swing for r in found] == sorted((r.swing for r in found), reverse=True)
    for r in found:
        assert set(r.options) == {r.home, r.away, "draw"}
        for name, p in r.options.items():
            put = f.scenario(force={r.fixture: None if name == "draw" else name})
            assert p == put.probability(target)
            assert put.season.id == f.season.scenario(
                force={r.fixture: None if name == "draw" else name}
            ).id  # fmt: skip
    first = found[0]
    assert (first.home, first.away) == ("brinmouth", "alder-bay")
    # A draw is as good as a defeat of the rival, and both are hoped for.
    assert first.want == ("draw", "alder-bay") and first.kind == "intervention"
    low, high = (f.scenario(force={first.fixture: w}) for w in ("brinmouth", None))
    gap = low.compare(high).probability(target)
    assert (first.swing, first.standard_error) == (gap.delta, gap.standard_error)
    other = f.rooting("brinmouth")
    assert [r.fixture for r in other[:2]] == ["round-38-eastwick", "round-38-corran"]
    # A game between two with nothing to do with the title.
    assert found[-1].swing == 0 and found[-1].want == ()
    json.dumps([r.to_dict() for r in found])


def test_a_result_that_tells_who_is_strong_is_not_the_same_as_one_put_in():
    """A rival's win is bad news of how strong it is, and that is not what is being asked."""
    future = synthetic.four().simulate(20_000, provider=synthetic.strengths(doubt=9.0))
    game = next(f.id for f in future.season.remaining if "corran" not in f.sides)
    (put,) = future.rooting("corran", fixtures=[game])
    (seen,) = future.rooting("corran", fixtures=[game], intervene=False)
    assert (put.kind, seen.kind) == ("intervention", "conditional")
    f = future.season.fixture(game)
    for side in f.sides:
        kept = future.given(future.wins_fixture(game, side))
        assert seen.options[side] == kept.probability(future.team("corran").champion)
    assert seen.options != put.options


def test_games_of_a_bracket_can_be_wanted_too_but_only_put_in():
    future = synthetic.draw().simulate(1_000)
    assert next_games(future) == ("match-13", "match-14", "match-15")
    found = future.rooting("seed-1")
    assert {r.fixture for r in found} == set(next_games(future))
    assert all(set(r.options) == {r.home, r.away} for r in found)
    with pytest.raises(Unsupported, match="can only be put in"):
        future.rooting("seed-1", intervene=False)
    assert "seed-8" not in {t for r in future.rooting("seed-8") for t in (r.home, r.away)}
    done = next(f.id for f in future.season.fixtures if f.status == "settled")
    with pytest.raises(Unsupported, match="not a game still to come"):
        future.rooting("seed-1", fixtures=[done])


def test_the_next_games_are_those_of_one_day_where_the_competition_is(four):
    season = synthetic.league(30)
    future = season.simulate(10)
    assert len(next_games(future)) == 10
    one, two = season.remaining[:2]
    later = {one.id: "2027-06-01T22:00:00Z", two.id: "2027-06-02T00:30:00Z"}
    late = replace(
        season,
        fixtures=tuple(f for f in season.fixtures if not f.remaining or f.id in later),
    ).scenario(move=later)
    for zone, want in (("America/New_York", [one.id, two.id]), ("UTC", [one.id])):
        there = replace(late, competition=replace(late.competition, zone=zone))
        assert list(next_games(there.simulate(5, provider=season.provider, partial=True))) == want
    # One put in is no longer to come.
    first = next_games(four)[0]
    assert first not in next_games(four.scenario(force={first: four.season.fixture(first).home}))


def test_a_result_that_cannot_be_is_not_offered():
    season = synthetic.four()
    f = next(g for g in season.remaining if "corran" not in g.sides)
    sure = Matrix({f.sides: 1.0}, default=0.5)
    future = season.simulate(200, provider=sure)
    assert future.rooting("corran", fixtures=[f.id]) == ()


def test_a_scenario_of_a_future_keeps_its_luck(four):
    f = four.season.remaining[0]
    event = four.team("corran").champion
    after = four.scenario(force={f.id: f.home})
    other = four.season.scenario(force={f.id: f.home}).simulate(400, seed=3)
    assert after.id == other.id
    one, two = four.compare(after).probability(event), after.compare(four).probability(event)
    # The other less this, so the order turns the sign.
    assert one.delta == after.probability(event) - four.probability(event) == -two.delta
    assert one.standard_error == two.standard_error
    given_ = four.given(event)
    # What was learned is learned of the changed season too.
    assert given_.scenario(force={f.id: f.home}).id == after.given(event).id
    with pytest.raises(Unsupported, match="before any condition"):
        given_.rooting("corran", fixtures=[four.season.remaining[0].id])


# Proof in a table by points.


def table(pairs, done, left, draws=True, points=(3, 1, 0)):
    names = sorted({t for p in pairs for t in p})
    rules = Competition(
        "soccer", "cup", "1", "1", tuple(Team(t, groups={"side": "one"}) for t in names),
        ranking=Ranking(level="side", order="points"), draws=draws, points=points,
    )  # fmt: skip
    listings = [
        Listing(
            source="m",
            id=f"d{i}",
            home=a,
            away=b,
            starts=START + timedelta(days=i),
            result=Result(way),
        )
        for i, ((a, b), way) in enumerate(done)
    ] + [
        Listing(source="m", id=f"g{i}", home=a, away=b, starts=START.replace(year=2028, day=i + 1))
        for i, (a, b) in enumerate(left)
    ]
    return freeze(rules, listings, START.replace(year=2027))


def ended(season, ways, worth=(3, 1, 0)):
    """Every team's points once the games left go these ways."""
    total = {t: 0 for t in season.competition.ids}
    rows = [(f.sides, f.result.winner) for f in season.settled]
    rows += [(f.sides, w) for f, w in zip(season.remaining, ways, strict=True)]
    for (a, b), w in rows:
        total[a] += worth[1 - w]
        total[b] += worth[1 + w]
    return total


@settings(max_examples=60, deadline=None)
@given(seed=st.integers(0, 2**32 - 1), n=st.integers(3, 5), draws=st.booleans())
def test_certainty_by_points_is_that_of_every_way_it_can_go(seed, n, draws):
    rng = np.random.default_rng(seed)
    names = [f"t{i}" for i in range(n)]
    pairs = [(a, b) for a in names for b in names if a != b]
    rng.shuffle(pairs)
    cut = int(rng.integers(1, 6))
    left = [tuple(p) for p in pairs[:cut]]
    kinds = (1, 0, -1) if draws else (1, -1)
    done = [(tuple(p), int(rng.choice(kinds))) for p in pairs[cut:]]
    worth = (3, 1, 0) if rng.random() < 0.5 else (2, 1, 0)
    season = table(pairs, done, left, draws, worth)
    team, place = names[int(rng.integers(n))], int(rng.integers(1, n))
    all_ways = list(product(kinds, repeat=cut))
    safe, out, mine = {}, {}, {}
    for ways in all_ways:
        total = ended(season, ways, worth)
        others = [p for t, p in total.items() if t != team]
        mine[ways] = total[team]
        safe[ways] = sum(p >= total[team] for p in others) < place
        out[ways] = sum(p > total[team] for p in others) >= place
    claim = season.certain(team, place)
    want = "clinched" if all(safe.values()) else "eliminated" if all(out.values()) else "open"
    assert claim.status == want and claim.unit == "points" and claim.left == sum(
        team in p for p in left
    )  # fmt: skip
    enough = [
        p for p in set(mine.values()) if all(safe[w] for w in all_ways if mine[w] >= p)
    ]  # fmt: skip
    assert claim.guarantee == min(enough, default=None)
    assert claim.best == max(mine.values()) and claim.won == ended_so_far(season, worth)[team]
    # Some of the games, named in any order.
    named = [f"g{i}" for i in rng.permutation(cut)[: int(rng.integers(0, cut + 1))]]
    _held_to(season, team, place, named, kinds, all_ways, safe, out)


def ended_so_far(season, worth):
    return {t: row.points(worth) for t, row in season.table().items()}


def _held_to(season, team, place, named, kinds, all_ways, safe, out):
    """Combinations and guarantees of some games, against every way of all of them."""
    at = [[f.id for f in season.remaining].index(id) for id in named]
    who = {id: season.fixture(id) for id in named}
    way = lambda id, w: {1: who[id].home, 0: None, -1: who[id].away}[w]  # noqa: E731

    def status(fixed):
        rest = [w for w in all_ways if all(w[at[k]] == v for k, v in fixed.items())]
        if all(safe[w] for w in rest):
            return "clinched"
        return "eliminated" if all(out[w] for w in rest) else "open"

    told = season.combinations(team, place, named)
    assert [(x["winners"], x["status"]) for x in told] == [
        ({id: way(id, w) for id, w in zip(named, ways, strict=True)}, status(dict(enumerate(ways))))
        for ways in product(kinds, repeat=len(named))
    ]
    least = []
    for ways in product((*kinds, "any"), repeat=len(named)):
        fixed = {k: v for k, v in enumerate(ways) if v != "any"}
        if status(fixed) == "clinched" and not any(
            status({k: v for k, v in fixed.items() if k != gone}) == "clinched" for gone in fixed
        ):
            least.append({named[k]: way(named[k], v) for k, v in fixed.items()})
    found = season.guarantees(team, place, named)
    key = lambda x: sorted(x.items(), key=str)  # noqa: E731
    assert sorted(found, key=lambda x: str(key(x))) == sorted(least, key=lambda x: str(key(x)))
    assert [len(x) for x in found] == sorted(len(x) for x in found)


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 2**32 - 1))
def test_results_that_settle_a_table_by_wins(seed):
    rng = np.random.default_rng(seed)
    names = [f"t{i}" for i in range(4)]
    pairs = [(a, b) for i, a in enumerate(names) for b in names[:i]] * 2
    rng.shuffle(pairs)
    left = [tuple(p) for p in pairs[:5]]
    done = [tuple(rng.permutation(p).tolist()) for p in pairs[5:]]
    season = race(names, done, left, 1)
    team, place = names[int(rng.integers(4))], int(rng.integers(1, 4))
    all_ways = list(product((1, -1), repeat=5))
    safe, out = {}, {}
    now = {t: r.won for t, r in season.table().items()}
    for ways in all_ways:
        won = dict(now)
        for (a, b), w in zip([f.sides for f in season.remaining], ways, strict=True):
            won[a if w > 0 else b] += 1
        others = [w for t, w in won.items() if t != team]
        safe[ways] = sum(w >= won[team] for w in others) < place
        out[ways] = sum(w > won[team] for w in others) >= place
    _held_to(season, team, place, ["g3", "g0", "g4"], (1, -1), all_ways, safe, out)


def test_a_guarantee_holds_in_every_season_played_under_it(last_day):
    season = last_day.season
    games = next_games(last_day)
    found = season.guarantees("redfield", 1, games)
    assert found[0] == {"round-38-eastwick": "redfield"} and len(found) == 5
    champion = last_day.team("redfield").champion
    for results in found:
        assert last_day.scenario(force=results).probability(champion) == 1
    claim = season.certain("redfield", 1)
    assert (claim.guarantee, claim.number, claim.unit) == (75, 3, "points")
    assert "certain with 75 points (3 more)" in str(claim)
    assert claim.to_dict()["unit"] == "points"
    assert season.guarantees("norrow", 1, games) == ()
    assert season.guarantees("redfield", 17, games[:3]) == ({},)


def test_what_cannot_be_proved_is_refused(last_day):
    season = last_day.season
    with pytest.raises(Unsupported, match="20 games are left.*at most 12"):
        synthetic.league(36).certain("redfield", 1)
    with pytest.raises(ValueError, match="named twice"):
        season.guarantees("redfield", 1, ["round-38-corran"] * 2)
    with pytest.raises(ValueError, match="at most 10"):
        season.guarantees("redfield", 1, [f.id for f in season.fixtures[:11]])
    with pytest.raises(ValueError, match="from 1 to 19"):
        season.certain("redfield", 20)
    shared = replace(
        season,
        competition=replace(
            season.competition, ranking=replace(season.competition.ranking, order="pct")
        ),
    )
    with pytest.raises(Unsupported, match="part of a win"):
        shared.certain("redfield", 1)
    pairs = [("a", "b"), ("b", "a")]
    short = replace(table(pairs, [], pairs), fixtures=())
    owed = replace(short, competition=replace(short.competition, games=2))
    with pytest.raises(Unsupported, match="owed and not listed"):
        owed.certain("a", 1)


# All of it at once.


def test_a_brief_says_which_kind_each_answer_is(last_day):
    season = synthetic.four()
    later, earlier = season.simulate(3_000), synthetic.four(7).simulate(3_000)
    told = brief(later, "Corran", earlier=earlier, plausible=0.01)
    kinds = [kind for kind, _ in told.answers.values()]
    assert kinds == ["probability", "attribution", "conditional", "intervention", "probability",
                     "probability"]  # fmt: skip
    assert set(KINDS) > set(kinds) and not told.refused
    body = json.loads(json.dumps(told.to_dict()))
    assert body["simulation_id"] == later.id and len(body["answers"]) == 6
    text = str(told)
    for part in ("Corran\n", "[attribution]", "Who ends its season? [probability]", "open to it"):
        assert part in text
    # A league has no bracket, and says so. Its last day is settled by proof.
    champion = last_day.team("redfield").champion
    told = brief(last_day, "redfield", champion, place=1)
    assert [k for k, _ in told.answers.values()].count("proof") == 2
    assert set(told.refused.values()) == {"no bracket is declared for this season"}
    text = str(told)
    assert "want draw or Alder Bay" in text and "makes no difference" in text
    assert "Redfield win Eastwick v Redfield" in text
    assert "Brinmouth v Alder Bay is drawn and Corran win Corran v Tallgrass" in text
    # What staying up takes is known from the rules.
    told = brief(last_day, "quarry", last_day.team("quarry").finishes("relegated"), top=2)
    assert told.answers["Is safety certain?"][1].place == 17 and "already so" in str(told)
    # A knockout has no table, and a way too rare to judge is not called easy.
    told = brief(synthetic.draw().simulate(5_000), "seed-1", plausible=0.9)
    assert any("no game of a table" in w for w in told.refused.values())
    assert any("The most open is in" in w for w in told.refused.values())
    told = brief(synthetic.draw().simulate(50), "seed-1")
    assert any("Draw more seasons" in w for w in told.refused.values())


def test_the_places_that_lead_somewhere_are_asked_about():
    future = synthetic.nba_format(150).simulate(300)
    told = brief(future, "pelham", top=1)
    (claim,) = [a for q, (_, a) in told.answers.items() if q == "Is the postseason certain?"]
    assert claim.place == 10 and claim.unit == "wins"


def test_a_question_can_be_asked_from_the_command_line(capsys):
    assert main(["demo", "--size", "four", "--draws", "500", "--ask", "Corran"]) == 0
    text = capsys.readouterr().out
    assert "What changed it? [attribution]" in text and "simulation " in text
    assert main(["demo", "--size", "four", "--draws", "500", "--ask", "Nobody"]) == 2


def test_a_change_never_drops_what_was_learned():
    """Through the season itself, a replay and a question in words, and with several conditions."""
    from statseye.engine.season.ask import World, ask
    from statseye.engine.season.change import replay

    whole = synthetic.four().simulate(3000, seed=4)
    one, two, *_, last = (f for f in whole.season.remaining)
    first = whole.wins_fixture(one.id, one.home)
    second = whole.team("corran").wins >= 2
    held = whole.given(first).given(second)
    for changes in (
        {"force": {last.id: last.home}},
        {"cancel": [last.id]},
        {"force": {last.id: last.away}},
    ):
        after = held.scenario(**changes)
        assert after.conditions == held.conditions and after.learned == held.learned
        right = whole.scenario(**changes).given(first).given(second)
        assert after.id == right.id == replay(held, held.season.scenario(**changes)).id
        assert after.probability(first) == after.probability(second) == 1
    told = ask(
        World(future=held), f"chance of beats({one.home}, {one.id}) if {last.id} = {last.home}"
    )
    assert told.value == 1 and told.rows[0]["now"] == 1
    assert told.basis["conditions"] == list(held.conditions)
    plain = ask(World(future=whole), f"chance of beats({one.home}, {one.id})")
    assert "conditions" not in plain.basis
    # Asked of a season that no longer plays the game it was about, it has no meaning.
    with pytest.raises(Unsupported, match="no longer still to come"):
        held.scenario(cancel=[one.id])
    # Put in as it was learned, nothing is left to learn. Put in otherwise, the two cannot both be.
    assert held.scenario(force={one.id: one.home}).probability(first) == 1
    with pytest.raises(Unsupported, match="none of"):
        held.scenario(force={one.id: one.away})
    # Nor is it dropped where the change makes it impossible.
    wins = whole.team("corran").wins
    most = wins >= int(max(wins.distribution().values))
    mine = next(f for f in whole.season.remaining if "corran" in f.sides)
    other = mine.home if mine.away == "corran" else mine.away
    with pytest.raises(Unsupported, match="none of"):
        whole.given(most).scenario(force={mine.id: other})
