"""Rates, spreads, windows and comparisons of participants' games, and how sure they are."""

import os
import random
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import mean, stdev

import pytest
from test_engine_grammar import game

from statseye.engine.context import Line
from statseye.engine.future import EventKey
from statseye.engine.grammar import Action
from statseye.engine.panel import Panel, sides
from statseye.engine.past import _t
from statseye.engine.rules import BASKETBALL_RULES, TENNIS_RULES
from statseye.engine.translate import tennis_points
from statseye.engine.units import units

ROOT = Path(__file__).parents[1]
NOON = datetime(2026, 11, 1, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def line(who, team, game, seconds=600.0, *, day=0, started=None, **counts):
    return Line(
        participant=who, team=team, event=game, seconds=seconds, started=started,
        known_at=NOON + day * DAY, source="box", counts=counts,
    )  # fmt: skip


def small():
    return Panel.of(
        {
            "2026": [
                line("a", "X", "g1", pts=10, poss=20, started=True),
                line("a", "X", "g2", pts=0, poss=10, started=False),
                line("b", "Y", "g1", pts=9, poss=30, started=True),
                line("b", "Y", "g2", 0.0, pts=0, poss=0),
            ],
            "2027": [line("a", "X", "g1", pts=20, poss=20, started=True), line("b", "Y", "g9")],
        },
        starts={"g1": NOON, "g2": NOON + DAY},
    )


def test_a_rate_is_of_the_sums_and_says_what_it_lacks():
    panel = small()
    assert len(panel) == 5 and panel.idle == 1
    told = panel.rate("pts", per="poss", scale=100)
    # 39 points in 80 possessions. The game with no counts is in neither.
    assert told.value == pytest.approx(48.75) and (told.n, told.missing) == (4, 1)
    assert told.clusters == {"team": 2, "season": 2} and told.thin
    assert panel.rate("pts").value == pytest.approx(39 / 4)
    assert panel.rate("pts", per="seconds", scale=600).value == pytest.approx(39 / 4)
    nothing = panel.rate("rebounds")
    assert nothing.value is None and nothing.missing == 5 and nothing.why == "nothing to count"
    one = panel.where(participant="a").rate("pts", per="poss")
    assert one.value == 0.6 and one.low is None and one.why == "all of one team"
    assert "all of one team" in str(one) and "thin" in str(told)
    assert panel.to_dict() == {
        "kind": "description", "games": 5, "participants": 2, "seasons": ["2026", "2027"],
        "idle": 1, "late": 0, "cutoff": None,
    }  # fmt: skip


def test_with_every_game_its_own_cluster_a_mean_has_the_usual_interval():
    values = [3, 9, 4, 4, 8, 1]
    panel = Panel.of({"s": [line("p", "T", f"g{i}", pts=v) for i, v in enumerate(values)]})
    told = panel.rate("pts", by=("event",))
    half = _t(5, 0.95) * stdev(values) / 6**0.5
    # Two clusters leave one degree of freedom, however many games there are.
    few = Panel.of({"s": [line("p", "TU"[i % 2], f"g{i}", pts=v) for i, v in enumerate(values)]})
    wide = few.rate("pts", by=("team",))
    assert wide.high - wide.value == pytest.approx(_t(1, 0.95) * wide.error)
    assert told.low == pytest.approx(mean(values) - half)
    assert told.high == pytest.approx(mean(values) + half)


def test_the_variance_of_two_kinds_of_cluster_by_hand():
    # Two teams in each of two seasons, one game each. The mean is 4.
    rows = {("A", "1"): 1, ("B", "1"): 3, ("A", "2"): 5, ("B", "2"): 7}
    panel = Panel.of(
        {s: [line(t, t, "g", pts=v) for (t, z), v in rows.items() if z == s] for s in "12"}
    )
    # Pulls are -3/4, -1/4, 1/4, 3/4. Teams sum to -1/2 and 1/2, seasons to -1 and 1.
    assert panel.rate("pts", by=("team",)).error ** 2 == pytest.approx(2 * 0.5)
    assert panel.rate("pts", by=("season",)).error ** 2 == pytest.approx(2 * 2)
    overlap = 4 / 3 * (9 + 1 + 1 + 9) / 16
    both = panel.rate("pts", by=("team", "season"))
    # 1 + 4 - 5/3 is less than the seasons alone, whose 4 stands.
    assert 1 + 4 - overlap < 4 and both.error**2 == pytest.approx(4)
    # Where the clusters do not overlap so much, the sum less the overlap is used.
    rows = {("A", "1"): 0, ("B", "1"): 6, ("A", "2"): 6, ("B", "2"): 12}
    panel = Panel.of(
        {s: [line(t, t, "g", pts=v) for (t, z), v in rows.items() if z == s] for s in "12"}
    )
    # Pulls -6/4, 0, 0, 6/4: 2 x 2 x 9/4 for each, less 4/3 x 2 x 9/4.
    assert panel.rate("pts").error ** 2 == pytest.approx(9 + 9 - 6)


def test_an_interval_that_counts_teams_covers_where_one_that_counts_games_does_not():
    rng = random.Random(11)
    held = {("team",): 0, ("event",): 0}
    for _ in range(300):
        lines = []
        for t in range(12):
            shift = rng.gauss(0, 1)
            lines += [
                line(f"T{t}", f"T{t}", f"{t}-{i}", pts=5 + shift + rng.gauss(0, 1))
                for i in range(15)
            ]
        panel = Panel.of({"s": lines})
        for by in held:
            told = panel.rate("pts", by=by)
            held[by] += told.low <= 5 <= told.high
    assert 0.91 <= held["team",] / 300 <= 0.98 and held["event",] / 300 < 0.65


def test_cohorts_are_compared_with_what_they_share():
    panel = small()
    starters, others = (lambda e: e.started is True), (lambda e: e.started is False)
    told = panel.compare(starters, others, "pts", per="poss", scale=100)
    assert told.value == pytest.approx(100 * 39 / 70 - 0) and told.n == 4
    with pytest.raises(ValueError, match="both groups"):
        panel.compare(starters, lambda e: True, "pts")
    none = panel.compare(starters, lambda e: e.team == "Z", "pts")
    assert none.value is None and none.why == "the second group has nothing"
    rows = panel.table(lambda e: e.started, "pts", per="poss", by=("participant",))
    assert [(r["cohort"], r["n"]) for r in rows] == [(False, 1), (True, 3)]
    # What every team has in both groups cancels: only how the gap varies is left.
    lines = []
    for t, shift in enumerate([0, 10, 20, 30, 45]):
        lines += [
            line(f"T{t}", f"T{t}", "h", pts=shift + 3, home=1),
            line(f"T{t}", f"T{t}", "a", pts=shift + (t % 2), home=0),
        ]
    panel = Panel.of({"s": lines})
    home, away = (lambda e: e.counts["home"] == 1), (lambda e: e.counts["home"] == 0)
    gap = panel.compare(home, away, "pts", by=("team",))
    assert gap.value == pytest.approx(3 - 0.4)
    assert gap.error == pytest.approx(stdev([3 - t % 2 for t in range(5)]) / 5**0.5)
    assert gap.error < panel.rate("pts", by=("team",)).error / 10


def test_spreads_and_windows_by_hand():
    values = [4, 8, 6, 20, 2]
    games = [line("p", "T" if i < 3 else "U", f"g{i}", pts=v) for i, v in enumerate(values)]
    starts = {f"g{i}": NOON + i * DAY for i in range(5)}
    panel = Panel.of({"s": games[::-1]}, starts=starts)
    assert panel.quantiles("pts", [0, 0.25, 0.5, 0.9, 1]) == [2, 4, 6, pytest.approx(15.2), 20]
    assert panel.distribution("pts") == {2: 1, 4: 1, 6: 1, 8: 1, 20: 1}
    assert panel.distribution("pts", per="seconds", scale=300)[10] == 1
    assert [w.value for w in panel.rolling("pts", window=2)] == [None, 6, 7, 13, 11]
    ahead = panel.rolling("pts", window=2, before=True)
    assert [w.value for w in ahead] == [None, None, 6, 7, 13]
    assert [w.event for w in ahead] == [f"g{i}" for i in range(5)]
    # What a game itself held does not move the value before it.
    other = Panel.of({"s": [*games[:4], line("p", "U", "g4", pts=99)]}, starts=starts)
    assert other.rolling("pts", window=2, before=True) == ahead
    assert panel.quantiles("none", [0.5]) == [None]
    empty = Panel.of({"s": [line("p", "T", "g0", pts=4, poss=0), line("p", "T", "g1", pts=4)]})
    assert empty.quantiles("pts", [0.5], per="poss") == [None]
    for wrong, why in (
        (lambda: panel.quantiles("pts", [1.1]), "from 0 to 1"),
        (lambda: panel.rolling("pts", window=0), "whole number"),
        (lambda: small().rolling("pts", window=2), "one participant"),
        (lambda: Panel.of({"s": games}).rolling("pts", window=2), "no start time"),
        (lambda: Panel.of({"s": [games[0], games[0]]}), "two lines"),
        (lambda: panel.rate("pts", by=()), "what repeats"),
        (lambda: panel.rate("pts", by=("mood",)), "mood"),
    ):
        with pytest.raises(ValueError, match=why):
            wrong()
    gap = Panel.of({"s": [games[0], line("p", "T", "g1"), games[2]]}, starts=starts)
    assert [w.value for w in gap.rolling("pts", window=2)] == [None, None, None]


def test_what_arrived_late_is_left_out_and_counted():
    games = [line("p", "T", f"g{i}", day=i, pts=i) for i in range(5)]
    panel = Panel.of({"s": games}, cutoff=NOON + 2 * DAY)
    assert (len(panel), panel.late) == (3, 2) and panel.rate("pts").value == 1
    assert panel.where(lambda e: e.counts["pts"] > 0).late == 2


def test_each_side_of_a_game_by_its_opportunities():
    home = [("home", 2, 700), ("away", 3, 650), ("home", 2, 600)]
    whole = game([home, home[:2], home[:1], home[1:2]])
    teams = {"home": "H", "away": "A"}
    made = sides(units(BASKETBALL_RULES, whole), teams, known_at=NOON, source="plays")
    assert [x.participant for x in made] == ["H", "A"] and made[0].seconds == 2880
    assert made[0].counts["points"] == 8 and made[1].counts["points"] == 9
    panel = Panel.of({"s": made})
    each = panel.where(participant="A").rate("points", per="opportunities")
    assert each.value == 9 / made[1].counts["opportunities"]
    # A game whose play list leaves a gap has its points, and no count of possessions.
    told = replace(units(BASKETBALL_RULES, whole), faults=((1, "nobody says"),))
    doubt = sides(told, teams, known_at=NOON, source="plays")
    assert "opportunities" not in doubt[0].counts and doubt[0].counts["points"] == 8
    assert Panel.of({"s": doubt}).rate("points", per="opportunities").missing == 2
    with pytest.raises(ValueError, match="not over"):
        sides(units(BASKETBALL_RULES, whole[:-1]), teams, known_at=NOON, source="plays")
    wrong = replace(told, state=replace(told.state, home=99))
    with pytest.raises(ValueError, match="do not add up"):
        sides(wrong, teams, known_at=NOON, source="plays")


def test_a_tennis_match_has_service_games_and_no_time():
    event = EventKey("tennis", "toy", "2027", "m")
    actions = tennis_points("SSSS;RRRR;" + "SSSS;" * 6 + "SSSS." + "SSSS;SS", event, first="home")
    actions.append(Action(event, 10_000, "end", side="away", detail={"reason": "retired"}))
    made = sides(
        units(TENNIS_RULES, actions), {"home": "H", "away": "A"}, known_at=NOON, source="points"
    )
    assert made[0].seconds is None and made[1].counts["broken"] == 1
    panel = Panel.of({"s": made})
    assert len(panel) == 2 and panel.idle == 0
    assert panel.rate("held", per="opportunities").missing == 0
    assert panel.rate("held", per="seconds").why == "nothing to count"


NBA = Path(os.environ.get("STATSEYE_NBA_CACHE", ROOT / ".data" / "nba"))


@pytest.mark.skipif(not (NBA / "player_game_logs-2026.parquet").exists(), reason="NBA archive")
def test_real_games_add_up_to_the_leagues_own_season():
    from statseye.engine.season import nba

    panel = Panel.of({"2025": nba.player_lines(NBA, 2025), "2026": nba.player_lines(NBA, 2026)})
    assert len(panel) > 50_000
    # The archive holds preseason visitors and exhibition sides too.
    assert len({e.team for e in panel}) > 30
    panel = panel.where(lambda e: e.event.startswith("002"))
    told = panel.rate("pts", per="poss", scale=100)
    raw = [e for e in panel if {"pts", "poss"} <= e.counts.keys()]
    whole = sum(e.counts["pts"] for e in raw) / sum(e.counts["poss"] for e in raw)
    assert told.value == pytest.approx(100 * whole) and told.clusters["season"] == 2
    assert told.thin and told.low < told.value < told.high
    # Thirty teams are the repeats that matter. The games alone would claim far too much.
    teams = panel.rate("pts", per="poss", scale=100, by=("team",))
    games = panel.rate("pts", per="poss", scale=100, by=("event", "participant"))
    assert teams.clusters == {"team": 30} and games.error != teams.error
