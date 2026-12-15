"""Descriptive history from action sequences, with the same code for every sport."""

from collections import defaultdict
from pathlib import Path

import pytest

pytest.importorskip("numpy")
from hypothesis import given, settings
from hypothesis import strategies as st
from test_engine_grammar import BOWL, EVERY, GAME, GAPS, QUARTERS, SECOND, STEP, edit, game
from test_engine_grammar import histories as versions_of_a_game
from test_engine_state import GAP, Shop, cutoffs, facts, key, leagues, night, tables

from statseye.engine import (
    BASKETBALL,
    FOOTBALL,
    Engine,
    EventKey,
    History,
    Summary,
    Unsupported,
    total,
)
from statseye.engine.analytics import history, summarize
from statseye.engine.grammar import Illegal, current, reduce, scoreboard
from statseye.engine.rules import BASKETBALL_RULES, FOOTBALL_RULES
from statseye.engine.sports import Checkpoint

ROOT = Path(__file__).resolve().parents[1]
GRIDIRON = (
    [("home", 6, 800), ("home", 1, 800), ("away", 3, 200)],
    [("away", 6, 500), ("away", 2, 500)],
    [("home", 3, 100)],
    [("home", 3, 10)],
)
# Two minutes, one minute and thirty seconds before the end of basketball's regulation.
LATE = [2760.0, 2820.0, 2850.0]


def agreed(rules, held, told, times) -> int:
    """Check a summary against the scoreboard at each time. Returns how many were compared."""
    compared = 0
    for played in sorted(set(times)):
        try:
            seen = scoreboard(rules, held, Checkpoint(f"{played:g}s", played))
        except Illegal:
            continue
        if seen is not None:
            assert told.at(played) == (seen.state.home, seen.state.away), (told.event, played)
            compared += 1
    return compared


def test_one_basketball_game_is_summarized_from_its_actions():
    told = summarize(BASKETBALL_RULES, game())
    assert isinstance(told, Summary) and told.event == GAME
    # 2-0, 2-3, 3-3, 3-5, 6-5, 8-5, 8-7, 8-10, 10-10, 11-10.
    assert (told.final, told.regulation, told.winner) == ((11, 10), (11, 10), 1)
    assert told.periods == ((3, 3), (3, 2), (2, 2), (3, 3)) and not told.overtime
    assert told.scores == (6, 4)
    assert (told.lead_changes, told.ties) == (4, 2)
    assert told.largest_lead == (3, 2) and told.longest_run == (5, 5)
    assert told.comeback == 2
    # Ahead from 0:20 to 1:10, from 23:40 to 46:01 and for the last three seconds.
    assert told.led == (50.0 + 1341.0 + 3.0, 350.0 + 480.0 + 79.0, 20.0 + 520.0 + 37.0)
    assert sum(told.led) == BASKETBALL.regulation
    assert told.at(1440.0) == (6, 5) and told.at(720.0) == (3, 3) and told.at(2880.0) == (11, 10)
    assert told.at(100.0) == (2, 3) and told.at(0.0) == (0, 0)
    # A score timed exactly at a moment inside a period counts, as on the scoreboard.
    for mark, score in (("4Q 01:59", (8, 10)), ("4Q 02:00", (8, 7)), ("1Q 11:40", (2, 0))):
        moment = BASKETBALL.checkpoint(mark)
        seen = scoreboard(BASKETBALL_RULES, game(), moment).state
        assert told.at(moment.elapsed) == (seen.home, seen.away) == score, mark
    assert agreed(BASKETBALL_RULES, game(), told, [t for t, *_ in told.worm]) == 10
    # At a period boundary the next period's first instant does not: the period had ended.
    opening = game([[("home", 2, 700)], [("away", 3, 720), ("home", 1, 719)], [], [("home", 2, 5)]])
    told = summarize(BASKETBALL_RULES, opening)
    assert told.at(720.0) == (2, 0) and told.at(721.0) == (3, 3)
    assert agreed(BASKETBALL_RULES, opening, told, [720.0, 721.0, 2875.0, 2880.0]) == 4
    # A score logged with an earlier clock than the play before it is placed at that play.
    back = game([[("home", 2, 500), ("away", 3, 510)], [], [], []])
    told = summarize(BASKETBALL_RULES, back)
    assert [row[0] for row in told.worm] == [220.0, 220.0] and told.at(215.0) == (0, 0)
    assert told.led == (0.0, 2660.0, 220.0)
    assert agreed(BASKETBALL_RULES, back, told, [210.0, 215.0, 220.0, 720.0]) == 4
    assert summarize(BASKETBALL_RULES, game()).to_dict()["winner"] == 1
    assert "worm" not in summarize(BASKETBALL_RULES, game()).to_dict()


def test_the_same_code_summarizes_american_football():
    told = summarize(FOOTBALL_RULES, game(GRIDIRON, event=BOWL))
    # 6-0, 7-0, 7-3, 7-9, 7-11, 10-11, 13-11.
    assert (told.final, told.winner, told.scores) == ((13, 11), 1, (4, 3))
    assert (told.lead_changes, told.ties) == (2, 0)
    assert told.largest_lead == (7, 4) and told.longest_run == (7, 11)
    assert told.comeback == 4
    assert told.led == (1210.0, 2290.0, 100.0) and sum(told.led) == FOOTBALL.regulation
    assert told.at(FOOTBALL.checkpoint("halftime").elapsed) == (7, 11)
    plays = game(GRIDIRON, event=BOWL)
    assert agreed(FOOTBALL_RULES, plays, told, [t for t, *_ in told.worm] + list(told.spans)) == 9
    assert told.at(FOOTBALL.checkpoint("4Q 00:10").elapsed) == (13, 11)
    # A level game is a draw there, and nobody came back.
    level = summarize(
        FOOTBALL_RULES, game([[("home", 3, 500)], [], [], [("away", 3, 5)]], event=BOWL)
    )
    assert level.finished and (level.winner, level.comeback, level.ties) == (0, 0, 1)


def test_a_summary_follows_overtime_corrections_and_what_is_missing():
    level = (*QUARTERS[:3], QUARTERS[3][:2])
    extra = game((*level, [("home", 2, 100)]))
    told = summarize(BASKETBALL_RULES, extra)
    assert (told.final, told.regulation, told.overtime) == ((12, 10), (10, 10), True)
    # Overtime adds no regulation time. The game was level when regulation ended.
    assert sum(told.led) == BASKETBALL.regulation and told.at(2880.0) == (10, 10)
    assert told.ties == 2 and told.lead_changes == 4
    # A correction counts from its arrival.
    actions = game()
    late = actions[-1].available_at + GAP
    fixed = [*actions, edit(actions[2], points=2, revision=2, available_at=late)]
    assert summarize(BASKETBALL_RULES, fixed, cutoff=late - SECOND).final == (11, 10)
    assert summarize(BASKETBALL_RULES, fixed).final == (11, 9)
    assert summarize(BASKETBALL_RULES, fixed).ties == 1
    # An unfinished game has no winner, and a second tip-off is passed over.
    cut = summarize(BASKETBALL_RULES, actions[:14])
    assert not cut.finished and (cut.winner, cut.comeback, cut.regulation) == (0, 0, None)
    twice = [*actions[:3], edit(actions[0], sequence=35), *actions[3:]]
    assert summarize(BASKETBALL_RULES, twice).skipped == 1
    assert summarize(BASKETBALL_RULES, twice).final == (11, 10)
    # Without clocks the score is still told, and time in the lead is not.
    bare = [edit(a, clock=None) if a.kind == "score" else a for a in actions]
    assert summarize(BASKETBALL_RULES, bare).led is None
    assert summarize(BASKETBALL_RULES, bare).lead_changes == 4
    with pytest.raises(ValueError, match="no actions to summarize"):
        summarize(BASKETBALL_RULES, [])


def test_a_history_adds_up_its_finished_games():
    first, second, tonight, fixed, own = night()
    past = history(BASKETBALL_RULES, [first + [fixed], second, tonight + [own], tonight[:0]])
    assert isinstance(past, History) and len(past) == 3 and past.unfinished == ()
    totals = past.totals()
    assert (totals["games"], totals["home_wins"], totals["away_wins"]) == (3, 3, 0)
    assert totals["home_points"] == pytest.approx(34 / 3)
    assert totals["away_points"] == pytest.approx(29 / 3)
    assert totals["winner_trailed"] == 3 and totals["overtime"] == 0
    assert past.by_period()[0] == (3.0, pytest.approx(8 / 3))
    assert past.count("lead_changes") == {4: 3}
    # Two games stood 6-5 at halftime and one, corrected, 6-4.
    assert past.standing("halftime") == {
        1: {"games": 2, "home": 2, "away": 0, "level": 0, "home_wins": 2},
        2: {"games": 1, "home": 1, "away": 0, "level": 0, "home_wins": 1},
    }
    with pytest.raises(ValueError, match="needs a moment of play"):
        past.standing("pregame")
    assert [row["event"][-1] for row in past.table()] == ["a0", "a1", "g1"]
    assert past.to_dict()["totals"]["games"] == 3
    # Bounded at tonight's halftime: two games had ended and the third is left out.
    half = tonight[8].available_at
    then = history(BASKETBALL_RULES, {"a": first + [fixed], "b": second, "c": tonight}, until=half)
    assert len(then) == 2 and then.unfinished == (GAME,)
    assert then.totals()["home_points"] == 11.0
    with pytest.raises(ValueError, match="needs each action's time of arrival"):
        history(BASKETBALL_RULES, [[edit(a, available_at=None) for a in first]], until=half)
    assert history(FOOTBALL_RULES, [game(GRIDIRON, event=BOWL)]).totals()["home_points"] == 13
    assert history(BASKETBALL_RULES, []).totals()["home_points"] is None
    assert history(BASKETBALL_RULES, []).by_period() == []


def test_the_engine_reads_history_and_coverage_from_the_ledger():
    first, second, tonight, fixed, own = night()
    half, end = tonight[8].available_at, tonight[-1].available_at
    batch = [edit(a, available_at=end) for a in game(event=key("b1"))]
    with Shop() as shop:
        db = shop.ledger()
        db.append(facts(first, second, tonight, [fixed, own], batch))
        engine = shop.register(db, tables(), exclude=["a1"])
        past = engine.history("nba")
        assert [g.event.event_id for g in past.games] == ["a0", "b1", "g1"]
        by_hand = history(BASKETBALL_RULES, [first + [fixed], batch, tonight + [own]])
        assert past.games == by_hand.games
        assert past.until is not None
        then = engine.history("nba", until=half)
        assert [g.event.event_id for g in then.games] == ["a0"] and then.unfinished == (GAME,)
        assert then.games[0].final == (11, 10)
        cover = engine.coverage("nba")
        assert (cover.games, cover.finished, cover.excluded) == (4, 4, 1)
        assert (cover.first, cover.last) == (first[0].available_at, end)
        assert cover.bases == {"recorded": 78}
        # The batch game reached halftime only in hindsight. The first game had no table yet.
        assert cover.moments == {
            "halftime": {"reached": 3, "hindsight": 1, "forecast": 1, "graded": 1, "pending": 0},
            "end 3Q": {"reached": 3, "hindsight": 1, "forecast": 1, "graded": 1, "pending": 0},
        }
        assert "halftime: 3 reached, 1 hindsight, 1 forecast" in str(cover)
        early = engine.coverage("nba", until=half + STEP)
        assert (early.games, early.finished) == (3, 2)
        assert early.moments["halftime"] == {
            "reached": 2,
            "hindsight": 0,
            "forecast": 1,
            "graded": 0,
            "pending": 1,
        }
        assert early.moments["end 3Q"]["reached"] == 1
        assert early.to_dict()["moments"]["halftime"]["pending"] == 1
    plain = Engine()
    plain.register("nba", BASKETBALL, [tables()])
    with pytest.raises(Unsupported, match="registered without event rules"):
        plain.history("nba")
    bare = plain.coverage("nba")
    assert (bare.games, bare.finished, bare.moments) == (None, None, {})


@given(st.data())
@settings(max_examples=60, deadline=None)
def test_a_summary_agrees_with_the_scoreboard_and_ignores_what_came_later(data):
    actions = data.draw(versions_of_a_game())
    times = sorted({a.available_at for a in actions})
    cutoff = data.draw(st.sampled_from(times))
    told = summarize(BASKETBALL_RULES, actions, cutoff=cutoff)
    early = [a for a in actions if a.available_at <= cutoff]
    # Later arrivals change nothing, in one game or in a history of several.
    assert summarize(BASKETBALL_RULES, early) == told
    bounded, cut = (
        history(BASKETBALL_RULES, [actions], until=cutoff),
        history(BASKETBALL_RULES, [early]),
    )
    assert (bounded.games, bounded.unfinished) == (cut.games, cut.unfinished)
    assert sum(told.scores) == len(told.worm)
    assert told.final == tuple(sum(p[side] for p in told.periods) for side in (0, 1))
    assert told.comeback <= max(told.largest_lead)
    # The summary reads the game as the permissive reducer does.
    state = reduce(BASKETBALL_RULES, early, strict=False)
    assert (told.final, told.periods) == ((state.home, state.away), state.periods)
    assert (told.skipped, told.finished) == (state.skipped, state.phase == "final")
    # It gives the scoreboard's score at every period boundary and at every time a score
    # was timed, the end of regulation before overtime included.
    held = current(early)
    times = [played for played, *_ in told.worm] + list(told.spans)
    compared = agreed(BASKETBALL_RULES, held, told, times + [t + 0.5 for t in times])
    if told.finished:
        assert sum(told.led) == BASKETBALL.regulation
    if told.finished and not told.skipped:
        assert compared == len(set(times)) + len({t + 0.5 for t in times if t < 2880.0})
        end = scoreboard(BASKETBALL_RULES, held, "end 4Q").state
        assert told.regulation == (end.home, end.away) == told.at(2880.0)


@given(st.data())
@settings(max_examples=25, deadline=None)
def test_history_and_coverage_bounded_at_a_time_ignore_later_actions(data):
    games = data.draw(leagues())
    (cutoff,) = cutoffs(data.draw, games)
    stored = facts(*games)
    with Shop() as shop:
        full = shop.build(stored)
        cut = shop.build([f for f in stored if f.available_at <= cutoff])
        assert full.coverage("nba", until=cutoff) == cut.coverage("nba", until=cutoff)
        whole, early = full.history("nba", until=cutoff), cut.history("nba", until=cutoff)
        assert (whole.games, whole.unfinished) == (early.games, early.unfinished)
        # Each count is what the engine itself lists and grades.
        cover = full.coverage("nba", until=cutoff)
        for mark, row in cover.moments.items():
            assert row["forecast"] == len(full.events("nba", mark, until=cutoff))
            card = full.score("nba", [total], as_of=mark, until=cutoff)
            assert (row["graded"], row["pending"]) == (sum(card.outcomes.values()), card.pending)
        assert cover.finished == len(whole) and cover.games == len(whole) + len(whole.unfinished)


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays").is_dir(), reason="local NBA play archive"
)
def test_archived_nba_games_tell_the_story_their_line_scores_do(monkeypatch):
    from research.intermission.archive import summaries
    from statseye.engine.translate import espn_basketball

    monkeypatch.chdir(ROOT)
    games, official = {}, {}
    for prefix in ("previous_", ""):
        for n, (event, _, body) in enumerate(summaries(prefix)):
            if (n % 12 and not EVERY) or event in GAPS:
                continue
            sides = {t["homeAway"]: t for t in body["header"]["competitions"][0]["competitors"]}
            lines = [
                [int(float(v["displayValue"])) for v in sides[s]["linescores"]]
                for s in ("home", "away")
            ]
            official[event] = list(zip(*lines, strict=True))
            games[event] = espn_basketball(body, EventKey("basketball", "nba", "all", event))
    past = history(BASKETBALL_RULES, games)
    assert len(past) == len(games) >= (1579 if EVERY else 125) and not past.unfinished
    home_wins = overtime = 0
    for told in past.games:
        lines = official[told.event.event_id]
        assert told.periods == tuple(lines), told.event
        assert told.at(1440.0) == tuple(sum(p[s] for p in lines[:2]) for s in (0, 1)), told.event
        assert told.regulation == tuple(sum(p[s] for p in lines[:4]) for s in (0, 1)), told.event
        assert told.led is not None and sum(told.led) == pytest.approx(2880.0), told.event
        assert told.skipped == 0 and told.comeback <= max(told.largest_lead)
        times = LATE + [played for played, *_ in told.worm[::9]]
        assert agreed(BASKETBALL_RULES, games[told.event.event_id], told, times) >= len(LATE)
        home_wins += sum(p[0] for p in lines) > sum(p[1] for p in lines)
        overtime += len(lines) > 4
    totals = past.totals()
    assert (totals["home_wins"], totals["overtime"]) == (home_wins, overtime)
    assert totals["home_wins"] + totals["away_wins"] == len(past) and totals["draws"] == 0
    quarters = past.by_period()
    for n in range(4):
        assert quarters[n][0] == pytest.approx(
            sum(lines[n][0] for lines in official.values()) / len(official)
        )
    standing = past.standing("halftime")
    assert sum(row["games"] for row in standing.values()) == len(past)
    # The side ahead at halftime won more often than not, as a count of these games.
    ahead = sum(row["home_wins"] for lead, row in standing.items() if lead > 0)
    behind = sum(row["games"] - row["home_wins"] for lead, row in standing.items() if lead > 0)
    assert ahead > behind
    if EVERY:
        assert totals["overtime"] == 69
    # One question through the query layer, checked against the scoreboard and line scores.
    from statseye.engine.past import came_back, final_margin, lead, overtime_rate, win_rate

    told = past.where(lead("4Q 02:00").between(-5, -1)).describe(
        win_rate, final_margin, overtime_rate, came_back("4Q 02:00")
    )
    chosen = [
        official[event]
        for event, actions in games.items()
        if -5 <= scoreboard(BASKETBALL_RULES, actions, "4Q 02:00").state.lead <= -1
    ]
    margins = [sum(p[0] for p in lines) - sum(p[1] for p in lines) for lines in chosen]
    row = told.row()
    assert row.games == len(chosen) >= 10 and told.source["unknown"] == 0
    assert (row["win_rate"].held, row["win_rate"].n) == (sum(m > 0 for m in margins), len(chosen))
    assert row["final_margin"].value == pytest.approx(sum(margins) / len(margins))
    assert row["overtime_rate"].held == sum(len(lines) > 4 for lines in chosen)
    # The home side was behind in every one, so its wins are the comebacks.
    assert row["came_back(4Q 02:00)"].held == row["win_rate"].held
    assert row["win_rate"].low < row["win_rate"].value < row["win_rate"].high
    if EVERY:
        # With 200 games the interval lies below one half. With a twelfth of them it does not.
        assert (row.games, row["win_rate"].held, row["overtime_rate"].held) == (200, 63, 36)
        assert row["win_rate"].high < 0.5


@pytest.mark.skipif(not (ROOT / ".data" / "field" / "2025.parquet").exists(), reason="NFL plays")
def test_archived_nfl_games_tell_their_story_through_the_same_code(monkeypatch):
    import duckdb

    from research.field import data
    from statseye.engine.translate import NFLVERSE, nflverse

    monkeypatch.chdir(ROOT)
    schedule = data.schedule()
    columns = ", ".join(f'"{name}"' for name in NFLVERSE)
    query = (
        f"select game_id, home_team, away_team, {columns} "
        "from read_parquet(?, file_row_number=true) order by file_row_number"
    )
    games = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for year in data.YEARS if EVERY else (2016, 2025):
            found = db.execute(query, [str(data.source(year))])
            names = [d[0] for d in found.description]
            by_game = defaultdict(list)
            for values in found.fetchall():
                by_game[values[0]].append(dict(zip(names, values, strict=True)))
            for name, rows in by_game.items():
                if name in schedule:
                    games[name] = nflverse(
                        rows,
                        EventKey("american-football", "nfl", str(year), name),
                        home=rows[0]["home_team"],
                        away=rows[0]["away_team"],
                    )
    past = history(FOOTBALL_RULES, games)
    assert len(past) == len(games) >= (4557 if EVERY else 530) and not past.unfinished
    for told in past.games:
        row = schedule[told.event.event_id]
        assert told.final == (row["h"], row["a"]), told.event
        assert told.skipped == 0
        times = [m - 2880.0 + 3600.0 for m in LATE] + [played for played, *_ in told.worm[::2]]
        assert agreed(FOOTBALL_RULES, games[told.event.event_id], told, times) >= len(LATE)
    totals = past.totals()
    assert totals["draws"] == sum(g.final[0] == g.final[1] for g in past.games) >= 1
    assert totals["home_wins"] + totals["away_wins"] + totals["draws"] == len(past)
    assert len(past.by_period()) == 4
    standing = past.standing("halftime")
    assert sum(row["games"] for row in standing.values()) == len(past)
    assert 0 < totals["share_led_home"] < 1 and totals["lead_changes"] > 0
    # The same kind of question, grouped by season, checked against the schedule.
    from statseye.engine.past import largest_lead, lead, season, win_rate

    told = past.where(lead("halftime") >= 10).group_by(season).describe(win_rate, largest_lead)
    expected: dict[str, list[bool]] = {}
    for name, actions in games.items():
        if scoreboard(FOOTBALL_RULES, actions, "halftime").state.lead >= 10:
            row = schedule[name]
            expected.setdefault(actions[0].event.season, []).append(row["h"] > row["a"])
    assert [r.key for r in told.rows] == [(year,) for year in sorted(expected)]
    for row in told.rows:
        won = expected[row.key[0]]
        assert (row.games, row["win_rate"].held) == (len(won), sum(won))
        assert row["largest_lead"].value >= 10 and row["largest_lead"].n == len(won)
        assert row["win_rate"].value > 0.5
    print({k: round(v, 3) if isinstance(v, float) else v for k, v in totals.items()})
