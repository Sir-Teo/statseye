"""Shared meanings and the hierarchy of a game: worked games, every prefix, and real archives."""

import csv
import json
import os
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from statseye.engine.future import EventKey
from statseye.engine.grammar import Action, reduce
from statseye.engine.rules import (
    BASKETBALL_RULES,
    FOOTBALL_RULES,
    SOCCER_RULES,
    TENNIS_RULES,
    rules_for,
    soccer,
    tennis,
)
from statseye.engine.semantics import READERS, readings
from statseye.engine.translate import (
    NFLVERSE,
    espn_basketball,
    nflverse,
    pointbypoint_format,
    tennis_points,
    wyscout_format,
    wyscout_soccer,
)
from statseye.engine.units import units

ROOT = Path(__file__).parent.parent
EVERY = os.environ.get("STATSEYE_FULL_ARCHIVE") == "1"
SOCCER = os.environ.get("STATSEYE_SOCCER_EVENTS")
TENNIS = os.environ.get("STATSEYE_TENNIS_POINTS")
NOON = datetime(2026, 11, 1, 12, tzinfo=UTC)
E = EventKey("basketball", "toy", "2027", "g")


def plays(*rows, event=E):
    """Each row: kind, period, clock, side, what the source calls it, and anything else."""
    made = []
    for i, (kind, period, clock, side, type_, *more) in enumerate(rows):
        extra = dict(more[0]) if more else {}
        points = extra.pop("points", 0)
        made.append(
            Action(
                event, 10 * (i + 1), kind, period=period, clock=clock, side=side, points=points,
                detail={"type": type_, **extra}, available_at=NOON + timedelta(seconds=i),
            )
        )  # fmt: skip
    return made


def told(unit):
    return (unit.side, unit.start, unit.end, unit.home, unit.away, unit.ended)


QUARTER = plays(
    ("period_start", 1, None, None, None),
    ("play", 1, 720, "home", "Jumpball"),
    ("attempt", 1, 700, "home", "Jump Shot"),
    ("play", 1, 698, "home", "Offensive Rebound"),
    ("score", 1, 690, "home", "Tip Shot", {"points": 2}),
    ("foul", 1, 690, "away", "Shooting Foul"),
    ("score", 1, 690, "home", "Free Throw - 1 of 1", {"points": 1}),
    ("substitution", 1, 690, "home", "Substitution"),
    ("turnover", 1, 675, "away", "Bad Pass Turnover"),
    ("foul", 1, 660, "away", "Personal Foul"),
    ("attempt", 1, 660, "home", "Free Throw - 1 of 2"),
    ("play", 1, 660, "home", "Offensive Rebound"),
    ("attempt", 1, 660, "home", "Free Throw - 2 of 2"),
    ("play", 1, 658, "away", "Defensive Rebound"),
    ("score", 1, 650, "home", "Free Throw - Technical", {"points": 1}),
    ("play", 1, 650, "home", "Offensive Rebound"),
    ("score", 1, 640, "away", "Layup Shot", {"points": 2}),
    ("period_end", 1, 0, None, "End Period"),
)


def test_a_quarter_worked_out_by_hand():
    """Home score three on a rebound and a foul, away lose it, home miss at the line,
    away score through a technical, and home let the rest run out."""
    found = units(BASKETBALL_RULES, QUARTER)
    assert [told(u) for u in found.level("possession")] == [
        ("home", 0, 30, 3, 0, "scored"),
        ("away", 30, 45, 0, 0, "turnover"),
        ("home", 45, 62, 0, 0, "missed"),
        ("away", 62, 80, 1, 2, "scored"),
        ("home", 80, 720, 0, 0, "period end"),
    ]
    assert found.check() == [] and found.faults == ()
    (period,) = found.level("period")
    assert (period.home, period.away, period.actions) == (4, 2, 18)
    assert not found.game.closed and found.game.actions == 18
    home, away = (found.rates()[s] for s in ("home", "away"))
    # Home are not seen to do anything in the last one. The league counts it all the same.
    assert [u.acted for u in found.level("possession")] == [True] * 4 + [False]
    assert home["opportunities"] == 3 and home["points"] == 3 and home["points per 100"] == 100
    assert away["opportunities"] == 2 and away["points"] == 2 and away["scored in"] == 0.5
    assert home["ended"] == {"missed": 1, "period end": 1, "scored": 1}
    assert home["seconds"] == 47 + 640
    assert (home["attempts"], home["conversions"]) == (5, 2)
    body = json.loads(json.dumps(found.to_dict()))
    assert body["levels"] == ["period", "possession"] and len(body["game"]["children"]) == 1
    with pytest.raises(ValueError, match="the levels are"):
        found.level("drive")


def test_what_each_action_means_in_the_shared_terms():
    held = [(r.action.detail["type"], r) for r in readings(BASKETBALL_RULES, QUARTER)]
    by = dict(held)
    basket = by["Tip Shot"]
    assert basket.attempt and basket.converted and basket.changed and basket.by_rule
    assert basket.outcome == "scored" and basket.exposure == 8
    miss = by["Jump Shot"]
    assert miss.attempt and not miss.converted and miss.after == "loose" and not miss.changed
    loss = by["Bad Pass Turnover"]
    assert (loss.control, loss.after, loss.outcome, loss.attempt) == ("away", "home", "lost", False)
    assert not loss.by_rule and loss.converted is None
    line = by["Free Throw - 1 of 1"]
    assert line.continues and line.after == "away" and by["Free Throw - 1 of 2"].after == "home"
    shots = plays(
        ("period_start", 1, None, None, None),
        ("attempt", 1, 700, "home", "Free Throw - Flagrant 2 of 2"),
    )
    assert list(readings(BASKETBALL_RULES, shots))[-1].after == "home"
    technical = by["Free Throw - Technical"]
    assert technical.attempt and technical.control is None and technical.after is None
    # What a source says that has no shared meaning stays beside it, and claims nothing.
    changed = by["Substitution"]
    assert (changed.control, changed.after, changed.outcome, changed.attempt) == (None,) * 3 + (
        False,
    )
    assert changed.to_dict()["detail"] == {"type": "Substitution"}
    assert sum(r.exposure for _, r in held) == 720
    with pytest.raises(ValueError, match="no reader for"):
        from dataclasses import replace

        from statseye.engine.sports import BASKETBALL

        list(readings(replace(BASKETBALL_RULES, sport=replace(BASKETBALL, key="netball")), QUARTER))
    assert set(READERS) == {"basketball", "american-football", "soccer", "tennis"}


def test_fouls_that_give_the_ball_back_and_balls_nobody_is_seen_to_win():
    start = ("period_start", 1, None, None, None)
    kept = plays(
        start,
        ("attempt", 1, 700, "home", "Dunk Shot"),
        ("play", 1, 699, "away", "Defensive Rebound"),
        ("foul", 1, 690, "home", "Personal Take Foul"),
        ("score", 1, 690, "away", "Free Throw - 1 of 1", {"points": 1}),
        ("score", 1, 680, "away", "Jump Shot", {"points": 3}),
        ("score", 1, 670, "home", "Free Throw - Flagrant 1 of 2", {"points": 1}),
        ("score", 1, 670, "home", "Free Throw - Flagrant 2 of 2", {"points": 1}),
        ("turnover", 1, 660, "home", "Traveling"),
    )
    found = units(BASKETBALL_RULES, kept)
    assert [(u.side, u.home + u.away, u.ended) for u in found.level("possession")] == [
        ("home", 0, "missed"), ("away", 4, "scored"), ("home", 2, None),
    ]  # fmt: skip
    assert found.faults == () and found.check() == []
    # The side with the ball fouls away from it and the other goes to the line.
    foul = plays(
        start,
        ("attempt", 1, 700, "home", "Dunk Shot"),
        ("play", 1, 699, "away", "Defensive Rebound"),
        ("foul", 1, 695, "away", "Loose Ball Foul"),
        ("score", 1, 695, "home", "Free Throw - 1 of 1", {"points": 1}),
    )
    found = units(BASKETBALL_RULES, foul)
    assert [u.ended for u in found.level("possession")] == ["missed", "foul", None]
    assert found.faults == ()
    # A source that leaves a play out is not put right.
    gap = plays(
        start,
        ("score", 1, 700, "home", "Dunk Shot", {"points": 2}),
        ("score", 1, 690, "home", "Dunk Shot", {"points": 2}),
        ("turnover", 1, 680, "away", "Traveling"),
        ("attempt", 1, 660, "home", "Jump Shot"),
        ("play", 1, 658, "home", "Offensive Rebound"),
        ("score", 1, 640, "away", "Jump Shot", {"points": 2}),
    )
    found = units(BASKETBALL_RULES, gap)
    assert [at for at, _ in found.faults] == [30, 70] and found.check() == []
    assert "nothing from the other side" in found.faults[0][1]
    assert "nothing to say how" in found.faults[1][1]
    assert found.level("possession")[-2].ended == "lost"


def test_a_jump_ball_and_a_second_rebound_say_who_has_the_ball():
    start = ("period_start", 1, None, None, None)
    cases = {
        # A missed shot nobody held, tipped off and taken by the side that defended it.
        "missed": [
            ("attempt", 1, 700, "home", "Jump Shot"), ("play", 1, 698, "away", "Jumpball"),
            ("play", 1, 698, "away", "Defensive Rebound"),
        ],
        # Held by both during a possession, and won by the other side.
        "jump ball": [
            ("attempt", 1, 700, "home", "Jump Shot"), ("play", 1, 699, "home", "Offensive Rebound"),
            ("attempt", 1, 695, "home", "Free Throw - 1 of 2"), ("play", 1, 690, "away", "Jumpball"),
            ("play", 1, 690, "away", "Defensive Rebound"),
        ],
    }  # fmt: skip
    for how, rows in cases.items():
        found = units(BASKETBALL_RULES, plays(start, *rows, ("turnover", 1, 680, "away", "Travel")))
        assert [(u.side, u.ended) for u in found.level("possession")] == [
            ("home", how), ("away", None),
        ], how  # fmt: skip
        assert found.faults == () and found.check() == []
    # One miss, kept alive by the side that shot and then taken by the other.
    twice = plays(
        start,
        ("attempt", 1, 700, "home", "Jump Shot"),
        ("play", 1, 699, "home", "Offensive Rebound"),
        ("play", 1, 697, "away", "Defensive Rebound"),
        ("score", 1, 680, "away", "Dunk Shot", {"points": 2}),
    )
    found = units(BASKETBALL_RULES, twice)
    assert [told(u)[:3] for u in found.level("possession")] == [("home", 0, 23), ("away", 23, 40)]
    assert found.level("possession")[0].ended == "missed" and found.faults == ()


def test_drives_run_on_over_a_quarter_and_hold_the_tries_they_bring():
    ball = lambda side, **more: {"possession": side, **more}  # noqa: E731
    down = dict(down=1, distance=10)
    rows = plays(
        ("period_start", 1, None, None, None),
        ("play", 1, 900, "away", "kickoff", ball("away")),
        ("play", 1, 890, "away", "run", ball("away", **down)),
        ("play", 1, 600, "away", "punt", ball("away", **down)),
        ("play", 1, 590, "home", "pass", ball("home", **down)),
        ("period_end", 1, 0, None, "marker"),
        ("period_start", 2, None, None, None),
        ("score", 2, 880, "home", "pass", ball("home", points=6, **down)),
        ("foul", 2, 880, "home", "no_play", ball("home")),
        ("attempt", 2, 880, "home", "run", ball("home")),
        ("play", 2, 880, "away", "kickoff", ball("away")),
        ("score", 2, 870, "home", "pass", ball("away", points=6, **down)),
        ("score", 2, 870, "home", "extra_point", ball("home", points=1)),
        ("play", 2, 870, "away", "kickoff", ball("away")),
        ("attempt", 2, 500, "away", "field_goal", ball("away", **down)),
        ("play", 2, 490, "home", "run", ball("home", **down)),
        ("period_end", 2, 0, None, "marker"),
        ("period_start", 3, None, None, None),
        ("play", 3, 880, "home", "run", ball("home", **down)),
    )  # fmt: skip
    found = units(FOOTBALL_RULES, rows)
    assert [told(u) for u in found.level("drive")] == [
        ("away", 0, 300, 0, 0, "punt"),
        ("home", 300, 920, 6, 0, "scored"),
        ("away", 920, 930, 7, 0, "returned"),
        ("away", 930, 1300, 0, 0, "missed"),
        ("home", 1300, 1800, 0, 0, "period end"),
        ("home", 1800, 1820, 0, 0, None),
    ]
    assert found.check() == [] and [h.home for h in found.level("half")] == [13, 0]
    # The try that followed was the other side's, so the drive it came back from has none.
    assert [u.attempts for u in found.level("drive")] == [0, 2, 0, 1, 0, 0]
    # A kick that is only received is not a drive the side ran.
    late = plays(
        ("period_start", 1, None, None, None),
        ("score", 1, 10, "home", "field_goal", ball("home", points=3, **down)),
        ("play", 1, 10, "away", "kickoff", ball("away")),
        ("period_end", 1, 0, None, "marker"),
        ("period_start", 2, None, None, None),
        ("period_end", 2, 0, None, "marker"),
        ("period_start", 3, None, None, None),
    )
    found = units(FOOTBALL_RULES, late)
    assert [(u.side, u.acted) for u in found.level("drive")[:2]] == [
        ("home", True),
        ("away", False),
    ]
    assert found.rates()["away"]["opportunities"] == 0 and found.check() == []


def test_play_is_counted_once_however_the_clock_is_listed():
    start = ("period_start", 1, None, None, None)
    back = plays(
        start,
        ("attempt", 1, 700, "home", "Jump Shot"),
        ("play", 1, 702, "away", "Defensive Rebound"),
        ("attempt", 1, 690, "away", "Jump Shot"),
    )
    assert [r.exposure for r in readings(BASKETBALL_RULES, back)] == [0, 20, 0, 10]
    # An extra period of football opens with a kick that shows how long it is.
    rows = [
        (k, p, None if k == "period_start" else 0, None, None)
        for p in (1, 2, 3, 4)
        for k in ("period_start", "period_end")
    ]
    extra = plays(
        *rows,
        ("period_start", 5, None, None, None),
        ("play", 5, 600, "away", "kickoff", {"possession": "away"}),
        ("play", 5, 590, "away", "run", {"possession": "away", "down": 1}),
    )
    assert [r.exposure for r in readings(FOOTBALL_RULES, extra)][-3:] == [0, 0, 10]


def test_soccer_sequences_end_at_a_shot_a_stoppage_or_the_other_sides_touch():
    rows = plays(
        ("period_start", 1, None, None, None),
        ("play", 1, 2700, "home", "Pass"),
        ("play", 1, 2690, "away", "Duel"),
        ("play", 1, 2680, "home", "Pass"),
        ("play", 1, 2670, "away", "Pass"),
        ("stoppage", 1, 2660, None, "Interruption"),
        ("play", 1, 2650, "away", "Free Kick"),
        ("foul", 1, 2640, "home", "Foul"),
        ("play", 1, 2600, "away", "Free Kick"),
        ("attempt", 1, 2590, "away", "Shot"),
        ("play", 1, 2580, "home", "Pass"),
        ("turnover", 1, 2570, "home", "Offside"),
        ("play", 1, 2500, "away", "Pass"),
        ("score", 1, 2490, "home", "Pass", {"points": 1, "own_goal": True}),
        ("play", 1, 2450, "away", "Pass"),
        ("score", 1, 2440, "away", "Shot", {"points": 1}),
        ("period_end", 1, 0, None, None),
    )
    found = units(SOCCER_RULES, rows)
    assert [(u.side, u.ended) for u in found.level("sequence")] == [
        ("home", "lost"), ("away", "stopped"), ("away", "stopped"), ("away", "missed"),
        ("home", "turnover"),
        ("away", "scored"), ("away", "scored"), ("home", "period end"),
    ]  # fmt: skip
    assert found.check() == [] and found.faults == ()
    away = found.rates()["away"]
    # The own goal is nobody's attempt. The side it counted for did not have the ball.
    assert (away["attempts"], away["conversions"], away["points"]) == (2, 1, 1)


def test_tennis_games_are_held_or_broken_and_sets_hold_games():
    text = "SSSS;RRRR;" + "SSSS;" * 6 + "SSSS." + "SSSS;SS"
    event = EventKey("tennis", "toy", "2027", "m")
    actions = tennis_points(text, event, first="home")
    found = units(TENNIS_RULES, actions)
    games = found.level("game")
    # Away broken in the second game, then seven holds, and home take the set 6-3.
    assert [g.ended for g in games[:3]] == ["held", "broken", "held"]
    assert found.measure == "points" and found.check() == []
    assert sum(g.actions for g in games) == len(actions) == found.game.actions
    assert games[1].side == "away" and games[1].won == "home" and games[1].home == 4
    state = reduce(TENNIS_RULES, actions)
    assert [(s.home, s.away) for s in found.level("set")] == list(state.periods)
    rates = found.rates()
    assert [s.closed for s in found.level("set")] == [True, False] and not games[-1].closed
    assert rates["away"]["broken"] == 1 and rates["home"]["rate"] == 1
    assert [p.side for p in found.level("point")[:8]] == ["home"] * 4 + ["away"] * 4
    broken = [*actions, Action(event, 10_000, "end", side="away", detail={"reason": "retired"})]
    assert units(TENNIS_RULES, broken).game.ended == "retired"


def test_a_tiebreak_is_one_game_and_both_serve_in_it():
    event = EventKey("tennis", "toy", "2027", "m")
    text = "SSSS;" * 12 + "S/SS/SS/SS/SS/SS/SS/R."
    found = units(TENNIS_RULES, tennis_points(text, event, first="home"))
    last = found.level("game")[-1]
    assert last.ended == "tiebreak" and len({p.side for p in last.children}) == 2
    assert found.check() == [] and found.level("set")[0].closed and not found.game.closed


WORDS = {
    "basketball": [
        ("attempt", "Jump Shot"), ("score", "Jump Shot"), ("play", "Defensive Rebound"),
        ("play", "Offensive Rebound"), ("turnover", "Traveling"), ("foul", "Personal Foul"),
        ("score", "Free Throw - 1 of 2"), ("attempt", "Free Throw - 2 of 2"), ("play", "Jumpball"),
        ("score", "Free Throw - Technical"), ("substitution", "Substitution"), ("stoppage", "Time"),
    ],
    "soccer": [
        ("play", "Pass"), ("play", "Duel"), ("attempt", "Shot"), ("score", "Shot"),
        ("foul", "Foul"), ("turnover", "Offside"), ("stoppage", "Interruption"),
    ],
    "american-football": [
        ("play", "run"), ("play", "punt"), ("play", "kickoff"), ("score", "pass"),
        ("score", "extra_point"), ("attempt", "field_goal"), ("foul", "no_play"),
        ("stoppage", "marker"),
    ],
}  # fmt: skip


def anything(rules, seed, per):
    """A game of plays in no sensible order: whatever a source might send, however wrong."""
    import random

    rng, key = random.Random(seed), rules.sport.key
    event = EventKey(key, "toy", "2027", "g")
    rows = []
    for period, length in enumerate(rules.sport.periods, 1):
        rows.append(("period_start", period, None, None, None))
        for clock in sorted((rng.uniform(0, length) for _ in range(per)), reverse=True):
            kind, type_ = rng.choice(WORDS[key])
            more, side = {}, rng.choice(("home", "away"))
            if kind == "score":
                more["points"] = 1 if key == "soccer" or "Free" in type_ else 2
            if key == "american-football":
                more["possession"] = rng.choice(("home", "away"))
                if rng.random() < 0.7:
                    more["down"] = 1
            rows.append((kind, period, round(clock), side, type_, more))
        rows.append(("period_end", period, 0, None, None))
    return plays(*rows, event=event)


@settings(max_examples=90, deadline=None)
@given(
    key=st.sampled_from(sorted(WORDS)),
    seed=st.integers(0, 10**6),
    per=st.integers(0, 25),
    cut=st.floats(0, 1),
)
def test_the_levels_add_up_whatever_is_sent_and_what_is_over_stays(key, seed, per, cut):
    rules = rules_for(key)
    actions = anything(rules, seed, per)
    whole = units(rules, actions)
    assert whole.check() == []
    assert whole.game.exposure == sum(rules.sport.periods)
    level = whole.levels[-1]
    # Seen part way through, every unit that was over but the last is as it would stay.
    at = NOON + timedelta(seconds=int(cut * (len(actions) - 1)))
    part = units(rules, actions, cutoff=at)
    assert part.check() == []
    early, late = part.level(level), whole.level(level)
    assert early[:-2] == late[: max(len(early) - 2, 0)]
    if not part.state.phase == "final" and part.state.phase == "live":
        assert not early[-1].closed and not part.game.closed


def test_a_correction_changes_the_score_and_the_units_together():
    from dataclasses import replace

    later = NOON + timedelta(hours=1)
    basket = QUARTER[16]
    fixed = replace(
        basket, kind="attempt", points=0, revision=2, available_at=later, basis="recorded"
    )
    gone = replace(QUARTER[8], revision=2, withdrawn=True, available_at=later)
    both = [*QUARTER, fixed, gone]
    before = units(BASKETBALL_RULES, both, cutoff=later - timedelta(seconds=1))
    assert before.to_dict() == units(BASKETBALL_RULES, QUARTER).to_dict()
    after = units(BASKETBALL_RULES, both)
    assert after.check() == [] and (after.state.home, after.state.away) == (4, 0)
    # Without the turnover nothing shows that away ever had the ball in between.
    assert [u.side for u in after.level("possession")] == ["home", "away"]
    with pytest.raises(ValueError, match="no actions"):
        units(BASKETBALL_RULES, [])


# Real archives. All of them with STATSEYE_FULL_ARCHIVE=1, a sample otherwise.


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_archived_nba_possessions_reconcile_and_match_the_leagues_count(monkeypatch):
    import duckdb

    from research.intermission.archive import summaries

    monkeypatch.chdir(ROOT)
    games = possessions = doubts = apart = 0
    off: Counter = Counter()
    with duckdb.connect(config={"threads": 1}) as db:
        league = {
            (day, team): (count, points)
            for year in (2026, 2027)
            for day, team, count, points in db.execute(
                "select g.game_date, t.nba_abbrev, g.poss, g.pts from read_parquet(?) g "
                "join read_parquet('.data/nba/team_seasons-2027.parquet') t using (team_id)",
                [f".data/nba/team_game_logs-{year}.parquet"],
            ).fetchall()
        }
    called = {"GS": "GSW", "NO": "NOP", "NY": "NYK", "SA": "SAS", "UTAH": "UTA", "WSH": "WAS"}
    for prefix in ("previous_", ""):
        for n, (event, _, body) in enumerate(summaries(prefix)):
            if n % 20 and not EVERY:
                continue
            key = EventKey("basketball", "nba", "x", event)
            found = units(BASKETBALL_RULES, espn_basketball(body, key))
            assert found.check() == [], event
            rates = found.rates()
            held = body["header"]["competitions"][0]
            # The day in New York, near enough for a game of any hour.
            day = (datetime.fromisoformat(held["date"]) - timedelta(hours=5)).date()
            for team in held["competitors"]:
                name, side = team["team"]["abbreviation"], team["homeAway"]
                count, points = league.get((day, called.get(name, name)), (None, None))
                if points == getattr(found.state, side):
                    off[rates[side]["opportunities"] - count] += 1
            apart = max(apart, abs(rates["home"]["opportunities"] - rates["away"]["opportunities"]))
            games += 1
            doubts += len(found.faults)
            possessions += len(found.level("possession"))
    assert games >= (1584 if EVERY else 75) and apart <= 4
    # Two counts of the same play, the league's made by its own scorers.
    compared = sum(off.values())
    assert compared >= (3150 if EVERY else 140)
    # The sample of 160 sides has five that are further off, the whole archive 32 of 3,161.
    near = 0.98 if EVERY else 0.95
    assert off[0] > 0.8 * compared and off[0] + off[1] + off[-1] > near * compared
    assert doubts < possessions / 1000
    if EVERY:
        assert (games, doubts) == (1584, 115)


@pytest.mark.skipif(not (ROOT / ".data" / "field" / "2025.parquet").exists(), reason="NFL plays")
def test_archived_nfl_drives_reconcile_and_match_the_sources_numbering(monkeypatch):
    import duckdb

    from research.field import data

    monkeypatch.chdir(ROOT)
    columns = ", ".join(f'"{name}"' for name in NFLVERSE)
    query = (
        f"select game_id, home_team, away_team, {columns} "
        "from read_parquet(?, file_row_number=true) order by file_row_number"
    )
    gaps: Counter = Counter()
    with duckdb.connect(config={"threads": 1}) as db:
        for year in data.YEARS if EVERY else (2025,):
            read = db.execute(query, [str(data.source(year))])
            names = [d[0] for d in read.description]
            by_game = defaultdict(list)
            for values in read.fetchall():
                by_game[values[0]].append(dict(zip(names, values, strict=True)))
            for key, rows in by_game.items():
                event = EventKey("american-football", "nfl", str(year), key)
                home, away = rows[0]["home_team"], rows[0]["away_team"]
                actions = nflverse(rows, event, home=home, away=away)
                found = units(FOOTBALL_RULES, actions)
                assert found.check() == [], key
                numbered = {a.groups["drive"] for a in actions if "drive" in a.groups}
                ran = sum(u.acted for u in found.level("drive"))
                gaps[ran - len(numbered)] += 1
    total = sum(gaps.values())
    assert total >= (4557 if EVERY else 280)
    # The source numbers a kick run back to the end of a half as a drive of its own.
    assert gaps[0] > 0.8 * total and gaps[0] + gaps[-1] > 0.98 * total


@pytest.mark.skipif(not SOCCER, reason="set STATSEYE_SOCCER_EVENTS to the public soccer data set")
def test_real_soccer_sequences_reconcile():
    formats = {c["wyId"]: c for c in json.loads((Path(SOCCER) / "competitions.json").read_text())}
    matches = shots = goals = 0
    for name in ("World_Cup", "European_Championship"):
        listed = json.loads((Path(SOCCER) / f"matches_{name}.json").read_text())
        events = defaultdict(list)
        for row in json.loads((Path(SOCCER) / f"events_{name}.json").read_text()):
            events[row["matchId"]].append(row)
        for match in listed:
            rules = wyscout_format(formats[match["competitionId"]], match)
            event = EventKey("soccer", "cup", "x", str(match["wyId"]))
            actions = wyscout_soccer(match, events[match["wyId"]], event, rules=rules)
            found = units(rules, actions)
            assert found.check() == [], event
            matches += 1
            timed = [a for a in actions if a.period != rules.mark]
            own = sum(bool(a.detail.get("own_goal")) for a in timed)
            tries = sum(a.kind in ("attempt", "score") for a in timed) - own
            rates = found.rates()
            shots += tries
            goals += found.state.home + found.state.away
            inside = [u for u in found.level("sequence")]
            assert sum(u.attempts for u in inside) >= tries, event
            assert sum(rates[s]["seconds"] for s in rates) <= found.game.exposure + 1e-6
    assert matches == 115 and shots > 2500 and goals > 250


@pytest.mark.skipif(not TENNIS, reason="set STATSEYE_TENNIS_POINTS to a point-by-point archive")
def test_real_service_games_reconcile():
    path = Path(TENNIS) / "pbp_matches_atp_main_archive.csv"
    read = held = broken = 0
    with path.open(encoding="utf-8", errors="replace", newline="") as file:
        for n, row in enumerate(csv.DictReader(file)):
            if n % 10 and not EVERY:
                continue
            rules = pointbypoint_format(row["tny_name"], row["tour"], row["draw"])
            event = EventKey("tennis", "atp", "x", str(n))
            try:
                actions = tennis_points(row["pbp"], event, first="home", rules=rules)
            except ValueError:
                continue
            if not actions:
                continue
            found = units(rules, actions)
            assert found.check() == [], n
            assert len(found.level("point")) == len(actions)
            read += 1
            ended = Counter(g.ended for g in found.level("game"))
            held, broken = held + ended["held"], broken + ended["broken"]
    assert read > 800 and 0.7 < held / (held + broken) < 0.85


def test_formats_other_than_the_registered_ones_are_followed_too():
    event = EventKey("tennis", "toy", "2027", "m")
    short = tennis(3, decider=10)
    text = "SSSS;" * 2
    found = units(short, tennis_points(text, event, first="away", rules=short))
    assert found.level("game")[0].side == "away" and found.check() == []
    cup = soccer()
    start = plays(("period_start", 1, None, None, None), ("play", 1, 2600, "home", "Pass"))
    assert units(cup, start).level("sequence")[0].side == "home"
