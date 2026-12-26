"""Any sport of two sides in the engine, from its scores alone."""

import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("numpy")

import numpy as np

from statseye.engine import (
    SOCCER,
    Contests,
    Engine,
    EventKey,
    FinishLive,
    GameState,
    Listed,
    Sport,
    Unsupported,
    away,
    draw,
    home,
    margin,
    total,
)
from statseye.engine.rules import FirstTo
from statseye.finish import Finish

T = datetime(2025, 1, 1, tzinfo=UTC)
HANDBALL = Sport("handball", "goals", draws=True, periods=(1800, 1800), period_code="H")
HOCKEY = Sport("ice-hockey", "goals", draws=False, periods=(1200, 1200, 1200), period_code="P")
BEST_OF_FIVE = Sport(
    "volleyball", "sets", draws=False, periods=(1,) * 5, period_code="S", clock=False, level=False
)
CURLING = Sport("curling", "stones", draws=False, periods=(1,) * 10, period_code="E", clock=False)


def games(sport, many=90, *, typical=28, spread=4, seed=3, level=True):
    rng = random.Random(seed)
    good = {f"t{i}": rng.gauss(0, spread) for i in range(8)}
    for n in range(many):
        a, b = rng.sample(sorted(good), 2)
        one = max(0, round(typical + good[a] / 2 - good[b] / 2 + 1 + rng.gauss(0, spread)))
        two = max(0, round(typical + good[b] / 2 - good[a] / 2 + rng.gauss(0, spread)))
        if one == two and not level:
            one += 1
        at = T + timedelta(days=n)
        event = EventKey(sport.key, "league", "2025", f"g{n}")
        yield Listed(event, at, a, b, (one, two), at + timedelta(hours=5))


@pytest.fixture(scope="module")
def handball():
    held = list(games(HANDBALL))
    engine = Engine()
    engine.register("handball", HANDBALL, [Contests(HANDBALL, held)])
    return engine, held


def test_a_sport_the_package_never_heard_of_is_forecast_from_its_scores(handball):
    engine, held = handball
    future = engine.event("handball", "g80").forecast("pregame")
    chances = [future.probability(x) for x in (home.wins(), draw(), away.wins())]
    assert sum(chances) == pytest.approx(1) and min(chances) > 0
    # One table of every score answers for the winner, the margin, the total and each side.
    assert future.probability(margin > 0) == pytest.approx(chances[0])
    assert future.expected(total) == pytest.approx(
        future.expected(home.score) + future.expected(away.score)
    )
    both = future.probability(home.wins() & (total > 55))
    assert 0 < both < min(chances[0], future.probability(total > 55))
    assert 45 < future.expected(total) < 65
    # Who wins keeps the chance the filter gave it.
    assert chances[0] == pytest.approx(future.raw.winner.home, abs=1e-6)
    drivers = future.explain()["drivers"]["margin"]
    assert sum(drivers.values()) == pytest.approx(future.raw.winner.mean)
    assert future.provenance.references["released_results"] == 80


def test_a_late_first_draw_only_enables_draws_at_release():
    held = list(games(HANDBALL, 24, level=False))
    held[20] = replace(held[20], score=(22, 22), ready=held[22].at)
    model = Contests(HANDBALL, held)
    pre = HANDBALL.checkpoint("pregame")
    waiting = model.forecast("g21", checkpoint=pre)
    released = model.forecast("g22", checkpoint=pre)
    assert waiting.provenance.references["released_results"] == 20
    assert released.provenance.references["released_results"] == 22
    # The final score table can put a tiny floor on a draw the filter ruled out.
    assert waiting.raw.winner.draw == 0 < released.raw.winner.draw
    assert waiting.probability(draw()) < released.probability(draw())
    assert waiting.provenance.references["settings"] != released.provenance.references["settings"]


def test_nothing_later_changes_what_was_told(handball):
    _, held = handball
    whole = Contests(HANDBALL, held)
    other = [replace(g, score=(99, 0)) if i > 60 else g for i, g in enumerate(held)]
    changed, short = Contests(HANDBALL, other), Contests(HANDBALL, held[:61])
    pregame = HANDBALL.checkpoint("pregame")
    for n in (20, 45, 60):
        told = [
            a.forecast(f"g{n}", checkpoint=pregame).forecast_id for a in (whole, changed, short)
        ]
        assert len(set(told)) == 1
    # A score that came out late is not learned from before.
    late = [replace(g, ready=T + timedelta(days=300)) if i == 59 else g for i, g in enumerate(held)]
    told = Contests(HANDBALL, late).forecast("g60", checkpoint=pregame)
    assert told.provenance.references["released_results"] == 59


def test_it_is_graded_with_the_questions_of_every_sport(handball):
    engine, _ = handball
    card = engine.score("handball", [home.wins(), total > 55, home.score])
    groups = card.summary()["groups"]
    assert card.pending == 0 and len(engine.events("handball")) == 70
    assert {r["scored"] for r in next(iter(groups.values())).values()} == {70}
    until = T + timedelta(days=50, hours=1)
    some = engine.score("handball", [home.wins()], until=until)
    assert some.pending == 1  # The game of that day is forecast and not over.


def test_too_few_results_other_moments_and_changes_are_refused(handball):
    engine, held = handball
    with pytest.raises(Unsupported, match="fewer than 20"):
        engine.event("handball", "g5").forecast("pregame")
    with pytest.raises(Unsupported):
        engine.event("handball", "g80").forecast("halftime")
    with pytest.raises(Unsupported):
        engine.event("handball", "g80").scenario(unavailable=["x"]).forecast("pregame")
    with pytest.raises(ValueError, match="twice"):
        Contests(HANDBALL, [held[0], held[0]])
    with pytest.raises(ValueError, match="not of soccer"):
        Contests(SOCCER, held)
    with pytest.raises(ValueError, match="out after"):
        replace(held[0], ready=held[0].at)
    with pytest.raises(ValueError, match="whole numbers"):
        replace(held[0], score=(1.5, 2))
    with pytest.raises(ValueError, match="goes with"):
        replace(held[0], ready=None)
    with pytest.raises(ValueError, match="play itself"):
        replace(held[0], away=held[0].home)


def test_a_sport_without_draws_is_told_none_and_a_game_to_come_is_forecast():
    held = list(games(HOCKEY, 60, typical=3, spread=1.5, level=False))
    ahead = Listed(
        EventKey("ice-hockey", "league", "2025", "next"), T + timedelta(days=70), "t1", "t2"
    )
    model = Contests(HOCKEY, [*held, ahead])
    future = model.forecast("next", checkpoint=HOCKEY.checkpoint("pregame"))
    assert future.probability(home.wins()) + future.probability(away.wins()) == pytest.approx(1)
    assert future.distribution(margin).probability(0) == 0
    assert model.outcome("next") is None and model.outcome("g50") is not None


def test_only_who_won_is_enough():
    held = [replace(g, score=(int(g.score[0] > g.score[1]), int(g.score[0] < g.score[1])))
            for g in games(BEST_OF_FIVE, 60, level=False)]  # fmt: skip
    future = Contests(BEST_OF_FIVE, held).forecast("g50", checkpoint=HOCKEY.checkpoint("pregame"))
    assert future.probability(home.wins()) + future.probability(away.wins()) == pytest.approx(1)
    with pytest.raises(Unsupported, match="where a score lands"):
        future.probability(total > 1)


def sets(many=120, *, need=3, seed=4):
    """Matches that are over once one side has three sets."""
    rng = random.Random(seed)
    good = {f"t{i}": rng.gauss(0, 1.2) for i in range(8)}
    for n in range(many):
        a, b = rng.sample(sorted(good), 2)
        chance, won = 1 / (1 + np.exp(good[b] - good[a])), [0, 0]
        while max(won) < need:
            won[int(rng.random() >= chance)] += 1
        at = T + timedelta(days=n)
        event = EventKey("volleyball", "league", "2025", f"g{n}")
        yield Listed(event, at, a, b, tuple(won), at + timedelta(hours=5), neutral=True)


def test_first_to_three_sets_leaves_only_scores_that_can_happen():
    held, pregame = list(sets()), HOCKEY.checkpoint("pregame")

    def told(**rules):
        return Contests(BEST_OF_FIVE, held, home=False, **rules).forecast(
            "g110", checkpoint=pregame
        )

    # With no rules some of the chance is on scores that cannot be, and that is said as it is.
    plain = told()
    odd = plain.probability(total < 3) + plain.probability(total > 5)
    said = " ".join(plain.provenance.assumptions)
    assert odd > 0.01 and "rules=FirstTo" in said and "small chance" not in said
    ruled = told(rules=FirstTo(BEST_OF_FIVE, 3))
    assert ruled.probability(total < 3) == ruled.probability(total > 5) == 0
    assert sum(ruled.probability(total == n) for n in (3, 4, 5)) == pytest.approx(1)
    assert ruled.probability((home.score == 3) | (away.score == 3)) == pytest.approx(1)
    assert ruled.provenance.references["removed_by_rules"] >= odd
    assert "FirstTo" not in " ".join(ruled.provenance.assumptions)


def test_rules_of_another_format_are_refused():
    held = list(sets(20))
    best_of_three = replace(BEST_OF_FIVE, periods=(1,) * 3)
    for wrong in (best_of_three, replace(BEST_OF_FIVE, key="snooker")):
        with pytest.raises(ValueError, match="expected event rules for volleyball"):
            Contests(BEST_OF_FIVE, held, home=False, rules=FirstTo(wrong, 2))


UNJOINED = "no game that was out joins the two sides"


def unjoined(held, event, **how):
    future = Contests(HANDBALL, held, **how).forecast(
        event, checkpoint=HANDBALL.checkpoint("pregame")
    )
    return UNJOINED in " ".join(future.provenance.assumptions)


def test_sides_that_no_game_joins_are_told_as_such():
    # Two groups of eight that never met, and then a game between them.
    one = list(games(HANDBALL, 40))
    two = [
        replace(
            g,
            event=g.event._replace(event_id="s" + g.event.event_id),
            home="s" + g.home,
            away="s" + g.away,
        )
        for g in games(HANDBALL, 40, seed=9)
    ]

    def ahead(name, day, a, b, **more):
        event = EventKey("handball", "league", "2025", name)
        return Listed(event, T + timedelta(days=day), a, b, **more)

    later = ahead("later", 60, "t1", "st1")
    held = [*one, *two, later, ahead("same", 60, "t1", "t2"), ahead("new", 60, "t1", "nobody")]
    assert unjoined(held, "later") and unjoined(held, "new")
    assert not unjoined(held, "same")
    # One game between two others joins all, from the time it is out.
    link = ahead("link", 50, "t5", "st6", score=(30, 28), ready=T + timedelta(days=55))
    assert not unjoined([*held, link], "later") and unjoined([*held, link], "link")
    late = replace(link, ready=T + timedelta(days=61))
    assert unjoined([*held, late], "later")
    # A part that was in both groups joins them too, such as somebody who moved.
    moved = [
        replace(g, contest={"home": {f"team:{g.home}": 1.0, "team:ann": 0.2}})
        for g in (one[3], two[30])
    ]
    held = [*one[:3], *one[4:], *two[:30], *two[31:], later]
    assert not unjoined([*held, *moved], "later") and unjoined([*held, moved[0]], "later")


def test_moments_of_sports_with_other_numbers_of_periods():
    assert str(HOCKEY.checkpoint("end 1P")) == "end 1P"
    with pytest.raises(ValueError, match="no halftime"):
        HOCKEY.checkpoint("halftime")
    assert str(HOCKEY.checkpoint("2P 10:00")) == "2P 10:00"
    assert str(CURLING.checkpoint("end 10E")) == "end 10E"
    with pytest.raises(ValueError, match="end 10E"):
        CURLING.checkpoint("end 11E")
    assert str(HANDBALL.checkpoint("end 1H")) == "halftime"


def halves(many=260, seed=5):
    """Matches of sides that differ, with what each side scored in each half."""
    rng = np.random.default_rng(seed)
    good = rng.normal(0, 0.35, 10)
    listed, first = [], []
    for n in range(many):
        a, b = rng.choice(10, 2, replace=False)
        rates = np.array([0.8 * np.exp(good[a] - good[b]), 0.6 * np.exp(good[b] - good[a])])
        one, two = rng.poisson(rates), rng.poisson(rates)
        at = T + timedelta(days=n)
        event = EventKey("soccer", "league", "2025", f"g{n}")
        score = tuple(int(v) for v in one + two)
        listed.append(Listed(event, at, f"t{a}", f"t{b}", score, at + timedelta(hours=3)))
        first.append(one)
    return listed, first, good


def second_half(listed, first, *, before=None, conditional=False, reflect=False, upto=None):
    table = Finish(12, 3, reflect=reflect)
    model = FinishLive(SOCCER, {"halftime": table}, before=before, conditional=conditional)
    for g, half in list(zip(listed, first, strict=True))[:upto]:
        rest = [s - int(h) for s, h in zip(g.score, half, strict=True)]
        model.learn("halftime", int(half[0] - half[1]), *rest, released=g.ready, event=g.event)
    return model


@pytest.mark.parametrize("conditional", [False, True])
@pytest.mark.parametrize("reflect", [False, True])
def test_who_plays_is_known_after_the_start_too(conditional, reflect):
    listed, first, good = halves()
    before = Contests(SOCCER, listed)
    how = dict(conditional=conditional, reflect=reflect)
    plain, strong = (second_half(listed, first, before=b, **how) for b in (None, before))
    half = SOCCER.checkpoint("halftime")
    level = GameState(half.elapsed, 0, 0)

    def told(model, g):
        return model.forecast(g.event, checkpoint=half, state=level, at=g.at + timedelta(hours=1))

    ahead = max(listed[200:], key=lambda g: good[int(g.home[1:])] - good[int(g.away[1:])])
    behind = min(listed[200:], key=lambda g: good[int(g.home[1:])] - good[int(g.away[1:])])
    one, two = (told(strong, g).probability(home.wins()) for g in (ahead, behind))
    same = [told(plain, g).probability(home.wins()) for g in (ahead, behind)]
    assert (
        one > same[0] + 0.05
        and two < same[1] - 0.05
        and same[0] == pytest.approx(same[1], abs=0.05)
    )
    future = told(strong, ahead)
    assert future.provenance.references["strength"] == before.name
    assert "as contests-v1 expected before play" in " ".join(future.provenance.assumptions)
    assert "strength" not in told(plain, ahead).provenance.references


def test_strength_after_the_start_learns_nothing_from_later_games():
    listed, first, _ = halves(120)
    half = SOCCER.checkpoint("halftime")
    g = listed[80]
    state = GameState(half.elapsed, 1, 0)
    told = []
    for upto in (None, 80):
        model = second_half(
            listed, first, before=Contests(SOCCER, listed[: (upto or 119) + 1]), upto=upto
        )
        told.append(
            model.forecast(g.event, checkpoint=half, state=state, at=g.at + timedelta(hours=1))
        )
    assert told[0].forecast_id == told[1].forecast_id


def test_strength_that_is_not_known_is_refused_and_said():
    listed, first, _ = halves(60)
    half = SOCCER.checkpoint("halftime")
    state = GameState(half.elapsed, 1, 0)
    before = Contests(SOCCER, listed)
    model = second_half(listed, first, before=before)
    with pytest.raises(Unsupported, match="strength before play"):
        model.forecast("g5", checkpoint=half, state=state, at=listed[5].at + timedelta(hours=1))
    # The first game told before play has none like it behind it.
    with pytest.raises(Unsupported, match="none of the games learned"):
        model.forecast("g20", checkpoint=half, state=state, at=listed[20].at + timedelta(hours=1))
    engine = Engine()
    engine.register("league", SOCCER, [before, model])
    game = engine.event("league", "g50")
    future = game.forecast("halftime", state=state, at=listed[50].at + timedelta(hours=1))
    assert future.probability(home.score >= 1) == pytest.approx(1)
