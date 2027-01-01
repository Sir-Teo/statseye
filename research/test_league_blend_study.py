"""Checks for inventory, date cutoffs, paired scoring and grouped resampling."""

import numpy as np
import pytest

from research.adaptive.simulation import league
from research.entrants.sources import History
from research.league_blend import archive, draws
from research.league_blend.data import blocks
from research.league_blend.draws import compare as compare_draws
from research.league_blend.replay import COLUMNS, METHODS, compare, jobs
from research.league_blend.report import clusters, scores, selections
from research.league_blend.sports import evaluate, paired, regressions, report
from statseye.gui.history import replay


def test_gaps_and_era_changes_start_separate_histories():
    assert list(blocks([2001, 2002, 2003, 2005, 2006], 2)) == [[2001, 2002], [2003], [2005, 2006]]
    assert list(blocks([2001, 2002, 2005, 2006], 0)) == [[2001, 2002], [2005, 2006]]
    sets = []
    for mode, n in (("opening", 213), ("pairs", 112), ("continuous", 16)):
        inventory = jobs(mode)
        assert len(inventory) == n
        keys = [(k, y) for k, s, years in inventory for y in years]
        assert len(keys) == len(set(keys)) == 213
        assert max(y for k, y in keys if k == "nba_recent") == 2026
        sets.append(set(keys))
    assert sets[0] == sets[1] == sets[2]
    assert len(jobs("fresh")) == 192
    assert not {g[2][0] for g in jobs("simulation")} & {g[2][0] for g in jobs("fresh")}


def test_research_probabilities_are_the_same_as_the_three_user_facing_replays():
    rows, recent = league(1)
    meta, p = compare(rows, "other", recent=recent)
    for idx, options in enumerate([{}, dict(adaptive=True), dict(adaptive=True, sport="other")]):
        games = list(replay(rows, **options))
        assert len(meta) == len(games)
        np.testing.assert_array_equal(meta[:, 1], [g.prior for g in games])
        np.testing.assert_array_equal(meta[:, -1], [g.outcome for g in games])
        np.testing.assert_allclose(p[:, idx, :], [g.prediction for g in games], rtol=0, atol=1e-12)
    # A jump is a label for scoring, never an input to any forecast.
    no_label, q = compare(rows, "other")
    assert meta[:, COLUMNS.index("jump")].sum() > 0
    assert not no_label[:, COLUMNS.index("jump")].any()
    np.testing.assert_array_equal(p, q)


def test_opening_counts_whole_days_and_preserves_all_predictions_before_feedback():
    rows, _ = league(0)
    meta, p = compare(rows, "soccer", opening=True)
    assert min(meta[:, 1]) == 8 and max(meta[:, 1]) == 96
    assert len(meta) == 96
    assert sum(meta[:, 1] < 20) == 16
    edited = rows[:]
    edited[32] = edited[32] | dict(home_score="99")
    newer, q = compare(edited, "soccer", opening=True)
    # First date was training. Third and fourth scored dates cannot learn
    # any of the eight outcomes of the fifth calendar date.
    np.testing.assert_array_equal(p[meta[:, 1] <= 32], q[newer[:, 1] <= 32])
    assert not np.array_equal(p[meta[:, 1] > 32], q[newer[:, 1] > 32])
    assert p.shape[1] == len(METHODS)


def test_sport_evaluation_skips_development_and_keeps_the_two_histories_separate(capsys):
    rows, _ = league(1)
    seasons = {int(r["season"]) for r in rows}
    history = {year: [r for r in rows if int(r["season"]) == year] for year in seasons}
    cutoff = max(seasons)
    continuous = evaluate("other", history, cutoff, False, version="v45")
    current = evaluate("other", history, cutoff, False, version="v49")
    latest = evaluate("other", history, cutoff, False, version="v50")
    unchanged = evaluate("other", history, cutoff, False)
    np.testing.assert_array_equal(unchanged[:, 0], latest[:, 1])
    np.testing.assert_array_equal(unchanged[:, 1], latest[:, 1])
    np.testing.assert_array_equal(latest[:, 0], current[:, 1])
    np.testing.assert_array_equal(latest[:, 0, 2], latest[:, 1, 2])
    previous = evaluate("other", history, cutoff, False, version="v48")
    np.testing.assert_array_equal(previous[:, 0], previous[:, 1])
    np.testing.assert_array_equal(current[:, 0], previous[:, 1])
    np.testing.assert_array_equal(current[:, 0], continuous[:, 1])
    assert np.any(current[:, 0, 0] != current[:, 1, 0])
    restart = evaluate("other", history, cutoff, True, version="v45")
    assert len(continuous) == len(history[cutoff]) > len(restart)
    np.testing.assert_array_equal(
        restart, evaluate("other", {cutoff: history[cutoff]}, cutoff, True, version="v45")
    )
    v44 = evaluate("other", history, cutoff, True, version="v44")
    np.testing.assert_array_equal(v44[:, 0], v44[:, 1])
    np.testing.assert_array_equal(v44[:, 1], restart[:, 0])
    assert np.any(restart[:, 0, 1] != restart[:, 1, 1])
    np.testing.assert_array_equal(restart[:, 0, 2], restart[:, 1, 2])
    # The v3 candidate stayed unchanged through v9 for Other.
    prior = evaluate("other", history, cutoff, True, version="v3")
    draws = evaluate("other", history, cutoff, True, version="v10")
    np.testing.assert_array_equal(prior[:, 1], draws[:, 0])
    mixture = evaluate("other", history, cutoff, True, version="v11")
    np.testing.assert_array_equal(draws[:, 1], mixture[:, 0])
    spacing = evaluate("other", history, cutoff, True, version="v12")
    np.testing.assert_array_equal(mixture[:, 1], spacing[:, 0])
    width = evaluate("other", history, cutoff, True, version="v13")
    np.testing.assert_array_equal(spacing[:, 1], width[:, 0])
    assert np.any(width[:, 0] != width[:, 1])
    np.testing.assert_array_equal(width[:, 1], restart[:, 0])
    assert not np.array_equal(prior[:, 0], prior[:, 1])
    report({"league": [restart, continuous], "second": [restart]})
    assert str(2 * len(restart) + len(continuous)) in capsys.readouterr().out


@pytest.mark.parametrize("sport", ["baseball", "ice-hockey", "tennis"])
def test_previous_candidate_is_the_current_control_on_identical_games(sport):
    games = [
        dict(
            date=f"2025-01-{i:02}",
            season="2025",
            neutral="1",
            home=home,
            away=away,
            home_score=1,
            away_score=0,
        )
        for i, (home, away) in enumerate([("A", "C"), ("D", "B"), ("A", "B")], start=1)
    ]
    current = evaluate(sport, {2025: games}, 2025, False, version="v4")
    previous = evaluate(sport, {2025: games}, 2025, False, version="v3")
    np.testing.assert_array_equal(previous[:, 1], current[:, 0])
    assert current[0, 0, 0] != current[0, 1, 0]


def test_soccer_replay_preserves_v4_and_learns_only_from_earlier_draws():
    rows, _ = league(1)
    first = int(rows[0]["season"])
    games = [r for r in rows if int(r["season"]) == first]
    games = [r | dict(home_score="1", away_score="0") for r in games]
    seasons = {first: games}
    p, y = paired("soccer", seasons, first, True, version="v5")
    np.testing.assert_array_equal(p[:, 0], p[:, 1])
    games[8] = games[8] | dict(away_score="1")
    q, outcomes = paired("soccer", seasons, first, True, version="v5")
    np.testing.assert_array_equal(p[:8], q[:8])
    assert (y == 0).all() and (outcomes[:8] == 1).sum() == 1
    assert q[8, 0, 1] != q[8, 1, 1]
    old, _ = paired("soccer", seasons, first, True, version="v4")
    np.testing.assert_array_equal(old[:, 1], q[:, 0])
    _, _, _, metrics = compare_draws(("primary", "test", seasons, first, True))
    np.testing.assert_array_equal(metrics[:, :, :3], scores(q, outcomes))
    np.testing.assert_array_equal(metrics[:, :, 3], (q[:, :, 1] - (outcomes == 1)[:, None]) ** 2)


def test_soccer_balance_keeps_the_prior_version_and_waits_for_an_earlier_draw():
    from research.league_blend import balance

    rows, _ = league(1)
    first = int(rows[0]["season"])
    games = [r | dict(home_score="1", away_score="0") for r in rows if int(r["season"]) == first]
    seasons = {first: games}
    p, _ = paired("soccer", seasons, first, True, version="v14")
    np.testing.assert_array_equal(p[:, 0], p[:, 1])
    games[8] = games[8] | dict(away_score="1")
    q, y = paired("soccer", seasons, first, True, version="v14")
    old, _ = paired("soccer", seasons, first, True, version="v13")
    np.testing.assert_array_equal(old[:, 1], q[:, 0])
    np.testing.assert_array_equal(p[:8], q[:8])
    delta = q[8:, 1, 1] - q[8:, 0, 1]
    assert 0 < abs(delta).max() <= 0.025
    _, _, _, metrics, changed = balance.compare(("primary", "test", seasons, first, True))
    np.testing.assert_array_equal(metrics[:, :, :3], scores(q, y))
    np.testing.assert_array_equal(metrics[:, :, 3], (q[:, :, 1] - (y == 1)[:, None]) ** 2)
    assert changed == (q[:, 0].argmax(1) != q[:, 1].argmax(1)).sum()


def test_soccer_home_draw_prior_respects_dates_neutral_sites_and_v14_control():
    from research.league_blend import draw_edge

    rows, _ = league(1)
    first = int(rows[0]["season"])
    games = [
        r | dict(home_score="1", away_score="0", neutral="0")
        for r in rows
        if int(r["season"]) == first
    ]
    games[8] = games[8] | dict(away_score="1")
    for i in range(16, 24):
        games[i] = games[i] | dict(neutral="1")
    job = ("primary", "test", {first: games}, first, True)
    _, _, _, v, prior, _ = draw_edge.compare(job)
    p, y = paired("soccer", job[2], first, True, version="v14")
    np.testing.assert_array_equal(v[:, 0, :3], scores(p, y)[:, 1])
    np.testing.assert_array_equal(v[:16, 0], v[:16, 1])
    assert np.all(prior[:8] == 8) and np.all(prior[8:16] == 16)
    assert np.all(v[16:24, 1, 3] > v[16:24, 0, 3])
    games[8] = games[8] | dict(away_score="0")
    _, _, _, without, _, _ = draw_edge.compare(job)
    np.testing.assert_array_equal(without[:, 0], without[:, 1])


def test_short_soccer_check_keeps_the_opening_window_separate():
    from research.league_blend import draw_edge

    prior = np.array([2, 19, 20, 99, 100])
    v = np.tile([[[0.3, 1.1, 0.55, 0.19], [0.29, 1.0, 0.56, 0.18]]], (5, 1, 1))
    data = [
        ("development", reset, "test", v.copy(), prior, np.zeros(5, int)) for reset in (True, False)
    ]
    data[0][3][:4, 1, 3] = 0.191
    rows, issues = draw_edge.summarize(data, development=True)
    assert issues == [("2-99", "restart", "draw_brier")]
    assert [r[3] for r in rows if r[:2] == ["earlier", "restart"]] == ["2", "2", "4", "1"]
    with pytest.raises(ValueError, match="Repeated division"):
        draw_edge.summarize(data + data, development=True)


def test_soccer_decision_checks_all_histories_and_does_not_trade_draw_error_for_picks(monkeypatch):
    sample = np.array([[[0.3, 1.1, 0.55, 0.19], [0.29, 1.0, 0.56, 0.18]]])
    results = {
        (group, restart): {key: sample.copy() for key in keys}
        for group, keys in [("primary", draws.PRIMARY), ("transfer", ("I1", "B1"))]
        for restart in (True, False)
    }
    monkeypatch.setattr(draws, "EXPECTED", dict.fromkeys(results, (2, 2)))
    draws.check(results)
    with pytest.raises(ValueError, match="both histories"):
        draws.check({})
    transfer = results["transfer", False]
    transfer["I1"][0, 1, 3] = 0.21
    with pytest.raises(ValueError, match="draw Brier"):
        draws.check(results)
    transfer["en.1"] = transfer.pop("I1")
    with pytest.raises(ValueError, match="division split"):
        draws.check(results)
    transfer.pop("en.1")
    with pytest.raises(ValueError, match="coverage"):
        draws.check(results)


def test_independent_selections_separate_debuts_from_other_sparse_opponents():
    meta = np.array(
        [[2024, 20, low, high, 0, 0, 0, 0] for low, high in [(0, 5), (4, 8), (5, 5), (0, 4)]]
    )
    groups = dict(selections("continuous", meta, np.repeat("nba", 4)))
    assert groups["all"].sum() == 4 and groups["20-99"].sum() == 4
    for i, name in enumerate(["debut", "limited", "established", "both_new"]):
        assert np.flatnonzero(groups[name]).tolist() == [i]


def test_benchmark_checks_candidate_coverage_losses_and_pick_tradeoffs(capsys):
    reference = dict(
        history="restart",
        sport="tennis",
        games="2",
        half_brier="0.25",
        log_loss="0.7",
        correct="0.6",
    )
    # Pool the two tours, and compare only the second model against the snapshot.
    games = np.array([[[0.3, 0.8, 0.7], [0.25000001, 0.69, 0.5]]])
    results = {True: {"tennis": [games, games]}}
    assert not list(regressions(results, [reference]))
    assert "top picks" in capsys.readouterr().out
    wrong = reference | dict(half_brier="0.249", log_loss="0.68")
    errors = list(regressions(results, [wrong]))
    assert len(errors) == 2 and "half_brier" in errors[0] and "log_loss" in errors[1]
    assert "coverage" in next(regressions(results, [reference | dict(games="3")]))
    assert "coverage" in next(regressions({}, [reference]))
    assert "Unexpected" in next(regressions(results, []))
    games[0, 1, 0] = np.nan
    assert "missing" in next(regressions(results, [reference]))


def test_loss_floor_and_credit_for_ties():
    p = np.array([[[0.5, 0, 0.5], [0, 1, 0], [0.6, 0.2, 0.2]]])
    brier, loss, credit = scores(p, np.array([0]))[0].T
    assert list(brier) == pytest.approx([0.25, 1, 0.12])
    assert list(loss) == pytest.approx(-np.log([0.5, 1e-9, 0.6]))
    assert list(credit) == [0.5, 0, 1]


def test_interval_uses_whole_leagues_and_gives_no_precision_for_one_league():
    values = np.zeros((3, 3, 3))
    values[:, 2, 0] = [0.1, 0.3, 0.8]
    result = next(clusters(values, ["nba", "nba", "mlb"], samples=1000))
    assert result["clusters"] == 2
    assert result["average_delta"] == pytest.approx(0.4)
    assert result["low95"] == pytest.approx(0.2)
    assert result["high95"] == pytest.approx(0.8)
    one = next(clusters(values, ["one"] * 3))
    assert one["high95"] == one["low95"] == ""


def test_football_replay_checks_coverage_and_both_college_histories(monkeypatch):
    from research.league_blend import football

    expected = {key: (1, 0.2, 0.6, 0.7) for key in football.EXPECTED}
    monkeypatch.setattr(football, "EXPECTED", expected)
    games = np.array([[[0.2, 0.6, 0.7]] * 2 + [[0.21, 0.61, 0.7], [0.2, 0.6, 0.7]]])
    results = {key: {2025: games.copy()} for key in expected}
    football.check(results)
    with pytest.raises(ValueError, match="missing competition"):
        football.check({})
    sample = results["College", False]
    sample[2025][0, 2, 1] = 0.59
    with pytest.raises(ValueError, match="loss did not improve"):
        football.check(results)
    sample[2026] = games
    with pytest.raises(ValueError, match="coverage"):
        football.check(results)


def test_college_schedule_uses_local_game_dates_final_scores_and_archive_pins(
    tmp_path, monkeypatch
):
    import json

    from research.league_blend import football

    monkeypatch.setattr(football, "DIR", tmp_path)
    monkeypatch.setattr(football, "YEARS", [2026])
    pins = tmp_path / "pins.json"
    monkeypatch.setattr(football, "PINS", pins)
    path = tmp_path / "calendar_2026.parquet"
    with football.duckdb.connect() as db:
        db.execute(
            """
            COPY (SELECT * FROM (VALUES
                (1,2026,'2026-12-10T01:00:00Z',true,10,20,7,0,'STATUS_FINAL'),
                (2,2026,'2026-12-09T20:00:00Z',false,30,40,0,3,'STATUS_FINAL'),
                (3,2026,'2026-12-09T21:00:00Z',false,50,60,0,0,'STATUS_CANCELED'),
                (4,2026,'2026-12-11T00:00:00Z',false,70,80,6,0,'STATUS_FINAL')
            ) t(game_id,season,game_date,neutral_site,home_id,away_id,home_score,away_score,status))
            TO ? (FORMAT PARQUET)
        """,
            [str(path)],
        )
    pins.write_text(json.dumps({"files": {path.name: football.checksum(path)}}))
    rows = football.college(2026)[2026]
    assert len(rows) == 2
    assert {row["date"] for row in rows} == {"2026-12-09"}
    assert {(r["home"], r["neutral"]) for r in rows} == {("10", "1"), ("30", "0")}
    path.write_bytes(b"replacement")
    with pytest.raises(ValueError, match="calendar changed"):
        football.college(2026)


def test_tennis_opponents_are_paired_with_v5_and_never_leak_same_date_results():
    rows = [
        dict(
            date=f"2026-01-{i:02}",
            season="2026",
            neutral="1",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
        )
        for i, h, a in [
            (1, "C", "D"),
            (2, "A", "C"),
            (2, "B", "D"),
            (3, "A", "B"),
            (3, "B", "C"),
            (4, "B", "D"),
        ]
    ]
    old, _ = paired("tennis", {2026: rows}, 2026, True, version="v5")
    now, _ = paired("tennis", {2026: rows}, 2026, True, version="v6")
    np.testing.assert_array_equal(old[:, 1], now[:, 0])
    assert now[0, 1, 0] > now[0, 0, 0]
    rows[3] = rows[3] | dict(away_score=2)
    edited, _ = paired("tennis", {2026: rows}, 2026, True, version="v6")
    np.testing.assert_array_equal(now[:2], edited[:2])
    assert not np.array_equal(now[2], edited[2])


def test_delayed_tennis_replay_withholds_every_date_until_the_specified_gap():
    from research.league_blend.opponents import forecasts

    rows = [
        dict(
            date=f"2026-01-{i:02}",
            season="2026",
            neutral="1",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
        )
        for i, h, a in [
            (1, "A", "B"),
            (1, "C", "D"),
            (2, "A", "C"),
            (3, "A", "B"),
            (4, "A", "C"),
            (5, "A", "C"),
        ]
    ]
    days = {2026: rows}
    normal = list(forecasts(days, 2026, 1))
    old, _ = paired("tennis", days, 2026, True, version="v6")
    np.testing.assert_allclose(np.array([row[1:3] for row in normal]), old, atol=1e-14, rtol=0)
    delayed = list(forecasts(days, 2026, 3))
    assert len(delayed) == 2 and len(normal) == 4
    assert delayed[0][0] == normal[2][0]
    rows[2]["away_score"] = 2
    changed = list(forecasts(days, 2026, 3))
    assert changed[0] == delayed[0]
    assert changed[1][1:3] != delayed[1][1:3]


def test_archive_restarts_and_continuous_warmup_on_overlapping_seasons():
    rows, _ = league(1)
    history = History("test", "division", "soccer", rows, {2021, 2022})
    restart, continuous = [archive.compare((history, r)) for r in (True, False)]
    groups = archive.aggregate([restart, continuous])
    # The omitted season supplies training only in the continuous history.
    assert restart[-1].shape == (2 * 112, 4, 3)
    assert continuous[-1].shape == (2 * 120, 4, 3)
    assert list(restart[-2][:, 0]).count(8) == 16
    assert continuous[-2][0, 0] == 120
    for label, n in (("2-19", 32), ("20-99", 160), ("100+", 32), ("both new", 64)):
        assert len(groups[label][0][1]) == n
    assert groups["continuous soccer"][0][0] == "division"
    assert "swing" not in groups  # 15 games per season, no eligible prior window
    malformed = list(rows)
    malformed[0] = rows[0] | {"season": "2021"}
    with pytest.raises(ValueError, match="Mixed seasons"):
        archive.compare((history._replace(rows=malformed), False))


def test_archive_snapshot_checks_the_full_sample_and_all_metrics():
    reference = dict(
        sample="restart", model="Blend", games="3", half_brier="0.2", log_loss="0.6", correct="0.5"
    )
    summary = {("restart", "Blend"): (3, 0.2, 0.6, 0.5)}
    archive.check(summary, [reference])
    for rows in (
        [],
        [reference, reference],
        [reference | {"correct": "0.4"}],
        [reference | {"games": "2"}],
    ):
        with pytest.raises(ValueError):
            archive.check(summary, rows)


def test_basketball_pairs_against_v6_and_does_not_learn_from_the_current_date():
    rows, _ = league(3)
    seasons = {2020: rows[:48]}
    previous, _ = paired("basketball", seasons, 2020, True, version="v6")
    current, _ = paired("basketball", seasons, 2020, True, version="v7")
    np.testing.assert_array_equal(previous[:, 1], current[:, 0])
    np.testing.assert_array_equal(current[:, 1, 1], current[:, 0, 1])
    assert not np.array_equal(current[:, 0], current[:, 1])
    rows[8] = rows[8] | dict(home_score="200", away_score="0")
    edited, _ = paired("basketball", {2020: rows[:48]}, 2020, True, version="v7")
    np.testing.assert_array_equal(current[:8], edited[:8])
    assert not np.array_equal(current[8:], edited[8:])


def test_basketball_workload_preserves_v15_and_withholds_the_entire_current_date():
    rows = [
        dict(
            date=f"2020-01-{day:02}", season="2020", home=h, away=a, home_score=margin, away_score=0
        )
        for day, h, a, margin in [
            (1, "A", "C", 1),
            (2, "B", "D", 7),
            (3, "A", "B", 9),
            (3, "C", "D", 3),
            (4, "A", "B", 2),
        ]
    ]
    seasons = {2020: rows}
    old, _ = paired("basketball", seasons, 2020, True, version="v15")
    p, _ = paired("basketball", seasons, 2020, True, version="v16")
    np.testing.assert_array_equal(p[:, 0], old[:, 1])
    assert (p[:2, 1, 0] < p[:2, 0, 0]).all()
    rows[2]["home_score"] = 30
    later, _ = paired("basketball", seasons, 2020, True, version="v16")
    np.testing.assert_array_equal(p[:2], later[:2])
    assert not np.array_equal(p[2], later[2])


def test_record_intervals_resample_whole_seasons_for_both_models():
    from research.league_blend.records import season_check

    # The first season has two games and the second has one. The extremes
    # of the paired bootstrap should be the two season averages.
    values = np.zeros((3, 2, 3))
    values[:, 0] = [0.25, 0.7, 0.5]
    values[:, 1] = [[0, 0.4, 1], [0.4, 0.9, 0], [0.35, 0.7, 0]]
    wins, bounds = season_check(values, [2024, 2024, 2025])
    np.testing.assert_array_equal(wins, [1, 1])
    np.testing.assert_allclose(bounds, [[-0.05, -0.05, -0.5], [0.1, 0, 0]], atol=1e-14)


def test_hockey_trials_share_one_cutoff_and_wait_for_the_first_tie():
    from functools import partial

    from research.league_blend import hockey
    from research.league_blend.sports import paired_models

    rows, _ = league(0)
    rows = [r | dict(home_score="1", away_score="0") for r in rows[:88]]
    rows[72]["away_score"] = "1"
    flags = []
    p, _, _ = paired_models(
        "ice-hockey",
        {2020: rows},
        2020,
        True,
        hockey.Baseline,
        partial(hockey.Trial, flags=flags),
        draw_change=True,
    )
    # Date 10 has the first draw. All eight fixtures on that date still
    # apply the automatic rule for 72 previous decisive results.
    assert flags == [True] * 72 + [False] * 8
    np.testing.assert_array_equal(p[:56, 0], p[:56, 1])
    for start, count in [(56, 64), (64, 72)]:
        old, revised = p[start : start + 8, :, 1].T
        np.testing.assert_allclose(revised, old * (0.1 + 0.9 * 0.5 ** ((count - 60) / 10)))
        assert np.all(revised > 0)
    assert np.any(p[72:, 1, 1] != p[72:, 0, 1])
    np.testing.assert_allclose(p[:, 0, 0] * p[:, 1, 2], p[:, 0, 2] * p[:, 1, 0])


def test_previous_season_trial_leaves_restarts_and_draw_mass_unchanged():
    from research.league_blend import carry
    from research.league_blend.sports import paired_models

    rows, _ = league(2)
    seasons = {year: [r for r in rows if int(r["season"]) == year] for year in (2020, 2021, 2022)}

    def forecast(restart):
        return paired_models("soccer", seasons, 2020, restart, carry.Baseline, carry.Trial)

    fresh, _, _ = forecast(True)
    np.testing.assert_array_equal(fresh[:, 0], fresh[:, 1])
    p, _, years = forecast(False)
    np.testing.assert_array_equal(p[years == 2020, 0], p[years == 2020, 1])
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    assert np.any(p[years == 2021, 0, 0] != p[years == 2021, 1, 0])
    # Editing the first match of the next season must not change any
    # forecast on that calendar date, even at the handover.
    seasons[2021][0] = seasons[2021][0] | dict(home_score="80")
    changed, _, _ = forecast(False)
    np.testing.assert_array_equal(p[years == 2021][:8], changed[years == 2021][:8])
    assert np.any(p[years == 2021][8:] != changed[years == 2021][8:])


def test_tennis_confidence_is_paired_against_v7_with_the_same_day_cutoff():
    from research.league_blend.opponents import paired_forecasts

    rows, _ = league(3)
    seasons = {2020: [r | dict(neutral="1", home_score="1", away_score="0") for r in rows[:80]]}
    previous, _ = paired("tennis", seasons, 2020, True, version="v7")
    current, _ = paired("tennis", seasons, 2020, True, version="v8")
    np.testing.assert_array_equal(previous[:, 1], current[:, 0])
    np.testing.assert_array_equal(current[:, 0].argmax(1), current[:, 1].argmax(1))
    assert np.any(current[:, 0] != current[:, 1])
    delayed = list(paired_forecasts(seasons, 2020, 1, version="v8"))
    np.testing.assert_array_equal([row[1:3] for row in delayed], current)
    seasons[2020][24]["away_score"] = "2"
    edited, _ = paired("tennis", seasons, 2020, True, version="v8")
    np.testing.assert_array_equal(current[:24], edited[:24])
    assert not np.array_equal(current[24:], edited[24:])
    with pytest.raises(ValueError, match="current date"):
        list(paired_forecasts(seasons, 2020, 0, version="v8"))


def test_opening_margin_preserves_the_v8_control_and_stops_at_twenty_games():
    rows, _ = league(3)
    seasons = {2020: rows[:176]}
    previous, _ = paired("american-football", seasons, 2020, True, version="v8")
    current, _ = paired("american-football", seasons, 2020, True, version="v9")
    np.testing.assert_array_equal(previous[:, 1], current[:, 0])
    np.testing.assert_array_equal(current[:, 0, 1], current[:, 1, 1])
    # Eight games per date. The first date supplies history and is never scored.
    assert len(current) == 21 * 8
    assert np.any(current[: 19 * 8, 0] != current[: 19 * 8, 1])
    np.testing.assert_array_equal(current[19 * 8 :, 0], current[19 * 8 :, 1])
    seasons[2020][8] = seasons[2020][8] | dict(home_score="99")
    edited, _ = paired("american-football", seasons, 2020, True, version="v9")
    np.testing.assert_array_equal(current[:8], edited[:8])
    assert np.any(current[8:] != edited[8:])


@pytest.mark.parametrize(
    "key,sport", [("nfl", "american-football"), ("mlb", "baseball"), ("nhl", "ice-hockey")]
)
def test_short_record_trials_exclude_inactive_games_and_keep_the_registered_cutoffs(
    monkeypatch, key, sport
):
    from research.league_blend import openings

    rows, _ = league(3)
    seasons = {2020: rows[:176]}
    monkeypatch.setattr(openings, "inputs", lambda *args: (sport, seasons))
    history = ("main", key, (2020, 2020, 2020))
    _, meta, values = openings.compare((*history, "restart"))
    _, paired_meta, paired_values = openings.compare((*history, "pairs"))
    assert meta[:, 1].min() == 8
    assert meta[:, 3].any()
    assert not meta[meta[:, 2] >= 20, 3].any()
    np.testing.assert_array_equal(paired_meta, meta[meta[:, 1] >= 20])
    np.testing.assert_array_equal(paired_values, values[meta[:, 1] >= 20])
    if key == "nfl":
        np.testing.assert_array_equal(values, evaluate(sport, seasons, 2020, True, version="v9"))
    else:
        current = evaluate(sport, seasons, 2020, True, version="v9")
        np.testing.assert_array_equal(current[:, 0], current[:, 1])
        np.testing.assert_array_equal(current[:, 0], values[:, 0])


def test_unknown_sport_pairs_with_v9_and_excludes_simulation_labels_and_same_day_results():
    from research.league_blend.unknown import replay as compare_other

    rows, recent = league(1)
    seasons = {2020: rows}
    meta, p = compare_other(seasons, 2020, False, minimum=20, recent=recent)
    unlabeled, q = compare_other(seasons, 2020, False, minimum=20)
    assert not unlabeled[:, 2].any() and meta[:, 2].any()
    np.testing.assert_array_equal(p, q)
    assert len(meta) == 336 and meta[:, 0].min() == 24
    old, _ = paired("other", seasons, 2020, False, version="v9")
    np.testing.assert_array_equal(old[16:, 1], p[:, 0])
    assert np.any(p[:, 0, 1] != p[:, 1, 1])
    np.testing.assert_allclose(p[:, 0, 0] * p[:, 1, 2], p[:, 0, 2] * p[:, 1, 0], atol=1e-14)
    seasons[2020][24] = rows[24] | dict(home_score="90")
    _, edited = compare_other(seasons, 2020, False, minimum=20)
    np.testing.assert_array_equal(p[:8], edited[:8])
    assert np.any(p[8:] != edited[8:])


def test_generic_draw_check_requires_both_histories_and_simulation_banks():
    from research.league_blend.unknown import EXPECTED, HISTORIES, SEEDS, check

    def means(brier):
        return np.array([[brier, 0.70, 0.55, 0.11], [brier - 0.001, 0.69, 0.55, 0.10]])

    results = {k: (n, 8, means(b)) for k, (n, b) in HISTORIES.items()}
    results.update({k: (EXPECTED[k], len(s), means(0.27)) for k, s in SEEDS.items()})
    check(results)
    with pytest.raises(ValueError, match="Missing comparison"):
        check({k: v for k, v in results.items() if k != "fresh"})
    for mode, metric in [("validation", 0), ("fresh", 1), ("restart", 2), ("continuous", 3)]:
        n, groups, values = results[mode]
        failed = values.copy()
        failed[1, metric] = 0.0 if metric == 2 else failed[0, metric]
        with pytest.raises(ValueError, match=mode):
            check(results | {mode: (n, groups, failed)})


@pytest.mark.parametrize("draws", ["allowed", "never"])
def test_explicit_draw_rules_for_other_still_match_v9(draws):
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import league_days

    rows, _ = league(2)
    days = {}
    for row in rows[:96]:
        if draws == "never" and row["home_score"] == row["away_score"]:
            row["home_score"] = str(int(row["away_score"]) + 1)
        days.setdefault(row["date"], []).append(row)
    old, new = (model(sport="other", draws=draws) for model in VERSIONS["v10"])
    for day in league_days(days):
        if old.prior:
            for g in day.games:
                assert old.components(g.contest) == new.components(g.contest)
        old.learn_day(day.games)
        new.learn_day(day.games)


def test_shift_candidates_share_v10_and_cannot_use_the_jump_label_or_todays_scores():
    from research.league_blend import shifts

    rows, recent = league(1)
    history = {2020: rows}
    meta, p = shifts.replay(history, 2020, False, minimum=20, recent=recent)
    unlabeled, q = shifts.replay(history, 2020, False, minimum=20)
    assert meta[:, 1].any() and not unlabeled[:, 1].any()
    np.testing.assert_array_equal(p, q)
    previous, _ = paired("other", history, 2020, False, version="v10")
    np.testing.assert_array_equal(p[:, 0], previous[16:, 1])
    np.testing.assert_array_equal(p[:, 1, 1], p[:, 0, 1])
    np.testing.assert_array_equal(p[:, 2, 1], p[:, 0, 1])
    odds = np.log(p[:, :, 0] / p[:, :, 2])
    delta = odds[:, 1:] - odds[:, :1]
    assert abs(delta).max() <= 0.25 + 1e-12
    assert (delta[:, 0] * delta[:, 1] >= -1e-14).all()
    assert (abs(delta[:, 1]) + 1e-12 >= abs(delta[:, 0])).all()
    assert (abs(delta[:, 1]) > abs(delta[:, 0]) + 1e-6).any()
    np.testing.assert_allclose(p[:8, 1], p[:8, 2], rtol=0, atol=1e-12)
    rows[24] = rows[24] | dict(home_score="92")
    _, changed = shifts.replay(history, 2020, False, minimum=20)
    np.testing.assert_array_equal(changed[:8], p[:8])
    assert np.any(changed[8:] != p[8:])


def test_shift_candidates_skip_a_debut_and_keep_the_same_conditional_odds_under_draw_rules():
    from research.league_blend.shifts import candidates
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import league_days

    rows, _ = league(0)
    days = {}
    for r in rows[:88]:
        days.setdefault(r["date"], []).append(r | dict(home_score="3", away_score="0"))
    trained = list(league_days(days))
    new = rows[88] | dict(home="Newcomer")
    debut = next(league_days({new["date"]: [new]})).games[0].contest
    result = []
    for mode in ("auto", "allowed", "never"):
        fit, new = (model(sport="other", draws=mode) for model in VERSIONS["v11"])
        for day in trained[:-1]:
            fit.learn_day(day.games)
            new.learn_day(day.games)
        p, fixed, extra = candidates(fit, debut)
        assert p == fixed == extra == new.forecast(debut)
        game = trained[-1].games[0].contest
        forecasts = candidates(fit, game)
        np.testing.assert_allclose(new.forecast(game), forecasts[1], rtol=0, atol=1e-12)
        assert new.forecast(game).draw == forecasts[0].draw
        result.append([p.home / p.away for p in forecasts])
    np.testing.assert_allclose(result, [result[0]] * 3)


def test_agreement_weight_is_symmetric_and_bounded_and_requires_matching_favorites():
    from research.league_blend.stability import weight

    for q, a, expected in [(0.5, -0.2, 0.1), (0, 1, 0.1), (0.025, 1, 0.2), (0.05, 2, 0.3)]:
        assert weight(q, a) == pytest.approx(expected)
        assert weight(-a, -q) == pytest.approx(expected)


def test_agreement_trial_uses_the_same_v11_history_and_never_sees_shift_labels():
    from research.league_blend import stability

    rows, recent = league(1)
    history = {0: rows}
    meta, p = stability.replay(history, 0, False, minimum=20, recent=recent)
    unlabeled, q = stability.replay(history, 0, False, minimum=20)
    assert meta[:, 0].any() and not unlabeled[:, 0].any()
    np.testing.assert_array_equal(p, q)
    before, _ = paired("other", history, 0, False, version="v11")
    np.testing.assert_array_equal(p[:, 0], before[16:, 1])
    np.testing.assert_array_equal(p[:, 1, 1], p[:, 0, 1])
    assert np.any(p[:, 0] != p[:, 1])
    debut = rows[24] | dict(home="Newcomer")
    _, pair = stability.replay({0: rows[:24] + [debut]}, 0, False, minimum=20)
    np.testing.assert_array_equal(pair[0, 0], pair[0, 1])
    rows[24] = rows[24] | dict(home_score="92")
    _, changed = stability.replay(history, 0, False, minimum=20)
    np.testing.assert_array_equal(changed[:8], p[:8])
    assert np.any(changed[8:] != p[8:])


def test_agreement_decision_requires_both_losses_and_checks_picks_by_sample():
    from research.league_blend.stability import SAMPLES, passes

    assert not set(SAMPLES["new"]) & set().union(*(v for k, v in SAMPLES.items() if k != "new"))
    assert not passes((0, -1, 1))
    assert not passes((-1, 0, 1))
    assert not passes((-1, -1, -1), history=True)
    assert passes((-1, -1, 0), history=True)
    assert not passes((-1, -1, 0), stable=True)
    assert passes((-1, -1, 1), stable=True)
    assert passes((-1, -1, -1))


def test_paired_scores_require_both_losses_and_reproduce_coverage(tmp_path):
    import csv

    from research.league_blend.paired import Comparison

    table = Comparison()
    pair = np.array([[[0.4, 0.8, 0.5], [0.3, 0.8, 1.0]]])
    assert not table.add("example", True, pair)
    assert table.rows[-1][-1] == "0.5"
    pair[0, 1, 1] -= 0.1
    assert table.add("example", False, pair)
    source = tmp_path / "example.py"
    with source.with_suffix(".csv").open("w", newline="") as f:
        csv.writer(f).writerows(table.rows)
    table.check(source)
    table.rows.pop()
    with pytest.raises(ValueError, match="Coverage"):
        table.check(source)
    pair[0, 0, 0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        table.add("example", False, pair)


def test_basketball_trial_uses_only_last_ten_and_keeps_debut_draw_and_controls():
    from math import log

    from research.league_blend.form import Baseline, Trial
    from statseye import any_sport

    def game(day, win=True, away="B"):
        row = dict(home="A", away=away, home_score=3 if win else 1, away_score=2)
        return any_sport.day_game(f"2020-01-{day:02}", row, 0)

    history = [game(i, i > 2) for i in range(1, 13)]
    old, new = (cls(sport="basketball", draws="allowed") for cls in (Baseline, Trial))
    for result in history:
        old.learn_day([result])
        new.learn_day([result])
    debut = game(13, away="C").contest
    assert new.components(debut) == old.components(debut)
    next_game = game(13).contest
    q, a, p = old.components(next_game)
    quick, adaptive, trial = new.components(next_game)
    assert (quick, adaptive, trial.draw) == (q, a, p.draw)
    z = log(p.home / p.away)
    assert log(trial.home / trial.away) == pytest.approx(z + 0.10 * (20 / 15 - 0.2 * (z - 0.4)))
    assert new.forecast(next_game) == trial


def test_college_trial_revisits_opponents_and_resets_venues_only_on_learning():
    from dataclasses import replace

    from research.league_blend.venues import CollegeRatings, Trial
    from statseye import any_sport

    def played(day, home, away, neutral=""):
        row = dict(home=home, away=away, home_score=2, away_score=1, neutral=neutral)
        return any_sport.day_game(f"2020-01-{day:02}", row, 0)

    old, new = CollegeRatings(), Trial()
    for model in (old, new):
        model.learn_day([played(1, "A", "C", "1")], 1)
        model.learn_day([played(2, "C", "D")], 1)

    def shift(game):
        prior = old.odds(game, 1, (1, 0))
        trial = new.odds(game, 1, (1, 0))
        assert prior[:2] == trial[:2]
        return trial.schedule - prior.schedule

    upcoming = played(3, "A", "B").contest
    # A played C once on neutral ground. C has since hosted D.
    assert shift(upcoming) == pytest.approx(0.6 / 2 + 1 / 5 / 4)
    assert shift(replace(upcoming, season="next")) == pytest.approx(1 / 5 / 4)
    assert shift(upcoming) == pytest.approx(0.6 / 2 + 1 / 5 / 4)
    assert set(new.met) == {"A", "C", "D"}


def test_margin_draw_trial_freezes_v11_and_withholds_the_entire_current_date():
    from research.league_blend.unknown import replay as compare_other

    rows, recent = league(1)
    history = {0: rows}
    meta, p = compare_other(history, 0, False, recent=recent, version="v12")
    before, _ = paired("other", history, 0, False, version="v11")
    np.testing.assert_array_equal(before[:, 1], p[:, 0])
    assert np.any(p[:, 0, 1] != p[:, 1, 1])
    np.testing.assert_allclose(p[:, 0, 0] * p[:, 1, 2], p[:, 0, 2] * p[:, 1, 0], atol=1e-14)
    unlabeled, q = compare_other(history, 0, False, version="v12")
    assert meta[:, 2].any() and not unlabeled[:, 2].any()
    np.testing.assert_array_equal(p, q)
    rows[8] = rows[8] | dict(home_score="101", away_score="0")
    _, edited = compare_other(history, 0, False, version="v12")
    np.testing.assert_array_equal(p[:8], edited[:8])
    assert np.any(p[8:] != edited[8:])


@pytest.mark.parametrize("draws", ["never", "allowed"])
@pytest.mark.parametrize("version", ["v12", "v13"])
def test_draw_revisions_keep_explicit_other_modes_unchanged(draws, version):
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import league_days

    old, new = (cls(sport="other", draws=draws) for cls in VERSIONS[version])
    rows, _ = league(1)
    days = {}
    for row in rows[:96]:
        if draws == "never" and row["home_score"] == row["away_score"]:
            row = row | dict(home_score=str(int(row["away_score"]) + 1))
        days.setdefault(row["date"], []).append(row)
    for day in league_days(days):
        if old.prior:
            for g in day.games:
                assert old.components(g.contest) == new.components(g.contest)
        old.learn_day(day.games)
        new.learn_day(day.games)


def test_draw_spacing_requires_all_leagues_draw_scores_and_top_picks(monkeypatch):
    from research.league_blend import unknown

    # Keep the actual 336-game simulation requirement with one seed per range.
    seeds = {name: [bank.start] for name, bank in unknown.SPACING_SEEDS.items()}
    monkeypatch.setattr(unknown, "SPACING_SEEDS", seeds)
    versions = []
    monkeypatch.setattr(unknown, "check_control", lambda *args, version: versions.append(version))
    values = np.tile([[0.2, 0.7, 0.5, 0.1], [0.19, 0.69, 0.5, 0.09]], (336, 1, 1))
    samples = {k: [(bank[0], np.zeros(336), values.copy())] for k, bank in seeds.items()}
    samples.update({k: [("soccer", np.zeros(336), values.copy())] for k in unknown.HISTORIES})
    unknown.check_spacing(samples)
    assert versions == ["v11", "v11"]
    with pytest.raises(ValueError, match="Missing"):
        unknown.check_spacing({k: v for k, v in samples.items() if k != "additional"})
    bad = samples["fresh"] * 2
    with pytest.raises(ValueError, match="league coverage"):
        unknown.check_spacing(samples | {"fresh": bad})
    for key, metric in [("additional", 0), ("validation", 1), ("restart", 2), ("continuous", 3)]:
        label, meta, data = samples[key][0]
        failed = data.copy()
        failed[:, 1, metric] = 0 if metric == 2 else failed[:, 0, metric]
        with pytest.raises(ValueError, match=key):
            unknown.check_spacing(samples | {key: [(label, meta, failed)]})


def test_width_comparison_holds_back_same_day_results_and_simulated_labels():
    from research.league_blend import width

    rows, recent = league(1)
    history = {0: rows}
    meta, p = width.replay(history, 0, False, minimum=20, recent=recent)
    unmarked, q = width.replay(history, 0, False, minimum=20)
    assert set(meta[:, 1]) == set(range(6)) and not unmarked[:, 1].any()
    np.testing.assert_array_equal(p, q)
    previous, _ = paired("other", history, 0, False, version="v12")
    np.testing.assert_array_equal(p[:, 0], previous[16:, 1])
    assert meta[:, 2].any()
    draw = p[:, :, 1]
    np.testing.assert_allclose(draw[:, 1], draw[:, 2] + draw[:, 3] - draw[:, 0], atol=1e-14)
    assert np.all(draw[:, 3] <= draw[:, 0])
    assert np.all(draw[:, 3] >= 0.95 * draw[:, 0] - 1e-14)
    assert np.any(draw[:, 2] != draw[:, 0])
    rows[24] = rows[24] | dict(home_score="98", away_score="0")
    _, changed = width.replay(history, 0, False, minimum=20)
    np.testing.assert_array_equal(p[:8], changed[:8])
    assert (p[8:] != changed[8:]).any()


def test_width_comparison_waits_for_a_draw_and_skips_first_draw():
    from research.league_blend.width import replay as compare_width

    rows, _ = league(0)
    games = [row | dict(home_score="2", away_score="0") for row in rows[:40]]
    games[24]["away_score"] = "2"
    meta, p = compare_width({0: games}, 0, False, minimum=20)
    assert meta[:8, -1].tolist().count(1) == 1
    for i in range(1, 4):
        np.testing.assert_array_equal(p[:8, 0], p[:8, i])
    assert np.all(p[:8, 0, 1] > 0)
    assert (p[8:, 0, 1] != p[8:, 1, 1]).any()


def test_width_comparison_decisions_separate_picks_and_draws_from_probability_losses():
    from research.league_blend.width import passes

    assert passes((-1, -1, 0, -1), True)
    assert not passes((-1, -1, -1, -1), True)
    assert not passes((-1, -1, 1, 0), True)
    assert passes((-1, -1, -1, 1), False)
    for history in (False, True):
        assert not passes((0, -1, 1, -1), history)
        assert not passes((-1, 0, 1, -1), history)


def test_width_comparison_requires_both_stable_and_shifted_improvements(monkeypatch):
    from research.league_blend import width

    monkeypatch.setitem(width.BANKS, "new", range(2))
    stable = np.tile([20, 0, 0, 0], (336, 1))
    shifted = stable.copy()
    shifted[:5, 1] = np.arange(1, 6)
    shifted[:5, 2] = 1
    scores = np.full((336, 4, 4), 0.25)
    scores[:, 1, :2] = 0.20
    draw = np.full((336, 2), 0.1)
    groups = [(0, stable, scores.copy(), draw), (1, shifted, scores.copy(), draw)]
    assert width.report("new", groups)
    with pytest.raises(ValueError, match="coverage"):
        width.report("new", groups[1:])
    # The aggregate still improves when either of the required subgroups fails.
    groups[1][2][:5, 1, 0] = 0.26
    assert not width.report("new", groups)
    groups[1][2][:5, 1, 0] = 0.20
    groups[0][2][:, 1, 1] = 0.26
    assert not width.report("new", groups)


def test_margin_gap_trial_reproduces_v13_and_hides_future_dates_and_shift_labels():
    from research.league_blend import gap, width

    rows, recent = league(1)
    args = dict(minimum=20, trial=gap.candidates)
    meta, p = width.replay({0: rows}, 0, False, recent=recent, **args)
    unmarked, q = width.replay({0: rows}, 0, False, **args)
    assert meta[:, 1].any() and not unmarked[:, 1].any()
    np.testing.assert_array_equal(p, q)
    previous, _ = paired("other", {0: rows}, 0, False, version="v13")
    np.testing.assert_array_equal(p[:, 0], previous[16:, 1])
    draw = p[:, :, 1]
    np.testing.assert_allclose(draw[:, 1], draw[:, 2] + draw[:, 3] - draw[:, 0], atol=1e-14)
    assert (draw[:, 2] > draw[:, 0]).any() and (draw[:, 2] < draw[:, 0]).any()
    assert (draw[:, 3] < draw[:, 0]).any() and (draw[:, 3] <= draw[:, 0]).all()
    np.testing.assert_allclose(
        p[:, :, 0] / (1 - draw), np.repeat((p[:, 0, 0] / (1 - draw[:, 0]))[:, None], 4, axis=1)
    )
    rows[24] = rows[24] | dict(home_score="99", away_score="0")
    _, edited = width.replay({0: rows}, 0, False, **args)
    np.testing.assert_array_equal(p[:8], edited[:8])
    assert (p[8:] != edited[8:]).any()


def test_margin_gap_opening_stops_on_complete_dates_and_waits_for_a_tie():
    from research.league_blend import gap, width

    rows, _ = league(0)
    games = [row | dict(home_score="1", away_score="0") for row in rows]
    games[24]["away_score"] = "1"
    meta, p = width.replay({0: games}, 0, False, opening=True, trial=gap.candidates)
    assert len(p) == 96 and meta[-1, 0] == 96
    for i in range(1, 4):
        np.testing.assert_array_equal(p[:24, 0], p[:24, i])
    assert (p[24:, 0] != p[24:, 1]).any()


def test_margin_gap_requires_both_histories_the_continuous_archive_and_all_seed_sets():
    from research.league_blend import gap

    checked = dict.fromkeys([*gap.BANKS, *gap.ARCHIVE, *gap.HISTORIES, "pooled"], True)
    for key in ("opening", "pairs", "development"):
        checked[key] = False
    assert gap.failed_comparisons(checked) == []
    for key, required in checked.items():
        if required:
            assert gap.failed_comparisons(checked | {key: False}) == [key]
        with pytest.raises(ValueError, match="Missing comparison"):
            gap.failed_comparisons({k: v for k, v in checked.items() if k != key})
    seeds = [s for bank in gap.BANKS.values() for s in bank]
    assert len(seeds) == len(set(seeds))


def test_margin_gap_archive_rejects_missing_coverage_and_regressions(monkeypatch):
    from research.league_blend import gap

    monkeypatch.setitem(gap.ARCHIVE, "full", 13)
    groups = [
        (i, np.array([[100, 0, 0, 0]]), np.full((1, 4, 4), 0.5), np.zeros((1, 2)))
        for i in range(13)
    ]
    assert gap.archive_report("full", groups)
    with pytest.raises(ValueError, match="coverage"):
        gap.archive_report("full", groups[1:])
    with pytest.raises(ValueError, match="coverage"):
        gap.archive_report("full", [groups[1], *groups[1:]])
    for metric, worse in enumerate((0.51, 0.51, 0.49)):
        groups[0][2][0, 1, metric] = worse
        assert not gap.archive_report("full", groups)
        groups[0][2][0, 1, metric] = 0.5


def test_decisive_replay_pins_v13_with_fixed_draws_and_no_same_date_or_shift_input():
    from research.league_blend import decisive

    rows, recent = league(1)
    history = {0: rows}
    meta, forecasts = decisive.replay(history, 0, False, minimum=20, recent=recent)
    unmarked, same = decisive.replay(history, 0, False, minimum=20)
    assert meta[:, 1].any() and not unmarked[:, 1].any()
    np.testing.assert_array_equal(same, forecasts)
    v13, _ = paired("other", history, 0, False, version="v13")
    np.testing.assert_array_equal(v13[16:, 1], forecasts[:, 0])
    assert forecasts.shape == (336, 4, 3)
    assert (forecasts[:, :, 1] == forecasts[:, :1, 1]).all()
    odds = np.log(forecasts[:, :, 0] / forecasts[:, :, 2])
    delta = odds[:, 1:] - odds[:, :1]
    assert (abs(delta) > 1e-6).any(axis=0).all()
    assert (abs(delta) <= 0.25 + 1e-12).all()
    rows[24] = rows[24] | dict(home_score="999", away_score="0")
    _, edited = decisive.replay(history, 0, False, minimum=20)
    np.testing.assert_array_equal(edited[:8], forecasts[:8])
    assert (edited[8:] != forecasts[8:]).any()


def test_decisive_adjustment_skips_debuts_and_opening_replay_stops_on_whole_dates():
    from research.league_blend import decisive

    rows, _ = league(0)
    for i in range(24, 32):
        rows[i] = rows[i] | dict(home=f"New arrival {i}")
    meta, p = decisive.replay({0: rows}, 0, False, minimum=20, opening=True)
    assert len(meta) == 80 and meta[-1, 0] == 96
    assert (p[:8] == p[:8, :1]).all()
    assert np.any(p[8:, 0] != p[8:, 1])


def test_decisive_brier_breakdown_and_tied_favorites():
    from research.league_blend.decisive import diagnostics

    meta = np.column_stack((np.full((3, 3), 20), np.arange(3)))
    p = np.array(
        [
            [[0.4, 0.2, 0.4], [0.5, 0.2, 0.3]],
            [[0.5, 0.2, 0.3], [0.4, 0.2, 0.4]],
            [[0.3, 0.2, 0.5], [0.2, 0.2, 0.6]],
        ]
    )
    changed, movement, direction = diagnostics(meta, p)[:, -3:].T
    assert changed.tolist() == [1, 1, 0]
    np.testing.assert_allclose(movement, 0.01)
    v = scores(p, np.arange(3))
    np.testing.assert_allclose(v[:, 1, 0] - v[:, 0, 0], movement + direction)


def test_decisive_rule_requires_all_histories_and_independent_leagues():
    from research.league_blend import decisive

    assert decisive.REQUIRED == {
        "restart",
        "continuous",
        "full",
        "pooled",
        "4800",
        "6000",
        "7200",
        "8400",
        "9600",
        "11000",
    }
    seeds = [seed for group in decisive.BANKS.values() for seed in group]
    assert len(set(seeds)) == len(seeds)
    assert decisive.passes((-1, -1, 0), True)
    assert not decisive.passes((-1, -1, -1), True)
    assert decisive.passes((-1, -1, -1), False)
    for historical in (True, False):
        assert not decisive.passes((0, -1, 1), historical)
        assert not decisive.passes((-1, 0, 1), historical)


def test_decisive_report_checks_subgroups_when_overall_scores_improve(monkeypatch):
    from research.league_blend import decisive

    monkeypatch.setitem(decisive.BANKS, "11000", range(2))

    def group(seed, worse):
        meta = np.tile([24, 0, 1, 0], (336, 1))
        if seed:
            meta[:10, 1] = 1
        p = np.tile([[0.5, 0.2, 0.3], [0.6, 0.2, 0.2]], (336, 1, 1))
        p[worse, 1] = [0.49, 0.2, 0.31]
        return seed, decisive.diagnostics(meta, p), scores(p, meta[:, -1])

    groups = [group(0, []), group(1, [])]
    assert decisive.report("11000", groups, [])
    for bad in ([group(0, slice(None)), groups[1]], [groups[0], group(1, slice(10))]):
        v = np.concatenate([g[2] for g in bad])
        assert (v[:, 1, :2].mean(0) < v[:, 0, :2].mean(0)).all()
        assert not decisive.report("11000", bad, [])
    with pytest.raises(ValueError, match="Unexpected simulated leagues"):
        decisive.report("11000", groups[:1], [])
    groups[0][1][0, -1] += 1
    with pytest.raises(ValueError, match="breakdown"):
        decisive.report("11000", groups, [])


def test_pick_changes_include_tied_favorites_and_offsetting_swaps():
    from research.league_blend.paired import Comparison, changed_picks
    from research.league_blend.visitors import report

    p = np.array(
        [
            [[0.3, 0.2, 0.5], [0.5, 0.2, 0.3]],
            [[0.3, 0.2, 0.5], [0.5, 0.2, 0.3]],
            [[0.4, 0.2, 0.4], [0.5, 0.2, 0.3]],
            [[0.5, 0.2, 0.3], [0.6, 0.2, 0.2]],
        ]
    )
    assert changed_picks(p).tolist() == [True, True, True, False]
    meta = np.array([[2026, 0, 1, 0], [2026, 0, 1, 2]])
    np.testing.assert_array_equal(scores(p[:2], meta[:, -1])[:, :, 2].sum(0), [1, 1])
    with pytest.raises(ValueError, match="pick changes"):
        report(Comparison(), False, meta, p[:2], check=True)


def test_short_simulation_stops_at_the_first_date_after_100_earlier_results():
    from research.league_blend import short

    seed = short.SEEDS.start
    mode, key, meta, values = short.evaluate(("simulation", seed, None))
    assert (mode, key) == ("simulation", seed)
    np.testing.assert_array_equal(meta[:, 0], np.repeat(np.arange(8, 100, 8), 8))
    assert not meta[:, 1].any()
    assert values.shape == (96, 2, 3)
    assert np.any(values[:, 0, 0] != values[:, 1, 0])


def test_short_transfer_requires_pooled_gains_in_both_losses_and_no_lost_picks():
    from research.league_blend import short
    from research.league_blend.paired import Comparison

    meta = np.array([[4, 0], [28, 0]])
    scores = np.array([[[0.2, 0.6, 1], [0.21, 0.61, 1]], [[0.2, 0.6, 1], [0.16, 0.5, 1]]])

    def passes(v):
        return short.report("transfer", [("a", meta, v), ("b", meta, v)], Comparison())

    assert passes(scores)
    for metric in range(3):
        changed = scores.copy()
        changed[1, 1, metric] = 0 if metric == 2 else scores[1, 0, metric]
        assert not passes(changed)


def test_visitor_bonus_depends_on_venue_and_earlier_appearance_counts():
    from dataclasses import replace

    from research.league_blend.visitors import Trial, bonus
    from statseye.any_sport import day_game

    game = day_game("2024-09-01", dict(home="A", away="B", home_score=3, away_score=0), 0).contest
    assert bonus(game, (0, 0)) == 0.4
    assert bonus(replace(game, neutral=True), (12, 0)) == 0
    for away, amount in enumerate((0.3, 0.2, 0.1, 0), start=1):
        assert bonus(game, (away + 7, away)) == 0
        assert bonus(game, (away + 8, away)) == amount
    assert Trial().odds(game, 1, (12, 0)).schedule == 2


def test_visitor_replay_withholds_today_and_only_carries_earlier_seasons_when_requested():
    from research.league_blend.visitors import replay

    def game(date, home, away, neutral=""):
        return dict(date=date, home=home, away=away, neutral=neutral, home_score=21, away_score=7)

    earlier = [game("2023-09-01", "A", "B"), game("2023-09-01", "C", "D")]
    start = [game("2024-09-01", "A", "C"), game("2024-09-01", "D", "E")]
    today = [game("2024-09-08", "A", "B"), game("2024-09-08", "D", "F", "1")]
    seasons = {2023: earlier, 2024: start + today}
    meta, p = replay(seasons, 2024, True)
    np.testing.assert_array_equal(meta[:, 1:3], [[0, 1], [0, 0]])
    assert p[0, 1, 0] > p[0, 0, 0]
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    np.testing.assert_array_equal(p[1, 0], p[1, 1])
    carried, q = replay(seasons, 2024, False)
    assert len(carried) == 4
    np.testing.assert_array_equal(carried[-2:, 1:3], [[1, 0], [0, 0]])
    np.testing.assert_array_equal(q[-2:, 0], q[-2:, 1])
    today[0]["away_score"] = 42
    np.testing.assert_array_equal(replay(seasons, 2024, True)[1], p)


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_tennis_gap_trial_requires_two_current_season_results_and_exactly_one_long_gap(draws):
    from dataclasses import replace
    from math import log

    from research.league_blend.returns import Control, Trial
    from statseye.any_sport import day_game

    def played(day, home="A", away="B"):
        row = dict(home=home, away=away, neutral="1", home_score=1, away_score=0)
        return day_game(day, row, 0)

    trial = Trial(draws=draws)
    control = Control(sport="tennis", draws=draws)
    for model in (control, trial):
        model.learn_day([played("2025-01-01", "A", "C")])
        model.learn_day([played("2025-02-01", "B", "D")])
    fixture = played("2025-03-03").contest
    assert trial.rest_edge(fixture) == -1
    assert trial.rest_edge(played("2025-03-03", "B", "A").contest) == 1
    for game in [
        played("2025-03-02").contest,
        played("2025-04-04").contest,
        played("2025-03-03", "A", "New").contest,
        replace(fixture, neutral=False),
        replace(fixture, season="next"),
    ]:
        assert trial.rest_edge(game) == 0
        assert control.components(game) == trial.components(game)
    q, a, before = control.components(fixture)
    quick, adaptive, after = trial.components(fixture)
    assert (quick, adaptive, after.draw) == (q, a, before.draw)
    assert log(after.home / after.away) == pytest.approx(log(before.home / before.away) - 0.30)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tennis_opponent_debuts_use_one_snapshot_per_date_and_expire(draws):
    from dataclasses import replace
    from math import log

    from research.league_blend.field import Control, Trial
    from statseye.any_sport import DAY, day_game

    def played(day, first, second, index=0):
        row = dict(home=first, away=second, neutral="1", home_score=1, away_score=0)
        return day_game(day, row, index)

    control = Control(sport="tennis", draws=draws)
    trial = Trial(draws=draws)
    initial = [played("2025-01-01", "C", "D")]
    today = [
        played("2025-01-02", "A", "X"),
        played("2025-01-02", "Y", "X", 1),
        played("2025-01-02", "B", "C", 2),
    ]
    for model in (trial, control):
        model.learn_day(initial)
        model.learn_day(today)
    game = played("2025-01-03", "A", "B").contest
    assert trial.fraction("A", game.at) == trial.fraction("Y", game.at) == 1 / 3
    assert trial.fraction("B", game.at) == 0
    assert trial.fraction("A", game.at + 364 * DAY) == 1 / 3
    assert trial.fraction("A", game.at + 365 * DAY) == 0
    assert trial.fraction("A", game.at) == 1 / 3
    for fixture in [replace(game, neutral=False), played("2025-01-03", "A", "New").contest]:
        assert trial.components(fixture) == control.components(fixture)
    for fixture, direction in [(game, -1), (played("2025-01-03", "B", "A").contest, 1)]:
        q, a, before = control.components(fixture)
        quick, adaptive, after = trial.components(fixture)
        assert (q, a, before.draw) == (quick, adaptive, after.draw)
        assert log(after.home / after.away) - log(before.home / before.away) == pytest.approx(
            direction * 0.05
        )


def test_tennis_opponent_debut_comparison_uses_only_released_games():
    from research.league_blend.field import Control, Trial
    from research.league_blend.opponents import model_forecasts

    def game(i, home, away):
        return dict(
            date=f"2025-01-{i:02}", home=home, away=away, neutral="1", home_score=1, away_score=0
        )

    rows = [game(1, "B", "C"), game(1, "A", "D"), game(2, "B", "New"), game(4, "A", "B")]

    def last(lag):
        return list(model_forecasts({2025: rows}, 2025, lag, (Control, Trial)))[-1][1:3]

    before, after = last(1)
    assert after.home > before.home
    before, after = last(3)
    assert after == before
    rows[2]["away_score"] = 2
    assert last(3) == (before, after)


def test_tennis_delayed_results_can_change_who_counts_as_returning():
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.returns import Control, Trial

    def game(date, home, away):
        return dict(date=date, home=home, away=away, neutral="1", home_score=1, away_score=0)

    rows = [
        game("2025-01-01", "A", "C"),
        game("2025-02-01", "B", "D"),
        game("2025-03-04", "A", "D"),
        game("2025-03-05", "A", "B"),
    ]

    def last(lag):
        return list(model_forecasts({2025: rows}, 2025, lag, (Control, Trial)))[-1][1:3]

    before, after = last(1)
    assert before == after
    earlier, adjusted = last(3)
    assert adjusted.home < earlier.home
    rows[2]["away_score"] = 2
    assert last(3) == (earlier, adjusted)
    assert last(1) != (before, after)


def test_handball_records_split_boundary_days_and_exclude_results_outside_both_windows():
    from research.league_blend.handball import Records
    from statseye.any_sport import day_game

    def played(day, score):
        row = dict(home="A", away="B", home_score=score, away_score=1)
        return day_game(f"2012-01-{day:02}", row, 0)

    records = Records()
    records.learn_day([played(1, 0)])
    for day in range(2, 26):
        records.learn_day([played(day, 2)])
    records.learn_day([played(26, 0), played(26, 2)])
    for day in range(27, 31):
        records.learn_day([played(day, 1)])
    # The short window includes one half of a split date, followed by four draws.
    # Thirty results drop only the loss on day one.
    assert records.difference("A", "B") == pytest.approx(2 * 24 / 34)
    assert records.difference("A", "New") is None
    records.learn_day([played(31, 2)])
    assert records.difference("B", "A") == pytest.approx(-2 * (24 / 34 + 1 / 9))


def test_handball_trial_holds_draws_fixed_and_only_uses_results_from_earlier_dates():
    from research.league_blend.handball import replay

    def game(day, home, away):
        return dict(date=f"2013-01-{day:02}", home=home, away=away, home_score=20, away_score=10)

    rows = [game(day, "A", "B") for day in range(1, 6)]
    rows.extend([game(6, "A", "B"), game(6, "C", "D"), game(7, "A", "B")])
    _, p, y = replay({2013: rows}, 2013, True)
    control, outcomes = paired("handball", {2013: rows}, 2013, True, version="v13")
    np.testing.assert_array_equal(y, outcomes)
    np.testing.assert_array_equal(p[:, 0], control[:, 1])
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    np.testing.assert_array_equal(p[-2, 0], p[-2, 1])
    odds = np.log(p[:, :, 0] / p[:, :, 2])
    assert odds[-3, 1] - odds[-3, 0] == pytest.approx(0.30)
    rows[5]["away_score"] = 30
    _, changed, _ = replay({2013: rows}, 2013, True)
    np.testing.assert_array_equal(changed[:-1], p[:-1])
    assert not np.array_equal(changed[-1], p[-1])


def test_draw_pooling_before_first_tie_keeps_positive_mass_and_expires_after_twenty_results():
    from research.league_blend import pooling, unknown

    rows, _ = league(0)
    games = [r | dict(home_score="2", away_score="0") for r in rows[:40]]
    games[24]["away_score"] = "2"
    meta, p = unknown.replay({0: games}, 0, False, version="v13", trial=pooling.adjust)
    # Uniform margins, with 8 then 16 results already released.
    np.testing.assert_allclose(p[:8, 1, 1], 0.7 * p[:8, 0, 1])
    np.testing.assert_allclose(p[8:16, 1, 1], 0.9 * p[8:16, 0, 1])
    assert meta[16:24, -1].tolist().count(1) == 1
    np.testing.assert_array_equal(p[16:24, 0], p[16:24, 1])
    assert (p[24:, 0, 1] != p[24:, 1, 1]).any()
    assert (p > 0).all()
    np.testing.assert_allclose(p[:, 0, 0] * p[:, 1, 2], p[:, 1, 0] * p[:, 0, 2], atol=1e-15)


def test_draw_pooling_reproduces_v13_without_exposing_today_or_simulation_labels():
    from research.league_blend import pooling, unknown

    games, recent = league(1)
    history = {0: games}

    def replay(labels=()):
        return unknown.replay(history, 0, False, version="v13", trial=pooling.adjust, recent=labels)

    meta, p = replay(recent)
    unmarked, q = replay()
    assert meta[:, 2].any() and not unmarked[:, 2].any()
    np.testing.assert_array_equal(p, q)
    old, y = paired("other", history, 0, False, version="v13")
    np.testing.assert_array_equal(p[:, 0], old[:, 1])
    np.testing.assert_array_equal(y, meta[:, -1])
    games[24] = games[24] | dict(home_score="99", away_score="0")
    _, edited = replay()
    np.testing.assert_array_equal(edited[:24], p[:24])
    assert (p[24:] != edited[24:]).any()


def test_draw_pooling_requires_stable_and_shifted_improvements_and_full_coverage(monkeypatch):
    from research.league_blend import pooling

    monkeypatch.setitem(pooling.BANKS, "unseen", range(2))
    monkeypatch.setattr(pooling.unknown, "report", lambda *args, **kwargs: None)
    values = np.tile([[0.2, 0.7, 1, 0.1], [0.19, 0.68, 1, 0.09]], (336, 1, 1))
    meta = np.tile([24, 2, 0, 0, 0], (336, 1))
    shifted = meta.copy()
    shifted[0, 2] = 1
    groups = [(0, meta, values.copy()), (1, shifted, values.copy())]
    assert pooling.report("unseen", groups)
    with pytest.raises(ValueError, match="coverage"):
        pooling.report("unseen", groups[1:])
    with pytest.raises(ValueError, match="subgroup"):
        pooling.report("unseen", [(0, meta, values), (1, meta, values)])
    groups[1][2][0, 1, 1] = 0.71
    assert not pooling.report("unseen", groups)
    groups[1][2][0, 1, 1] = 0.68
    groups[0][2][:, 1, 0] = 0.20
    assert not pooling.report("unseen", groups)


def test_draw_pooling_rejects_a_continuous_archive_regression_despite_pick_gains(monkeypatch):
    from research.league_blend import pooling

    monkeypatch.setitem(pooling.ARCHIVE, "full", 13)
    monkeypatch.setattr(pooling.unknown, "report", lambda *args, **kwargs: None)
    meta = np.array([[24, 3, 0, 0, 1]])
    scores = np.array([[[0.20, 0.7, 0, 0.10], [0.19, 0.6, 1, 0.09]]])
    groups = [(k, meta, scores.copy()) for k in range(13)]
    assert pooling.report("full", groups)
    with pytest.raises(ValueError, match="archive coverage"):
        pooling.report("full", groups[1:])
    groups[0][2][0, 1, 0] = 0.50
    assert not pooling.report("full", groups)


def test_draw_pooling_moderate_margins_keep_first_draw_and_auto_stays_scale_invariant():
    from research.league_blend import pooling, unknown

    rows, _ = league(0)

    def replay(factor):
        games = [
            row | dict(home_score=str(factor * (1 + 2 * (i % 2))), away_score="0")
            for i, row in enumerate(rows[:32])
        ]
        games[8]["home_score"] = "0"
        return unknown.replay({0: games}, 0, False, version="v13", trial=pooling.adjust)[1]

    p = replay(1)
    # The smallest margin over the RMS winning margin is 1/sqrt(5).
    np.testing.assert_array_equal(p[:8, 0], p[:8, 1])
    assert np.any(p[8:, 0, 1] != p[8:, 1, 1])
    np.testing.assert_allclose(p, replay(10), rtol=0, atol=1e-12)


def test_soccer_settings_use_the_same_games_as_the_sport_and_generic_benchmarks():
    from research.league_blend import settings

    rows, _ = league(5)
    history = {year: [row for row in rows if int(row["season"]) == year] for year in (2020, 2021)}
    for restart in (True, False):
        _, _, _, metrics = settings.compare(("transfer", "example", history, 2021, restart))
        for index, sport in [(0, "other"), (2, "soccer")]:
            predictions, outcomes = paired(sport, history, 2021, restart, version="v13")
            np.testing.assert_array_equal(
                metrics[:, index, :3], scores(predictions, outcomes)[:, 1]
            )
            np.testing.assert_array_equal(metrics[:, index, 4], predictions[:, 1, 1])
            np.testing.assert_array_equal(metrics[:, index, 5], outcomes == 1)
            np.testing.assert_array_equal(
                metrics[:, index, 3], (metrics[:, index, 4] - metrics[:, index, 5]) ** 2
            )
        assert np.array_equal(metrics[:, 1], metrics[:, 2]) == restart
        assert metrics.shape == (112 if restart else 120, 3, 6)


def test_soccer_setting_comparison_requires_separate_divisions_and_matching_coverage(monkeypatch):
    from research.league_blend import settings

    monkeypatch.setitem(draws.EXPECTED, ("transfer", True), (1, 2))
    with pytest.raises(ValueError, match="coverage"):
        settings.report("transfer", True, {"one": np.zeros((3, 3, 6))}, [])
    with pytest.raises(ValueError, match="divisions"):
        settings.report("transfer", True, {"en.1": np.zeros((2, 3, 6))}, [])


def test_baseball_rematches_withhold_doubleheaders_and_reverse_the_margin_on_the_road():
    from research.league_blend.rematches import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2021-05-{day:02}", season="2021", home=h, away=a, home_score=m, away_score=0)
        for day, h, a, m in [
            (1, "A", "C", 2),
            (1, "B", "D", 2),
            (2, "A", "B", 6),
            (2, "A", "B", 1),
            (3, "B", "A", 2),
            (10, "A", "B", 1),
            (18, "A", "B", 3),
        ]
    ]

    def forecasts():
        p, _, _ = paired_models("baseball", {2021: rows}, 2021, True, Baseline, Trial)
        return p

    p = forecasts()
    np.testing.assert_array_equal(p[[0, 1, 4], 0], p[[0, 1, 4], 1])
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    assert (p[2:4, 1, 0] > p[2:4, 0, 0]).all()
    z = np.log(p[:, :, 0] / p[:, :, 2])
    assert np.all(np.abs(z[:, 1] - z[:, 0]) <= np.minimum(0.12, np.abs(z[:, 0]) / 2) + 1e-12)
    rows[2]["home_score"] = 3
    edited = forecasts()
    np.testing.assert_array_equal(p[:2], edited[:2])
    assert not np.array_equal(p[2], edited[2])


def test_hockey_density_counts_prior_dates_including_day_nine_and_keeps_rest_and_draws():
    from research.league_blend.density import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2000-01-{day:02}", season="2000", home=h, away=a, home_score=1, away_score=0)
        for day, h, a in [
            (1, "A", "X"),
            (8, "B", "Y"),
            (9, "A", "C"),
            (10, "A", "B"),
            (10, "B", "A"),
            (11, "A", "B"),
            (12, "B", "New"),
        ]
    ]
    p, _, _ = paired_models("ice-hockey", {2000: rows}, 2000, True, Baseline, Trial)
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    # Day nine is the first scored game. Both day-ten forecasts keep B’s
    # rest advantage and use the same schedule cutoff. A’s first game
    # expires on day eleven, leaving equal counts despite the doubleheader.
    z = np.log(p[:, :, 0] / p[:, :, 2])
    np.testing.assert_allclose(z[:, 1] - z[:, 0], [0, -0.04, 0.04, 0, 0], atol=1e-12)
    np.testing.assert_array_equal(p[3:, 0], p[3:, 1])


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_college_hosts_revisit_each_visitor_without_changing_controls_or_previous_rounds(draws):
    from math import log

    from research.league_blend.sports import VERSIONS
    from statseye import any_sport

    def played(day, h, a, *, season="2020", neutral=False):
        row = dict(
            home=h, away=a, season=season, home_score=7, away_score=3, neutral=str(int(neutral))
        )
        return any_sport.day_game(f"2020-01-{day:02}", row, 0)

    models = [cls(sport="college-football", draws=draws) for cls in VERSIONS["v17"]]

    def learn(g):
        for fit in models:
            fit.learn_day([g])

    def shift(g):
        (q, a, p), (quick, adaptive, trial) = [fit.components(g.contest) for fit in models]
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        return log(trial.home / trial.away) - log(p.home / p.away)

    learn(played(1, "A", "C"))
    learn(played(2, "A", "C"))
    learn(played(3, "A", "D", neutral=True))
    # Each visit counts. C has two games to A's three. D's neutral appearance
    # counts in the denominator but does not make D a visitor.
    gap = 0.60 * 2 * (1 - 2 / 3) / 5
    fixture = played(4, "A", "D", neutral=True)
    assert shift(fixture) == pytest.approx(-gap)
    assert shift(played(4, "D", "A")) == pytest.approx(gap)
    assert shift(played(4, "A", "New")) == 0
    assert shift(played(5, "A", "D", season="next")) == 0
    assert shift(fixture) == pytest.approx(-gap)
    learn(played(4, "D", "C", neutral=True))
    assert shift(played(5, "A", "D")) == 0
    learn(played(5, "A", "B", season="next"))
    assert dict(models[1]._football.hosted) == {"A": ["B"]}


def test_college_comparison_detects_a_changed_component_even_with_identical_blend():
    from research.league_blend.sports import VERSIONS, paired_models

    baseline = VERSIONS["v17"][0]

    class DifferentQuick(baseline):
        def components(self, game):
            quick, adaptive, p = super().components(game)
            return (
                quick._replace(home=quick.home / 2, away=quick.away + quick.home / 2),
                adaptive,
                p,
            )

    rows, _ = league(1)
    with pytest.raises(ValueError, match="Quick or Adaptive"):
        paired_models(
            "college-football", {0: rows[:12]}, 0, True, baseline, DifferentQuick, check_inputs=True
        )


def test_college_mix_replay_verifies_prior_season_weight_and_withholds_the_current_date():
    from research.league_blend.college_mix import replay as compare_college

    def season(y):
        return [
            dict(date=f"{y}-01-{day:02}", season=str(y), home=h, away=a, home_score=m, away_score=0)
            for day, h, a, m in [
                (1, "A", "C", 5),
                (1, "B", "D", 3),
                (2, "A", "B", 10),
                (2, "C", "D", 14),
                (3, "B", "C", 1),
            ]
        ]

    seasons = {2020: season(2020), 2021: season(2021)}
    restart, years, changed = compare_college(seasons, 2021, True)
    assert years.tolist() == [2021] * 3 and not changed.any()
    np.testing.assert_allclose(restart[:, 1], restart[:, 2], atol=1e-12)
    np.testing.assert_allclose(restart[:, 0], restart[:, 3], atol=1e-12)
    continuous, years, _ = compare_college(seasons, 2021, False)
    assert years.tolist() == [2021] * 5
    assert not np.array_equal(continuous[:, 1], continuous[:, 2])
    seasons[2021][2]["home_score"] = 35
    after, _, _ = compare_college(seasons, 2021, False)
    np.testing.assert_array_equal(continuous[:4], after[:4])
    assert not np.array_equal(continuous[4], after[4])


def test_form_and_close_forecasts_hold_back_the_entire_doubleheader():
    from research.league_blend import close, swing

    rows = [
        dict(
            date=f"2020-01-{day:02}",
            season="2020",
            home="A",
            away="B",
            home_score=int(day <= 10),
            away_score=int(day > 10),
        )
        for day in [*range(1, 17), 16, 17]
    ]
    history = History("original", "mlb", "baseball", rows, {2020})
    _, _, p, y, flags = swing.replay(history)
    values, years, swung, _ = close.replay({2020: rows}, 2020, True)
    np.testing.assert_array_equal(flags, [False] * 13 + [True] * 3)
    np.testing.assert_array_equal(swung, flags)
    np.testing.assert_array_equal(years, [2020] * 16)
    np.testing.assert_array_equal(scores(p, y)[:, 2], values[:, 0])

    rows[15]["home_score"] = 10
    _, _, updated, _, _ = swing.replay(history)
    np.testing.assert_array_equal(p[:-1], updated[:-1])
    assert not np.array_equal(p[-1], updated[-1])
    updated_scores, *_ = close.replay({2020: rows}, 2020, True)
    np.testing.assert_array_equal(values[-2], updated_scores[-2])


def test_swing_disagreements_include_joint_favorites_and_draw_runner_up():
    from research.league_blend import swing

    q = [0.5, 0.2, 0.3]
    p = np.array([[q, q, [0.4, 0.4, 0.2]], [q, q, [0.1, 0.43, 0.47]], [q, q, q]])
    rows = swing.summarize(
        [("league", "soccer", p, np.array([0, 2, 0]), np.array([True, True, False]))]
    ).rows
    results = {(r[0], r[1]): r for r in rows[1:]}
    assert results["swing", "gap-0-2"][-2:] == ["-0.5", "1"]
    assert results["swing", "gap-2-5"][-2:] == ["1", "1"]
    assert results["restart", "pooled"][-2:] == ["0.5", "2"]
    assert results["other", "pooled"][-2:] == ["0", "0"]
    with pytest.raises(ValueError, match="Incomplete"):
        swing.verify(rows[:2])


def test_close_baseball_has_a_season_cutoff_and_a_bounded_shift(monkeypatch):
    from research.league_blend import close
    from statseye import any_sport
    from statseye.adaptive import Chances

    row = dict(home="A", away="B", season="2020", home_score=1, away_score=0)
    game = any_sport.day_game("2020-01-17", row, 0).contest
    q = Chances(0.9, 0, 0.1)
    b = Chances(0.45, 0.1, 0.45)
    monkeypatch.setattr(close.Baseline, "components", lambda self, c: (q, q, b))
    trial = close.Trial(sport="baseball")
    trial.played["2020", "A"] = trial.played["2019", "B"] = 15
    trial.played["2020", "B"] = 14
    assert trial.components(game) == (q, q, b)
    trial.played["2020", "B"] += 1
    quick, adaptive, new = trial.components(game)
    assert (quick, adaptive, new.draw) == (q, q, b.draw)
    assert np.log(new.home / new.away) == pytest.approx(0.05)
    b = Chances(0.5, 0.1, 0.4)
    assert trial.components(game) == (q, q, b)


def test_close_baseball_requires_both_histories_and_no_net_pick_loss_after_swings():
    from research.league_blend.close import passed

    picks = {(r, label): 0 for r in (False, True) for label in ("all", "swing")}
    assert passed([True] * 4, picks)
    assert not passed([True] * 3 + [False], picks)
    for key in picks:
        assert not passed([True] * 4, picks | {key: -1})


def test_basketball_surprises_pair_with_v18_and_do_not_learn_the_current_date():
    from research.league_blend.surprises import form_labels

    rows = [
        dict(
            date=f"2020-01-{day:02}",
            season="2020",
            home="A",
            away="B",
            home_score=int(day <= 10),
            away_score=int(day > 10),
        )
        for day in [*range(1, 17), 16, 17]
    ]
    seasons = {2020: rows}
    flags = form_labels(seasons, 2020, True)
    assert flags.tolist() == [False] * 13 + [True] * 3
    old, _ = paired("basketball", seasons, 2020, True, version="v18")
    p, _ = paired("basketball", seasons, 2020, True, version="v19")
    np.testing.assert_array_equal(p[:, 0], old[:, 1])
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    assert (p[:, 0, 0] != p[:, 1, 0]).any()
    rows[15]["home_score"] = 10
    later, _ = paired("basketball", seasons, 2020, True, version="v19")
    np.testing.assert_array_equal(p[:-1], later[:-1])
    assert not np.array_equal(p[-1], later[-1])


def test_basketball_confidence_uses_the_gap_before_schedule_effects(monkeypatch):
    from types import SimpleNamespace

    from research.league_blend.favorites import Baseline, Trial
    from statseye.adaptive import Chances

    model = Trial(sport="basketball")
    match = SimpleNamespace(seen=(5, 4), prior=100, margin_logit=-3, rest_edge=-1, workload=-0.15)
    monkeypatch.setattr(model, "_match", lambda game: match)
    q = Chances(0.4, 0.1, 0.5)
    p = Chances(0.6, 0.1, 0.3)
    monkeypatch.setattr(Baseline, "components", lambda self, game: (q, q, p))
    assert model.components(None) == (q, q, p)
    match.seen = (5, 5)
    quick, adaptive, after = model.components(None)
    assert (quick, adaptive, after.draw) == (q, q, p.draw)
    # The two schedule effects cancel the 0.40 allowance, leaving log(2).
    assert np.log(after.home / after.away) == pytest.approx(0.75 * np.log(2))
    match.rest_edge = 1
    match.workload = 0.15
    assert model.components(None) == (q, q, p)


def test_basketball_switches_share_credit_and_separate_expected_and_realized_picks():
    from research.league_blend.switches import attribution

    p = np.array(
        [
            [[0.52, 0, 0.48], [0.49, 0, 0.51]],
            [[0.5, 0, 0.5], [0.6, 0, 0.4]],
            [[0.6, 0, 0.4], [0.5, 0, 0.5]],
            [[0.1, 0.7, 0.2], [0.2, 0.5, 0.3]],
        ]
    )
    values, changed, expected = attribution(p, np.array([0, 0, 2, 1]))
    np.testing.assert_array_equal(changed, [True, True, True, False])
    np.testing.assert_allclose(expected, [0.02, 0.10, 0, 0])
    np.testing.assert_array_equal(values[:, 1, 2] - values[:, 0, 2], [-1, 0.5, 0.5, 0])


@pytest.mark.parametrize("restart", [True, False])
def test_switches_check_both_cutoffs_against_the_release_archive(restart):
    from research.league_blend.sports import VERSIONS
    from research.league_blend.switches import replay as switches_replay

    rows, _ = league(1)
    h = History("test", "basketball", "basketball", rows, {int(r["season"]) for r in rows})
    p, y, labels = switches_replay((h, restart))
    old, new = VERSIONS["v19"]
    *_, values = archive.compare((h, restart), reference=old, model_type=new)
    assert len(set(labels)) == len(h.years)
    np.testing.assert_array_equal(scores(p, y), values[:, 2:])


def test_archive_detects_changed_favorites_even_when_the_draw_chance_is_unchanged():
    from research.league_blend.favorites import Baseline
    from statseye.adaptive import Chances

    class Flipped(Baseline):
        def components(self, game):
            q, a, p = super().components(game)
            return q, a, Chances(p.away, p.draw, p.home)

    rows, _ = league(1)
    h = History("test", "basketball", "basketball", rows[:32], {2020})
    with pytest.raises(ValueError, match="Archive favorites"):
        archive.compare((h, True), reference=Baseline, model_type=Flipped, keep_favorites=True)


def test_half_brier_parts_split_draws_from_home_away_errors_and_count_missed_ties():
    from research.league_blend.error_parts import measures
    from research.league_blend.report import brier_parts

    forecasts = np.array([[0.6, 0, 0.4], [0.5, 0.2, 0.3], [0.1, 0.2, 0.7]])
    p = np.repeat(forecasts[None, :, :], 3, axis=0)
    y = np.arange(3)
    parts = brier_parts(p, y)
    np.testing.assert_allclose(parts.sum(2), scores(p, y)[:, :, 0], atol=1e-15)
    # On the draw, Quick misses the draw by one and the win gap by 0.2.
    np.testing.assert_allclose(parts[1, 0], [0.75, 0.01])
    np.testing.assert_allclose(parts[0, 1], [0.03, 0.16])
    np.testing.assert_array_equal(measures(p, y)[:, :, 5].sum(0), [1, 0, 0])
    with pytest.raises(ValueError, match="Invalid forecast"):
        measures(p * 0.99, y)


def test_error_parts_reproduce_the_benchmark_cutoff_and_control_scores():
    from research.league_blend.error_parts import replay as breakdown

    rows, _ = league(1)
    seasons = {
        int(year): [row for row in rows if row["season"] == year]
        for year in sorted({row["season"] for row in rows})
    }
    for restart in (True, False):
        p, y = paired("basketball", seasons, 2021, restart, version="v19")
        result = breakdown("basketball", seasons, 2021, restart)
        np.testing.assert_array_equal(result[:, 2, :3], scores(p, y)[:, 1])
        assert len(result) == (224 if restart else 240)


def test_rare_draws_withhold_the_first_tie_for_its_whole_date():
    from research.league_blend.rare_draws import replay as trial

    rows = [
        dict(date=f"2019-01-{day:02}", season="2019", home=h, away=a, home_score=hs, away_score=10)
        for day, h, a, hs in [
            (1, "A", "B", 12),
            (1, "C", "D", 9),
            (2, "A", "C", 10),
            (2, "B", "D", 8),
            (3, "A", "D", 11),
        ]
    ]
    p, y, _, prior = trial({2019: rows}, 2019, True)
    np.testing.assert_array_equal(prior, [0, 0, 1])
    assert (p[:2, 1, 1] > p[:2, 0, 1]).all()
    assert p[2, 1, 1] < p[2, 0, 1]
    assert (y == 1).sum() == 1
    rows[2]["home_score"] = 15
    later, _, _, counts = trial({2019: rows}, 2019, True)
    np.testing.assert_array_equal(counts, [0, 0, 0])
    np.testing.assert_array_equal(p[:2], later[:2])
    assert not np.array_equal(p[2], later[2])


def test_rare_draws_preserve_the_never_setting_and_use_four_initial_draws():
    from research.league_blend.rare_draws import Baseline, Trial
    from statseye.any_sport import day_game

    games = [
        day_game(f"2019-01-0{i}", dict(home="A", away="B", home_score=hs, away_score=4), i)
        for i, hs in enumerate([5, 3, 6], 1)
    ]
    for mode in ["never", "auto", "allowed"]:
        old, new = (cls(sport="australian-football", draws=mode) for cls in (Baseline, Trial))
        for g in games[:2]:
            old.learn_day([g])
            new.learn_day([g])
        c = games[2].contest
        q, a, before = old.components(c)
        quick, adaptive, after = new.components(c)
        assert (q, a) == (quick, adaptive)
        if mode == "never":
            assert before == after and after.draw == 0
        else:
            assert after.draw / before.draw == pytest.approx((4 / 402) / (0.32 / 34))


def test_handball_sharpens_only_short_records_and_preserves_the_draw(monkeypatch):
    from types import SimpleNamespace

    from research.league_blend.handball_confidence import Baseline, Trial
    from statseye.adaptive import Chances

    model = Trial(sport="handball", promotion=True)
    match = SimpleNamespace(seen=(0, 10))
    p = Chances(0.6, 0.1, 0.3)
    monkeypatch.setattr(Baseline, "components", lambda self, game: (p, p, p))
    monkeypatch.setattr(model, "_match", lambda game: match)
    for n in [0, 1, 2, 3, 4, 5, 20]:
        match.seen = (10, n)
        q, a, trial = model.components(None)
        assert (q, a, trial.draw) == (p, p, p.draw)
        if 1 <= n < 5:
            assert np.log(trial.home / trial.away) == pytest.approx(
                np.log(2) * (1 + 0.2 * (1 - n / 5))
            )
        else:
            assert trial == p
    p = Chances(0.899, 0.1, 0.001)
    match.seen = (1, 8)
    assert np.log(model.forecast(None).home / model.forecast(None).away) == pytest.approx(
        np.log(899) + 0.35
    )


@pytest.mark.parametrize("sport", ["australian-football", "soccer"])
@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_afl_and_soccer_trials_preserve_debuts_and_adjust_only_winner_odds(sport, draws):
    from research.league_blend import afl, soccer_mix
    from statseye.any_sport import day_game

    def played(day, h, a, margin):
        row = dict(home=h, away=a, season="2010", home_score=5 + margin, away_score=5, neutral="1")
        return day_game(f"2010-01-{day:02}", row, day)

    study = afl if sport == "australian-football" else soccer_mix
    other = soccer_mix if study is afl else afl
    old, trial, untouched = (
        cls(sport=sport, draws=draws) for cls in (study.Baseline, study.Trial, other.Trial)
    )
    for fixture in (played(1, "A", "C", 4), played(2, "B", "D", -1), played(3, "C", "D", 2)):
        for fit in (old, trial, untouched):
            fit.learn_day([fixture])
    debut = played(4, "A", "New", 1).contest
    assert trial.components(debut) == old.components(debut)
    game = played(4, "A", "B", 1).contest
    q, a, p = old.components(game)
    quick, adaptive, new = trial.components(game)
    assert untouched.components(game) == (q, a, p)
    assert (q, a, p.draw) == (quick, adaptive, new.draw)
    assert sum(new) == pytest.approx(1)
    z = np.log(p.home / p.away)
    if study is afl:
        ratings = trial._football
        gap = (ratings.strength["A"] - ratings.strength["B"]) / old._match(game).scale
        expected = 0.25 * (np.clip(2 * gap, -4, 4) - z)
    else:
        margin = old._match(game).margin_logit
        inputs = (np.log(q.home / q.away) + np.log(a.home / a.away)) / 2
        expected = 0.15 * ((20 * margin + inputs) / 21 - z)
    assert expected != 0
    assert np.log(new.home / new.away) - z == pytest.approx(expected)
    assert trial.forecast(played(4, "B", "A", 1).contest) == pytest.approx(new[::-1])


def test_soccer_history_ranges_exclude_the_whole_date_and_restart_at_the_boundary():
    from research.league_blend.soccer_mix import earlier

    seasons = {
        year: [
            dict(
                date=f"{year}-02-{i:02}",
                season=str(year),
                home=h,
                away=a,
                home_score=s,
                away_score=1,
            )
            for i, h, a, s in [
                (1, "A", "B", 1),
                (1, "C", "D", 1),
                (2, "A", "C", 2),
                (3, "A", "D", 2),
                (3, "B", "C", 1),
            ]
        ]
        for year in (2018, 2019)
    }
    np.testing.assert_array_equal(earlier(seasons, 2019, True), [3, 3])
    np.testing.assert_array_equal(earlier(seasons, 2019, False), [5, 5, 7, 8, 8])


def test_nfl_form_uses_uncorrected_earlier_results_and_resets_each_season():
    from research.league_blend.nfl_form import Baseline, Trial
    from statseye.any_sport import day_game

    def played(day, home, away, margin, season="2020"):
        row = dict(home=home, away=away, home_score=10 + margin, away_score=10, season=season)
        return day_game(f"2020-01-{day:02}", row, 0)

    old, new = (cls(sport="american-football") for cls in (Baseline, Trial))
    for day in [1, 2]:
        g = played(day, "A", "B", 1)
        for m in (old, new):
            m.learn_day([g])
    assert not new.recent
    errors = []
    for day in range(3, 15):
        g = played(day, "A", "B", 5)
        p = old.forecast(g.contest)
        t = new.forecast(g.contest)
        if day > 3:
            assert t.home > p.home and t.draw == p.draw
        errors.append(1 - (p.home - p.away))
        for m in (old, new):
            m.learn_day([g])
        assert list(new.recent["A"]) == pytest.approx(errors[-10:])
    for g in [played(15, "A", "C", 3), played(15, "A", "B", 2, season="2021")]:
        assert old.components(g.contest) == new.components(g.contest)
    new.learn_day([g])
    assert len(new.recent["A"]) == 1


def test_tennis_v20_matches_the_trial_with_delays_and_preserves_the_v19_control():
    from research.league_blend.opponent_gaps import Baseline, Verified
    from research.league_blend.opponents import model_forecasts

    rows = [
        dict(
            date=f"2026-02-{day:02}",
            season="2026",
            home=h,
            away=a,
            home_score=s,
            away_score=1,
            neutral="1",
        )
        for day, h, a, s in [
            (1, "C", "D", 2),
            (2, "A", "E", 2),
            (4, "A", "C", 2),
            (4, "B", "F", 0),
            (8, "A", "B", 2),
            (8, "C", "F", 2),
            (13, "A", "B", 0),
        ]
    ]
    seasons = {2026: rows}
    v19, _ = paired("tennis", seasons, 2026, True, version="v19")
    v20, _ = paired("tennis", seasons, 2026, True, version="v20")
    np.testing.assert_array_equal(v19[:, 1], v20[:, 0])
    assert np.any(v20[:, 0] != v20[:, 1])
    for delay in (1, 3):
        values = list(model_forecasts(seasons, 2026, delay, (Baseline, Verified)))
        assert any(row[1] != row[2] for row in values)
        if delay == 1:
            np.testing.assert_array_equal([row[1:3] for row in values], v20)
    rows[4]["away_score"] = 5
    later, _ = paired("tennis", seasons, 2026, True, version="v20")
    np.testing.assert_array_equal(v20[:-1], later[:-1])
    assert not np.array_equal(v20[-1], later[-1])


@pytest.mark.parametrize("delay", [1, 3])
def test_tennis_short_records_use_only_available_dates(delay):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_records import Baseline, Verified

    rows = [
        dict(
            date=f"2026-02-{day:02}",
            season="2026",
            home=h,
            away=a,
            home_score=2,
            away_score=1,
            neutral="1",
        )
        for day, h, a in [
            (1, "A", "C"),
            (1, "D", "B"),
            (4, "A", "B"),
            (4, "C", "A"),
            (4, "B", "E"),
            (5, "A", "B"),
            (7, "A", "B"),
        ]
    ]

    def compare():
        return list(model_forecasts({2026: rows}, 2026, delay, (Baseline, Verified)))

    values = compare()
    counts = [1, 0, 1, 3, 4] if delay == 1 else [1, 0, 1, 1, 3]
    assert [few for *_, few in values] == counts
    assert values[0][1] != values[0][2]
    assert values[1][1] == values[1][2]
    rows[2]["home_score"] = 0
    edited = compare()
    assert [v[1:3] for v in edited[:3]] == [v[1:3] for v in values[:3]]
    assert (edited[3][2] != values[3][2]) == (delay == 1)
    assert edited[-1][2] != values[-1][2]


@pytest.mark.parametrize("delay", [1, 3])
def test_tennis_first_appearances_use_the_released_record_in_both_models(delay):
    from research.league_blend.tour_debuts import forecasts

    rows = [
        dict(
            date=f"2026-01-{day:02}",
            season="2026",
            home="A",
            away=opponent,
            home_score=2,
            away_score=1,
            neutral=neutral,
        )
        for day, opponent, neutral in [
            *((day, "B", "1") for day in range(1, 6)),
            (6, "C", "1"),
            (8, "D", "1"),
            (8, "E", "1"),
            (8, "F", "0"),
            (11, "D", "1"),
        ]
    ]

    def compare():
        return list(forecasts({2026: rows}, 2026, delay))[-5:]

    values = compare()
    assert [v[3] for v in values] == [delay == 1, True, True, False, False]
    for _, (base, trial, previous, updated), _, eligible in values:
        assert (base != trial) == eligible
        assert (previous != updated) == eligible
        assert np.subtract(trial, base) == pytest.approx(2 * np.subtract(updated, previous))
    rows[6]["home_score"] = 0
    edited = compare()
    assert [v[1] for v in values[:-1]] == [v[1] for v in edited[:-1]]
    assert values[-1][1] != edited[-1][1]


@pytest.mark.parametrize("count", [4, 5, 10, 20])
def test_tennis_debut_odds_are_symmetric_and_require_an_established_opponent(count):
    from research.league_blend.tour_debuts import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, a):
        row = dict(season="2026", home=h, away=a, home_score=2, away_score=1, neutral="1")
        return day_game(f"2026-01-{day:02}", row, day)

    old, new = (model(sport="tennis", draws="allowed") for model in (Baseline, Trial))
    for i in range(1, count + 1):
        played = game(i, "A", "B")
        old.learn_day([played])
        new.learn_day([played])
    c = game(21, "A", "New").contest
    before, after = old.forecast(c), new.forecast(c)
    assert new.forecast(game(21, "New", "A").contest) == pytest.approx(after[::-1])
    assert after.draw == before.draw > 0
    if count < 5:
        assert before == after
    else:
        z = np.log(before.home / before.away)
        limit = min(abs(z) / 2, 0.30)
        shift = np.clip((min(1, count / 10) - z) / 4, -limit, limit)
        assert np.log(after.home / after.away) == pytest.approx(z + shift)


def test_afl_margin_history_shares_the_boundary_date_and_keeps_neutral_symmetry():
    from research.league_blend.afl_margins import Baseline, Trial
    from statseye.any_sport import day_game

    def played(day, h, a, margin, neutral="1", index=0):
        row = dict(home=h, away=a, home_score=50 + margin, away_score=50, neutral=neutral)
        return day_game(f"2021-03-{day:02}", row, index)

    first = [played(1, "A", "C", 30), played(1, "D", "A", 5, index=1)]
    later = [played(i, "A", "B", 10, neutral="0") for i in range(2, 16)]
    old, new = (cls(sport="australian-football") for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day(first)
        for match in later:
            model.learn_day([match])
    # Fourteen home results each contribute -0.15 at scale 10.
    # On the first date A has a capped win (+1.5) and a narrow loss (+0.5).
    assert new.record("A", 10) == pytest.approx((1 - 14 * 0.15) / 20)
    assert new.record("B", 10) == pytest.approx(14 * 0.15 / 19)
    future = played(17, "A", "B", 0).contest
    debut = played(16, "New", "A", 0).contest
    q, a, p = old.components(future)
    quick, adaptive, trial = new.components(future)
    assert (quick, adaptive, trial.draw) == (q, a, p.draw)
    assert trial != p
    assert new.components(debut) == old.components(debut)
    assert new.forecast(played(17, "B", "A", 0).contest) == pytest.approx(trial[::-1])
    assert new.forecast(future) == trial
    new.learn_day([played(16, "B", "A", 10)])
    assert new.record("A", 10) == pytest.approx(-14 * 0.15 / 20)


@pytest.mark.parametrize("restart", [False, True])
def test_afl_stage_counts_reset_even_when_forecasts_carry_across_seasons(restart):
    from research.league_blend.error_parts import observations

    seasons = {
        year: [
            dict(
                date=f"{year}-01-{day:02}",
                season=str(year),
                home=h,
                away=a,
                home_score=2,
                away_score=1,
            )
            for day, h, a in [
                (1, "A", "B"),
                (1, "C", "D"),
                (2, "A", "D"),
                (2, "B", "C"),
                (3, "C", "A"),
            ]
        ]
        for year in (2019, 2020)
    }

    def run():
        return list(observations("australian-football", seasons, 2020, restart))

    rows = run()
    assert [n for _, n, _, _ in rows] == ([2, 2, 4] if restart else [0, 0, 2, 2, 4])
    seasons[2020][2]["home_score"] = 0
    revised = run()
    assert [r[2] for r in rows[:-1]] == [r[2] for r in revised[:-1]]
    assert rows[-1][2] != revised[-1][2]


def test_soccer_final_odds_wait_for_a_draw_and_hold_out_the_whole_match_date():
    from research.league_blend import draw_odds

    seasons = {
        2018: [
            dict(
                date=f"2018-01-{day:02}",
                season="2018",
                home=h,
                away=a,
                home_score=s,
                away_score=1,
                neutral=neutral,
            )
            for day, h, a, s, neutral in [
                (1, "A", "B", 3, "0"),
                (1, "C", "D", 0, "0"),
                (2, "A", "C", 1, "0"),
                (2, "B", "D", 2, "0"),
                (3, "A", "D", 2, "0"),
                (3, "B", "C", 0, "1"),
                (3, "E", "A", 2, "0"),
                (4, "A", "D", 0, "0"),
            ]
        ]
    }
    job = ("development", "test", seasons, 2018, True)
    _, _, _, metrics, prior, changed = draw_odds.compare(job)
    assert not changed.any()
    np.testing.assert_array_equal(prior, [2, 2, 4, 4, 4, 7])
    np.testing.assert_array_equal(metrics[[0, 1, 3, 4], 0], metrics[[0, 1, 3, 4], 1])
    assert metrics[2, 0, 3] != metrics[2, 1, 3]
    before, y = paired("soccer", seasons, 2018, True, version="v21")
    np.testing.assert_array_equal(metrics[:, 0, :3], scores(before, y)[:, 1])
    seasons[2018][4]["home_score"] = 8
    revised = draw_odds.compare(job)[3]
    np.testing.assert_array_equal(metrics[:-1], revised[:-1])
    assert not np.array_equal(metrics[-1], revised[-1])
    seasons[2018][2]["home_score"] = 2
    without = draw_odds.compare(job)[3]
    np.testing.assert_array_equal(without[:, 0], without[:, 1])


@pytest.mark.parametrize(
    "home,away,shift",
    [
        (None, 12, 0),
        (0, 12, 0),
        (4, 8, 0),
        (9, 8, -0.025),
        (12, 10, -0.05),
        (13, 7, -0.125),
        (18, 6, -0.125),
        (18, 13, 0),
        (19, 7, 0),
    ],
)
def test_afl_break_penalty_is_symmetric_bounded_and_skips_missing_results(home, away, shift):
    from research.league_blend.afl_breaks import adjustment

    assert adjustment(home, away) == pytest.approx(shift)
    assert adjustment(away, home) == pytest.approx(-shift)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_afl_breaks_use_the_last_completed_game_in_this_season_only(draws):
    from research.league_blend.afl_breaks import Baseline, Trial
    from statseye.any_sport import day_game

    def fixture(day, h, a, season="2021"):
        row = dict(home=h, away=a, home_score=50, away_score=40, neutral="1", season=season)
        return day_game(f"2021-03-{day:02}", row, 0)

    for sport in ("australian-football", "handball"):
        breaks = []
        old = Baseline(sport=sport, draws=draws)
        new = Trial(sport=sport, draws=draws, breaks=breaks)
        for g in [fixture(1, "A", "C"), fixture(7, "B", "D")]:
            old.learn_day([g])
            new.learn_day([g])
        for game in [fixture(14, "A", "E"), fixture(14, "A", "B", "2022")]:
            assert old.components(game.contest) == new.components(game.contest)
        game = fixture(14, "A", "B").contest
        q, a, p = old.components(game)
        quick, adaptive, trial = new.components(game)
        assert (quick, adaptive, trial.draw) == (q, a, p.draw)
        if sport == "handball":
            assert trial == p and not breaks
            continue
        assert breaks == [(13, None, False), (None, None, False), (13, 7, True)]
        assert np.log(trial.home / trial.away) == pytest.approx(np.log(p.home / p.away) - 0.125)
        assert new.forecast(fixture(14, "B", "A").contest) == pytest.approx(trial[::-1])
        assert new.forecast(game) == trial
        # Learning an intervening game changes the break for the next forecast.
        both = fixture(10, "A", "B")
        old.learn_day([both])
        new.learn_day([both])
        assert new.components(game) == old.components(game)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_soccer_league_and_team_weights_keep_the_previous_draw_and_debut_forecast(draws):
    from research.league_blend.soccer_history import Baseline, Verified
    from statseye.any_sport import day_game

    def fixture(day, home, away, margin):
        row = dict(home=home, away=away, home_score=5 + margin, away_score=5)
        return day_game(f"2019-02-{day:02}", row, 0)

    for sport in ("soccer", "handball"):
        base, trial = (cls(sport=sport, draws=draws) for cls in (Baseline, Verified))
        for match in [
            fixture(1, "A", "C", 3),
            fixture(2, "B", "D", 1 if draws == "never" else 0),
            fixture(3, "B", "A", 1),
            fixture(4, "D", "A", 2),
        ]:
            base.learn_day([match])
            trial.learn_day([match])
        debut = fixture(5, "C", "New", 0).contest
        assert base.components(debut) == trial.components(debut)
        game = fixture(5, "A", "B", 0).contest
        q, a, p = base.components(game)
        quick, adaptive, adjusted = trial.components(game)
        assert (q, a, p.draw) == (quick, adaptive, adjusted.draw)
        if sport != "soccer":
            assert p == adjusted
            continue
        margin = base._match(game).margin_logit
        inputs = (np.log(q.home / q.away) + np.log(a.home / a.away)) / 2
        early = 0.60 * np.log(a.home / a.away) + 0.40 * margin
        target = early + (inputs - early) * 4 / 404
        z = np.log(p.home / p.away)
        assert np.log(adjusted.home / adjusted.away) == pytest.approx(z + 0.15 * (target - z))
        assert adjusted != p and sum(adjusted) == pytest.approx(1)
        assert trial.forecast(game) == adjusted


def test_soccer_pooled_pick_check_can_reject_improved_probability_losses():
    from research.league_blend.soccer_mix import summarize

    values = np.array([[[0.25, 0.8, 0.5, 0.1], [0.24, 0.75, 0.0, 0.1]]] * 3)
    counts = np.array([2, 20, 100])
    records = [
        ("development", restart, "example", values, counts, np.ones(3, dtype=bool))
        for restart in (True, False)
    ]
    _, failures = summarize(records, True, check_picks=True)
    assert failures == [("pooled", "correct", r) for r in ("restart", "continuous")]


def test_hockey_split_keeps_the_win_gap_and_stops_after_the_first_draw_date():
    from research.league_blend.hockey_split import Baseline, Verified
    from research.league_blend.sports import paired_models

    rows, _ = league(0)
    rows = [r | dict(home_score="1", away_score="0") for r in rows[:88]]
    rows[72]["away_score"] = "1"

    def run():
        p, _, _ = paired_models(
            "ice-hockey",
            {2020: rows},
            2020,
            True,
            Baseline,
            Verified,
            preserve_gap=True,
            check_inputs=True,
        )
        return p

    p = run()
    np.testing.assert_array_equal(p[:56, 0], p[:56, 1])
    for start, count in [(56, 64), (64, 72)]:
        old, new = p[start : start + 8].transpose(1, 0, 2)
        fraction = 0.1 + 0.9 * 0.5 ** ((count - 60) / 10)
        np.testing.assert_allclose(new[:, 1], old[:, 1] * fraction)
        np.testing.assert_allclose(new[:, 0] - old[:, 0], new[:, 2] - old[:, 2])
        assert (new[:, 0] > old[:, 0]).all() and (new[:, 1] > 0).all()
    np.testing.assert_array_equal(p[72:, 0], p[72:, 1])
    # A different outcome on that date cannot change any forecast made that day.
    rows[72]["away_score"] = "0"
    revised = run()
    np.testing.assert_array_equal(p[:72], revised[:72])
    assert (revised[72:, 1, 1] < revised[72:, 0, 1]).all()


def test_baseball_records_discount_only_the_previous_season_and_count_neutral_games():
    from research.league_blend.baseball_records import Trial
    from statseye.any_sport import day_game

    model = Trial(sport="baseball")
    row = dict(home="A", away="B", home_score=1, away_score=0)
    model.learn_day([day_game("2019-06-01", row, 0)])
    model.learn_day(
        [
            day_game("2020-06-01", row | dict(away_score=1), 0),
            day_game("2020-06-01", row | dict(neutral="1", away_score=2), 1),
        ]
    )
    assert model.rate("A", "2020") == pytest.approx((-1.08 + 0.92 / 3) / (62 + 1 / 3))
    assert model.rate("B", "2021") == pytest.approx(1.08 / 182)
    assert model.rate("C", "2021") is None


def test_baseball_records_preserve_favorites_and_hold_back_doubleheaders():
    from research.league_blend.baseball_records import Baseline, Verified
    from research.league_blend.paired import changed_picks
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2021-05-{day:02}", season="2021", home=h, away=a, home_score=m, away_score=1)
        for day, h, a, m in [
            (1, "A", "C", 3),
            (1, "B", "D", 0),
            (2, "A", "B", 3),
            (2, "A", "B", 0),
            (3, "A", "B", 2),
            (3, "C", "E", 1),
        ]
    ]

    def forecasts():
        p, _, _ = paired_models(
            "baseball", {2021: rows}, 2021, True, Baseline, Verified, check_inputs=True
        )
        assert not changed_picks(p).any()
        return p

    p = forecasts()
    np.testing.assert_array_equal(p[0], p[1])
    np.testing.assert_array_equal(p[3, 0], p[3, 1])
    z = np.log(p[0, :, 0] / p[0, :, 2])
    target = 0.16 + 4 / 61
    assert z[1] == pytest.approx(
        z[0] + np.clip(0.25 * (target - z[0]), -abs(z[0]) / 2, abs(z[0]) / 2)
    )
    assert z[0] != z[1]
    rows[2]["home_score"] = 0
    after = forecasts()
    np.testing.assert_array_equal(p[:2], after[:2])
    assert not np.array_equal(p[2], after[2])


def test_baseball_record_adjustment_matches_the_app_at_the_season_boundary():
    from research.league_blend.baseball_records import Baseline
    from statseye.adaptive import upcoming

    rows = [
        dict(
            date=f"2020-05-{day:02}",
            season="2020",
            home="A",
            away="B",
            home_score=str(day % 3 + 1),
            away_score="1",
        )
        for day in range(1, 23)
    ]
    fixture = dict(date="2021-05-01", season="2021", home="B", away="A")
    (first,) = upcoming(rows + [fixture | dict(home_score="", away_score="")], sport="baseball")
    rows.append(fixture | dict(home_score="2", away_score="3"))
    old = compare(rows, "baseball", model_type=Baseline)[1][-1, 2]
    current = compare(rows, "baseball")[1][-1, 2]
    assert not np.array_equal(old, current)
    game = list(replay(rows, adaptive=True, sport="baseball"))[-1]
    np.testing.assert_array_equal(current, game.prediction)
    np.testing.assert_array_equal(current, [first["win"], first["level"], first["lose"]])


def test_basketball_home_week_counts_away_margins_and_holds_back_doubleheaders():
    from research.league_blend.home_week import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-01-{day:02}", season="2020", home=h, away=a, home_score=m, away_score=0)
        for day, h, a, m in [
            (1, "B", "C", 4),
            (3, "D", "A", 3),
            (10, "A", "B", 9),
            (10, "A", "B", 3),
            (11, "A", "B", 4),
        ]
    ]

    def compare_games():
        p, _, _ = paired_models(
            "basketball", {2020: rows}, 2020, True, Baseline, Trial, check_inputs=True
        )
        return p

    p = compare_games()
    np.testing.assert_array_equal(p[0], p[1])
    z = np.log(p[:, :, 0] / p[:, :, 2])
    assert z[0, 1] - z[0, 0] == pytest.approx(-0.03 / np.sqrt(12.5))
    assert z[2, 1] - z[2, 0] == pytest.approx(0.12 / np.sqrt(115 / 4))
    rows[2]["home_score"] = 1
    edited = compare_games()
    np.testing.assert_array_equal(p[:2], edited[:2])
    assert not np.array_equal(p[2], edited[2])


def test_basketball_home_week_skips_stale_neutral_and_opening_games():
    from research.league_blend.home_week import Baseline, Trial
    from statseye.any_sport import day_game

    row = dict(home="A", away="B", home_score=4, away_score=0)
    model = Trial(sport="basketball")
    for day, away in [(1, "B"), (3, "C")]:
        model.learn_day([day_game(f"2020-01-{day:02}", row | dict(away=away), 0)])

    def changed(day, **options):
        c = day_game(f"2020-01-{day:02}", row | options, 0).contest
        return model.components(c) != Baseline.components(model, c)

    assert not changed(11)
    assert not changed(10, season="2021")
    assert not changed(10, neutral="1")
    assert not changed(10, away="new")
    assert not changed(10, home="new")
    assert changed(10)


def test_basketball_home_week_decision_requires_both_losses_and_net_correct_gains():
    from research.league_blend.home_week import passed, pick_changes

    def row(name, history, picks):
        return [name, history, *([""] * 7), str(picks)]

    samples = ("nba_recent", "transfer")
    rows = [
        [],
        row("nba_recent", "restart", -2),
        row("transfer", "restart", 3),
        row("nba_recent", "continuous", 1),
        row("transfer", "continuous", 0),
        row("nba_recent-swing", "continuous", -8),
        row("nba", "restart", -6),
    ]
    picks = pick_changes(rows, samples)
    assert picks == {"restart": 1, "continuous": 1}
    with pytest.raises(ValueError, match="Missing"):
        pick_changes(rows[0:4], samples)
    with pytest.raises(ValueError, match="repeated"):
        pick_changes(rows + [rows[1]], samples)
    held = dict(restart=0, continuous=0)
    assert passed([True] * 4, picks, [True] * 2, held)
    assert not passed([True] * 4, held, [True] * 2, picks)
    assert not passed([True] * 4, picks, [True, False], held)
    assert not passed([True] * 3 + [False], picks, [True] * 2, held)
    assert not passed([True] * 4, picks, [True] * 2, held | dict(restart=-1))


def test_basketball_home_week_clips_individual_margins_and_the_total_shift():
    from research.league_blend.home_week import Baseline, Trial
    from statseye.any_sport import day_game

    row = dict(home="A", away="B", home_score=1, away_score=0)
    model = Trial(sport="basketball")
    model.learn_day([day_game("2020-01-01", row, i) for i in range(12)])
    model.learn_day([day_game("2020-01-02", row | dict(home_score=100), 0)])

    def shift(day):
        c = day_game(day, row, 0).contest
        old = Baseline.components(model, c)[2]
        new = model.forecast(c)
        return np.log((new.home / new.away) / (old.home / old.away))

    assert shift("2020-01-09") == pytest.approx(0.02)
    model.learn_day([day_game("2020-01-03", row | dict(home_score=100), i) for i in range(10)])
    assert shift("2020-01-04") == pytest.approx(0.10)


def test_basketball_home_week_archive_checks_all_picks_and_scores():
    from research.league_blend.home_week import verify_switches

    scores = ["continuous", "20", "0.2", "0.6", "0.7", "0.1", "0.5", "0.8", "2"]
    archive = [[], ["nba-swing", *scores], ["basketball", *scores]]
    changed = [[], ["pooled", *scores, "1", "4"]]
    verify_switches(archive, changed)
    changed[1][9] = "3"
    with pytest.raises(ValueError, match="Pick counts"):
        verify_switches(archive, changed)


def test_afl_draw_odds_match_v54_and_keep_the_first_draw_date_blind():
    from research.league_blend.afl_balance import Baseline as V54
    from research.league_blend.afl_draw_odds import Baseline, Verified
    from research.league_blend.rare_draws import replay as draw_replay

    rows = [
        dict(date=f"2020-05-{d:02}", season="2020", home=h, away=a, home_score=s, away_score=4)
        for d, h, a, s in [
            (1, "A", "B", 3),
            (1, "C", "D", 11),
            (2, "A", "C", 4),
            (2, "D", "B", 7),
            (3, "B", "D", 8),
            (3, "New", "C", 5),
        ]
    ]

    def forecasts():
        p, _, _, counts = draw_replay({2020: rows}, 2020, True, models=(Baseline, Verified))
        return p, counts

    p, counts = forecasts()
    np.testing.assert_array_equal(counts, [0, 0, 1, 1])
    np.testing.assert_array_equal(p[-1, 0], p[-1, 1])
    assert (p[:2, 1, 1] > p[:2, 0, 1]).all()
    assert p[2, 1, 1] < p[2, 0, 1]
    np.testing.assert_array_equal(
        p[:, 1], compare(rows, "australian-football", opening=True, model_type=V54)[1][:, 2]
    )
    rows[2]["home_score"] = 12
    changed, counts = forecasts()
    np.testing.assert_array_equal(counts, [0, 0, 0, 0])
    np.testing.assert_array_equal(p[:2], changed[:2])
    assert not np.array_equal(p[2], changed[2])


def test_hockey_odds_use_final_matchup_only_after_the_first_draw_date():
    from research.league_blend.hockey_odds import Baseline, Verified
    from research.league_blend.sports import paired_models

    rows, _ = league(0)
    rows = [r | dict(home_score="1", away_score="0") for r in rows[:88]]
    rows[72]["away_score"] = "1"

    def run():
        p, _, _ = paired_models(
            "ice-hockey",
            {2020: rows},
            2020,
            True,
            Baseline,
            Verified,
            draw_change=True,
            check_inputs=True,
        )
        return p

    pair = run()
    np.testing.assert_array_equal(pair[:72, 0], pair[:72, 1])
    old, new = pair[72:].transpose(1, 0, 2)
    win = old[:, 0] / (1 - old[:, 1])
    target = 0.16 * (1 - 0.65 * (2 * win - 1) ** 2)
    weight = 0.4 * (10 / 80) * (400 / 480)
    np.testing.assert_allclose(new[:, 1], old[:, 1] + weight * (target - old[:, 1]))
    np.testing.assert_array_equal(old.argmax(1), new.argmax(1))
    rows[72]["away_score"] = "0"
    decisive = run()
    np.testing.assert_array_equal(pair[:72], decisive[:72])
    np.testing.assert_array_equal(decisive[:, 0], decisive[:, 1])


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_baseball_workload_counts_both_games_and_withholds_the_current_date(draws):
    from functools import partial

    from research.league_blend.baseball_load import Baseline, RecordedTrial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-05-{day:02}", season="2020", home=h, away=a, home_score=m, away_score=1)
        for day, h, a, m in [
            (1, "B", "C", 0),
            (2, "D", "B", 2),
            (3, "A", "E", 4),
            (3, "A", "E", 3),
            (4, "A", "B", 0),
            (4, "A", "B", 2),
            (5, "A", "B", 0),
            (6, "C", "A", 3),
            (7, "B", "C", 4),
        ]
    ]

    def forecasts():
        groups = []
        p, _, _ = paired_models(
            "baseball",
            {2020: rows},
            2020,
            True,
            partial(Baseline, draws=draws),
            partial(RecordedTrial, draws=draws, groups=groups),
            check_inputs=True,
        )
        assert groups == ["unchanged"] * 2 + ["multiple"] * 4 + ["single"]
        return p

    p = forecasts()
    z = np.log(p[:, :, 0] / p[:, :, 2])
    np.testing.assert_allclose(z[:, 1] - z[:, 0], [0, 0, -0.12, -0.12, -0.08, 0.12, 0.04])
    np.testing.assert_array_equal(p[2], p[3])
    rows[4]["home_score"] = 5
    revised = forecasts()
    np.testing.assert_array_equal(p[:4], revised[:4])
    assert not np.array_equal(p[4], revised[4])


def test_baseball_workload_requires_recent_results_in_this_season_without_expiring_on_forecast():
    from research.league_blend.baseball_load import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, season="2020"):
        row = dict(home=home, away=away, home_score=1, away_score=0, season=season)
        return day_game(f"2020-04-{day:02}", row, 0)

    for sport in ("baseball", "basketball"):
        old, trial = (cls(sport=sport) for cls in (Baseline, Trial))
        for g in [game(1, "A", "X"), game(7, "B", "D"), game(8, "B", "Y")]:
            for model in (old, trial):
                model.learn_day([g])
        for c in [
            game(16, "A", "B"),
            game(9, "A", "B"),
            game(9, "B", "C"),
            game(9, "B", "Y", "2021"),
        ]:
            assert trial.components(c.contest) == old.components(c.contest)
        c = game(9, "X", "B").contest
        assert trial.workload("X", c) is None
        assert trial.workload("B", c) == (1, 1)
        assert trial.workload("B", game(9, "B", "Y", "2021").contest) is None
        assert trial.workload("A", game(8, "A", "B").contest) == (0, 0)
        current = game(9, "D", "B").contest
        assert (trial.forecast(current) != old.forecast(current)) == (sport == "baseball")


def test_forecast_loss_slopes_match_scored_perturbations_and_half_brier_identity():
    from research.league_blend.paired import adjustment_slopes

    pair = np.array(
        [
            [[0.4, 0.3, 0.3], [0.44, 0.3, 0.26]],
            [[0.8, 0.1, 0.1], [0.7, 0.1, 0.2]],
            [[0.4, 0, 0.6], [0.25, 0, 0.75]],
        ]
    )
    y = np.array([0, 1, 2])
    slopes = adjustment_slopes(pair, y)
    p, t = pair.transpose(1, 0, 2)
    original = scores(pair, y)
    curvature = 0.5 * ((t - p) ** 2).sum(1)
    np.testing.assert_allclose(original[:, 1, 0] - original[:, 0, 0], slopes[:, 0] + curvature)
    assert slopes[1, 1] == slopes[1, 2] == 0
    assert slopes[0, 1] != slopes[0, 2]

    def moved(weight):
        linear = p + weight * (t - p)
        z = (1 - weight) * np.log(p[:, 0] / p[:, 2]) + weight * np.log(t[:, 0] / t[:, 2])
        home = (1 - p[:, 1]) / (1 + np.exp(-z))
        odds = np.column_stack((home, p[:, 1], 1 - p[:, 1] - home))
        result = scores(np.stack((linear, odds), axis=1), y)
        return np.column_stack((result[:, 0, :2], result[:, 1, 1]))

    step = 1e-5
    np.testing.assert_allclose((moved(step) - moved(-step)) / (2 * step), slopes, atol=1e-10)


def test_forecast_loss_slopes_reject_a_log_floor_crossing_or_variable_draw_in_logit_path():
    from research.league_blend.paired import adjustment_slopes, loss_slopes

    p = np.array([[[0.5, 0.2, 0.3], [0.6, 0.0, 0.4]]])
    with pytest.raises(ValueError, match="floor"):
        loss_slopes(p, np.array([1]))
    assert loss_slopes(p, np.array([0])).shape == (1, 2)
    with pytest.raises(ValueError, match="fixed draws"):
        adjustment_slopes(p, np.array([0]))
    with pytest.raises(ValueError, match="outcome"):
        loss_slopes(p, np.array([-1]))


@pytest.mark.parametrize("neutral", ["0", "1"])
def test_nfl_history_matches_final_odds_and_only_counts_completed_season_dates(neutral):
    from research.league_blend.nfl_history import Baseline, Trial
    from statseye.any_sport import day_game

    def played(day, home, away, margin, season="2021"):
        row = dict(
            home=home,
            away=away,
            home_score=10 + margin,
            away_score=10,
            season=season,
            neutral=neutral,
        )
        return day_game(f"2021-01-{day:02}", row, 0)

    for sport in ("american-football", "college-football"):
        old, new = (cls(sport=sport) for cls in (Baseline, Trial))
        for model in (old, new):
            model.learn_day([played(1, "A", "B", 7, "2020")])
            model.learn_day([played(2, "A", "C", 4)])
            g = played(3, "D", "B", 1)
            model.learn_day([g])
        for game in (played(5, "A", "B", 4, "2022"), played(4, "A", "F", 2)):
            assert old.components(game.contest) == new.components(game.contest)
        c = played(4, "A", "B", 0).contest
        q, a, p = old.components(c)
        quick, adaptive, t = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, t.draw)
        if sport != "american-football":
            assert t == p
            continue
        scale = old._adaptive._scale
        season = 2 * (4 / 5 + 1 / 5) / scale + (0.30 if neutral == "0" else 0)
        z = np.log(p.home / p.away)
        target = (400 * season + 3 * np.log(q.home / q.away)) / 403
        delta = np.clip(0.15 * (target - z), -0.30, 0.30) * min(1, abs(z) / 0.4)
        assert np.log(t.home / t.away) == pytest.approx(z + delta)
        assert p != t and t == new.forecast(c)


@pytest.mark.parametrize("delay", [1, 3])
def test_tennis_field_keeps_opponent_status_until_results_are_released(delay):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_field import Baseline, Verified

    rows = [
        dict(
            date=f"2026-03-{day:02}",
            season="2026",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for day, h, a in [
            (1, "C", "X"),
            (1, "Y", "Z"),
            (4, "A", "C"),
            (4, "D", "B"),
            (4, "A", "B"),
            (5, "A", "B"),
            (7, "A", "B"),
        ]
    ]
    pairs = list(model_forecasts({2026: rows}, 2026, delay, (Baseline, Verified)))
    assert [old != new for _, old, new, *_ in pairs] == [False, False, False, delay == 1, True]


def test_afl_month_uses_full_earlier_dates_and_matches_v54():
    from functools import partial

    from research.league_blend.afl_balance import Baseline as V54
    from research.league_blend.afl_month import Baseline, Verified
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-05-{d:02}", season="2020", home=h, away=a, home_score=s, away_score=4)
        for d, h, a, s in [
            (1, "A", "C", 5),
            (1, "B", "D", 3),
            (8, "A", "D", 7),
            (8, "A", "B", 4),
            (15, "A", "B", 6),
            (15, "B", "D", 7),
            (15, "A", "New", 4),
        ]
    ]

    def forecasts():
        counts = []
        p, _, _ = paired_models(
            "australian-football",
            {2020: rows},
            2020,
            True,
            Baseline,
            partial(Verified, counts=counts),
            check_inputs=True,
        )
        assert counts == [2, 2, 4, 4, 4]
        np.testing.assert_array_equal(
            p[:, 1], compare(rows, "australian-football", opening=True, model_type=V54)[1][:, 2]
        )
        return p

    p = forecasts()
    np.testing.assert_array_equal(p[:2, 0], p[:2, 1])
    assert p[2, 1, 0] < p[2, 0, 0]
    # Sorted by pairing within each date. A–B is first and A–New is second.
    np.testing.assert_array_equal(p[3, 0], p[3, 1])
    # Reassign a fixture on the same date. Only the next date may use it.
    rows[2]["home"] = "C"
    edited = forecasts()
    np.testing.assert_array_equal(p[0], edited[0])
    np.testing.assert_array_equal(edited[2, 0], edited[2, 1])


def test_handball_venue_margins_use_only_matching_roles_and_reset_at_season_boundaries():
    from research.league_blend.handball_margins import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, a, margin=1, *, neutral=False, season="2020"):
        row = dict(
            home=h,
            away=a,
            home_score=10 + margin,
            away_score=10,
            neutral=str(int(neutral)),
            season=season,
        )
        return day_game(f"2020-01-{day:02}", row, 0)

    history = [
        game(1, "A", "C", -4),
        game(2, "D", "B", 2),
        game(3, "A", "B", 9, neutral=True),
        game(4, "B", "A", 3),
    ]
    model = Trial(sport="handball", promotion=True)
    old = Baseline(sport="handball", promotion=True)
    for result in history:
        model.learn_day([result])
        old.learn_day([result])
    current = game(5, "A", "B").contest
    scale = model._match(current).scale
    shift = 0.25 * (4**2 - 2**2) / (scale**2 * 5)
    assert model.adjustment(current) == pytest.approx(shift)
    q, a, p = model.components(current)
    quick, adaptive, before = old.components(current)
    assert (q, a, p.draw) == (quick, adaptive, before.draw)
    assert p.home / p.away == pytest.approx(before.home / before.away * np.exp(shift))
    for other in [
        game(5, "B", "A"),
        game(5, "A", "New"),
        game(5, "A", "B", neutral=True),
        game(5, "A", "B", season="next"),
    ]:
        assert model.components(other.contest) == old.components(other.contest)


def test_handball_margin_trial_holds_out_the_whole_day_and_preserves_non_handball_forecasts():
    from research.league_blend.handball_margins import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-04-{d:02}", home=h, away=a, season="2020", home_score=s, away_score=10)
        for d, h, a, s in [
            (1, "A", "C", 32),
            (1, "D", "B", 11),
            (3, "A", "B", 13),
            (3, "A", "C", 10),
            (4, "A", "B", 19),
        ]
    ]

    def replay_trial(sport):
        return paired_models(sport, {2020: rows}, 2020, True, Baseline, Trial, check_inputs=True)[0]

    other = replay_trial("soccer")
    np.testing.assert_array_equal(other[:, 0], other[:, 1])
    before = replay_trial("handball")
    assert before[0, 0, 0] != before[0, 1, 0]
    rows[3]["home_score"] = 40
    after = replay_trial("handball")
    np.testing.assert_array_equal(before[:2], after[:2])
    assert before[2, 1, 0] != after[2, 1, 0]


def test_basketball_gaps_use_original_probabilities_and_only_completed_dates():
    from research.league_blend.basketball_gaps import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-01-{day:02}", season="2020", home=h, away=a, home_score=m, away_score=0)
        for day, h, a, m in [
            (1, "A", "C", 8),
            (1, "B", "D", 4),
            (2, "A", "C", 3),
            (2, "B", "D", 2),
            (2, "C", "A", 5),
            (3, "A", "B", 9),
            (3, "A", "D", 6),
            (4, "A", "B", 5),
        ]
    ]
    p, _, _ = paired_models(
        "basketball", {2020: rows}, 2020, True, Baseline, Trial, check_inputs=True
    )
    np.testing.assert_array_equal(p[:3, 0], p[:3, 1])
    gaps = np.abs(p[:, 0, 0] - p[:, 0, 2])
    z = np.log(p[:, :, 0] / p[:, :, 2])
    first = 0.01 * (gaps[1] - gaps[0] - gaps[2])
    assert first != 0 and p[4, 0, 0] != p[4, 1, 0]
    np.testing.assert_allclose(z[3:, 1] - z[3:, 0], [first, first, first - 0.01 * gaps[4]])


def test_basketball_gaps_skip_missing_history_and_bound_the_season_effect():
    from research.league_blend.basketball_gaps import Baseline, Trial
    from statseye.any_sport import day_game

    model = Trial(sport="basketball")
    row = dict(season="2020", home="A", away="B", home_score=5, away_score=0)
    for day in (1, 2, 3):
        model.learn_day([day_game(f"2020-01-0{day}", row, 0)])
    model.gaps["2020", "A"] = 30.0

    def changes(**options):
        c = day_game("2020-01-04", row | options, 0).contest
        before = Baseline.components(model, c)[2]
        after = model.forecast(c)
        return np.log(after.home / after.away) - np.log(before.home / before.away)

    assert changes(season="2021") == changes(away="C") == 0
    assert changes(neutral="1") == pytest.approx(-0.15)
    assert changes(home="B", away="A") == pytest.approx(0.15)


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_basketball_v30_preserves_v29_history_even_when_no_predictions_were_requested(draws):
    from research.league_blend.basketball_gaps import Baseline, Verified
    from statseye.any_sport import day_game

    baseline, model = (cls(sport="basketball", draws=draws) for cls in (Baseline, Verified))
    row = dict(season="2020", home="A", away="B", home_score=5, away_score=0)
    for day, visitor in enumerate(("B", "C", "B", "C", "C", "B", "C"), 1):
        game = day_game(f"2020-01-{day:02}", row | dict(away=visitor), 0)
        baseline.learn_day([game])
        model.learn_day([game])
        assert baseline._form.totals == model._form.totals
    fixture = day_game("2020-01-08", row, 0).contest
    old, new = baseline.components(fixture), model.components(fixture)
    assert old[:2] == new[:2]
    assert old[2].draw == new[2].draw
    assert old[2].home > new[2].home
    assert baseline._match(fixture) == model._match(fixture)._replace(basketball_gap=0)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tour_week_measures_each_opponents_prior_week_and_expires_after_sixty_days(draws):
    from datetime import date, timedelta

    from research.league_blend.tour_week import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, a, neutral="1"):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral=neutral, season="2025")
        return day_game((date(2025, 1, 1) + timedelta(days=day)).isoformat(), row, 0)

    for reverse in (False, True):
        model = Trial(sport="tennis", draws=draws)
        model.learn_day([game(0, "C", "X")])
        model.learn_day([game(1, "D", "Y")])
        today = [game(8, "A", "D"), game(8, "C", "B"), game(8, "C", "Z")]
        model.learn_day(today[::-1] if reverse else today)
        fixture = game(68, "A", "B").contest
        assert model.fraction("A", fixture.at) == pytest.approx(1 / 3)
        # C last played eight days earlier. The other match today cannot count.
        assert model.fraction("B", fixture.at) == 0
        for other in (game(69, "A", "B"), game(10, "A", "New"), game(10, "A", "B", "0")):
            assert model.components(other.contest) == Baseline.components(model, other.contest)
        q, a, old = Baseline.components(model, fixture)
        quick, adaptive, new = model.components(fixture)
        assert (q, a, old.draw) == (quick, adaptive, new.draw)
        z = np.log(old.home / old.away)
        assert new.home > old.home
        assert np.log(new.home / new.away) == pytest.approx(z + min(0.15, abs(z) / 2) / 3)


def test_tour_week_history_comparison_excludes_unshared_windows_and_detects_reversed_boosts():
    from datetime import date

    from research.league_blend.tour_week import compare_histories, shared_window

    days = date(2026, 1, 1).toordinal() + np.array([66, 67, 68])
    p = np.array([[[0.6, 0, 0.4], [0.62, 0, 0.38]]] * 3)
    y = np.array([0, 0, 2])
    data = shared_window((days, p, y), 2026)
    np.testing.assert_array_equal(data[0], days[1:])
    old = p.copy()
    old[-1, 1] = old[-1, 0]
    other = shared_window((days, old, y), 2026)
    np.testing.assert_array_equal(compare_histories(data, other), [True, False])
    with pytest.raises(ValueError, match="different players"):
        compare_histories(data, (other[0], other[1][:, ::-1], other[2]))
    with pytest.raises(ValueError, match="Mismatched"):
        compare_histories(data, (other[0], other[1], other[2][::-1]))


@pytest.mark.parametrize("lag", [1, 3])
def test_tennis_v31_uses_the_date_of_a_loss_even_when_release_is_delayed(lag):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_losses import Baseline, Verified

    rows = [
        dict(
            date=f"2026-02-{d:02}",
            season="2026",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for d, h, a in [
            (1, "B", "Y"),
            (1, "C", "Z"),
            (5, "C", "A"),
            (6, "A", "B"),
            (8, "A", "B"),
            (10, "A", "B"),
        ]
    ]
    pairs = list(model_forecasts({2026: rows}, 2026, lag, (Baseline, Verified)))
    # The day-six win cancels the day-five loss only once released.
    # By day ten B's win on day one has expired and B's day-six loss counts.
    shifts = [0, -0.4 if lag == 1 else 0, -0.4 if lag == 3 else 0, 0.4]
    for (_, old, new, *_), shift in zip(pairs, shifts, strict=True):
        assert np.log(new.home / new.away) == pytest.approx(np.log(old.home / old.away) + shift)


def test_hockey_form_uses_unadjusted_surprises_and_decays_once_per_game_on_a_date():
    from research.league_blend.hockey_form import Baseline, Trial
    from research.league_blend.sports import paired_models

    def game(date, away, margin):
        return dict(
            date=date, season=date[:4], home="A", away=away, home_score=margin, away_score=0
        )

    rows = [
        game("2000-01-01", "B", 1),
        game("2000-01-01", "C", 1),
        game("2000-01-02", "B", 4),
        game("2000-01-03", "B", 3),
        game("2000-01-03", "B", 0),
        game("2000-01-04", "B", 1),
        game("2000-01-05", "C", 0),
    ]

    def replay_games():
        p, _, _ = paired_models(
            "ice-hockey",
            {2000: rows, 2001: [game("2001-01-01", "B", 2)]},
            2000,
            False,
            Baseline,
            Trial,
            check_inputs=True,
        )
        return p

    p = replay_games()
    np.testing.assert_array_equal(p[[0, 4, 5], 0], p[[0, 4, 5], 1])
    first = 1 - (p[0, 0, 0] - p[0, 0, 2])
    both = 1 - (p[1:3, 0, 0] - p[1:3, 0, 2]).sum()
    z = np.log(p[:, :, 0] / p[:, :, 2])
    np.testing.assert_allclose(
        z[1:4, 1] - z[1:4, 0], -0.02 * np.array([first, first, 0.85**2 * first + both])
    )
    rows[3]["home_score"] = 0
    edited = replay_games()
    np.testing.assert_array_equal(edited[:3], p[:3])
    assert not np.array_equal(edited[3], p[3])


def test_baseball_stage_restarts_counts_and_holds_back_doubleheaders():
    from research.league_blend.baseball_stage import Baseline, Trial
    from research.league_blend.paired import changed_picks
    from research.league_blend.sports import paired_models

    def game(date, margin):
        return dict(date=date, season=date[:4], home="A", away="B", home_score=margin, away_score=0)

    rows = [game("2020-04-01", 1), game("2020-04-02", 2)]
    later = [
        game("2021-04-01", 3),
        game("2021-04-02", 0),
        game("2021-04-02", 2),
        game("2021-04-03", 3),
    ]

    def forecasts():
        p, _, _ = paired_models(
            "baseball", {2020: rows, 2021: later}, 2021, False, Baseline, Trial, check_inputs=True
        )
        assert not changed_picks(p).any()
        return p

    p = forecasts()
    np.testing.assert_array_equal(p[0, 0], p[0, 1])
    np.testing.assert_array_equal(p[1], p[2])
    z = np.log(p[:, :, 0] / p[:, :, 2])
    expected = -0.25 * (1 - np.array([1, 1, 3]) / 20) * z[1:, 0]
    np.testing.assert_allclose(z[1:, 1] - z[1:, 0], np.clip(expected, -0.2, 0.2))
    later[1]["home_score"] = 5
    updated = forecasts()
    np.testing.assert_array_equal(updated[:3], p[:3])
    assert not np.array_equal(updated[3], p[3])


def test_baseball_stage_keeps_middle_games_and_tapers_toward_the_record():
    from research.league_blend.baseball_stage import Baseline, Trial
    from statseye.any_sport import day_game

    model = Trial(sport="baseball")
    for i in range(163):
        date = f"2021-{1 + i // 28:02}-{1 + i % 28:02}"
        result = day_game(date, dict(home="A", away="B", home_score=i % 3, away_score=1), 0)
        if i in (19, 20, 80, 81, 120, 160, 162):
            c = result.contest
            old = Baseline.components(model, c)[2]
            new = model.forecast(c)
            if 20 <= i <= 80:
                assert new == old
            else:
                target = model._match(c).baseball_target
                z = np.log(old.home / old.away)
                raw = -z / 80 if i == 19 else min(1, (i - 80) / 80) * (target - z) / 4
                limit = min(0.2, abs(z) / 2)
                assert np.log(new.home / new.away) == pytest.approx(z + np.clip(raw, -limit, limit))
                assert new != old and new.draw == old.draw
        model.learn_day([result])


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize(
    "sport,promotion", [("soccer", True), ("soccer", False), ("handball", True)]
)
def test_soccer_entry_checks_the_previous_season_and_current_appearances(sport, promotion, draws):
    from research.league_blend.soccer_entry import Baseline, Trial
    from statseye.any_sport import day_game

    base, trial = (cls(sport=sport, promotion=promotion, draws=draws) for cls in (Baseline, Trial))

    def play(date, *pairs):
        games = [
            day_game(date, dict(home=h, away=a, home_score=2, away_score=1), i)
            for i, (h, a) in enumerate(pairs)
        ]
        for model in (base, trial):
            model.learn_day(games)

    def compare_at(date, h, a, side):
        c = day_game(date, dict(home=h, away=a, home_score=0, away_score=0), 0).contest
        q, b, p = base.components(c)
        quick, adaptive, after = trial.components(c)
        assert (quick, adaptive, after.draw) == (q, b, p.draw)
        if sport == "soccer" and promotion and side:
            assert np.log(after.home / after.away) == pytest.approx(
                np.log(p.home / p.away) + 0.20 * side
            )
        else:
            assert p == after

    play("2018-01-01", ("A", "R"), ("B", "C"))
    play("2019-01-01", ("A", "B"), ("C", "D"))
    compare_at("2020-01-01", "A", "R", 0)
    play("2020-01-01", ("A", "R"), ("B", "New"))
    compare_at("2020-01-02", "R", "A", 1)
    compare_at("2020-01-02", "A", "New", -1)
    compare_at("2020-01-02", "R", "New", 0)
    compare_at("2020-01-02", "C", "New", 0)
    compare_at("2020-01-02", "A", "B", 0)
    compare_at("2021-01-02", "R", "A", 0)
    play("2020-01-02", ("R", "A"), ("A", "R"), ("R", "B"))
    compare_at("2020-01-03", "A", "R", -1)
    play("2020-01-03", ("A", "R"))
    compare_at("2020-01-04", "A", "R", 0)


def test_soccer_entry_reports_returning_teams_separately_without_observing_today():
    from research.league_blend.soccer_entry import evaluate

    def row(date, home, away):
        return dict(date=date, season=date[:4], home=home, away=away, home_score=1, away_score=0)

    seasons = {
        2018: [row("2018-01-01", "A", "R"), row("2018-01-01", "B", "C")],
        2019: [row("2019-01-01", "A", "B")],
        2020: [
            row("2020-01-01", "A", "R"),
            row("2020-01-01", "B", "New"),
            row("2020-01-02", "A", "New"),
            row("2020-01-02", "R", "B"),
        ],
    }

    def sample(restart):
        return evaluate(("development", "example", seasons, 2020, restart))[-1]

    values, affected, returning, _, expected, actual, _ = sample(False)
    np.testing.assert_array_equal(affected, [False, False, True, True])
    np.testing.assert_array_equal(returning[affected], [False, True])
    np.testing.assert_array_equal(actual[affected], [False, True])
    assert (expected[affected, 1] > expected[affected, 0]).all()
    assert not sample(True)[1].any()
    seasons[2020][2]["away_score"] = 3
    updated = sample(False)
    np.testing.assert_array_equal(expected, updated[4])
    np.testing.assert_array_equal(updated[5][affected], [True, True])
    assert not np.array_equal(values, updated[0])


def test_college_home_trial_counts_prior_hosts_on_complete_dates_only():
    from research.league_blend.college_home import Baseline, Verified
    from research.league_blend.sports import paired_models

    def game(day, h, a, neutral=False):
        return dict(
            date=f"2020-10-{day:02}",
            season="2020",
            home=h,
            away=a,
            home_score=7,
            away_score=0,
            neutral=str(int(neutral)),
        )

    rows = [
        game(1, "A", "B"),
        game(1, "C", "D"),
        game(1, "E", "F", True),
        game(2, "A", "C"),
        game(2, "B", "C"),
        game(2, "C", "D", True),
        game(3, "A", "E"),
        game(3, "B", "C"),
        game(3, "C", "New"),
        game(4, "C", "A"),
        game(5, "C", "A"),
    ]

    def forecasts():
        p, _, _ = paired_models(
            "college-football", {2020: rows}, 2020, True, Baseline, Verified, check_inputs=True
        )
        return p

    p = forecasts()
    z = np.log(p[:, :, 0] / p[:, :, 2])
    np.testing.assert_allclose(
        z[:, 1] - z[:, 0], [-0.4, -0.25, 0, -0.25, 0, 0, -0.25, 0], atol=1e-12
    )
    np.testing.assert_array_equal(p[[2, 4, 5, 7], 0], p[[2, 4, 5, 7], 1])
    rows[3]["home_score"] = 0
    rows[3]["away_score"] = 14
    edited = forecasts()
    np.testing.assert_array_equal(p[:3], edited[:3])
    assert not np.array_equal(p[3], edited[3])


def test_basketball_yesterday_uses_only_the_previous_day_and_the_current_season():
    from research.league_blend.basketball_yesterday import Trial
    from research.league_blend.basketball_yesterday_groups import group
    from statseye.any_sport import day_game

    def game(day, h, a, *, neutral="0", season="2020"):
        row = dict(home=h, away=a, season=season, home_score=5, away_score=2, neutral=neutral)
        return day_game(f"2020-01-{day:02}", row, 0)

    model = Trial(sport="basketball")
    model.learn_day([game(1, "Old", "X")])
    model.learn_day([game(2, "A", "X")])
    model.learn_day(
        [
            game(10, "B", "C"),
            game(10, "N", "D", neutral="1"),
            game(10, "M", "Z"),
            game(10, "Z", "M"),
        ]
    )

    def check(h, a, expected, label, day=11, **opts):
        c = game(day, h, a, **opts).contest
        assert model.shift(c) == expected
        assert group(model, c) == label

    check("A", "B", 0.10, "visitor_home")
    check("A", "C", -0.10, "visitor_away")
    check("A", "N", 0, "visitor_skipped")
    check("A", "M", 0, "visitor_skipped")
    check("Old", "B", 0, "visitor_skipped")
    check("New", "B", 0, "visitor_skipped")
    check("B", "A", 0, "host")
    check("B", "N", 0.10, "both")
    check("A", "B", 0, "other", neutral="1")
    check("A", "B", 0, "other", season="2021")
    check("A", "B", 0, "other", day=12)


def test_basketball_yesterday_preserves_training_draws_and_same_day_forecasts():
    from research.league_blend.basketball_yesterday import Baseline, Trial
    from research.league_blend.sports import paired_models

    rows = [
        dict(date=f"2020-01-{d:02}", season="2020", home=h, away=a, home_score=4, away_score=2)
        for d, h, a in [
            (1, "A", "C"),
            (1, "B", "D"),
            (2, "B", "C"),
            (3, "A", "B"),
            (3, "A", "C"),
            (4, "A", "B"),
            (6, "A", "B"),
        ]
    ]

    def replay():
        p, _, _ = paired_models(
            "basketball", {2020: rows}, 2020, True, Baseline, Trial, check_inputs=True
        )
        z = np.log(p[:, :, 0] / p[:, :, 2])
        np.testing.assert_allclose(z[:, 1] - z[:, 0], [0.10, 0.10, -0.10, 0.10, 0], atol=1e-12)
        return p

    original = replay()
    rows[3]["away_score"] = 11
    np.testing.assert_array_equal(original[:3], replay()[:3])


def test_basketball_yesterday_control_matches_v30_and_rejects_score_or_coverage_changes():
    import csv
    from pathlib import Path

    from research.league_blend import basketball_yesterday
    from research.league_blend.favorites import check_control

    with Path(basketball_yesterday.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.reader(f))
    check_control(rows, "basketball_gaps.csv")
    for column in (2, 3):
        changed = rows[1].copy()
        changed[column] = "0"
        with pytest.raises(ValueError, match="Basketball control"):
            check_control([rows[0], changed, *rows[2:]], "basketball_gaps.csv")


def test_handball_draws_change_only_after_the_first_draw_date_and_exclude_debuts():
    from research.league_blend.handball_draws import Baseline, Trial
    from research.league_blend.rare_draws import replay as draw_replay

    rows = [
        dict(date=f"2020-01-{day:02}", season="2020", home=h, away=a, home_score=m, away_score=20)
        for day, h, a, m in [
            (1, "A", "B", 22),
            (1, "C", "D", 21),
            (2, "A", "C", 20),
            (2, "B", "D", 19),
            (3, "B", "C", 19),
            (4, "A", "E", 22),
        ]
    ]

    def run():
        p, _, _, draws = draw_replay(
            {2020: rows}, 2020, True, sport="handball", models=(Baseline, Trial)
        )
        return p, draws

    p, draws = run()
    np.testing.assert_array_equal(draws, [0, 0, 1, 1])
    np.testing.assert_array_equal(p[[0, 1, 3], 0], p[[0, 1, 3], 1])
    assert p[2, 1, 1] < p[2, 0, 1]
    rows[2]["home_score"] = 24
    later, draws = run()
    np.testing.assert_array_equal(later[:2], p[:2])
    np.testing.assert_array_equal(later[:, 0], later[:, 1])
    assert not draws.any()


@pytest.mark.parametrize(
    "sport,mode",
    [("handball", "auto"), ("handball", "never"), ("handball", "allowed"), ("soccer", "auto")],
)
def test_handball_draws_keep_conditional_odds_and_explicit_modes(sport, mode):
    from research.league_blend.handball_draws import Baseline, Trial
    from statseye.any_sport import day_game

    model = Trial(sport=sport, draws=mode, promotion=True)
    for day, score in enumerate([24, 25, 21 if mode == "never" else 20, 19], 1):
        g = day_game(
            f"2020-01-0{day}", dict(home="A", away="B", home_score=score, away_score=20), 0
        )
        if day < 4:
            model.learn_day([g])
    q, a, p = Baseline.components(model, g.contest)
    quick, adaptive, trial = model.components(g.contest)
    assert (q, a) == (quick, adaptive)
    if (sport, mode) == ("handball", "auto"):
        assert trial.draw < p.draw
        assert p.home * trial.away == pytest.approx(trial.home * p.away)
    else:
        assert trial == p


def test_other_odds_preserve_draw_modes_named_sports_debuts_and_three_way_ties():
    from research.league_blend.other_odds import adjust
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def played(day, h="A", a="B"):
        row = dict(home=h, away=a, home_score=1, away_score=0)
        return day_game(f"2025-01-{day:02}", row, 0)

    for sport, mode in [
        ("other", "auto"),
        ("other", "allowed"),
        ("other", "never"),
        ("soccer", "auto"),
    ]:
        model = VERSIONS["v13"][1](sport=sport, draws=mode)
        for day in [1, 2, 3, 4]:
            model.learn_day([played(day)])
        debut = played(5, "New").contest
        p = model.forecast(debut)
        assert adjust(model, debut, p) == p
        c = played(5).contest
        p = model.forecast(c)
        revised = adjust(model, c, p)
        if (sport, mode) == ("other", "auto"):
            assert revised.draw == pytest.approx(0.6 * p.draw)
        else:
            assert revised == p
        tie = Chances(1 / 3, 1 / 3, 1 / 3)
        assert adjust(model, c, tie) == tie


def test_other_odds_use_final_win_chances_and_ignore_current_date_and_jump_labels():
    from research.league_blend import other_odds, unknown
    from research.league_blend.paired import changed_picks

    games, recent = league(1)

    def run(labels, factor=1):
        rows = [
            row | {k: str(factor * int(row[k])) for k in ("home_score", "away_score")}
            for row in games
        ]
        return unknown.replay(
            {0: rows}, 0, False, version="v13", recent=labels, trial=other_odds.adjust
        )

    meta, p = run(recent)
    assert meta[:, 2].any()
    assert not changed_picks(p).any()
    np.testing.assert_array_equal(run(())[1], p)
    np.testing.assert_allclose(run(recent, 10)[1], p, rtol=0, atol=1e-12)
    np.testing.assert_allclose(p[:, 0, 0] * p[:, 1, 2], p[:, 0, 2] * p[:, 1, 0], atol=1e-15)
    assert np.any(p[:, 0, 1] != p[:, 1, 1])
    games[24] = games[24] | dict(home_score="90", away_score="0")
    _, edited = run(recent)
    np.testing.assert_array_equal(p[:24], edited[:24])
    assert np.any(edited[24:] != p[24:])


def test_other_odds_require_all_favorites_preserved_even_when_accuracy_improves():
    from research.league_blend import other_odds, pooling

    meta = np.array([[24, 3, 0, 0, 1]])
    values = np.array([[[0.20, 0.7, 0, 0.10], [0.19, 0.6, 1, 0.09]]])
    with pytest.raises(ValueError, match="favorite"):
        pooling.report(
            "holdout", [(14400, meta, values)], banks=other_odds.BANKS, keep_favorites=True
        )


def test_automatic_draw_trials_reproduce_all_prior_controls_and_allow_extra_seeds(tmp_path):
    from research.league_blend.pooling import check_controls

    control = tmp_path / "previous.csv"
    control.write_text("full,all,200,0.2,0.6,0.7,0.1,0.18\n", encoding="utf-8")
    old = ["full", "all", "200", "0.2", "0.6", "0.7", "0.1", "0.16"]
    rows = [["holdout", *old[1:]], old]
    check_controls(rows, control)
    for column in range(7):
        broken = old.copy()
        broken[column] = "changed"
        with pytest.raises(ValueError, match="control"):
            check_controls([rows[0], broken], control)
    with pytest.raises(ValueError, match="control"):
        check_controls(rows + [old], control)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tour_wins_uses_pre_date_control_odds_and_expires_across_seasons(draws):
    from datetime import date, timedelta

    from research.league_blend.tour_wins import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home="A", away="B", neutral="1"):
        when = date(2025, 12, 29) + timedelta(days=day)
        row = dict(
            home=home, away=away, home_score=1, away_score=0, neutral=neutral, season=str(when.year)
        )
        return day_game(when.isoformat(), row, 0)

    for reverse in (False, True):
        model = Trial(sport="tennis", draws=draws)
        control = Baseline(sport="tennis", draws=draws)
        warmup = [game(0, "A", "X"), game(0, "Y", "B")]
        today = [game(1), game(1, "C", "A")]
        for m in (model, control):
            m.learn_day(warmup)
        p = control.forecast(today[0].contest)
        gap = p.home - p.away
        assert gap > 0
        for m in (model, control):
            m.learn_day(today[::-1] if reverse else today)
        assert model.record("A", today[0].contest.at) == 0
        fixture = game(15).contest
        assert model.record("A", fixture.at) == pytest.approx(gap / 4)
        assert model.record("B", fixture.at) == 0
        for other in (game(16), game(15, away="New"), game(15, neutral="0")):
            assert model.components(other.contest) == control.components(other.contest)
        q, a, old = control.components(fixture)
        quick, adaptive, new = model.components(fixture)
        assert (q, a, old.draw) == (quick, adaptive, new.draw)
        z = np.log(old.home / old.away)
        assert new.home > old.home
        assert np.log(new.home / new.away) == pytest.approx(z + 0.1 * gap * min(1, abs(z) / 0.3))
        assert model.forecast(game(15, "B", "A").contest) == pytest.approx(new[::-1])
        model.learn_day([game(15)])
        assert model.record("A", game(16).contest.at) == pytest.approx((old.home - old.away) / 3)


@pytest.mark.parametrize("lag", [1, 3])
def test_tour_wins_waits_for_upset_results_and_counts_earlier_losses(lag):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_wins import Baseline, Trial

    rows = [
        dict(
            date=f"2026-04-{day:02}",
            season="2026",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for day, h, a in [(1, "B", "A"), (1, "C", "D"), (4, "A", "B"), (5, "A", "B"), (7, "A", "B")]
    ]
    pairs = list(model_forecasts({2026: rows}, 2026, lag, (Baseline, Trial)))
    assert pairs[0][1] == pairs[0][2]
    _, old, new, *_ = pairs[1 if lag == 1 else 2]
    z = np.log(old.home / old.away)
    base = pairs[0][1]
    assert base.home < base.away
    shift = 0.1 * (base.home - base.away) * min(1, abs(z) / 0.3)
    assert shift < 0
    assert np.log(new.home / new.away) == pytest.approx(z + shift)
    if lag == 3:
        assert pairs[1][1] == pairs[1][2]


@pytest.mark.parametrize("draws", ["allowed", "auto", "never"])
@pytest.mark.parametrize("factor", [0.01, 1, 100])
def test_baseball_cycle_requires_an_unambiguous_large_result_and_four_later_games(draws, factor):
    from research.league_blend.baseball_cycle import Baseline, Trial
    from statseye.adapt import Played
    from statseye.any_sport import DAY, side
    from statseye.skill import Contest

    def game(d, margin=1, home="A", away="B", season="first"):
        c = Contest(str(d), d * DAY, season, side(home), side(away), True)
        return Played(c, factor * margin, (d + 1) * DAY)

    def fit(first, extra=()):
        model = Trial(sport="baseball", draws=draws)
        model.learn_day(first)
        model.learn_day([game(1), game(1, -2)])
        model.learn_day([game(2)])
        model.learn_day([game(3), *extra])
        return model

    model = fit([game(0, 6)])
    target = game(6).contest
    assert model.signal("A", target) == 1
    assert model.signal("B", target) == -1
    for g in (game(7), game(5), game(6, away="New"), game(6, season="next")):
        assert model.components(g.contest) == Baseline.components(model, g.contest)
    q, a, old = Baseline.components(model, target)
    quick, adaptive, p = model.components(target)
    assert (q, a, old.draw) == (quick, adaptive, p.draw)
    assert np.log(p.home / p.away) == pytest.approx(np.log(old.home / old.away) + 0.04)
    assert model.forecast(game(6, home="B", away="A").contest) == pytest.approx(p[::-1])
    for other in (
        fit([game(0)]),
        fit([game(0, 6), game(0, 7)]),
        fit([game(0, 6)], [game(3)]),
    ):
        assert other.signal("A", target) == 0
        assert other.components(target) == Baseline.components(other, target)


def test_baseball_cycle_withholds_all_current_date_results_and_handles_one_qualifier():
    from research.league_blend.baseball_cycle import Baseline, Trial
    from research.league_blend.sports import paired_models

    def game(day, margin, away):
        return dict(
            date=f"2020-06-{day:02}",
            season="2020",
            home="A",
            away=away,
            home_score=margin,
            away_score=0,
        )

    rows = [
        game(1, 8, "X"),
        *(game(d, 1, "B") for d in range(2, 6)),
        game(7, 1, "B"),
        game(7, 9, "B"),
    ]

    def paired_rows(sport):
        p, _, _ = paired_models(sport, {2020: rows}, 2020, True, Baseline, Trial, check_inputs=True)
        return p

    p = paired_rows("baseball")
    np.testing.assert_array_equal(p[:-2, 0], p[:-2, 1])
    np.testing.assert_array_equal(p[-1], p[-2])
    z = np.log(p[-1, :, 0] / p[-1, :, 2])
    assert z[1] - z[0] == pytest.approx(0.02)
    rows[-1]["home_score"] = 13
    np.testing.assert_array_equal(p, paired_rows("baseball"))
    other = paired_rows("basketball")
    np.testing.assert_array_equal(other[:, 0], other[:, 1])


@pytest.mark.parametrize("factor", [1, 100, 0.01])
def test_handball_schedule_refits_earlier_opponents_and_carries_only_once(factor):
    from research.league_blend.handball_schedule import Baseline, Trial
    from statseye.adapt import Played
    from statseye.any_sport import DAY, side
    from statseye.skill import Contest

    def game(day, home, away, season="first", neutral=True):
        c = Contest(str(day), day * DAY, season, side(home), side(away), neutral)
        return Played(c, factor, (day + 1) * DAY)

    model = Trial(sport="handball", draws="allowed")
    model.learn_day([game(0, "A", "B")])
    assert model.ratings == pytest.approx({"A": 0.25, "B": -0.25})
    # A did not play today. B's win still changes the value of A's win over B.
    model.learn_day([game(1, "B", "C")])
    assert model.ratings == pytest.approx({"A": 1 / 3, "B": 0, "C": -1 / 3})
    debut = game(2, "A", "New").contest
    assert model.components(debut) == Baseline.components(model, debut)

    def check(g, target):
        q, a, old = Baseline.components(model, g.contest)
        quick, adaptive, new = model.components(g.contest)
        assert (quick, adaptive, new.draw) == (q, a, old.draw)
        z = np.log(old.home / old.away)
        assert np.log(new.home / new.away) == pytest.approx(
            z + np.clip(0.1 * (target - z), -0.3, 0.3)
        )

    check(game(5, "A", "C", "next"), 1.3)
    check(game(3, "A", "C"), 2.0)
    check(game(3, "C", "A"), -2.0)
    check(game(3, "A", "C", neutral=False), 2.4)
    model.learn_day([game(5, "B", "New", "next")])
    check(game(6, "A", "C", "next"), 1.3)
    model.learn_day([game(6, "A", "C", "next")])
    assert model.ratings["A"] == pytest.approx((1 + 2 * 0.65 / 3) / 4)


def test_handball_schedule_keeps_all_forecasts_on_one_date_independent_of_the_results():
    from research.league_blend.handball_schedule import Baseline, Trial, previous_season_groups
    from research.league_blend.sports import paired_models

    def row(when, h, v):
        return dict(date=when, season=when[:4], home=h, away=v, home_score=2, away_score=1)

    past = [row("2010-09-01", "A", "B"), row("2010-09-02", "B", "C")]
    today = [row("2011-09-01", "A", "C"), row("2011-09-01", "A", "New")]
    seasons = {2010: past, 2011: [*today, row("2011-09-02", "C", "A")]}

    def replay_models(sport):
        return paired_models(sport, seasons, 2011, False, Baseline, Trial, check_inputs=True)

    p, y, years = replay_models("handball")
    season, outcome, returning = previous_season_groups(seasons, 2011, False)
    np.testing.assert_array_equal(season, years)
    np.testing.assert_array_equal(outcome, y)
    np.testing.assert_array_equal(returning, [1, 0, 1])
    np.testing.assert_array_equal(previous_season_groups(seasons, 2011, True)[2], [1])
    today[0]["away_score"] = 9
    new, _, _ = replay_models("handball")
    np.testing.assert_array_equal(p[:2], new[:2])
    assert not np.array_equal(p[2], new[2])
    other, _, _ = replay_models("soccer")
    np.testing.assert_array_equal(other[:, 0], other[:, 1])


@pytest.mark.parametrize(
    "win,draw,change",
    [
        (0.50, 0.25, 0),
        (0.54, 0.25, 0),
        (0.60, 0.20, 0.0044),
        (0.70, 0.20, 0.0052),
        (0.99, 0.25, -0.015),
        (0.75, 0.01, 0.015),
    ],
)
def test_soccer_gap_taper_cap_and_conditional_win_odds(win, draw, change):
    from research.league_blend.soccer_gap import adjust
    from statseye.adaptive import Chances

    before = Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))
    after = adjust(before)
    assert sum(after) == pytest.approx(1)
    assert after.draw == pytest.approx(draw + change)
    assert after.home / (1 - after.draw) == pytest.approx(win)
    assert after == pytest.approx(adjust(Chances(*before[::-1]))[::-1])
    if not change:
        assert before == after


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_gap_leaves_first_draw_date_neutral_games_and_debuts_unchanged(mode):
    from research.league_blend.soccer_gap import Baseline, Trial, adjust
    from statseye.any_sport import day_game

    def fixture(day, h, a, margin, neutral="0"):
        row = dict(home=h, away=a, home_score=3 + margin, away_score=3, neutral=neutral)
        return day_game(f"2018-09-{day:02}", row, 0)

    for sport in ("soccer", "handball"):
        old, trial = (cls(sport=sport, draws=mode, promotion=True) for cls in (Baseline, Trial))
        past = [fixture(1, "A", "C", 3), fixture(1, "D", "B", 2)]
        today = [fixture(3, "A", "B", int(mode == "never")), fixture(3, "C", "D", 2)]
        for model in (old, trial):
            model.learn_day(past)
        for match in today:
            assert old.components(match.contest) == trial.components(match.contest)
        for model in (old, trial):
            model.learn_day(today)
        for skip in [fixture(5, "A", "B", 2, "1"), fixture(5, "A", "New", 0)]:
            assert old.components(skip.contest) == trial.components(skip.contest)
        game = fixture(5, "A", "B", 1).contest
        q, a, p = old.components(game)
        quick, adaptive, changed = trial.components(game)
        assert (q, a) == (quick, adaptive)
        if sport != "soccer" or mode == "never":
            assert changed == p
        else:
            assert changed == pytest.approx(adjust(p))
            assert changed.draw != p.draw


def test_soccer_gap_reports_heavy_favorites_and_only_counts_changed_forecasts(monkeypatch):
    from research.league_blend import draw_edge, soccer_gap
    from statseye.adaptive import Chances

    before = [Chances(0.81, 0.15, 0.04), Chances(0.16, 0.2, 0.64), Chances(0.35, 0.3, 0.35)]
    pair = np.array([(p, soccer_gap.adjust(p)) for p in before])
    y = np.array([1, 0, 1])

    def forecasts(job, models):
        return "primary", True, "en.1", pair, y, np.array([10, 30, 31])

    monkeypatch.setattr(draw_edge, "forecasts", forecasts)
    record, groups = soccer_gap.compare(None)
    assert record[:3] == ("primary", True, "en.1")
    np.testing.assert_array_equal(groups[:, :2], [[1, 1], [1, 0]])
    np.testing.assert_allclose(groups[:, 2:4], pair[:2, :, 1])
    np.testing.assert_allclose(groups[:, 4:8], record[3][:2, 1] - record[3][:2, 0])
    pair[0, 1] = [0.83, 0.13, 0.04]
    with pytest.raises(ValueError, match="exceeded the cap"):
        soccer_gap.compare(None)


@pytest.mark.parametrize(
    "games,wins,expected",
    [
        (30, 15, 0),
        (40, 20, 0.25),
        (50, 15, -0.5),
        (50, 20, 0),
        (60, 33, 0.5),
        (70, 35, 1),
        (70, 21, -1),
        (80, 24, -1),
        (80, 40, 1),
        (80, 8, 0),
        (80, 60, 0),
    ],
)
def test_basketball_standings_use_this_seasons_record_and_taper(games, wins, expected):
    from research.league_blend.basketball_standings import Trial

    model = Trial(sport="basketball")
    model.results["s1", "A"] = [1] * wins + [0] * (games - wins)
    assert model.rating("s1", "A") == pytest.approx(expected)
    assert model.rating("s2", "A") is None


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_basketball_standings_wait_for_completed_dates_and_preserve_earlier_updates(mode):
    from research.league_blend.basketball_standings import Baseline, Verified
    from statseye.adapt import Played
    from statseye.any_sport import DAY, side
    from statseye.skill import Contest

    def game(i, h, v, score, season="first"):
        c = Contest(f"{h}-{v}-{i}", i * DAY, season, side(h), side(v), True)
        return Played(c, score, (i + 1) * DAY)

    old, new = (cls(sport="basketball", draws=mode) for cls in (Baseline, Verified))
    for i in range(70):
        home = 1 if i % 2 else -1
        if i < 2 and mode == "allowed":
            home = 0
        # B wins 21 games as the visitor. A earns 35 wins, counting two draws as one.
        batch = [game(i, "A", "X", home), game(i, "Y", "B", -1 if i % 10 < 3 else 1)]
        old.learn_day(batch)
        new.learn_day(batch[::-1])
    for skip in (game(71, "A", "New", 1), game(72, "A", "B", 1, "next")):
        assert old.components(skip.contest) == new.components(skip.contest)
    fixture = game(70, "A", "B", 1)
    q, a, p = old.components(fixture.contest)
    quick, adaptive, adjusted = new.components(fixture.contest)
    assert (quick, adaptive, adjusted.draw) == (q, a, p.draw)
    assert np.log(adjusted.home / adjusted.away) == pytest.approx(np.log(p.home / p.away) + 0.20)
    assert new.forecast(game(70, "B", "A", 1).contest) == pytest.approx(adjusted[::-1])
    batch = [fixture, game(70, "A", "Y", -1)]
    old.learn_day(batch)
    new.learn_day(batch[::-1])
    assert new._standings._value("first", "A") == pytest.approx(1)
    assert old._form.totals == new._form.totals
    assert old._gaps.totals == new._gaps.totals


@pytest.mark.parametrize(
    "study, control, old, new, picks, archive_picks",
    [
        ("basketball_standings", "basketball_gaps", "v33", "v34", (1, 4), (58, 43)),
        ("basketball_agreement", "basketball_standings", "v34", "v35", (27, 2), (24, 42)),
    ],
)
def test_basketball_snapshots_agree_with_both_versions_and_pick_totals(
    study, control, old, new, picks, archive_picks
):
    import csv
    from pathlib import Path

    from research.league_blend import home_week, surprises
    from research.league_blend.favorites import check_control

    folder = Path(home_week.__file__).parent

    def rows(name):
        with (folder / name).open(newline="") as f:
            return list(csv.reader(f))

    evaluation = rows(f"{study}.csv")
    wide = rows(f"{study}-archive.csv")
    check_control(evaluation, f"{control}.csv")
    home_week.verify_switches(wide, rows(f"{study}-switches.csv"))
    versions = [(old, 3), (new, 6)]
    surprises.check_archive(wide[-2:], versions)
    for version, offset in versions:
        nba = [row for row in evaluation if row[0] == "nba_recent"]
        snapshot = [row for row in rows(f"{version}.csv") if row[1] == "basketball"]
        assert len(nba) == len(snapshot) == 2
        for trial, sport in zip(nba, snapshot, strict=True):
            assert (trial[1], trial[2]) == (sport[0], sport[2])
            np.testing.assert_allclose(
                np.array(trial[offset : offset + 3], float),
                np.array(sport[3:], float),
                rtol=0,
                atol=5.1e-8,
            )
    histories = ("restart", "continuous")
    assert home_week.pick_changes(evaluation, ("nba_recent", "transfer")) == dict(
        zip(histories, picks, strict=True)
    )
    assert home_week.pick_changes(wide, ("basketball",)) == dict(
        zip(histories, archive_picks, strict=True)
    )


def test_basketball_rounding_tolerance_only_changes_the_affected_count(monkeypatch):
    from research.league_blend import surprises

    # One last-bit difference and one genuine shift across the 50% threshold.
    p = np.array(
        [
            [[0.6, 0, 0.4], [0.6 + 1e-16, 0, 0.4 - 1e-16]],
            [[0.49, 0, 0.51], [0.51, 0, 0.49]],
        ]
    )
    monkeypatch.setattr(surprises, "inputs", lambda *args: ("basketball", {}))
    monkeypatch.setattr(surprises, "form_labels", lambda *args: np.zeros(2, bool))
    monkeypatch.setattr(
        surprises, "paired_models", lambda *args, **kwargs: (p, np.array([0, 0]), [2023, 2023])
    )
    job = ("nba_recent", True, False)
    exact = surprises.evaluate(job)
    rounded = surprises.evaluate(job, affected_tolerance=1e-12)
    np.testing.assert_array_equal(exact[3], [True, True])
    np.testing.assert_array_equal(rounded[3], [False, True])
    np.testing.assert_array_equal(rounded[2], [False, True])
    for index in (0, 1, 2, 4):
        np.testing.assert_array_equal(exact[index], rounded[index])


def test_basketball_standings_changes_split_loss_by_favorite_with_joint_credit():
    from research.league_blend.standings_picks import summarize

    pair = np.array(
        [
            [[0.49, 0, 0.51], [0.52, 0, 0.48]],
            [[0.50, 0, 0.50], [0.51, 0, 0.49]],
            [[0.70, 0, 0.30], [0.65, 0, 0.35]],
        ]
    )
    values = scores(pair, np.array([2, 0, 0]))
    row = summarize(pair, values)
    assert list(map(float, row[:5])) == pytest.approx([2, 1.5, 1, 1.03, 0.52])
    diff = values[:, 1, :2] - values[:, 0, :2]
    assert list(map(float, row[5:7])) == pytest.approx(diff[:2].sum(0) / 3)
    assert list(map(float, row[7:])) == pytest.approx(diff[2] / 3)
    with pytest.raises(ValueError, match="changed favorite"):
        summarize(pair[-1:], values[-1:])


@pytest.mark.parametrize("reverse", [False, True])
def test_basketball_venue_counts_twenty_results_and_shares_a_split_date(reverse):
    from research.league_blend.basketball_venue import Trial
    from statseye.any_sport import day_game

    def game(i, team, other, margin):
        row = dict(home=team, away=other, season="S", home_score=100 + margin, away_score=100)
        return day_game(f"2020-01-{i:02}", row, i)

    model = Trial(sport="basketball")
    model.learn_day([game(1, "A", "X", 10)])
    batch = [game(2, "A", "X", 50), game(2, "A", "Y", -10)]
    model.learn_day(batch[::-1] if reverse else batch)
    for i in range(3, 22):
        model.learn_day([game(i, "B", "A", -5)])
    # Exclude day 1. The 20th slot shares day 2's capped +2 and -1.
    assert model.rating("S", "A", 10) == pytest.approx((19 * 0.5 + 0.5) / 24)
    assert model.rating("S", "B", 10) == pytest.approx(-19 * 0.5 / 23)
    assert model.rating("next", "A", 10) is None


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("sign", [-1, 1])
def test_basketball_venue_sums_margins_and_preserves_other_forecasts(draws, sign):
    from research.league_blend.basketball_venue import Baseline, Trial
    from statseye.any_sport import day_game

    def game(i, home, away, neutral="0", season="S"):
        row = dict(
            home=home,
            away=away,
            home_score=100 + sign * 10,
            away_score=100,
            neutral=neutral,
            season=season,
        )
        return day_game(f"2020-01-{i:02}", row, i)

    old, new = (cls(sport="basketball", draws=draws) for cls in (Baseline, Trial))
    for i in range(1, 7):
        batch = [game(i, "A", "X"), game(i, "B", "Y", "1")]
        old.learn_day(batch)
        new.learn_day(batch[::-1])
    for fixture in [
        game(7, "A", "B", "1"),
        game(7, "A", "New"),
        game(7, "A", "B", season="next"),
        game(7, "A", "Y"),
    ]:
        assert new.components(fixture.contest) == old.components(fixture.contest)
    for home, away in (("A", "B"), ("B", "A")):
        c = game(7, home, away).contest
        q, a, p = old.components(c)
        quick, adaptive, shifted = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, shifted.draw)
        assert np.log(shifted.home / shifted.away) == pytest.approx(
            np.log(p.home / p.away) + sign * 0.15
        )
    batch = [game(7, "A", "B"), game(7, "A", "Y")]
    new.learn_day(batch)
    old.learn_day(batch)
    assert new._gaps.totals == old._gaps.totals
    assert new._form.totals == old._form.totals
    assert new._standings.records == old._standings.records


def test_basketball_venue_matches_games_across_histories_and_separates_extra_dates():
    from research.league_blend.venue_picks import breakdown

    flip = [[0.49, 0, 0.51], [0.52, 0, 0.48]]
    same = [[0.60, 0, 0.40], [0.59, 0, 0.41]]
    restart = (["a", "b", "c"], np.array([flip, flip, same]), np.array([0, 2, 0]))
    continuous = (
        ["extra", "b", "c", "a"],
        np.array([flip, same, flip, flip]),
        np.array([2, 2, 0, 0]),
    )
    assert breakdown(restart, continuous) == [
        ["restart", "both", "1", "1"],
        ["restart", "this_history_only", "1", "-1"],
        ["continuous", "both", "1", "1"],
        ["continuous", "this_history_only", "1", "1"],
        ["continuous", "extra_games", "1", "-1"],
    ]
    with pytest.raises(ValueError, match="duplicate"):
        breakdown(restart, (["a", "a", "b", "c"], *continuous[1:]))
    with pytest.raises(ValueError, match="Missing continuous"):
        breakdown(restart, (["d", "b", "c", "extra"], *continuous[1:]))
    with pytest.raises(ValueError, match="Mismatched"):
        breakdown(restart, (*continuous[:2], np.array([2, 0, 0, 0])))


@pytest.mark.parametrize("combined", [-2.0, -0.5, 0.0, 0.5, 2.0])
@pytest.mark.parametrize("quick", [-1, 0, 1])
@pytest.mark.parametrize("adaptive", [-1, 0, 1])
def test_basketball_agreement_needs_both_components_to_back_the_boost(combined, quick, adaptive):
    from research.league_blend.basketball_agreement import Trial
    from statseye.adaptive import Chances

    def prediction(sign):
        return Chances(0.3 + sign * 0.1, 0.4, 0.3 - sign * 0.1)

    expected = (
        0
        if quick * combined > 0 and adaptive * combined > 0
        else np.clip(0.15 * combined, -0.15, 0.15)
    )
    assert Trial.shift(combined, prediction(quick), prediction(adaptive)) == pytest.approx(expected)


@pytest.mark.parametrize("sign", [1, -1])
@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_agreement_keeps_the_control_or_the_whole_venue_adjustment(sign, draws):
    from research.league_blend.basketball_agreement import Baseline, Verified
    from research.league_blend.basketball_venue import Trial as Venue
    from statseye.any_sport import day_game

    def game(i, h, v, **options):
        row = dict(home=h, away=v, home_score=100 + sign * 10, away_score=100, season="S")
        return day_game(f"2022-01-{i:02}", row | options, i)

    old, venue, new = (cls(sport="basketball", draws=draws) for cls in (Baseline, Venue, Verified))
    for i in range(1, 7):
        batch = [game(i, "A", "X"), game(i, "B", "Y")]
        old.learn_day(batch)
        venue.learn_day(batch)
        new.learn_day(batch[::-1])
    for g in (
        game(7, "A", "X", neutral="1"),
        game(7, "A", "B", season="next"),
        game(7, "New", "Y"),
    ):
        assert old.components(g.contest) == new.components(g.contest)
    c = game(7, "A", "B").contest
    q, a, p = old.components(c)
    proposed = venue.forecast(c)
    assert p != proposed
    assert (q.home > q.away) == (sign == 1)
    assert a.home > a.away
    quick, adaptive, adjusted = new.components(c)
    assert (quick, adaptive, adjusted.draw) == (q, a, p.draw)
    assert adjusted == pytest.approx(p if sign == 1 else proposed)
    batch = [game(7, "A", "B"), game(7, "A", "Y")]
    old.learn_day(batch)
    new.learn_day(batch[::-1])
    assert new._standings.records == old._standings.records
    assert new._form.totals == old._form.totals
    assert new._gaps.totals == old._gaps.totals


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_openers_only_shift_decisive_odds_until_a_team_has_five_games(draws):
    from research.league_blend.basketball_openers import Baseline, Trial
    from statseye.any_sport import day_game

    def game(i, h, v, **options):
        row = dict(home=h, away=v, home_score=106, away_score=100, season="S")
        return day_game(f"2022-01-{i:02}", row | options, i)

    old, new = (cls(sport="basketball", draws=draws) for cls in (Baseline, Trial))
    for count in range(1, 6):
        batch = [game(count, "A", "X"), game(count, "Y", "B")]
        old.learn_day(batch)
        new.learn_day(batch[::-1])
        day = count + 1
        for g in (
            game(day, "A", "B", neutral="1"),
            game(day, "A", "B", season="next"),
            game(day, "New", "B"),
            game(day, "A", "Y"),
        ):
            assert new.components(g.contest) == old.components(g.contest)
        for h, v, sign in (("A", "B", 1), ("B", "A", -1)):
            c = game(day, h, v).contest
            q, a, p = old.components(c)
            quick, adaptive, actual = new.components(c)
            assert (quick, adaptive, actual.draw) == (q, a, p.draw)
            shift = np.log(actual.home / actual.away) - np.log(p.home / p.away)
            assert shift == pytest.approx(sign * (5 - count) * 0.04)
            assert sum(actual) == pytest.approx(1.0)
        assert new._form.totals == old._form.totals
        assert new._gaps.totals == old._gaps.totals


@pytest.mark.parametrize("reverse", [False, True])
def test_basketball_openers_count_all_games_on_a_date_and_exclude_mixed_and_neutral_runs(reverse):
    from research.league_blend.basketball_openers import Trial
    from statseye.any_sport import day_game

    model = Trial(sport="basketball")
    games = [
        day_game(
            "2022-01-01",
            dict(home=h, away=v, home_score=101, away_score=100, season="S", neutral=neutral),
            i,
        )
        for i, (h, v, neutral) in enumerate(
            [("A", "B", "0"), ("B", "C", "0"), ("A", "D", "1"), ("D", "C", "0")], 1
        )
    ]
    model.learn_day(games[::-1] if reverse else games)
    assert [model._bonus("S", name) for name in "ABCDE"] == [0, 0, -0.06, 0, None]


def test_basketball_openers_reproduce_the_change_in_both_early_archive_windows():
    import csv
    from pathlib import Path

    folder = Path(archive.__file__).parent

    def rows(name):
        with (folder / name).open(newline="") as f:
            return {r["sample"]: r for r in csv.DictReader(f) if r.get("model", "Blend") == "Blend"}

    old = rows("archive-v34.csv")
    current = rows("archive-v35.csv")
    data = rows("basketball_openers-openings.csv")
    for window in ("2-19", "20-99"):
        step = data[f"{window} v34-v35"]
        trial = data[f"{window} v35-trial"]
        n = int(step["games"])
        total = int(old[window]["games"])
        assert int(current[window]["games"]) == total
        assert int(trial["games"]) == n
        # Only basketball changed. The archive reports all sports to seven places.
        for metric in ("half_brier", "log_loss", "correct"):
            assert step["trial_" + metric] == trial["base_" + metric]
            change = float(step["trial_" + metric]) - float(step["base_" + metric])
            observed = float(current[window][metric]) - float(old[window][metric])
            assert n * change / total == pytest.approx(observed, abs=1.01e-7)
        assert float(trial["log_odds_slope"]) > 0
    for step in ("v34-v35", "v35-trial"):
        pooled = data[f"20-99 {step}"]
        parts = [
            r
            for key, r in data.items()
            if key.startswith("20-99 ") and key.endswith(" " + step) and key != pooled["sample"]
        ]
        for field in ("games", "changed_picks", "net_picks", "affected"):
            assert sum(int(r[field]) for r in parts) == int(pooled[field])
        for field in ("base_half_brier", "base_log_loss", "trial_half_brier", "trial_log_loss"):
            mean = sum(int(r["games"]) * float(r[field]) for r in parts) / int(pooled["games"])
            assert mean == pytest.approx(float(pooled[field]), abs=1e-9)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_baseball_schedule_matches_trial_on_complete_dates_and_keeps_component_forecasts(draws):
    from datetime import date, timedelta

    from research.league_blend.baseball_schedule import Baseline, Verified
    from statseye.any_sport import day_game

    def game(day, h, v, margin, index=0):
        row = dict(home=h, away=v, home_score=4 + margin, away_score=4)
        return day_game(day, row, index)

    old, new = (cls(sport="baseball", draws=draws) for cls in (Baseline, Verified))
    for day in ("2020-01-01", "2020-01-02", "2021-01-01", "2022-01-01"):
        batch = [
            game(day, "A", "X", 3),
            game(day, "A", "X", -1, 1),
            game(day, "B", "Y", -2, 2),
        ]
        if old.prior:
            first, second = [new.components(g.contest) for g in batch[:2]]
            assert first == second
            assert new.components(game(day, "A", "New", 2).contest) == old.components(
                game(day, "A", "New", 2).contest
            )
        old.learn_day(batch)
        new.learn_day(batch[::-1])
        tomorrow = date.fromisoformat(day) + timedelta(days=1)
        fixture = game(tomorrow.isoformat(), "A", "B", 1).contest
        q, a, p = old.components(fixture)
        quick, adaptive, current = new.components(fixture)
        assert (q, a, p.draw) == (quick, adaptive, current.draw)
        assert p != current
        assert [x == max(p) for x in p] == [x == max(current) for x in current]


def test_baseball_schedule_scores_agree_with_prior_and_current_snapshots():
    import csv
    from pathlib import Path

    from research.league_blend.baseball_load import control

    def rows(name):
        with Path(archive.__file__).with_name(name).open(newline="") as f:
            return list(csv.reader(f))

    study = rows("baseball_schedule.csv")
    control(study)
    assert len(study) == 9
    for row in study[1:]:
        assert row[5] == row[8]
        assert row[9:] == ["0", "0"]
        if row[0].endswith("-all"):
            assert float(row[6]) < float(row[3])
            assert float(row[7]) < float(row[4])
    recent = [row for row in study[1:] if row[0] == "recent-all"]
    for version, offset in (("v35", 3), ("v36", 6)):
        sample = [row for row in rows(f"{version}.csv") if row[1] == "baseball"]
        assert len(sample) == len(recent) == 2
        for scored, expected in zip(recent, sample, strict=True):
            assert (scored[1], scored[2]) == (expected[0], expected[2])
            np.testing.assert_allclose(
                np.array(scored[offset : offset + 3], float),
                np.array(expected[3:], float),
                rtol=0,
                atol=5.1e-8,
            )


@pytest.mark.parametrize("sign", [-1, 1])
def test_baseball_weights_bound_includes_interior_clipping_points_and_fixed_games(sign):
    from research.league_blend.baseball_weights import log_bound

    # The first two shifts enter their cap at 1/4 and exit at 3/4.
    # Their total tangent change stops at -0.20. The minimum change
    # per unit weight occurs at 3/4, before the trial endpoint.
    path = np.array(
        [
            [-0.2 * sign, 0.4 * sign, 0.1, -0.5 * sign],
            [0.2 * sign, -0.4 * sign, 0.1, 0.5 * sign],
            [0.1, 0, 0.2, -0.2],
            [0, 1, 0, 0.3],
            [0, 0.1, 0.2, 0],
        ]
    )
    assert log_bound(path) == pytest.approx(-0.2 / (0.75 * 5))
    assert log_bound(path[2:]) == 0


def test_baseball_weights_share_the_interaction_and_recover_the_full_loss_change():
    from research.league_blend.baseball_weights import contributions

    # Wins add 1. Margins add 2 on their own, opponents 4, and the
    # interaction contributes 6. Split the interaction equally.
    values = np.array([0, 1, 3, 5, 13])[None, :, None] * np.array([1, -2, 0])
    parts = contributions(values)
    np.testing.assert_array_equal(parts[0, :, 0], [1, 5, 7])
    np.testing.assert_array_equal(parts.sum(1), values[:, -1] - values[:, 0])


@pytest.mark.parametrize("neutral", [False, True])
def test_baseball_weights_recover_v36_and_change_only_the_win_term(neutral):
    from research.league_blend.baseball_weights import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, margin, index):
        row = dict(
            home=home, away=away, home_score=4 + margin, away_score=4, neutral=str(int(neutral))
        )
        return day_game(day, row, index)

    variants, paths = [], []
    baseline = Baseline(sport="baseball")
    trial = Trial(sport="baseball", variants=variants, paths=paths)
    batch = [game("2020-01-01", "A", "X", 2, 1), game("2020-01-01", "B", "Y", -1, 2)]
    baseline.learn_day(batch)
    trial.learn_day(batch[::-1])
    c = game("2020-01-02", "A", "B", 2, 1).contest
    q, a, expected = baseline.components(c)
    quick, adaptive, new = trial.components(c)
    assert (quick, adaptive, new.draw) == (q, a, expected.draw)
    assert variants[-1][-1] == pytest.approx(expected)
    w, m, wo, mo = trial.targets(c)
    edge = 0 if neutral else 0.16
    assert w == pytest.approx(edge + 4 / 61)
    assert m == pytest.approx(edge + 6 / (61 * trial._adaptive._scale))
    assert wo - edge == pytest.approx((w - edge) * 60 / 61)
    assert mo - edge == pytest.approx((m - edge) * 60 / 61)
    old = variants[-1][0]
    z = np.log(old.home / old.away)
    assert paths[-1] == pytest.approx((((wo + mo) / 2 - z) / 8, (wo - z) / 16))
    cap = min(abs(z) / 2, 0.2)
    assert np.log(new.home / new.away) == pytest.approx(z + np.clip(sum(paths[-1]), -cap, cap))
    debut = game("2020-01-02", "New", "B", 1, 2).contest
    assert trial.components(debut) == baseline.components(debut)
    assert paths[-1] == (0, 0)


def test_baseball_weight_results_match_both_versions_and_rule_out_smaller_moves_after_swings():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_weights

    with Path(baseball_weights.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.reader(f))
    baseball_weights.check_control(rows[:-2])
    assert [row[:3] for row in rows[-2:]] == [
        ["pooled-swing", "restart", "7107"],
        ["pooled-swing", "continuous", "7107"],
    ]
    for data in rows[1:]:
        row = dict(zip(rows[0], data, strict=True))
        for loss, suffix in [("half_brier", "brier"), ("log_loss", "log")]:
            change = float(row[f"base_{loss}"]) - float(row[f"v35_{loss}"])
            parts = sum(float(row[f"{key}_{suffix}"]) for key in ("wins", "margins", "opponents"))
            assert change == pytest.approx(parts, abs=1.01e-9)
        log_change = float(row["trial_log_loss"]) - float(row["base_log_loss"])
        assert float(row["log_lower_bound"]) <= log_change + 1.01e-9
        if row["sample"].endswith("-swing"):
            assert float(row["log_lower_bound"]) > 0
        assert row["base_correct"] == row["trial_correct"]


@pytest.mark.parametrize("factor", [1, 10])
@pytest.mark.parametrize("draws", ["never", "auto", "allowed"])
def test_hockey_losses_use_todays_scale_and_skip_equal_thresholds_and_debuts(factor, draws):
    from research.league_blend.hockey_losses import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, margin, i=0, season="S"):
        row = dict(
            home=home,
            away=away,
            home_score=factor * (3 + margin),
            away_score=factor * 3,
            neutral="1",
            season=season,
        )
        return day_game(f"2000-01-{day:02}", row, i)

    old, trial = (cls(sport="ice-hockey", draws=draws) for cls in (Baseline, Trial))
    batch = [game(1, "A", "X", -3), game(1, "B", "Y", 3, 1)]
    batch.extend(game(1, f"C{i}", f"D{i}", m, i) for i, m in enumerate([3, 1, 1, 1, 1, 1], 2))
    for model in (old, trial):
        model.learn_day(batch)
    # A's loss equals exactly 1.5 times the initial RMS of two.
    c = game(2, "A", "B", 1).contest
    assert trial.shift(c) == 0
    assert trial.components(c) == old.components(c)
    # Unrelated results lower the scale. All prior losses are reconsidered.
    for model in (old, trial):
        model.learn_day([game(2, "C2", "D2", 1)])
    c = game(3, "A", "B", 1).contest
    q, a, p = old.components(c)
    quick, adaptive, new = trial.components(c)
    assert (quick, adaptive, new.draw) == (q, a, p.draw)
    assert np.log(new.home / new.away) - np.log(p.home / p.away) == pytest.approx(-0.2 / 11)
    assert trial.shift(game(3, "B", "A", 1).contest) == pytest.approx(0.2 / 11)
    for g in (game(3, "A", "New", 1), game(3, "A", "B", 1, season="next")):
        assert trial.components(g.contest) == old.components(g.contest)


def test_hockey_losses_hold_back_doubleheaders_and_include_wins_and_ties_in_the_record():
    from research.league_blend.hockey_losses import Baseline, Trial
    from research.league_blend.sports import paired_models

    def row(day, home, away, margin):
        return dict(
            date=f"2001-02-{day:02}",
            season="2001",
            home=home,
            away=away,
            home_score=6 + margin,
            away_score=6,
        )

    rows = [row(1, "A", "X", -6), row(1, "B", "Y", 1), row(1, "C", "D", 1)]
    rows.extend([row(2, "A", "B", 0), row(2, "A", "B", 1), row(3, "A", "B", 1)])

    def play():
        return paired_models(
            "ice-hockey", {2001: rows}, 2001, True, Baseline, Trial, check_inputs=True
        )[0]

    p = play()
    np.testing.assert_array_equal(p[0], p[1])
    odds = np.log(p[:, :, 0] / p[:, :, 2])
    np.testing.assert_allclose(odds[:, 1] - odds[:, 0], -0.2 / np.array([11, 11, 13]))
    rows[3]["home_score"] = 0
    edited = play()
    np.testing.assert_array_equal(edited[:2], p[:2])
    assert not np.array_equal(edited[2], p[2])


def test_hockey_loss_snapshots_match_both_versions_and_meet_the_pick_requirement():
    import csv
    from pathlib import Path

    from research.league_blend import hockey_losses

    folder = Path(hockey_losses.__file__).parent

    def rows(name):
        with (folder / name).open(newline="") as f:
            return list(csv.reader(f))

    study = rows("hockey_losses.csv")
    hockey_losses.check_control(study)
    for version, offset in (("v36", 3), ("v37", 6)):
        reference = [r for r in rows(f"{version}.csv") if r[1] == "ice-hockey"]
        primary = [r for r in study if r[0] == "primary"]
        assert len(reference) == len(primary) == 2
        for expected, actual in zip(reference, primary, strict=True):
            assert (expected[0], expected[2]) == (actual[1], actual[2])
            np.testing.assert_allclose(
                np.array(actual[offset : offset + 3], float),
                np.array(expected[3:], float),
                rtol=0,
                atol=5.1e-8,
            )
    for history, net in (("restart", 1), ("continuous", 9)):
        samples = {r[0]: r for r in study if r[1] == history}
        for label in ("primary", "transfer"):
            r = samples[label]
            assert float(r[6]) < float(r[3]) and float(r[7]) < float(r[4])
        for col in (2, 9, 10, 11):
            assert int(samples["transfer"][col]) == sum(
                int(samples[k][col]) for k in ("seventies", "later")
            )
        assert sum(int(samples[k][9]) for k in ("primary", "transfer")) == net


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_handball_away_counts_a_fortnight_in_the_current_season_and_limits_the_shift(mode):
    from research.league_blend.handball_away import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, neutral="0", season="first"):
        row = dict(home=h, away=v, home_score=4, away_score=2, neutral=neutral, season=season)
        return day_game(f"2010-10-{day:02}", row, 0)

    model = Trial(sport="handball", draws=mode, promotion=True)
    for day in (1, 2, 3):
        model.learn_day([game(day, "A", "B")])
    model.learn_day([game(4, "A", "B", neutral="1")])

    def check(g, expected):
        c = g.contest
        assert model.adjustment(c) == pytest.approx(expected)
        q, a, p = Baseline.components(model, c)
        quick, adaptive, trial = model.components(c)
        assert (quick, adaptive, trial.draw) == (q, a, p.draw)
        assert trial.home / trial.away == pytest.approx(p.home / p.away * np.exp(expected))
        if expected == 0:
            assert trial == p

    check(game(15, "B", "A"), 0.20)
    check(game(15, "A", "B"), -0.20)
    check(game(15, "B", "A", neutral="1"), 0)
    check(game(15, "B", "New"), 0)
    check(game(17, "B", "A"), 0.10)
    check(game(18, "B", "A"), 0)
    model.learn_day([game(6, "C", "B", season="second")])
    check(game(7, "B", "A", season="second"), 0)
    check(game(7, "B", "C", season="second"), 0.10)


def test_handball_away_holds_back_the_whole_date_and_leaves_other_sports_unchanged():
    from research.league_blend.handball_away import Baseline, Trial
    from research.league_blend.sports import paired_models

    def row(day, h, v):
        return dict(
            date=f"2012-10-{day:02}", season="2012", home=h, away=v, home_score=2, away_score=1
        )

    rows = [
        row(1, "A", "B"),
        row(2, "C", "D"),
        row(3, "A", "C"),
        row(3, "C", "A"),
        row(4, "A", "B"),
    ]

    def replay_pairs(sport):
        return paired_models(sport, {2012: rows}, 2012, True, Baseline, Trial, check_inputs=True)[0]

    p = replay_pairs("handball")
    np.testing.assert_array_equal(p[:2, 0], p[:2, 1])
    # A and B each have one previous away game, including A's second game on day 3.
    np.testing.assert_array_equal(p[2, 0], p[2, 1])
    rows[3]["away"] = "D"
    updated = replay_pairs("handball")
    assert updated[2, 1, 0] < updated[2, 0, 0]
    for sport in ("soccer", "basketball", "ice-hockey"):
        other = replay_pairs(sport)
        np.testing.assert_array_equal(other[:, 0], other[:, 1])


def test_handball_away_disagreements_use_archive_thresholds_and_split_credit(capsys):
    from research.league_blend.handball_away import disagreements

    home, away, tied = (0.6, 0.1, 0.3), (0.3, 0.1, 0.6), (0.45, 0.1, 0.45)
    audit = [(home, 2), (tied, 19), (away, 20), (home, 21)]
    forecasts = np.array([[away, home], [home, home], [tied, away], [home, away]])
    outcomes = np.array([0, 0, 2, 0])

    for restart, expected in [
        (True, "different 3 revised 2 correct 2.5 1.5 3.0"),
        (False, "different 1 revised 1 correct 1.0 0.5 1.0"),
    ]:
        disagreements(forecasts, outcomes, audit, restart)
        assert capsys.readouterr().out.splitlines() == [
            expected,
            "same 1 revised 1 correct 1.0 1.0 0.0",
        ]


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_ratings_require_twenty_results_and_reuse_only_the_last_season(mode):
    from research.league_blend.soccer_ratings import Baseline, Trial
    from statseye.any_sport import day_game

    def fixture(day, home="A", away="B", season="one", neutral=False):
        row = dict(
            home=home,
            away=away,
            home_score=3,
            away_score=1,
            season=season,
            neutral=str(int(neutral)),
        )
        return day_game(f"2010-10-{day:02}", row, 0)

    old, trial = (cls(sport="soccer", draws=mode) for cls in (Baseline, Trial))

    def learn(g):
        old.learn_day([g])
        trial.learn_day([g])

    for day in range(1, 20):
        learn(fixture(day))
    assert old.components(fixture(20).contest) == trial.components(fixture(20).contest)
    learn(fixture(20))
    debut = fixture(21, away="New").contest
    assert trial.components(debut) == old.components(debut)

    def check(game, target):
        q, a, p = old.components(game)
        quick, adaptive, adjusted = trial.components(game)
        assert (q, a, p.draw) == (quick, adaptive, adjusted.draw)
        z = np.log(p.home / p.away)
        assert adjusted != p
        assert np.log(adjusted.home / adjusted.away) == pytest.approx(
            z + np.clip(0.15 * (target - z), -0.25, 0.25)
        )

    # Twenty identical games shrink the difference by 40 / (40 + 10).
    gap = 0.8 * (2 - 0.45)
    check(fixture(21).contest, gap + 0.45)
    check(fixture(21, season="two", neutral=True).contest, 0.9 * gap)
    check(fixture(21, "B", "A", season="two", neutral=True).contest, -0.9 * gap)
    learn(fixture(21, "C", "D", season="two"))
    check(fixture(22, season="two").contest, 0.9 * gap + 0.45)
    check(fixture(22, season="three").contest, 0.45)


def test_soccer_ratings_refit_previous_opponents_and_hold_out_the_whole_date():
    from research.league_blend.soccer_ratings import Baseline, Trial
    from research.league_blend.sports import paired_models
    from statseye.any_sport import day_game

    def row(day, h, a):
        return dict(
            date=f"2010-10-{day:02}", home=h, away=a, home_score=3, away_score=1, neutral="1"
        )

    model = Trial(sport="soccer")
    for day, h, v in [(1, "A", "B"), (2, "B", "C")]:
        game = row(day, h, v)
        model.learn_day([day_game(game["date"], game, 0)])
        # B's second match changes A's rating without a new match for A.
        np.testing.assert_allclose(model.ratings["A"], [2 / (13 - day), 0])
    rows = [row(d, "A", "B") for d in range(1, 21)]
    rows.extend([row(21, "B", "A"), row(21, "A", "B"), row(22, "B", "A")])

    def run(sport):
        pair, _, _ = paired_models(
            sport, {2010: rows}, 2010, True, Baseline, Trial, check_inputs=True
        )
        return pair

    p = run("soccer")
    rows[-3]["away_score"] = 15
    updated = run("soccer")
    np.testing.assert_array_equal(p[:-1], updated[:-1])
    assert not np.array_equal(p[-1], updated[-1])
    other = run("handball")
    np.testing.assert_array_equal(other[:, 0], other[:, 1])


def test_soccer_ratings_scores_match_every_control_and_the_pooled_decision():
    import csv
    from pathlib import Path

    from research.league_blend import soccer_ratings

    def snapshots(filename):
        with Path(soccer_ratings.__file__).with_name(filename).open(newline="") as f:
            rows = list(csv.DictReader(f))
        saved = {(r["group"], r["division"], r["history"]): r for r in rows}
        assert len(saved) == len(rows) == 58
        return saved

    base = snapshots("soccer_history.csv")
    trial = snapshots("soccer_ratings.csv")
    assert trial.keys() == base.keys()
    for key, row in trial.items():
        assert (row["games"], row["draw_brier"]) == (base[key]["games"], base[key]["draw_brier"])
        for metric in ("half_brier", "log_loss", "correct"):
            assert row["base_" + metric] == base[key]["trial_" + metric]
        if key[1] == "2-19":
            assert row["changed_picks"] == "0"
            assert all(
                row["base_" + k] == row["trial_" + k] for k in ("half_brier", "log_loss", "correct")
            )

    for history, net in (("restart", -10), ("continuous", 5)):
        for group, division in (("primary", "all"), ("transfer", "all"), ("earlier", "2-99")):
            row = trial[group, division, history]
            for metric in ("half_brier", "log_loss"):
                before, after = (float(row[k + metric]) for k in ("base_", "trial_"))
                assert after > before if group == "primary" else after < before
        main, other, pooled = (
            trial[group, "all", history] for group in ("primary", "transfer", "pooled")
        )
        assert int(main["net_picks"]) + int(other["net_picks"]) == int(pooled["net_picks"]) == net

        divisions = [
            row
            for (group, key, mode), row in trial.items()
            if group == "transfer" and key != "all" and mode == history
        ]
        assert len(divisions) == 20
        for metric in ("half_brier", "log_loss"):
            totals = np.array(
                [
                    int(r["games"]) * (float(r["trial_" + metric]) - float(r["base_" + metric]))
                    for r in divisions
                ]
            )
            assert (totals.sum() - totals < 0).all()
        if history == "continuous":
            france = trial["transfer", "fr.1", history]
            assert int(other["net_picks"]) - int(france["net_picks"]) == -1


def test_tour_breaks_hold_same_day_activity_fixed_and_count_each_opponent():
    from research.league_blend.tour_breaks import Trial
    from statseye.any_sport import DAY, day_game

    def result(day, h, a, index=0):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral="1")
        return day_game(f"2025-04-{day:02}", row, index)

    first = result(1, "B", "C")
    multiple = [result(4, "A", "B"), result(4, "D", "A", 1)]
    for order in (multiple, multiple[::-1]):
        trial = Trial(sport="tennis")
        trial.learn_day([first])
        trial.learn_day(order)
        now = first.contest.at
        # Both of A's first matches count. Only B had played in the previous three days.
        assert trial.rate("A", now + 4 * DAY) == 1 / 4
        assert trial.rate("B", now + 4 * DAY) == 0
        trial.learn_day([result(5, "B", "A")])
        assert trial.rate("A", now + 5 * DAY) == 1 / 4
        trial.learn_day([result(9, "A", "B")])
        assert trial.rate("A", now + 10 * DAY) == 1 / 5
        assert trial.rate("A", now + 368 * DAY) == 1 / 5
        assert trial.rate("A", now + 369 * DAY) == 0
        assert trial.rate("A", now + 10 * DAY) == 1 / 5


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_tour_breaks_change_only_neutral_tennis_confidence_for_two_returning_players(mode):
    from research.league_blend.tour_breaks import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, a, neutral="1"):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral=neutral)
        return day_game(f"2025-04-{day:02}", row, 0)

    for sport in ("tennis", "other"):
        base, trial = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for g in [game(1, "C", "D"), game(2, "A", "C"), game(3, "E", "B")]:
            base.learn_day([g])
            trial.learn_day([g])
        for g in [game(4, "A", "New"), game(4, "A", "B", "0")]:
            assert trial.components(g.contest) == base.components(g.contest)
        for h, v, direction in [("A", "B", 1), ("B", "A", -1)]:
            c = game(4, h, v).contest
            q, a, before = base.components(c)
            quick, adaptive, after = trial.components(c)
            assert (q, a, before.draw) == (quick, adaptive, after.draw)
            z = np.log(before.home / before.away)
            shift = direction * 0.1 * min(1, abs(z) / 0.3) if sport == "tennis" else 0
            assert np.log(after.home / after.away) == pytest.approx(z + shift)
            assert np.argmax(after) == np.argmax(before)


@pytest.mark.parametrize("lag", [1, 3])
def test_tour_breaks_store_activity_on_match_dates_even_with_delayed_scores(lag):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_breaks import Baseline, Verified

    rows = [
        dict(
            date=f"2026-01-{d:02}",
            season="2026",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for d, h, a in [(1, "C", "D"), (1, "B", "E"), (4, "A", "C"), (5, "A", "B"), (7, "A", "B")]
    ]
    pairs = list(model_forecasts({2026: rows}, 2026, lag, (Baseline, Verified)))
    assert len(pairs) == 3
    assert pairs[0][1] == pairs[0][2]
    assert (pairs[1][1] == pairs[1][2]) == (lag == 3)
    _, old, new, *_ = pairs[2]
    # A faced active C on day four. By day seven the day-five match against
    # active A also counts for B only if scores are released the next day.
    difference = 1 / 3 - (1 / 4 if lag == 1 else 0)
    z = np.log(old.home / old.away)
    assert np.log(new.home / new.away) == pytest.approx(
        z + 0.30 * difference * min(1, abs(z) / 0.3)
    )


def test_tour_breaks_reproduce_both_versions_and_keep_the_delayed_reversal_visible():
    import csv
    from pathlib import Path

    from research.league_blend import tour_breaks

    root = Path(tour_breaks.__file__).parent
    with (root / "tour_breaks.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 12
    assert all(r["base_correct"] == r["trial_correct"] for r in rows)
    for version, side in (("v37", "base"), ("v38", "trial")):
        with (root / f"{version}.csv").open() as f:
            controls = {r["history"]: r for r in csv.DictReader(f) if r["sport"] == "tennis"}
        for row in rows:
            if row["sample"] == "both":
                ref = controls[row["history"]]
                assert row["games"] == ref["games"]
                for k in ("half_brier", "log_loss", "correct"):
                    assert f"{float(row[side + '_' + k]):.7f}" == ref[k]
    for r in rows:
        if r["sample"].startswith("both"):
            delayed = r["sample"] == "both delayed" and r["history"] == "continuous"
            for k in ("half_brier", "log_loss"):
                assert (float(r["trial_" + k]) > float(r["base_" + k])) == delayed


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_tour_activity_uses_both_last_dates_across_seasons_and_preserves_the_favorite(mode):
    from research.league_blend.tour_activity import Baseline, Verified
    from statseye.any_sport import day_game

    def game(day, h, a, neutral="1"):
        row = dict(
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral=neutral,
            season="first" if day < 4 else "second",
        )
        return day_game(f"2025-01-{day:02}", row, 0)

    for sport in ("tennis", "other"):
        old, trial = (cls(sport=sport, draws=mode) for cls in (Baseline, Verified))
        for g in [game(1, "A", "C"), game(3, "D", "B")]:
            old.learn_day([g])
            trial.learn_day([g])
        for g in [game(5, "A", "New"), game(5, "A", "B", "0")]:
            assert trial.components(g.contest) == old.components(g.contest)
        for day, scale in [(8, -0.15), (5, 0.1), (6, 0), (7, 0), (8, -0.15)]:
            for h, v in [("A", "B"), ("B", "A")]:
                c = game(day, h, v).contest
                q, a, p = old.components(c)
                quick, adaptive, after = trial.components(c)
                assert (q, a, p.draw) == (quick, adaptive, after.draw)
                z = np.log(p.home / p.away)
                step = scale * np.clip(z / 0.3, -1, 1) if sport == "tennis" else 0
                assert np.log(after.home / after.away) == pytest.approx(z + step)
                assert np.argmax(p) == np.argmax(after)


@pytest.mark.parametrize("lag", [1, 3])
@pytest.mark.parametrize("study", ["activity", "balance"])
def test_tour_confidence_counts_matches_by_play_date_even_when_results_arrive_later(lag, study):
    from research.league_blend import tour_activity, tour_balance
    from research.league_blend.opponents import model_forecasts

    rows = [
        dict(
            date=f"2025-02-{day:02}",
            season="2025",
            home=h,
            away=a,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for day, h, a in [
            (1, "A", "C"),
            (1, "D", "B"),
            (6, "A", "D"),
            (7, "A", "B"),
            (7, "A", "C"),
            (11, "A", "B"),
        ]
    ]
    # On day seven, the day-six win has reached only the next-day replay.
    # Neither day-seven fixture has reached either model for the other one.
    if study == "balance":
        models = tour_balance.Baseline, tour_balance.Verified
        day_seven = 2 / 6 - 1 / 5 if lag == 1 else 0
        factors = [0.10 * v for v in [2 / 5, day_seven, day_seven, 4 / 8 - 2 / 6]]
    else:
        models = tour_activity.Baseline, tour_activity.Verified
        day_seven = 0 if lag == 1 else -0.15
        factors = [-0.15, day_seven, day_seven, 0.1]
    pairs = model_forecasts({2025: rows}, 2025, lag, models)
    for (_, before, after, *_), factor in zip(pairs, factors, strict=True):
        z = np.log(before.home / before.away)
        assert np.log(after.home / after.away) == pytest.approx(
            z + factor * np.clip(z / 0.3, -1, 1)
        )


@pytest.mark.parametrize(
    "study,old,new",
    [
        ("tour_activity", "v38", "v39"),
        ("tour_balance", "v42", "v43"),
        ("tour_frequency", "v44", "v46"),
        ("tour_follow", "v47", "v48"),
    ],
)
def test_tour_confidence_reproduces_both_versions_and_improves_both_reporting_schedules(
    study, old, new
):
    import csv
    from pathlib import Path

    from research.league_blend import tour_activity

    root = Path(tour_activity.__file__).parent
    with (root / f"{study}.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 12
    assert all(r["base_correct"] == r["trial_correct"] and int(r["net_picks"]) == 0 for r in rows)
    for version, side in ((old, "base"), (new, "trial")):
        with (root / f"{version}.csv").open() as f:
            controls = {r["history"]: r for r in csv.DictReader(f) if r["sport"] == "tennis"}
        for row in rows:
            if row["sample"] == "both":
                ref = controls[row["history"]]
                assert row["games"] == ref["games"]
                for k in ("half_brier", "log_loss", "correct"):
                    assert f"{float(row[side + '_' + k]):.7f}" == ref[k]
    for sample in ("both", "both delayed"):
        combined = [r for r in rows if r["sample"] == sample]
        assert {r["history"] for r in combined} == {"restart", "continuous"}
        for row in combined:
            for k in ("half_brier", "log_loss"):
                assert float(row["trial_" + k]) < float(row["base_" + k])


def test_tour_activity_scores_completed_matches_only_after_checking_labels(monkeypatch, capsys):
    from research.league_blend import tour_activity

    labels = np.array([[1, 2, -1, 0, 1, 0], [2, 0, -1, 0, 0, 0]])
    monkeypatch.setattr(tour_activity, "competition_labels", lambda *args: labels)
    pair = np.array([[[0.9, 0, 0.1], [0.95, 0, 0.05]], [[0.6, 0, 0.4], [0.7, 0, 0.3]]])
    group = [("atp", (np.array([1, 2]), pair, np.array([2, 0])))]
    tour_activity.report_completed(group, 2025, 2026, 1)
    fields = capsys.readouterr().out.split()
    assert fields[:5] == ["Completed", "2025", "2026", "1", "1"]
    assert list(map(float, fields[5:])) == pytest.approx([0.16, -np.log(0.6), 0.09, -np.log(0.7)])
    labels[0, 1] = 0
    with pytest.raises(ValueError, match="Retirement labels"):
        tour_activity.report_completed(group, 2025, 2026, 1)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_afl_favorites_only_use_unadjusted_forecasts_from_earlier_dates_this_season(draws):
    from research.league_blend.afl_favorites import Baseline, Trial
    from statseye.any_sport import day_game

    def game(d, h, a, season="2021", home_score=80):
        row = dict(home=h, away=a, home_score=home_score, away_score=40, neutral="1", season=season)
        return day_game(f"2021-03-{d:02}", row, 0)

    for sport in ("australian-football", "handball"):
        old = Baseline(sport=sport, draws=draws)
        trial = Trial(sport=sport, draws=draws)
        warm = [game(1, "A", "C"), game(1, "D", "B")]
        old.learn_day(warm)
        trial.learn_day(warm)
        enabled = draws == "auto" and sport == "australian-football"
        for day in range(2, 6):
            match = game(day, "A", "B")
            q, a, p = old.components(match.contest)
            quick, adaptive, after = trial.components(match.contest)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            assert p.home > p.away
            expected = 0.025 * min(day - 2, 3) if enabled else 0.0
            assert np.log(after.home / after.away) == pytest.approx(
                np.log(p.home / p.away) + expected
            )
            assert trial.forecast(game(day, "B", "A").contest) == pytest.approx(after[::-1])
            assert trial.forecast(match.contest) == after
            old.learn_day([match])
            trial.learn_day([match])
        for fixture in (game(6, "A", "New"), game(6, "A", "B", season="2022")):
            assert trial.components(fixture.contest) == old.components(fixture.contest)


def test_afl_favorites_share_the_boundary_day_and_ignore_the_actual_winner():
    from research.league_blend.afl_favorites import Trial
    from statseye.any_sport import day_game

    def game(day, h, a, i, score):
        row = dict(home=h, away=a, home_score=score, away_score=40, neutral="1", season="2021")
        return day_game(f"2021-03-{day:02}", row, i)

    for score in (20, 80):
        model = Trial(sport="australian-football")
        model.learn_day([game(1, "A", "C", 0, 80), game(1, "D", "B", 1, 80)])
        assert model.total("2021", "A") == 0
        matches = [game(2, "A", t, i, score) for i, t in enumerate(["C", "C", "B", "D"])]
        expected = []
        for g in matches:
            p = model.forecast(g.contest)
            expected.append(np.sign(p.home - p.away) / 2)
        model.learn_day(matches[::-1])
        assert model.total("2021", "A") == pytest.approx(3 * sum(expected) / 4)
        assert model.total("2022", "A") is None


def test_afl_favorites_do_not_feed_a_flipped_pick_back_into_later_forecasts(monkeypatch):
    from research.league_blend.afl_favorites import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    model = Trial(sport="australian-football")
    row = dict(home="A", away="B", home_score=90, away_score=80, neutral="1", season="2021")
    games = [day_game(f"2021-05-{day:02}", row, day) for day in range(1, 5)]
    for g in games[:2]:
        model.learn_day([g])

    def estimate(self, contest):
        p = Chances(0.7, 0, 0.3) if contest == games[2].contest else Chances(0.499, 0, 0.501)
        return p, p, p

    monkeypatch.setattr(Baseline, "components", estimate)
    model.learn_day([games[2]])
    assert model.total("2021", "A") == 0.5
    assert model.forecast(games[3].contest).home > 0.5
    model.learn_day([games[3]])
    assert model.total("2021", "A") == model.total("2021", "B") == 0


@pytest.mark.parametrize(
    "study,version,picks",
    [
        ("afl_favorites", "v39", (-4, -3)),
        ("afl_shared", "v46", (-2, 0)),
        ("afl_venue", "v53", (-2, 5)),
    ],
)
def test_afl_trials_reproduce_the_current_control_and_the_failed_comparisons(study, version, picks):
    import csv
    from pathlib import Path

    from research.league_blend import afl_favorites

    root = Path(afl_favorites.__file__).parent
    with (root / f"{study}.csv").open() as stream:
        rows = list(csv.reader(stream))
    afl_favorites.check_control(rows)
    with (root / f"{version}.csv").open() as stream:
        control = {row[0]: row[2:] for row in csv.reader(stream) if row[1] == "australian-football"}
    totals = {r[1]: r for r in rows if r[0] == "all"}
    assert set(totals) == {"restart", "continuous"}
    for history, r in totals.items():
        assert [r[2], *(f"{float(v):.7f}" for v in r[3:6])] == control[history]
        if study == "afl_venue" and history == "continuous":
            assert float(r[6]) < float(r[3]) and float(r[7]) < float(r[4])
        else:
            assert float(r[6]) > float(r[3]) and float(r[7]) > float(r[4])
        assert int(r[9]) == picks[history == "continuous"]
        groups = [s for s in rows if s[1] == history and s[0] in ("opposes", "supports")]
        assert sum(int(s[2]) for s in groups) == int(r[11])


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
@pytest.mark.parametrize("sign", [-1, 1])
def test_college_margins_use_only_completed_games_and_both_teams_season_counts(draws, sign):
    from research.league_blend.college_margins import Baseline, Trial
    from statseye.any_sport import day_game

    def fixture(day, h, a, neutral=False, season="2020"):
        row = dict(
            home=h,
            away=a,
            home_score=30 + sign * 7,
            away_score=30,
            neutral=str(int(neutral)),
            season=season,
        )
        return day_game(f"2020-10-{day:02}", row, 0)

    for sport in ("college-football", "american-football"):
        old = Baseline(sport=sport, draws=draws)
        new = Trial(sport=sport, draws=draws)
        for day in range(1, 9):
            games = [fixture(day, "A", "C", True)]
            if day == 1:
                games.append(fixture(day, "E", "F"))
            if day > 1:
                games.append(fixture(day, "B", "D"))
            for model in (old, new):
                model.learn_day(games)
            for g in [
                fixture(day + 1, "A", "B", True),
                fixture(day + 1, "A", "New"),
                fixture(day + 1, "A", "B", season="2021"),
            ]:
                assert old.components(g.contest) == new.components(g.contest)
            contest = fixture(day + 1, "A", "B").contest
            q, a, b = old.components(contest)
            quick, adaptive, p = new.components(contest)
            assert (q, a, b.draw) == (quick, adaptive, p.draw)
            m = day / (day + 2) + (day - 1) / (day + 1)
            scale = np.clip((day - 3) / 4, 0, 1) if sport == "college-football" else 0
            assert np.log(p.home / p.away) - np.log(b.home / b.away) == pytest.approx(
                sign * min(0.3, 0.20 * m) * scale
            )
            assert p == new.forecast(contest)


def test_college_margin_replay_keeps_every_fixture_on_the_same_date_blind():
    from research.league_blend.college_margins import Baseline, Trial
    from research.league_blend.sports import paired_models

    def game(day, h, a):
        return dict(
            date=f"2018-10-{day:02}",
            season="2018",
            home=h,
            away=a,
            home_score=21,
            away_score=7,
            neutral="0",
        )

    rows = [game(day, h, a) for day in range(1, 4) for h, a in [("A", "C"), ("B", "D")]]
    rows.extend([game(4, "A", "B"), game(4, "A", "D"), game(5, "A", "B")])

    def replay():
        p, y, _ = paired_models(
            "college-football", {2018: rows}, 2018, True, Baseline, Trial, check_inputs=True
        )
        return p, y

    p, y = replay()
    rows[-3]["away_score"] = 49
    changed, outcomes = replay()
    np.testing.assert_array_equal(p[:-1], changed[:-1])
    assert y[-3] != outcomes[-3]
    assert not np.array_equal(changed[-1], p[-1])
    assert p[-3, 1, 0] > p[-3, 0, 0]
    np.testing.assert_array_equal(p[-2, 1], p[-2, 0])


def test_college_margins_identify_the_failed_gate_and_account_for_every_changed_game():
    import csv
    from pathlib import Path

    from research.league_blend import college_margins

    with Path(college_margins.__file__).with_suffix(".csv").open() as stream:
        rows = list(csv.reader(stream))
    college_margins.check_control(rows)
    for history in ("restart", "continuous"):
        groups = {row[0]: row for row in rows if row[1] == history}
        total = groups["all"]
        assert float(total[6]) > float(total[3])
        assert (float(total[7]) > float(total[4])) == (history == "continuous")
        assert int(total[9]) == -4
        for col in (9, 10, 11):
            assert sum(int(groups[key][col]) for key in ("raised", "lowered")) == int(total[col])
        assert int(total[11]) == 1783


def test_college_margin_half_brier_terms_reproduce_intermediate_scores_including_draws():
    from research.league_blend.college_margins import brier_terms

    p = np.array(
        [
            [[0.6, 0.1, 0.3], [0.65, 0.1, 0.25]],
            [[0.45, 0.15, 0.4], [0.42, 0.15, 0.43]],
            [[0.2, 0.1, 0.7], [0.12, 0.1, 0.78]],
        ]
    )
    y = np.arange(3)
    linear, squared = brier_terms(p, y).T
    for step in [0, 0.5, 1]:
        pair = p.copy()
        pair[:, 1] = p[:, 0] + step * (p[:, 1] - p[:, 0])
        values = scores(pair, y)
        np.testing.assert_allclose(
            values[:, 1, 0] - values[:, 0, 0], step * linear + step**2 * squared, atol=1e-15
        )


@pytest.mark.parametrize(
    "h,a,shift",
    [
        (3, 11, 0),
        (4, 6, 0),
        (6, 7, -0.10),
        (10, 11, -0.10),
        (11, 6, 0.15),
        (16, 10, 0.10),
        (17, 6, 0),
        (None, 10, 0),
    ],
)
def test_nfl_breaks_boundaries_and_close_favorites(h, a, shift):
    from research.league_blend.nfl_breaks import adjustment
    from statseye.adaptive import Chances

    assert adjustment(Chances(0.7, 0, 0.3), h, a) == pytest.approx(shift)
    assert adjustment(Chances(0.3, 0, 0.7), a, h) == pytest.approx(-shift)
    close = Chances(0.48, 0.05, 0.47)
    assert adjustment(close, h, a) == pytest.approx(shift * np.log(0.48 / 0.47) / 0.4)
    for p in [
        Chances(0.5, 0, 0.5),
        Chances(0.6, 1 / 3, 1 / 15),
        Chances(0.5000000000000001, 0, 0.4999999999999999),
    ]:
        assert adjustment(p, h, a) == 0


@pytest.mark.parametrize("neutral", ["0", "1"])
def test_nfl_breaks_revisit_the_last_date_in_the_current_season(neutral):
    from research.league_blend.nfl_breaks import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h="A", a="B", season="2020"):
        return day_game(
            f"2020-11-{day:02}",
            dict(home=h, away=a, home_score=20, away_score=10, season=season, neutral=neutral),
            0,
        )

    for sport in ("american-football", "college-football"):
        old = Baseline(sport=sport)
        new = Trial(sport=sport)
        for g in (game(1, "A", "C"), game(6, "D", "B")):
            old.learn_day([g])
            new.learn_day([g])
        for g in (game(12, a="New"), game(12, season="2021"), game(18)):
            assert old.components(g.contest) == new.components(g.contest)
        c = game(12).contest
        q, a, p = old.components(c)
        quick, adaptive, trial = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        z = np.log(p.home / p.away)
        step = 0.15 * min(1, abs(z) / 0.4) if sport == "american-football" else 0
        assert np.log(trial.home / trial.away) == pytest.approx(z + step)
        assert new.forecast(c) == trial
        for model in (old, new):
            model.learn_day([game(7, "C", "A")])
        assert old.components(c) == new.components(c)


def test_nfl_postseason_replay_learns_prior_dates_including_unscored_games():
    from research.league_blend.nfl_breaks import Baseline, Trial
    from research.league_blend.nfl_form import replay

    rows = [
        dict(date=f"2021-01-{day:02}", home=h, away=a, season="2020", home_score=10, away_score=0)
        for day, h, a in [
            (1, "A", "C"),
            (1, "B", "D"),
            (8, "C", "B"),
            (15, "A", "B"),
            (15, "C", "D"),
            (22, "A", "C"),
        ]
    ]

    def run():
        return replay(
            "american-football",
            {2020: rows},
            2020,
            1,
            2,
            (Baseline, Trial),
            score_dates={"2021-01-15", "2021-01-22"},
        )

    _, counts, values, affected = run()
    np.testing.assert_array_equal(counts, [3, 3, 5])
    np.testing.assert_array_equal(affected, [True, True, False])
    rows[3]["away_score"] = 20
    _, _, edited, _ = run()
    np.testing.assert_array_equal(values[1], edited[1])
    assert not np.array_equal(values[2], edited[2])


def test_nfl_breaks_separate_regular_season_results_from_playoffs():
    import csv
    from pathlib import Path

    from research.league_blend import nfl_breaks

    root = Path(nfl_breaks.__file__).parent

    def read(name):
        with (root / f"{name}.csv").open() as f:
            return list(csv.DictReader(f))

    for old, new in zip(read("nfl_experience"), read("nfl_breaks"), strict=True):
        for name in ("history", "sample", "games"):
            assert old[name] == new[name]
        for k in ("half_brier", "log_loss", "correct"):
            assert old["trial_" + k] == new["base_" + k]
        assert new["trial_correct"] == new["base_correct"]
        if new["sample"] == "all":
            assert float(new["trial_half_brier"]) > float(new["base_half_brier"])
    rows = read("nfl_postseason")
    for mode in ("restart", "pairs", "continuous"):
        groups = {r["sample"]: r for r in rows if r["mode"] == mode}
        assert groups["all"]["games"] == "133"
        assert groups["all"]["affected"] == "42"
        for col in ("games", "affected"):
            assert sum(int(groups[label][col]) for label in ("WC", "DIV", "CON", "SB")) == int(
                groups["all"][col]
            )
            assert sum(
                int(groups[label][col]) for label in ("DIV-home-bye", "DIV-home-played")
            ) == int(groups["DIV"][col])
        for col in ("half_brier", "log_loss"):
            assert float(groups["all"]["trial_" + col]) < float(groups["all"]["base_" + col])
        assert all(row["trial_correct"] == row["base_correct"] for row in groups.values())


def test_draw_frequency_requires_frequent_draws_and_returning_teams_in_auto(monkeypatch):
    from research.league_blend.draw_frequency import adjust
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def played(day, home="A", margin=1):
        row = dict(home=home, away="B", home_score=margin, away_score=0)
        return day_game(f"2025-01-{day:02}", row, 0)

    p = Chances(0.48, 0.20, 0.32)
    for sport, mode in (("other", "allowed"), ("soccer", "auto"), ("other", "auto")):
        model = VERSIONS["v13"][1](sport=sport, draws=mode)
        game = played(21).contest
        for day in range(1, 18):
            model.learn_day([played(day)])
        assert adjust(model, game, p) == p
        for day in range(18, 21):
            model.learn_day([played(day, margin=0)])
        assert adjust(model, game, p) == p
        model.learn_day([played(21, margin=0)])
        game = played(22).contest
        if (sport, mode) != ("other", "auto"):
            assert adjust(model, game, p) == p
            continue
        assert adjust(model, played(22, "New").contest, p) == p
        monkeypatch.setattr(type(model._mix), "_trend", lambda self, m: -2)
        revised = adjust(model, game, p)
        weight = (4 / 21 - 0.15) / 0.05
        move = 0.25 * (0.24 + 0.04 * 21 / 421 - 0.20) - 0.20 * 400 / 421 * 0.20
        assert revised.draw == pytest.approx(p.draw + weight * move)
        assert revised.home / revised.away == pytest.approx(1.5)
        tied = Chances(0.4, 0.2, 0.4)
        result = adjust(model, game, tied)
        assert result != tied and result.home == result.away
        high = Chances(0.30, 0.34, 0.36)
        assert adjust(model, game, high) == high


def test_draw_frequency_withholds_the_whole_date_and_shift_labels():
    from research.league_blend import draw_frequency, unknown
    from research.league_blend.paired import changed_picks

    games, recent = league(1)

    def run(labels):
        return unknown.replay(
            {0: games}, 0, False, version="v13", recent=labels, trial=draw_frequency.adjust
        )

    meta, p = run(recent)
    assert meta[:, 2].any()
    assert not changed_picks(p).any()
    np.testing.assert_array_equal(run(())[1], p)
    assert np.any(p[40:48, 0, 1] != p[40:48, 1, 1])
    assert games[48]["date"] == games[55]["date"] != games[56]["date"]
    games[48] = games[48] | dict(home_score="99", away_score="0")
    _, edited = run(recent)
    np.testing.assert_array_equal(p[:48], edited[:48])
    assert np.any(edited[48:] != p[48:])


def test_draw_frequency_snapshot_covers_new_leagues_and_keeps_the_historical_rejection():
    import csv
    from pathlib import Path

    from research.league_blend import draw_frequency, other_odds, pooling

    with Path(draw_frequency.__file__).with_suffix(".csv").open(newline="") as stream:
        rows = list(csv.reader(stream))
    pooling.check_controls(rows, other_odds.__file__)
    data = {(r[0], r[1]): dict(zip(rows[0], r, strict=True)) for r in rows[1:]}
    assert len(data) == len(rows) - 1
    assert all(row["changed_picks"] == "0" for row in data.values())
    assert all(row["trial_correct"] == row["v13_correct"] for row in data.values())
    additional = draw_frequency.BANKS["additional_holdout"]
    assert len(additional) == 384
    for seeds in other_odds.BANKS.values():
        assert set(additional).isdisjoint(seeds)
    assert int(data["additional_holdout", "all"]["games"]) == 336 * len(additional)
    for metric in ("half_brier", "log_loss"):
        for history in ("restart", "full", "additional_holdout"):
            row = data[history, "all"]
            assert float(row[f"trial_{metric}"]) < float(row[f"v13_{metric}"])
        row = data["continuous", "all"]
        assert float(row[f"trial_{metric}"]) > float(row[f"v13_{metric}"])


def test_baseball_quick_uses_schedule_minus_quick_and_preserves_joint_favorites():
    from research.league_blend.baseball_quick import adjust
    from statseye.adaptive import Chances

    p = Chances(0.52, 0.10, 0.38)
    quick = Chances(0.4, 0.2, 0.4)
    assert adjust(p, quick, None) == p
    assert adjust(p, quick, 0) == p
    shifted = adjust(p, quick, 0.4)
    assert shifted.draw == p.draw
    assert np.log(shifted.home / shifted.away) == pytest.approx(np.log(0.52 / 0.38) + 0.05)
    assert sum(shifted) == pytest.approx(1)
    clipped = adjust(p, Chances(1.0, 0, 0), 0)
    assert np.log(clipped.home / clipped.away) == pytest.approx(np.log(0.52 / 0.38) - 0.10)
    close = Chances(0.49, 0, 0.51)
    capped = adjust(close, quick, 1)
    assert np.log(capped.home / capped.away) == pytest.approx(np.log(0.49 / 0.51) / 2)
    for tie in (Chances(0.36, 0.36, 0.28), Chances(0.45, 0.10, 0.45)):
        assert adjust(tie, quick, 0.5) == tie


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_baseball_quick_withholds_doubleheaders_and_leaves_debuts_alone(draws):
    from research.league_blend.baseball_quick import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, margin, i):
        row = dict(home=h, away=v, home_score=4 + margin, away_score=4)
        return day_game(f"2024-06-{day:02}", row, i)

    old, new = (model(sport="baseball", draws=draws) for model in (Baseline, Trial))
    earlier = [game(1, "A", "C", 3, 0), game(1, "B", "D", -2, 1)]
    today = [game(2, "A", "B", 1, 0), game(2, "A", "B", -3, 1)]
    for model in (old, new):
        model.learn_day(earlier)
    first, second = (new.components(g.contest) for g in today)
    assert first == second
    q, a, p = old.components(today[0].contest)
    assert first[:2] == (q, a)
    assert first[2] != p and first[2].draw == p.draw
    debut = game(2, "E", "B", 1, 2).contest
    assert new.components(debut) == old.components(debut)
    old.learn_day(today)
    new.learn_day(today[::-1])
    future = game(3, "A", "B", 1, 0).contest
    assert old.components(future)[:2] == new.components(future)[:2]
    assert new.components(future) != first


def test_baseball_quick_path_reproduces_caps_and_rejects_invalid_endpoints():
    from research.league_blend.baseball_quick import adjust, path_to_trial, raw_shift
    from statseye.adaptive import Chances

    quick = Chances(0.5, 0, 0.5)
    games = [Chances(0.54, 0.1, 0.36), Chances(0.49, 0.01, 0.50), Chances(0.5, 0, 0.5)]
    pair = np.array([(p, adjust(p, quick, 2)) for p in games])
    shifts = [raw_shift(quick, 2)] * 3
    y = np.array([2, 1, 0])
    start, step, cap, gradient = path_to_trial(pair, y, shifts).T
    np.testing.assert_array_equal(start, [0, 0, 0])
    np.testing.assert_array_equal(step, [0.25] * 3)
    np.testing.assert_allclose(cap, [0.1, abs(np.log(0.49 / 0.50)) / 2, 0])
    np.testing.assert_allclose(gradient, [0.6, 0, -0.5])
    with pytest.raises(ValueError, match="reproduce"):
        path_to_trial(pair, y, [-0.25] * 3)
    pair[0] = [0.3, 0.4, 0.3]
    with pytest.raises(ValueError, match="bound"):
        path_to_trial(pair, y, shifts)


def test_baseball_quick_reproduces_controls_and_rules_out_smaller_weights_after_swings():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_quick

    with Path(baseball_quick.__file__).with_suffix(".csv").open(newline="") as stream:
        rows = list(csv.reader(stream))
    baseball_quick.check_control(rows)
    for values in rows[1:]:
        row = dict(zip(rows[0], values, strict=True))
        assert row["base_correct"] == row["trial_correct"]
        for metric in ("half_brier", "log_loss"):
            assert float(row[f"trial_{metric}"]) > float(row[f"base_{metric}"])
        for key in ("probability_brier_slope", "probability_log_slope", "logit_log_slope"):
            assert float(row[key]) > 0
        bound = float(row["raw_log_lower_bound"])
        assert bound <= float(row["trial_log_loss"]) - float(row["base_log_loss"]) + 1e-9
        if row["sample"] == "pooled-swing":
            assert bound > 0


def test_tour_weekends_withholds_whole_date_and_counts_breaks_across_new_year():
    from research.league_blend.tour_weekends import Trial
    from statseye.any_sport import DAY, day_game

    trial = Trial(sport="tennis")

    def game(date, opponent, index=0):
        row = dict(home="A", away=opponent, home_score=1, away_score=0, neutral="1")
        return day_game(date, row, index)

    saturday = game("2024-12-28", "B")
    trial.learn_day([saturday, game("2024-12-28", "C", 1)])
    first = saturday.contest.at
    assert trial.rate("A", first) == 0
    assert trial.rate("A", first + DAY) == 0.5
    assert trial.rate("B", first + 181 * DAY) == 0
    assert trial.rate("B", first + 180 * DAY) == pytest.approx(1 / 3)
    trial.learn_day([game("2024-12-31", "D")])
    trial.learn_day([game("2025-01-03", "E")])
    trial.learn_day([game("2025-01-05", "F")])
    # All gaps through Sunday are three days or less. The next Thursday
    # counts in the denominator because it follows a four-day break.
    assert trial.rate("A", first + 10 * DAY) == 0.5
    trial.learn_day([game("2025-01-09", "G")])
    assert trial.rate("A", first + 13 * DAY) == pytest.approx(2 / 5)


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_tour_weekends_restricts_shift_to_returning_neutral_tennis_players(mode):
    from research.league_blend.tour_weekends import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, neutral="1"):
        row = dict(home=h, away=v, home_score=1, away_score=0, neutral=neutral)
        return day_game(f"2025-02-{day:02}", row, 0)

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for g in [game(1, "A", "C"), game(3, "D", "B")]:
            old.learn_day([g])
            new.learn_day([g])
        for fixture in [game(7, "A", "New"), game(7, "A", "B", "0")]:
            assert old.components(fixture.contest) == new.components(fixture.contest)
        for home, away, sign in [("A", "B", 1), ("B", "A", -1)]:
            c = game(7, home, away).contest
            q, a, p = old.components(c)
            quick, adaptive, after = new.components(c)
            assert (q, a, p.draw) == (quick, adaptive, after.draw)
            z = np.log(p.home / p.away)
            shift = sign * 0.1 * min(1, abs(z) / 0.30) if sport == "tennis" else 0
            assert np.log(after.home / after.away) == pytest.approx(z + shift)
            assert np.argmax(p) == np.argmax(after)
            assert (p != after) == (sport == "tennis")


def test_tour_weekends_compares_only_matching_tour_dates_and_results(capsys):
    from research.league_blend.tour_weekends import compare_histories

    days = np.array([1, 2, 183, 184])
    pair = np.tile([[[0.6, 0, 0.4], [0.61, 0, 0.39]]], (4, 1, 1))
    y = np.array([0, 2, 0, 2])
    full = [("atp", (days, pair, y))]
    partial = [("atp", (days[1:], pair[1:], y[1:]))]
    compare_histories(partial, full)
    text = capsys.readouterr().out
    assert "Common matches early 2" in text and "Common matches late 1" in text
    for bad in [
        ("wta", (days, pair, y)),
        ("atp", (days + 1, pair, y)),
        ("atp", (days, pair, y[::-1])),
    ]:
        with pytest.raises(ValueError, match="Mismatched"):
            compare_histories(partial, [bad])


def test_tour_weekends_reproduces_v39_and_keeps_the_continuous_rejection():
    import csv
    from pathlib import Path

    from research.league_blend import tour_weekends
    from research.league_blend.paired import Comparison

    path = Path(tour_weekends.__file__).with_suffix(".csv")
    results = Comparison()
    with path.open(newline="") as stream:
        results.rows = list(csv.reader(stream))
    tour_weekends.check_previous(results, path.with_name("tour_activity.csv"))
    pooled = {}
    for r in results.rows[1:]:
        assert r[5] == r[8] and float(r[9]) == 0
        if r[0].startswith("both"):
            pooled[r[0], r[1]] = tuple(float(r[i + 3]) < float(r[i]) for i in [3, 4])
    assert pooled == {
        ("both", "restart"): (True, True),
        ("both", "continuous"): (False, False),
        ("both delayed", "restart"): (True, True),
        ("both delayed", "continuous"): (True, True),
    }


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_tour_upsets_use_decisive_odds_and_charge_both_players_on_complete_dates(mode):
    from research.league_blend.tour_upsets import Baseline, Trial
    from statseye.any_sport import DAY, day_game

    def game(day, home, away, index=0, neutral="1"):
        row = dict(home=home, away=away, home_score=1, away_score=0, neutral=neutral)
        return day_game(f"2025-01-{day:02}", row, index)

    old, trial = (model(sport="tennis", draws=mode) for model in (Baseline, Trial))
    for day in [1, 2, 3]:
        batch = [game(day, "A", "B"), game(day, "C", "D", 1)]
        if day == 2:
            # With allowed draws B has <35% outright, but >35% conditional
            # on a decisive result. Only the latter determines an upset.
            batch[0] = game(day, "B", "A")
            p = old.forecast(batch[0].contest)
            assert p.home / (p.home + p.away) > 0.35
            if mode == "allowed":
                assert p.home < 0.35
        if day == 3:
            batch.extend([game(day, "D", "C", 2), game(day, "A", "B", 3, neutral="0")])
            assert old.forecast(batch[2].contest).home < 0.35
        old.learn_day(batch)
        trial.learn_day(batch[::-1])
    at = batch[0].contest.at
    for player in ("C", "D"):
        assert trial.rate(player, at) == 0
        assert trial.rate(player, at + DAY) == pytest.approx(1 / 7)
        assert trial.rate(player, at + 21 * DAY) == pytest.approx(1 / 6)
        assert trial.rate(player, at + 22 * DAY) == 0
    assert trial.rate("B", at + DAY) == 0
    for fixture in [game(4, "C", "New"), game(4, "C", "B", neutral="0"), game(4, "D", "C")]:
        assert old.components(fixture.contest) == trial.components(fixture.contest)
    for h, v, sign in [("C", "B", -1), ("B", "C", 1)]:
        fixture = game(4, h, v).contest
        q, a, p = old.components(fixture)
        quick, adaptive, revised = trial.components(fixture)
        assert (q, a, p.draw) == (quick, adaptive, revised.draw)
        z = np.log(p.home / p.away)
        delta = sign * min(1, abs(z) / 0.30) / 14
        assert np.log(revised.home / revised.away) == pytest.approx(z + delta)
        assert revised != p
        assert np.argmax(p) == np.argmax(revised)


def test_tour_upsets_classification_never_uses_the_corrected_forecast(monkeypatch):
    from research.league_blend.tour_upsets import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import DAY, day_game

    def game(day, home, away, index=0):
        row = dict(home=home, away=away, home_score=1, away_score=0, neutral="1")
        return day_game(f"2025-03-{day:02}", row, index)

    model = Trial(sport="tennis")
    model.learn_day([game(1, "A", "B"), game(1, "C", "D", 1)])
    baseline = Baseline.components

    def control(self, game):
        q, a, _ = baseline(self, game)
        return q, a, Chances(0.30, 0, 0.70) if self.prior == 2 else Chances(0.35, 0, 0.65)

    monkeypatch.setattr(Baseline, "components", control)
    model.learn_day([game(2, "A", "B")])
    g = game(3, "A", "C")
    assert model.forecast(g.contest).home < 0.35
    model.learn_day([g])
    # The original 35% forecast is on the boundary, so A's second
    # win contributes only to the denominator and C has no upset.
    assert model.rate("A", g.contest.at + DAY) == pytest.approx(1 / 6)
    assert model.rate("C", g.contest.at + DAY) == 0


def test_tour_upsets_reproduce_controls_and_check_both_directions_of_the_reversal():
    import csv
    from pathlib import Path

    from research.league_blend import tour_upsets
    from research.league_blend.paired import Comparison

    path = Path(tour_upsets.__file__)
    results = Comparison()
    with path.with_suffix(".csv").open(newline="") as stream:
        results.rows = list(csv.reader(stream))
    tour_upsets.check_previous(results, path.with_name("tour_activity.csv"))
    with path.with_name("tour_upsets_development.csv").open(newline="") as stream:
        dev = list(csv.reader(stream))
    assert dev[0] == results.rows[0]
    assert [r[:3] for r in dev[1:]] == [
        ["atp early", "restart", "1731"],
        ["atp carry", "continuous", "1245"],
        ["atp reset", "restart", "1210"],
        ["wta early", "restart", "1787"],
        ["wta carry", "continuous", "1102"],
        ["wta reset", "restart", "1069"],
    ]
    for rows, direction in ((results.rows[1:], 1), (dev[1:], -1)):
        for row in rows:
            assert row[5] == row[8] and int(row[10]) > 0
            assert all(direction * (float(row[k + 3]) - float(row[k])) > 0 for k in [3, 4])


def test_soccer_totals_keep_one_prior_season_and_use_both_teams_goal_counts():
    from research.league_blend.soccer_totals import Totals
    from statseye.adaptive import league_days

    def batch(year, h, v, home, away):
        row = dict(
            home=h, away=v, home_score=home, away_score=away, season=str(year), date=f"{year}-01-01"
        )
        return next(league_days({row["date"]: [row]}))

    totals = Totals()
    first = batch(2022, "A", "B", 4, 2)
    second = batch(2023, "A", "C", 0, 0)
    third = batch(2024, "C", "D", 1, 0)
    totals.learn(first)
    assert totals.counts("A", "2023") == (0.5, 3)
    assert totals.counts("A", "2022") == (1, 6)
    totals.learn(second)
    assert totals.counts(None, "2023") == (1.5, 3)
    assert totals.counts("B", "2023") == (0.5, 3)
    assert totals.counts("C", "2023") == (1, 0)
    avg = (80 * 2.65 + 3) / 81.5
    assert totals.estimate(second.games[0].contest) == pytest.approx(
        avg + (3 - 1.5 * avg) / 21.5 - avg / 21
    )
    totals.learn(third)
    assert totals.counts("B", "2024") == (0, 0)
    assert totals.counts(None, "2024") == (1.5, 1)


@pytest.mark.parametrize("relative", [False, True])
def test_soccer_totals_withhold_all_scores_on_a_date_and_preserve_the_control(relative):
    from research.league_blend import soccer_pace, soccer_totals

    compare = soccer_pace.compare if relative else soccer_totals.compare

    rows = [
        dict(
            date=f"2022-01-{day:02}",
            season="2022",
            home=h,
            away=v,
            home_score=x,
            away_score=y,
            neutral=neutral,
        )
        for day, h, v, x, y, neutral in [
            (1, "A", "B", 1, 0, "0"),
            (1, "C", "D", 2, 0, "0"),
            (2, "A", "D", 1, 1, "0"),
            (2, "B", "C", 0, 1, "0"),
            (3, "A", "C", 0, 0, "0"),
            (3, "B", "D", 1, 2, "0"),
            (3, "A", "New", 0, 1, "0"),
            (3, "B", "C", 1, 1, "1"),
            (4, "A", "D", 0, 0, "0"),
        ]
    ]
    job = ("development", "test", {2022: rows}, 2022, True)
    _, _, _, values, n, changed = compare(job)[:6]
    if relative:
        restart, short = compare(job, opening=True)
        assert restart
        np.testing.assert_array_equal(short[:, 0], n)
        np.testing.assert_array_equal(short[:, [5, 7]], values[:, :, 0])
    assert not changed.any()
    np.testing.assert_array_equal(n, [2, 2, 4, 4, 4, 4, 8])
    # The first draw date, the debut and the neutral fixture stay fixed.
    protected = [0, 1, 3, 4]
    np.testing.assert_array_equal(values[protected, 0], values[protected, 1])
    rows[4].update(home_score=3, away_score=3)
    edited = compare(job)[3]
    np.testing.assert_array_equal(values[:-1], edited[:-1])
    np.testing.assert_array_equal(values[:, 0], edited[:, 0])
    assert edited[-1, 1, 3] > values[-1, 1, 3]


def test_soccer_totals_components_recover_the_full_change_and_preserve_every_favorite():
    import csv
    from pathlib import Path

    from research.league_blend import soccer_totals

    with Path(soccer_totals.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    failures = []
    for row in rows:
        assert row["base_correct"] == row["trial_correct"] and int(row["changed_picks"]) == 0
        for metric, key in [("half_brier", "brier"), ("log_loss", "log"), ("draw_brier", "draw")]:
            delta = float(row[f"trial_{metric}"]) - float(row[f"base_{metric}"])
            terms = sum(float(row[f"{term}_{key}"]) for term in ("balance", "league", "teams"))
            assert terms == pytest.approx(delta, abs=1.01e-9)
            if row["division"] in ("all", "2-99") and delta >= 0:
                failures.append((row["group"], row["history"], metric))
    assert failures == [
        ("primary", "continuous", key) for key in ("half_brier", "log_loss", "draw_brier")
    ]


@pytest.mark.parametrize("win,draw", [(0.5, 0.20), (0.99, 0.31), (0.1, 0.25)])
def test_soccer_totals_bound_the_change_and_keep_the_decisive_odds(win, draw):
    from research.league_blend.soccer_totals import shift
    from statseye.adaptive import Chances

    p = Chances(win * (1 - draw), draw, (1 - win) * (1 - draw))
    for goals in [0, 2.65, 10]:
        new = shift(p, goals)
        assert abs(new.draw - draw) <= 0.025 + 1e-15
        assert 0 < new.draw < 1 / 3
        assert sum(new) == pytest.approx(1)
        assert new.home / (new.home + new.away) == pytest.approx(win)


def test_soccer_pace_benchmarks_keep_controls_and_meet_all_eighteen_comparisons():
    import csv
    from pathlib import Path

    from research.league_blend import soccer_pace

    root = Path(soccer_pace.__file__).parent

    def read(name):
        with (root / name).open() as stream:
            return list(csv.DictReader(stream))

    rows = read("soccer_pace.csv")
    checks = 0
    for row, old in zip(rows, read("soccer_totals.csv"), strict=True):
        for key in (
            "group",
            "history",
            "division",
            "games",
            *[k for k in row if k.startswith("base_")],
        ):
            assert row[key] == old[key]
        assert row["base_correct"] == row["trial_correct"]
        assert int(row["changed_picks"]) == 0
        if row["division"] in ("all", "2-99"):
            for metric in ("half_brier", "log_loss", "draw_brier"):
                assert float(row["trial_" + metric]) < float(row["base_" + metric])
                checks += 1
    assert checks == 18
    for old, new in zip(read("v39.csv"), read("v40.csv"), strict=True):
        if old["sport"] != "soccer":
            assert new == old
            continue
        sample = next(
            r
            for r in rows
            if r["group"] == "primary" and r["division"] == "all" and r["history"] == old["history"]
        )
        assert old["games"] == new["games"] == sample["games"]
        for key in ("half_brier", "log_loss", "correct"):
            assert old[key] == f"{float(sample['base_' + key]):.7f}"
            assert new[key] == f"{float(sample['trial_' + key]):.7f}"


def test_soccer_pace_archive_preserves_all_controls_picks_and_other_sports():
    import csv
    from pathlib import Path

    def snapshot(version):
        with Path(archive.__file__).with_name(f"archive-{version}.csv").open() as f:
            return {(r["sample"], r["model"]): r for r in csv.DictReader(f)}

    # Tennis was the only change between v37 and v39 and is outside the archive.
    previous, current = snapshot("v37"), snapshot("v40")
    assert previous.keys() == current.keys()
    affected = {*archive.RELEASE, "restart soccer", "continuous soccer"}
    for (sample, model), row in previous.items():
        new = current[sample, model]
        assert new["games"] == row["games"]
        assert new["correct"] == row["correct"]
        if model != "Blend" or sample not in affected:
            assert new == row
        elif sample in ("restart", "continuous", "restart soccer", "continuous soccer"):
            for metric in ("half_brier", "log_loss"):
                assert float(new[metric]) < float(row[metric])


@pytest.mark.parametrize("sport", ["soccer", "handball"])
@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_soccer_previous_venue_preserves_draws_and_resets_at_season_start(sport, draws):
    from research.league_blend.soccer_venue import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, home, away, season="first", neutral="0"):
        row = dict(home=home, away=away, season=season, home_score=2, away_score=1, neutral=neutral)
        return day_game(f"2021-01-{day:02}", row, day)

    old, new = (cls(sport=sport, draws=draws) for cls in (Baseline, Trial))
    for model in old, new:
        model.learn_day([match(1, "C", "A"), match(1, "B", "D")])

    def check(g, expected):
        q, a, p = old.components(g.contest)
        quick, adaptive, after = new.components(g.contest)
        assert (quick, adaptive, after.draw) == (q, a, p.draw)
        if sport != "soccer" or not expected:
            assert p == after
        else:
            assert sum(after) == pytest.approx(1)
            assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(
                expected
            )

    check(match(2, "A", "B"), -0.10)
    check(match(2, "B", "A"), 0.10)
    check(match(2, "A", "B", "second"), 0)
    check(match(2, "A", "B", neutral="1"), 0)
    check(match(2, "A", "New"), 0)
    check(match(2, "A", "D"), 0)
    check(match(2, "A", "B"), -0.10)
    for model in old, new:
        model.learn_day([match(2, "A", "B")])
    check(match(3, "A", "B"), 0.04)
    for model in old, new:
        model.learn_day([match(3, "A", "B", neutral="1")])
    check(match(4, "B", "A"), 0)


def test_soccer_previous_venue_averages_the_whole_last_date_and_skips_invalid_dates():
    from research.league_blend.soccer_venue import Trial
    from statseye.any_sport import day_game

    def match(day, home, away):
        row = dict(home=home, away=away, home_score=1, away_score=0)
        return day_game(f"2021-01-{day:02}", row, day)

    batch = [match(1, "A", "C"), match(1, "D", "A"), match(1, "B", "E")]
    query = match(2, "A", "B")
    for order in [batch, batch[::-1]]:
        fit = Trial(sport="soccer")
        fit.learn_day(order)
        assert fit.offset(query.contest) == pytest.approx(-0.05)
        with pytest.raises(ValueError, match="finite winning margins"):
            fit.learn_day([query, query._replace(margin=float("nan"))])
        assert fit.offset(query.contest) == pytest.approx(-0.05)


@pytest.mark.parametrize("restart", [True, False])
def test_soccer_previous_venue_labels_use_last_season_and_hold_out_complete_dates(restart):
    from research.league_blend.soccer_venue import previous_season

    def row(year, day, home, away):
        return dict(
            date=f"{year}-10-0{day}",
            season=str(year),
            home=home,
            away=away,
            home_score=1,
            away_score=0,
        )

    seasons = {
        2020: [row(2020, 1, "A", "B"), row(2020, 1, "C", "D"), row(2020, 2, "B", "C")],
        2021: [
            row(2021, 1, "A", "D"),
            row(2021, 1, "New", "E"),
            row(2021, 2, "New", "D"),
            row(2021, 2, "A", "D"),
        ],
        2022: [row(2022, 1, "B", "C"), row(2022, 1, "A", "D"), row(2022, 2, "B", "E")],
    }
    expected = [[2020, -1]]
    if not restart:
        expected.extend([[2021, 2], [2021, 0]])
    expected.extend([[2021, 2], [2021, 1]])
    if not restart:
        expected.extend([[2022, 2], [2022, 0]])
    expected.append([2022, 1])
    np.testing.assert_array_equal(previous_season(seasons, 2020, restart), expected)
    np.testing.assert_array_equal(previous_season(seasons, 2021, restart), expected[1:])


def test_soccer_previous_venue_benchmark_preserves_v40_and_reports_the_transfer_failure():
    import csv
    from pathlib import Path

    from research.league_blend import soccer_venue

    def read(name):
        with Path(soccer_venue.__file__).with_name(name).open() as stream:
            rows = list(csv.DictReader(stream))
        table = {(r["group"], r["division"], r["history"]): r for r in rows}
        assert len(table) == len(rows)
        return table

    baseline = read("soccer_pace.csv")
    trial = read("soccer_venue.csv")
    assert len(baseline) == 56
    assert trial.keys() == baseline.keys() | {
        ("pooled", "all", h) for h in ("restart", "continuous")
    }
    for key, old in baseline.items():
        row = trial[key]
        assert (row["games"], row["draw_brier"]) == (old["games"], old["trial_draw_brier"])
        for metric in ("half_brier", "log_loss", "correct"):
            assert row["base_" + metric] == old["trial_" + metric]

    for mode, net, changed in [("restart", 12, 124), ("continuous", 7, 89)]:
        pooled = trial["pooled", "all", mode]
        parts = [trial[g, "all", mode] for g in ("primary", "transfer")]
        assert int(pooled["net_picks"]) == sum(int(p["net_picks"]) for p in parts) == net
        assert (
            int(pooled["changed_picks"]) == sum(int(p["changed_picks"]) for p in parts) == changed
        )
        for group, key in [
            ("primary", "all"),
            ("transfer", "all"),
            ("earlier", "2-99"),
            ("earlier", "2-19"),
        ]:
            row = trial[group, key, mode]
            for metric in ("half_brier", "log_loss"):
                delta = float(row["trial_" + metric]) - float(row["base_" + metric])
                assert delta > 0 if group == "transfer" and mode == "continuous" else delta < 0


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_roles_use_individual_carried_counts_and_end_at_a_change_of_venue(mode):
    from research.league_blend.soccer_roles import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, a, season="current", neutral="0"):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral=neutral, season=season)
        return day_game(f"2021-02-{day:02}", row, day)

    old, new = (cls(sport="soccer", draws=mode) for cls in (Baseline, Trial))

    def learn(*games):
        for model in old, new:
            model.learn_day(list(games))

    def check(g, offset):
        q, a, p = old.components(g.contest)
        quick, adaptive, after = new.components(g.contest)
        assert (q, a, p.draw) == (quick, adaptive, after.draw)
        if not offset:
            assert p == after
        assert new.offset(g.contest) == pytest.approx(offset)
        assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(offset)

    for i in range(1, 6):
        learn(match(i, "A", "C", "past"))
    check(match(6, "A", "C"), 0)
    learn(match(6, "C", "A"), match(6, "B", "D"))
    # A carries two earlier appearances. B has only this season.
    shift = 0.35 / 9 + 0.35 / 7
    check(match(7, "A", "B"), -shift)
    check(match(7, "B", "A"), shift)
    check(match(7, "B", "A", neutral="1"), 0)
    check(match(7, "A", "New"), 0)
    check(match(7, "A", "B", "next"), 0)
    learn(match(7, "A", "C"), match(7, "B", "D"))
    check(match(8, "A", "B"), -0.35 / 8)
    learn(match(8, "B", "D", neutral="1"))
    check(match(9, "A", "B"), 0)
    learn(match(9, "B", "A"))
    check(match(10, "B", "A"), 0)


def test_soccer_roles_use_complete_dates_and_leave_other_sports_unchanged():
    from research.league_blend.soccer_roles import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, a):
        row = dict(home=h, away=a, home_score=2, away_score=1)
        return day_game(f"2023-01-{day:02}", row, day)

    batch = [match(1, "A", "C"), match(1, "D", "A"), match(1, "B", "E")]
    target = match(2, "A", "B")
    for sport in ("soccer", "handball"):
        for order in (batch, batch[::-1]):
            fit = Trial(sport=sport)
            fit.learn_day(order)
            assert fit.offset(target.contest) == pytest.approx(-0.05 if sport == "soccer" else 0)
            if sport == "handball":
                old = Baseline(sport=sport)
                old.learn_day(order)
                assert fit.components(target.contest) == old.components(target.contest)
            issued = fit.forecast(target.contest)
            with pytest.raises(ValueError, match="finite winning margins"):
                fit.learn_day([target, target._replace(margin=float("nan"))])
            assert fit.forecast(target.contest) == issued


def test_soccer_roles_keep_the_control_and_reconcile_divisions_and_history_ranges():
    import csv
    from pathlib import Path

    from research.league_blend import soccer_roles

    def read(name):
        with Path(soccer_roles.__file__).with_name(name).open() as stream:
            source = list(csv.DictReader(stream))
        rows = {(r["group"], r["division"], r["history"]): r for r in source}
        assert len(rows) == len(source) == 58
        return rows

    trial = read("soccer_roles.csv")
    previous = read("soccer_venue.csv")
    assert trial.keys() == previous.keys()
    for key, row in trial.items():
        for name in ("games", "base_half_brier", "base_log_loss", "base_correct", "draw_brier"):
            assert row[name] == previous[key][name]

    def reconcile(pooled, parts):
        for name in ("games", "changed_picks", "net_picks"):
            assert int(pooled[name]) == sum(int(r[name]) for r in parts)
        for name in ("trial_half_brier", "trial_log_loss", "trial_correct"):
            average = sum(int(r["games"]) * float(r[name]) for r in parts) / int(pooled["games"])
            assert float(pooled[name]) == pytest.approx(average, abs=1.01e-9)

    for history in ("restart", "continuous"):
        pooled = trial["pooled", "all", history]
        divisions = [
            row
            for (group, division, mode), row in trial.items()
            if group in ("primary", "transfer") and division != "all" and mode == history
        ]
        assert len(divisions) == 22
        reconcile(pooled, divisions)
        reconcile(pooled, [trial["earlier", key, history] for key in ("2-19", "20-99", "100+")])
        reconcile(
            trial["earlier", "2-99", history],
            [trial["earlier", key, history] for key in ("2-19", "20-99")],
        )
        assert int(pooled["net_picks"]) == (4 if history == "restart" else 5)
        for group, division in [
            ("primary", "all"),
            ("transfer", "all"),
            ("earlier", "2-99"),
            ("earlier", "2-19"),
        ]:
            row = trial[group, division, history]
            for metric in ("half_brier", "log_loss"):
                assert float(row["trial_" + metric]) < float(row["base_" + metric])


def test_soccer_roles_change_only_soccer_in_the_sports_and_archive_replays():
    import csv
    from pathlib import Path

    root = Path(archive.__file__).parent

    def rows(name):
        with (root / name).open(newline="") as stream:
            return list(csv.DictReader(stream))

    for old, new in zip(rows("v40.csv"), rows("v41.csv"), strict=True):
        if old["sport"] != "soccer":
            assert old == new
        else:
            assert old["games"] == new["games"]
            assert float(new["correct"]) >= float(old["correct"])
            for metric in ("half_brier", "log_loss"):
                assert float(new[metric]) < float(old[metric])

    affected = {*archive.RELEASE, "restart soccer", "continuous soccer"}
    for old, new in zip(rows("archive-v40.csv"), rows("archive-v41.csv"), strict=True):
        for field in ("games", "sample", "model"):
            assert old[field] == new[field]
        if new["model"] != "Blend" or new["sample"] not in affected:
            assert old == new
        elif new["sample"] in (
            "2-19",
            "restart",
            "continuous",
            "restart soccer",
            "continuous soccer",
        ):
            for metric in ("half_brier", "log_loss"):
                assert float(new[metric]) < float(old[metric])
            expected = 4 if new["sample"].startswith("continuous") else 15
            assert (
                round(int(new["games"]) * (float(new["correct"]) - float(old["correct"])))
                == expected
            )


@pytest.mark.parametrize("factor", [1, 10])
def test_handball_goals_compare_only_wins_to_the_season_mean(factor):
    from research.league_blend.handball_goals import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, x=1, y=0, neutral="0", season="one"):
        row = dict(
            home=h,
            away=v,
            home_score=x * factor,
            away_score=y * factor,
            neutral=neutral,
            season=season,
        )
        return day_game(f"2012-10-{day:02}", row, 0)

    model = Trial(sport="handball", promotion=True)
    model.learn_day([game(1, "B", "A", 24, 26)])
    model.learn_day([game(2, "C", "D", 28, 26)])
    model.learn_day([game(3, "A", "D", 26, 26)])
    model.learn_day([game(4, "E", "A", 50, 48)._replace(total=None)])

    def check(g, expected):
        c = g.contest
        assert model.adjustment(c) == pytest.approx(expected)
        q, a, p = Baseline.components(model, c)
        quick, adaptive, trial = model.components(c)
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        assert trial.home / trial.away == pytest.approx(p.home / p.away * np.exp(expected))
        if expected == 0:
            assert trial == p

    # Mean total of 52. The margin-only result contributes to the RMS margin alone.
    shift = 0.30 * (2 / 6 + 2 / 5) / np.sqrt(3)
    check(game(5, "A", "C"), shift)
    check(game(5, "C", "A"), -shift)
    check(game(5, "A", "E"), 0)
    check(game(5, "A", "C", neutral="1"), 0)
    check(game(5, "A", "C", season="two"), 0)
    model.learn_day([game(6, "X", "Y", 80, 78)])
    check(game(7, "X", "A"), -0.25)
    check(game(7, "A", "X"), 0.25)


def test_handball_goals_hold_back_all_scores_on_the_forecast_date():
    from research.league_blend.handball_goals import Baseline, Trial
    from research.league_blend.sports import paired_models

    def row(day, h, v, goals):
        return dict(
            date=f"2012-10-{day:02}", home=h, away=v, home_score=goals, away_score=goals - 2
        )

    rows = [
        row(1, "A", "B", 26),
        row(2, "C", "D", 29),
        row(3, "A", "B", 26),
        row(3, "C", "A", 26),
        row(4, "A", "C", 26),
    ]

    def replay_pairs(sport):
        return paired_models(sport, {2012: rows}, 2012, True, Baseline, Trial, check_inputs=True)[0]

    p = replay_pairs("handball")
    rows[2] = row(3, "A", "B", 38)
    updated = replay_pairs("handball")
    np.testing.assert_array_equal(p[:2], updated[:2])
    np.testing.assert_array_equal(p[:, 0], updated[:, 0])
    assert updated[2, 1, 0] < p[2, 1, 0]
    for sport in ("soccer", "basketball", "ice-hockey"):
        other = replay_pairs(sport)
        np.testing.assert_array_equal(other[:, 0], other[:, 1])


def test_hockey_pace_uses_scores_from_this_season_and_half_the_previous_one():
    from research.league_blend.hockey_pace import Baseline, Trial
    from statseye.any_sport import day_game

    def result(day, h, a, x, y, season):
        row = dict(home=h, away=a, home_score=x, away_score=y, season=season)
        return day_game(f"1990-10-{day:02}", row, 0)

    model = Trial(sport="ice-hockey")
    model.learn_day([result(1, "A", "C", 12, 1, "first")])
    model.learn_day([result(2, "B", "A", 1, 1, "second")])
    model.learn_day([result(3, "B", "C", 4, 2, "second")])
    model.learn_day([result(4, "B", "C", 9, 8, "third")._replace(total=None)])
    model.learn_day([result(5, "C", "A", 5, 3, "third")])
    game = result(6, "A", "B", 1, 2, "third").contest
    q, a, p = Baseline.components(model, game)
    quick, adaptive, after = model.components(game)
    assert (quick, adaptive) == (q, a)
    assert after.home * p.away == pytest.approx(after.away * p.home)
    # Two weighted games, 12 goals. A has nine goals in 1.5 games and B four in one.
    pace = np.sqrt((4 / 6 + 20) / 21)
    gap = (p.home - p.away) / (1 - p.draw)
    target = 0.16 / np.sqrt(pace) * (1 - 0.30 * gap**2)
    assert after.draw == pytest.approx(
        p.draw + np.clip((target - p.draw) * 100 / 401, -0.025, 0.025)
    )
    new = result(6, "A", "New", 1, 2, "third").contest
    assert model.components(new) == Baseline.components(model, new)


@pytest.mark.parametrize("name", ["hockey_pace", "hockey_close", "hockey_parity"])
def test_hockey_draw_trial_waits_for_a_completed_draw_date_and_preserves_explicit_settings(name):
    from functools import partial
    from importlib import import_module

    from research.league_blend.sports import paired_models

    study = import_module(f"research.league_blend.{name}")
    Baseline, Trial = study.Baseline, study.Trial

    rows, _ = league(0)
    rows = [r | dict(home_score="3", away_score="1") for r in rows[:88]]
    rows[72]["away_score"] = "3"

    def run(sport="ice-hockey", mode="auto"):
        p, _, _ = paired_models(
            sport,
            {2020: rows},
            2020,
            True,
            partial(Baseline, draws=mode),
            partial(Trial, draws=mode),
            draw_change=True,
            check_inputs=True,
        )
        return p

    pair = run()
    np.testing.assert_array_equal(pair[:72, 0], pair[:72, 1])
    assert (abs(pair[72:, 0, 1] - pair[72:, 1, 1]) > 1e-12).all()
    for sport, mode in [("ice-hockey", "allowed"), ("soccer", "auto")]:
        other = run(sport, mode)
        np.testing.assert_array_equal(other[:, 0], other[:, 1])
    rows[72]["away_score"] = "1"
    decisive = run()
    np.testing.assert_array_equal(pair[:72], decisive[:72])
    np.testing.assert_array_equal(decisive[:, 0], decisive[:, 1])
    disabled = run(mode="never")
    np.testing.assert_array_equal(disabled[:, 0], disabled[:, 1])


def test_hockey_pace_preserves_controls_and_favorites_in_both_historical_replays():
    import csv
    from pathlib import Path

    from research.league_blend import hockey_pace

    def rows(name):
        with Path(hockey_pace.__file__).with_name(name).open(newline="") as f:
            return list(csv.DictReader(f))

    with Path(hockey_pace.__file__).with_suffix(".csv").open(newline="") as f:
        hockey_pace.check_control(list(csv.reader(f)))
    study = rows("hockey_pace.csv")
    assert len(study) == 12
    for row in study:
        assert row["trial_correct"] == row["base_correct"]
        if row["sample"] == "modern":
            assert row["affected"] == "0"
        for metric in ("half_brier", "log_loss", "draw_brier"):
            old, new = (float(row[f"{side}_{metric}"]) for side in ("base", "trial"))
            if row["sample"] in {"primary", "transfer"}:
                assert new < old
            if row["sample"] == "modern":
                assert new == old


@pytest.mark.parametrize("previous,current", [("v41", "v42"), ("v52", "v53")])
def test_hockey_revisions_preserve_picks_controls_and_all_other_sports(previous, current):
    import csv
    from pathlib import Path

    def rows(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    for prefix in ("", "archive-"):
        for before, after in zip(rows(prefix + previous), rows(prefix + current), strict=True):
            if prefix:
                changes = after["model"] == "Blend" and after["sample"] in {
                    *archive.RELEASE,
                    "restart ice-hockey",
                    "continuous ice-hockey",
                }
            else:
                changes = after["sport"] == "ice-hockey"
            if changes:
                for metric in ("half_brier", "log_loss"):
                    assert float(after.pop(metric)) < float(before.pop(metric))
            assert before == after


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("factor", [1, 10])
def test_baseball_runs_compare_season_totals_and_away_games_in_league_units(draws, factor):
    from research.league_blend.baseball_runs import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, x, y, *, season="one", neutral="0"):
        row = dict(
            home=h,
            away=v,
            home_score=x * factor,
            away_score=y * factor,
            season=season,
            neutral=neutral,
        )
        return day_game(f"2024-06-{day:02}", row, 0)

    model = Trial(sport="baseball", draws=draws)
    for g in [
        game(1, "A", "C", 3, 1),
        game(2, "D", "B", 3, 5, neutral="1"),
        game(3, "D", "B", 10, 2),
        game(4, "B", "E", 8, 5)._replace(total=None),
    ]:
        model.learn_day([g])

    def check(g, shift):
        c = g.contest
        assert model.raw_shift(c) == pytest.approx(shift)
        q, a, p = Baseline.components(model, c)
        quick, adaptive, after = model.components(c)
        assert (quick, adaptive, after.draw) == (q, a, p.draw)
        assert after.home / after.away == pytest.approx(p.home / p.away * np.exp(shift))
        if not shift:
            assert after == p

    # League mean is eight runs. B played twice but only once on the road.
    change = (0.5 / 42 + 0.5 / 41 + 0.5 / 41) / 8
    check(game(5, "A", "B", 1, 0), change)
    check(game(5, "B", "A", 1, 0), -change)
    check(game(5, "A", "E", 1, 0), 0)
    check(game(5, "A", "B", 1, 0, season="two"), 0)


def test_baseball_runs_leave_doubleheader_results_out_and_skip_other_sports():
    from research.league_blend.baseball_runs import Baseline, Trial
    from research.league_blend.sports import paired_models

    def game(day, h, v, score):
        return dict(
            date=f"2024-06-{day:02}", home=h, away=v, home_score=score, away_score=score - 1
        )

    rows = [
        game(1, "A", "C", 3),
        game(1, "D", "B", 5),
        game(2, "A", "B", 1),
        game(2, "A", "B", 6),
        game(3, "A", "B", 4),
    ]

    def run(sport):
        return paired_models(sport, {2024: rows}, 2024, True, Baseline, Trial, check_inputs=True)[0]

    before = run("baseball")
    rows[2] = game(2, "A", "B", 15)
    after = run("baseball")
    np.testing.assert_array_equal(before[:2], after[:2])
    np.testing.assert_array_equal(before[:, 0], after[:, 0])
    assert after[2, 1, 0] != before[2, 1, 0]
    for sport in ("soccer", "ice-hockey", "basketball"):
        other = run(sport)
        np.testing.assert_array_equal(other[:, 0], other[:, 1])


def test_baseball_run_totals_bound_large_adjustments_in_either_direction():
    from research.league_blend.baseball_runs import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, x, y):
        return day_game(f"2024-06-{day:02}", dict(home=h, away=v, home_score=x, away_score=y), 0)

    model = Trial(sport="baseball")
    for day in range(1, 25):
        model.learn_day([game(day, "A", "C", 1, 0)])
    model.learn_day([game(25, "D", "B", 100, 99)])
    for home, visitor, sign in [("A", "B", 1), ("B", "A", -1)]:
        c = game(26, home, visitor, 1, 0).contest
        assert model.raw_shift(c) * sign > 0.10
        before = Baseline.components(model, c)[2]
        after = model.components(c)[2]
        assert after.home / after.away == pytest.approx(
            before.home / before.away * np.exp(sign * 0.1)
        )


def test_baseball_runs_reconcile_pooled_swings_and_reject_smaller_weights_on_recent_games():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_runs

    with Path(baseball_runs.__file__).with_suffix(".csv").open(newline="") as stream:
        rows = list(csv.reader(stream))
    baseball_runs.check_control(rows)
    for history, net, swings in [("restart", 37, -3), ("continuous", 32, 20)]:
        samples = {r[0]: dict(zip(rows[0], r, strict=True)) for r in rows[1:] if r[1] == history}
        pooled = samples["pooled-swing"]
        for key in ("games", "net_picks", "changed_picks", "affected"):
            assert int(pooled[key]) == sum(
                int(samples[f"{k}-swing"][key]) for k in ("recent", "transfer")
            )
        assert int(pooled["net_picks"]) == swings
        assert sum(int(samples[f"{k}-all"]["net_picks"]) for k in ("recent", "transfer")) == net
        for key, row in samples.items():
            delta = float(row["trial_log_loss"]) - float(row["base_log_loss"])
            bound = float(row["raw_log_lower_bound"])
            assert bound <= delta + 1e-9
            if key.startswith("recent"):
                assert bound > 0
            for metric in ("half_brier", "log_loss"):
                assert (
                    float(row[f"trial_{metric}"]) < float(row[f"base_{metric}"])
                ) == key.startswith("transfer")


@pytest.mark.parametrize("factor", [1, 10])
@pytest.mark.parametrize("neutral", ["0", "1"])
def test_nfl_points_use_pregame_team_totals_and_reset_each_season(factor, neutral):
    from research.league_blend.nfl_points import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, x, y, season="one"):
        return day_game(
            f"2011-10-{day:02}",
            dict(
                home=h,
                away=v,
                home_score=x * factor,
                away_score=y * factor,
                season=season,
                neutral=neutral,
            ),
            0,
        )

    played = [
        game(1, "A", "C", 30, 10),
        game(2, "D", "B", 25, 15),
        game(3, "E", "B", 50, 40)._replace(total=None),
    ]
    c = game(4, "A", "B", 30, 15).contest
    for sport in ["american-football", "college-football"]:
        old, new = (cls(sport=sport) for cls in (Baseline, Trial))
        for g in played:
            old.learn_day([g])
            new.learn_day([g])
        for g in (game(4, "A", "E", 0, 0), game(4, "A", "B", 0, 0, "two")):
            assert new.target(g.contest) is None
            assert old.components(g.contest) == new.components(g.contest)
        if sport == "college-football":
            assert old.components(c) == new.components(c)
            continue
        # Four games at 20 points for each team augment 30–10 and 15–25.
        # The margin-only result enters the RMS margin but not the point averages.
        margin = (22 * 21 - 19 * 18) / 20
        target = 2 * margin / np.sqrt(200) + (0 if neutral == "1" else 0.30)
        assert new.target(c) == pytest.approx(target)
        q, a, p = old.components(c)
        quick, adaptive, trial = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        z = np.log(p.home / p.away)
        shift = np.clip(0.10 * (target - z), -0.20, 0.20) * min(1, abs(z) / 0.40)
        assert np.log(trial.home / trial.away) == pytest.approx(z + shift)
        assert new.forecast(c) == trial


def test_clipped_brier_bound_includes_breakpoints_and_both_signs_of_curvature():
    from research.league_blend.paired import clipped_brier_bound

    rng = np.random.default_rng(90)
    y = rng.integers(0, 3, 100)
    z = rng.uniform(-4, 4, len(y))
    draw = rng.uniform(0.001, 0.30, len(y))
    step = rng.uniform(-1.5, 1.5, len(y))
    cap = rng.uniform(0, 0.4, len(y))
    step[0] = cap[1] = 0

    def pair(weight):
        win = 1 / (1 + np.exp(-z[:, None] - np.clip(weight * step, -cap, cap)[:, None] * [0, 1]))
        home = win * (1 - draw[:, None])
        return np.stack(
            (home, np.broadcast_to(draw[:, None], home.shape), 1 - home - draw[:, None]), axis=2
        )

    bound = clipped_brier_bound(pair(1), y, step, cap)
    breaks = cap[step != 0] / abs(step[step != 0])
    for w in np.r_[np.linspace(0.001, 1, 51), breaks[(breaks > 0) & (breaks < 1)]]:
        old, new = scores(pair(w), y)[:, :, 0].mean(0)
        assert new - old >= w * bound - 1e-14
    assert clipped_brier_bound(pair(0), y, step * 0, cap) == 0
    with pytest.raises(ValueError, match="does not reproduce"):
        clipped_brier_bound(pair(1), y, -step, cap)
    with pytest.raises(ValueError, match="nonnegative cap"):
        clipped_brier_bound(pair(1), y, step, -cap)
    # At even odds with no draw, a 0.10 shift hurts an away winner.
    even = np.array([[[0.5, 0, 0.5], [1 / (1 + np.exp(-0.10)), 0, 1 / (1 + np.exp(0.10))]]])
    assert clipped_brier_bound(even, [2], [0.30], [0.10]) == pytest.approx(0.025)


def test_nfl_points_match_earlier_controls_across_histories_and_in_the_playoffs():
    import csv
    from pathlib import Path

    from research.league_blend import nfl_points

    def read(name):
        with Path(nfl_points.__file__).with_name(name + ".csv").open(newline="") as f:
            return list(csv.DictReader(f))

    for name in ("nfl_points", "nfl_points_postseason"):
        postseason = name.endswith("postseason")
        control = "nfl_postseason" if postseason else "nfl_breaks"
        history = "mode" if postseason else "history"
        for old, new in zip(read(control), read(name), strict=True):
            for key in (
                "sample",
                history,
                "games",
                "base_half_brier",
                "base_log_loss",
                "base_correct",
            ):
                assert old[key] == new[key]
            assert new["base_correct"] == new["trial_correct"]
            if new["sample"] == "all":
                if postseason:
                    assert new["games"] == "133"
                failure = "continuous" if postseason else "restart"
                for metric in ("half_brier", "log_loss"):
                    assert (float(new["trial_" + metric]) > float(new["base_" + metric])) == (
                        new[history] == failure
                    )


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_basketball_rematch_uses_the_latest_date_and_preserves_training(draws):
    from research.league_blend.basketball_rematches import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h="A", v="B", **options):
        row = dict(home=h, away=v, home_score=105, away_score=100, season="S")
        return day_game(day, row | options, 1)

    base, trial = (cls(sport="basketball", draws=draws) for cls in (Baseline, Trial))
    for day in ("2021-12-31", "2022-01-01"):
        batch = [game(day), game(day, "C", "D")]
        for model in (base, trial):
            model.learn_day(batch)
    for g in [
        game("2022-03-03"),
        game("2022-01-02", season="next"),
        game("2022-01-02", neutral="1"),
        game("2022-01-02", "A", "New"),
        game("2022-01-02", "A", "C"),
    ]:
        assert trial.components(g.contest) == base.components(g.contest)
    for g in [game("2022-03-02"), game("2022-01-02")]:
        q, a, p = base.components(g.contest)
        quick, adaptive, actual = trial.components(g.contest)
        assert q.home > q.away and a.home > a.away
        assert (quick, adaptive, actual.draw) == (q, a, p.draw)
        assert np.log(actual.home / actual.away) == pytest.approx(np.log(p.home / p.away) - 0.05)
    for model in (base, trial):
        model.learn_day([game("2022-01-02", home_score=99)])
    assert base._form.totals == trial._form.totals
    assert base._gaps.totals == trial._gaps.totals
    c = game("2022-01-03").contest
    q, a, p = base.components(c)
    actual = trial.forecast(c)
    assert q.home > q.away and a.home > a.away
    assert np.log(actual.home / actual.away) == pytest.approx(np.log(p.home / p.away) + 0.05)


@pytest.mark.parametrize("reverse", [False, True])
def test_basketball_rematch_averages_busy_dates_and_requires_agreement(reverse, monkeypatch):
    from research.league_blend.basketball_rematches import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def game(i, home, away):
        return day_game("2022-02-01", dict(home=home, away=away, home_score=110, away_score=90), i)

    games = [game(1, "A", "B"), game(2, "B", "A"), game(3, "C", "A")]
    trial = Trial(sport="basketball")
    trial.learn_day(games[::-1] if reverse else games)
    q = Chances(0.6, 0, 0.4)
    p = Chances(0.5, 0.1, 0.4)
    for a in [Chances(0.5, 0, 0.5), Chances(0.3, 0, 0.7), q]:
        monkeypatch.setattr(Baseline, "components", lambda self, c, component=a: (q, component, p))
        for v in ("B", "C"):
            c = day_game(
                "2022-02-02", dict(home="A", away=v, home_score=110, away_score=90), 4
            ).contest
            actual = trial.forecast(c)
            if v == "B" or a != q:
                assert actual == p
            else:
                assert actual.draw == p.draw
                assert actual.home / actual.away == pytest.approx(p.home / p.away * np.exp(0.05))
        assert trial.forecast(games[-1].contest) == p
        assert Trial(sport="ice-hockey").forecast(c) == p


def test_basketball_rematch_evaluation_reproduces_controls_and_rejection():
    import csv
    from pathlib import Path

    from research.league_blend import home_week, surprises
    from research.league_blend.favorites import check_control

    def read(suffix):
        with Path(home_week.__file__).with_name(f"basketball_rematches{suffix}.csv").open() as f:
            return list(csv.reader(f))

    evaluation = read("")
    check_control(evaluation, "basketball_agreement.csv")
    wide = read("-archive")
    home_week.verify_switches(wide, read("-switches"))
    surprises.check_archive(wide[-2:], [("v42", 3)])
    assert home_week.pick_changes(evaluation, ("nba_recent", "transfer")) == {
        "restart": -39,
        "continuous": -20,
    }
    assert home_week.pick_changes(wide, ("basketball",)) == {"restart": -12, "continuous": -28}
    for row in evaluation[1:]:
        if row[0] in ("nba_recent", "transfer"):
            for k in (3, 4):
                assert (float(row[k + 3]) > float(row[k])) == (row[0] == "nba_recent")


def test_rematch_winners_use_earlier_scores_and_verify_the_direction():
    from research.league_blend.paired import Comparison
    from research.league_blend.rematch_winners import previous_results, summarize

    def row(d, h, v):
        return dict(home=h, away=v, date=f"2024-01-0{d}", home_score=91, away_score=90, season="S")

    rows = [row(1, "A", "B"), row(1, "D", "E"), row(2, "B", "A"), row(4, "B", "A")]
    y, previous, venue = previous_results({2024: rows}, 2024, True)
    assert list(y) == [0, 0]
    assert list(previous) == [2, 0]
    assert list(venue) == [-1, 1]
    p = 1 / (1 + np.exp(-0.025))
    x, v = [p, 0, 1 - p], [1 - p, 0, p]
    pair = np.array([[v, x], [x, v]])
    results = Comparison()
    summarize(results, "example", True, pair, y, previous, venue)
    assert results.rows[2][12] == "0.500000000"
    with pytest.raises(ValueError, match="previous winner"):
        summarize(results, "example", True, pair, y, previous[::-1], venue)
    with pytest.raises(ValueError, match="one decisive meeting"):
        previous_results({2024: rows + [rows[-1]]}, 2024, True)


def test_rematch_winner_groups_reconcile_to_the_main_evaluation():
    import csv
    from pathlib import Path

    folder = Path(archive.__file__).parent
    with (folder / "rematch_winners.csv").open() as stream:
        data = {(r[0], r[1]): r for r in list(csv.reader(stream))[1:]}
    with (folder / "basketball_rematches.csv").open() as stream:
        for row in list(csv.reader(stream))[1:]:
            name, history = row[:2]
            if name not in ("nba_recent", "nba", "wnba"):
                continue
            assert data[name, history][:10] == row[:10]
            affected, switched, held = (
                data[name + " " + part, history] for part in ("affected", "switched", "held")
            )
            assert [switched[2], affected[2]] == row[10:]
            assert int(affected[2]) == int(switched[2]) + int(held[2])
            assert switched[9] == row[9]
            if name == "nba_recent":
                assert all(float(v) > 0 for v in data[name, history][-3:])


@pytest.mark.parametrize("reverse", [False, True])
def test_handball_expectations_hold_back_dates_and_never_learn_from_their_own_shift(reverse):
    from research.league_blend.handball_expectations import Baseline, Trial
    from statseye.any_sport import day_game

    def game(d, h, v, margin, **options):
        row = dict(home=h, away=v, home_score=25 + margin, away_score=25, season="S")
        return day_game(f"2020-09-{d:02}", row | options, d)

    old, new = (cls(sport="handball", promotion=True) for cls in (Baseline, Trial))
    opening = [game(1, "A", "X", 2), game(1, "Y", "B", 4)]
    for model in (old, new):
        model.learn_day(opening)
    assert new.errors["S", "A"] == [1]
    assert new.errors["S", "B"] == [-1]
    for c in [
        game(2, "A", "New", 1),
        game(2, "A", "B", 0, neutral="1"),
        game(2, "A", "B", 0, season="T"),
    ]:
        assert old.components(c.contest) == new.components(c.contest)
    games = [game(2, "A", "B", 0), game(2, "A", "Y", -2)]
    expected = []
    for g in games:
        q, a, p = old.components(g.contest)
        quick, adaptive, actual = new.components(g.contest)
        assert (quick, adaptive, actual.draw) == (q, a, p.draw)
        assert actual.home / actual.away == pytest.approx(
            p.home / p.away * np.exp(0.2 if not g.margin else 0)
        )
        expected.append(np.sign(g.margin) - (p.home - p.away))
    old.learn_day(games)
    new.learn_day(games[::-1] if reverse else games)
    assert sorted(new.errors["S", "A"]) == pytest.approx(sorted([1, *expected]))
    c = game(3, "B", "A", 1).contest
    q, a, p = old.components(c)
    quick, adaptive, actual = new.components(c)
    diff = (-1 - expected[0]) / 6 - (1 + sum(expected)) / 7
    assert (quick, adaptive, actual.draw) == (q, a, p.draw)
    assert actual.home / actual.away == pytest.approx(
        p.home / p.away * np.exp(np.clip(diff / 2, -0.25, 0.25))
    )


@pytest.mark.parametrize("sport", ["handball", "soccer", "basketball"])
def test_handball_expectations_cap_and_sport_boundary(sport):
    from research.league_blend.handball_expectations import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, i):
        return day_game(
            f"2021-01-0{day}", dict(home="A", away="B", home_score=22, away_score=20), i
        )

    base, trial = (cls(sport=sport) for cls in (Baseline, Trial))
    for model in (base, trial):
        model.learn_day([game(1, i) for i in range(5)])
    c = game(2, 0).contest
    p = base.forecast(c)
    a = trial.forecast(c)
    if sport == "handball":
        assert a.home / a.away == pytest.approx(p.home / p.away * np.exp(0.25))
    else:
        assert p == a


def test_handball_mixture_checks_require_matched_games_and_preserve_draw_estimates():
    from research.league_blend.handball_mixtures import aligned, component_pair

    base = np.array([[0.4, 0.2, 0.4], [0.5, 0.1, 0.4]])
    component = np.array([[0.75, 0, 0.25], [0.2, 0.2, 0.6]])
    pair = component_pair(base, component)
    aligned((base, pair[:, 0, 1]), (pair[:, 0], pair[:, 1, 1]))
    np.testing.assert_allclose(pair[:, 1], [[0.6, 0.2, 0.2], [0.225, 0.1, 0.675]])
    with pytest.raises(ValueError, match="Missing decisive"):
        component_pair(base, np.array([[0, 1, 0], [0.5, 0, 0.5]]))
    with pytest.raises(ValueError, match="share a control"):
        aligned((base,), (base[::-1],))


def test_handball_joint_brier_requires_positive_derivatives_and_all_models():
    import csv
    from pathlib import Path

    from research.league_blend.handball_mixtures import check_joint_brier

    with Path(archive.__file__).with_name("handball_mixtures.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 48
    slopes = {True: {}, False: {}}
    for row in rows:
        name = row["sample"]
        if name.endswith(" development"):
            continue
        restart = row["history"] == "restart"
        if not restart and name not in ("Quick", "Adaptive"):
            assert float(row["brier_slope"]) > 0 and float(row["log_slope"]) > 0
        if name in ("draws", "balance"):
            assert float(row["draw_slope"]) < 0 if restart else float(row["draw_slope"]) > 0
        else:
            assert float(row["draw_slope"]) == 0
            slopes[restart][name] = float(row["brier_slope"])
    assert slopes[True]["Quick"] < 0 < slopes[False]["Quick"]
    assert slopes[False]["Adaptive"] < 0 < slopes[True]["Adaptive"]
    check_joint_brier(slopes)
    slopes[False]["Adaptive"] = -0.06 * slopes[True]["Adaptive"]
    with pytest.raises(ValueError, match="joint handball mixture"):
        check_joint_brier(slopes)
    del slopes[True]["strength"]
    with pytest.raises(ValueError, match="Incomplete"):
        check_joint_brier(slopes)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_hockey_recent_totals_use_both_cutoffs_and_keep_final_draw_chances(mode):
    from research.league_blend.hockey_totals import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home="A", away="B", score=(4, 3), **options):
        row = dict(home=home, away=away, home_score=score[0], away_score=score[1], season="S")
        return day_game(f"1981-03-{day:02}", row | options, day)

    old, trial = (cls(sport="ice-hockey", draws=mode) for cls in (Baseline, Trial))
    for fit in (old, trial):
        fit.learn_day([game(1, "X", "A", (6, 4)), game(1, "D", "B", (4, 3))])
        fit.learn_day([game(15, "B", "E", (3, 1)), game(15, "A", "C", (2, 1))])
        fit.learn_day(
            [game(18, "A", "D", (0, 0) if mode != "never" else (3, 2)), game(18, "B", "G", (2, 0))]
        )

    def check(result, diff):
        c = result.contest
        q, a, p = old.components(c)
        quick, adaptive, new = trial.components(c)
        assert (q, a, p.draw) == (quick, adaptive, new.draw)
        assert np.log(new.home / new.away) - np.log(p.home / p.away) == pytest.approx(
            np.clip(0.002 * diff, -0.12, 0.12)
        )
        if diff == 0:
            assert p == new

    recent = 4 if mode != "never" else -6
    check(game(22), recent + 2 - 3)
    check(game(23), recent + 1)
    check(game(23, "B", "A"), -recent - 1)
    check(game(26), 0)
    check(game(22), recent + 2 - 3)
    for c in (game(22, neutral="1"), game(22, season="T"), game(22, "New", "B")):
        check(c, 0)
    for fit in (old, trial):
        fit.learn_day([game(23, "A", "X", (70, 4))])
    check(game(24), -100)


@pytest.mark.parametrize("missing", [None, 0, -1, float("nan"), float("inf")])
def test_hockey_recent_totals_skip_incomplete_records_until_expiry(missing):
    from research.league_blend.hockey_totals import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, x):
        row = dict(home=home, away=away, home_score=x, away_score=0)
        return day_game(f"1982-01-{day:02}", row, day)

    for sport in ("ice-hockey", "basketball", "soccer"):
        old, new = (cls(sport=sport) for cls in (Baseline, Trial))
        for fit in (old, new):
            fit.learn_day([game(1, "X", "A", 1)._replace(total=missing), game(1, "B", "Z", 2)])
            fit.learn_day([game(17, "A", "C", 4), game(17, "B", "D", 0)])
        c = game(22, "A", "B", 2).contest
        assert old.components(c) == new.components(c)
        c = game(23, "A", "B", 2).contest
        assert (old.components(c) != new.components(c)) == (sport == "ice-hockey")


def test_hockey_recent_totals_withhold_the_entire_day_and_use_both_results():
    from research.league_blend.hockey_totals import Baseline, Trial
    from research.league_blend.sports import paired_models

    def row(day, h, v, x, y):
        return dict(date=f"1990-01-{day:02}", home=h, away=v, home_score=x, away_score=y)

    rows = [
        row(1, "A", "X", 2, 1),
        row(1, "B", "Y", 1, 0),
        row(2, "A", "C", 1, 0),
        row(2, "A", "B", 3, 2),
        row(3, "A", "B", 2, 0),
    ]

    def play():
        return paired_models(
            "ice-hockey", {1990: rows}, 1990, True, Baseline, Trial, check_inputs=True
        )[0]

    before = play()
    rows[2] = row(2, "A", "C", 5, 4)
    after = play()
    np.testing.assert_array_equal(before[:2], after[:2])
    for pair, goals in ((before, 1), (after, 9)):
        odds = np.log(pair[:, :, 0] / pair[:, :, 2])
        assert odds[2, 1] - odds[2, 0] == pytest.approx(-0.004 * (2 + goals))


def test_hockey_recent_totals_probability_and_pick_boundaries():
    from research.league_blend.hockey_totals import crossings, loss_limit, path_summary

    pair = np.array([[[0.6, 0, 0.4], [0.2, 0, 0.8]]] * 2)
    y = np.array([0, 2])
    # At half weight the symmetric forecasts exchange their scores.
    assert loss_limit(pair, y) == pytest.approx(0.5)
    assert loss_limit(pair[:1], y[:1]) == 0
    assert loss_limit(pair[1:], y[1:]) == pytest.approx(1)
    cuts, delta = crossings(pair, y)
    np.testing.assert_allclose(cuts, 0.25)
    np.testing.assert_array_equal(delta, [-1, 1])
    assert path_summary([(cuts, delta)], 0.5)["width"] == pytest.approx(0.5)
    paths = [
        (np.array([0.25, 0.5, 0.5]), np.array([1, -1, -1])),
        (np.array([0.375, 0.75]), np.array([1, 1])),
    ]
    assert path_summary(paths, 0.75) == dict(
        intervals=4, passing=3, width=0.5, passing_ties=3, gains=1, gains_at_ties=1
    )
    assert path_summary(paths, 0) == {}
    pair[0, 0] = [0.5, 0, 0.5]
    with pytest.raises(ValueError, match="Tied endpoint"):
        crossings(pair, y)
    pair[0, 0] = [0.3, 0.5, 0.2]
    with pytest.raises(ValueError, match="fixed draw"):
        crossings(pair, y)


@pytest.mark.parametrize(
    "study,restart,continuous",
    [
        ("hockey_totals", -30, -7),
        ("hockey_rates", -6, 0),
        ("hockey_conceded", -5, 5),
        ("hockey_share", 0, -3),
    ],
)
def test_hockey_pick_breakdown_matches_frozen_replay(study, restart, continuous):
    import csv
    from pathlib import Path

    from research.league_blend.hockey_totals import check_control

    folder = Path(archive.__file__).parent
    with (folder / f"{study}.csv").open() as stream:
        rows = list(csv.reader(stream))
    check_control(rows)
    main = {(r[0], r[1]): r for r in rows[1:]}
    with (folder / f"{study}_picks.csv").open() as stream:
        groups = list(csv.reader(stream))[1:]
    assert len(groups) == 12
    for history, net in (("restart", restart), ("continuous", continuous)):
        changes = []
        for label in ("primary", "transfer"):
            record = main[label, history]
            all_games, switched, held = [
                row for row in groups if row[0].split()[0] == label and row[1] == history
            ]
            assert all_games[:10] == record[:10]
            assert int(switched[2]) + int(held[2]) == int(record[2])
            assert switched[2] == record[10]
            assert switched[9] == record[9] and held[9] == "0"
            assert 0 < float(all_games[-1]) <= 1
            for index in range(3, 9):
                mean = sum(int(r[2]) * float(r[index]) for r in (switched, held)) / int(record[2])
                assert mean == pytest.approx(float(record[index]), abs=1e-9)
            if study == "hockey_totals":
                assert min(map(float, main[label + "-swing", history][12:14])) > 0
            else:
                for r in (all_games, held):
                    assert float(r[6]) < float(r[3]) and float(r[7]) < float(r[4])
                worsened = (
                    history == "restart"
                    or study == "hockey_share"
                    or (study == "hockey_conceded" and label == "primary")
                )
                for metric in (3, 4):
                    assert (float(switched[metric + 3]) > float(switched[metric])) == worsened
            changes.append(int(switched[9]))
        assert sum(changes) == net


def _venue_game(day, home, away, x=80, y=50, **kwargs):
    from statseye.any_sport import day_game

    row = dict(home=home, away=away, home_score=x, away_score=y, **kwargs)
    return day_game(f"2020-09-{day:02}", row, 0)


@pytest.mark.parametrize("totals", [True, False])
@pytest.mark.parametrize("first_home", [True, False])
def test_venue_scores_keep_games_by_role_not_date(totals, first_home):
    from research.league_blend.venue_scores import VenueScores

    home = _venue_game(1 if first_home else 2, "A", "C", 80, 45)
    away = _venue_game(2 if first_home else 1, "B", "A", 64, 70)
    scores_by_role = VenueScores(totals=totals)
    for game in sorted((home, away), key=lambda g: g.contest.at):
        scores_by_role.learn_day([game])
    query = _venue_game(3, "Z", "A").contest
    last = -1 if first_home else 1
    assert scores_by_role.difference(query, "A") == (last, -9 if totals else 10)
    assert scores_by_role.difference(_venue_game(3, "Z", "A", season="new").contest, "A") == (0, 0)
    assert scores_by_role.difference(_venue_game(2, "Z", "A").contest, "A") == (0, 0)
    assert scores_by_role.difference(query, "C") == (0, 0)


@pytest.mark.parametrize("bad", ["neutral", "repeat", "double", None, -1, 1, np.inf, np.nan])
def test_venue_scores_do_not_reach_back_past_unusable_games(bad):
    from research.league_blend.venue_scores import VenueScores

    tracker = VenueScores(totals=True)
    tracker.learn_day([_venue_game(1, "A", "B")])
    match = _venue_game(2, "C", "A")
    if bad == "neutral":
        fixtures = [_venue_game(2, "C", "A", neutral="1")]
    elif bad == "repeat":
        fixtures = [_venue_game(2, "A", "C")]
    elif bad == "double":
        fixtures = [_venue_game(2, "X", "A"), match]
    else:
        fixtures = [match._replace(total=bad)]
    tracker.learn_day(fixtures)
    query = _venue_game(5, "A", "B").contest
    assert tracker.difference(query, "A") == (0, 0)
    tracker.learn_day([_venue_game(3, "A", "Y")])
    assert tracker.difference(query, "A") == (0, 0)
    tracker.learn_day([_venue_game(4, "D", "A", 0, 0)])
    assert tracker.difference(query, "A") == (-1, 130)


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("sport", ["australian-football", "american-football"])
@pytest.mark.parametrize("points", [25, 85, 230])
def test_venue_score_trials_only_adjust_the_intended_winner_odds(sport, draws, points):
    from research.league_blend import afl_scoring, nfl_venue

    for module in (afl_scoring, nfl_venue):
        old, new = (cls(sport=sport, draws=draws) for cls in (module.Baseline, module.Trial))
        for model in old, new:
            model.learn_day(
                [_venue_game(1, "B", "X", points, points - 15), _venue_game(1, "Y", "A", 90, 70)]
            )
            model.learn_day([_venue_game(2, "Z", "B", 100, 80), _venue_game(2, "A", "W", 110, 70)])
        c = _venue_game(3, "A", "B").contest
        q, a, p = old.components(c)
        quick, adaptive, trial = new.components(c)
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        z = np.log(p.home / p.away)
        scale = np.sqrt((15**2 + 20**2 + 20**2 + 40**2) / 4)
        shift = 0
        enabled = draws == "auto" and (module is afl_scoring) == (sport == "australian-football")
        assert (new.points is not None) == enabled
        if enabled:
            if sport == "australian-football":
                shift = np.clip(0.1 * (80 - points) / scale, -0.15, 0.15)
            else:
                delta = (180 - 160) + (2 * points - 15 - 180)
                shift = np.clip(0.05 * delta / scale, -0.15, 0.15) * min(1, abs(z) / 0.4)
                assert np.argmax(p) == np.argmax(trial)
        assert np.log(trial.home / trial.away) == pytest.approx(z + shift)
        for game in (
            _venue_game(3, "A", "B", neutral="1"),
            _venue_game(3, "New", "B"),
            _venue_game(3, "A", "B", season="other"),
        ):
            assert new.components(game.contest) == old.components(game.contest)
        assert new.forecast(c) == trial


def test_venue_score_evaluations_and_omitted_seasons():
    import csv
    from pathlib import Path

    from research.league_blend import afl_scoring

    def read(name):
        with Path(afl_scoring.__file__).with_name(name + ".csv").open() as stream:
            return list(csv.reader(stream))

    def check_omissions(rows, history, offset, flip_years):
        group = [r for r in rows[1:] if r[1] == history]
        seasons = [r for r in group if r[0].isdigit()]
        total = next(r for r in group if r[0] == "all")
        assert sum(int(r[2]) for r in seasons) == int(total[2])
        for k, expected in enumerate(flip_years, offset):
            changes = {r[0]: int(r[2]) * (float(r[k + 3]) - float(r[k])) for r in seasons}
            full = sum(changes.values())
            assert full / int(total[2]) == pytest.approx(
                float(total[k + 3]) - float(total[k]), abs=2e-9
            )
            assert {yr for yr, d in changes.items() if full * (full - d) < 0} == expected
        return total

    afl = read("afl_scoring")
    afl_scoring.check_control(afl)
    for history, net in (("restart", -3), ("continuous", -2)):
        total = check_omissions(afl, history, 3, [{"2019"}, {"2019", "2021"}])
        assert total[9:] == [str(net), "31" if history == "restart" else "24", "871"]
        assert float(total[6]) < float(total[3]) and float(total[7]) < float(total[4])
    regular = read("nfl_venue")
    playoffs = read("nfl_venue_postseason")
    for history in ("restart", "pairs", "continuous"):
        total = check_omissions(regular, history, 4, [set(), set()])
        assert total[3] == "2170" and total[6] == total[9]
        assert float(total[7]) > float(total[4]) and float(total[8]) > float(total[5])
        assert min(map(float, total[10:])) > 0
        post = check_omissions(playoffs, history, 3, [{"2021"}, {"2021"}])
        assert post[2] == "133" and post[9:] == ["0", "99"]
        assert float(post[6]) < float(post[3]) and float(post[7]) < float(post[4])


@pytest.mark.parametrize("pace", [0.0001, 0.8, 1.0, 1.2, 100.0])
@pytest.mark.parametrize("win", [0.01, 0.35, 0.5, 0.65, 0.99])
def test_soccer_curve_uses_signed_odds_and_bounded_draw_change(pace, win):
    from research.league_blend.soccer_curve import adjust
    from statseye.adaptive import Chances

    for draw in (0.05, 0.28, 0.33, 1 / 3, 0.5):
        p = Chances((1 - draw) * win, draw, (1 - draw) * (1 - win))
        assert adjust(p, None) == p
        result = adjust(p, pace)
        if draw >= 1 / 3:
            assert result == p
            continue
        target = 0.29 * 4 * win * (1 - win) * (0.95 + 0.1 * win) / np.sqrt(np.sqrt(pace))
        assert result.draw == pytest.approx(
            draw + np.clip(0.15 * (target - draw), -0.025, min(0.025, (1 / 3 - draw) / 2))
        )
        assert result.home / result.away == pytest.approx(p.home / p.away)
        assert sum(result) == pytest.approx(1)
        assert 0 < result.draw < 1 / 3
        assert (np.asarray(p) == max(p)).tolist() == (np.asarray(result) == max(result)).tolist()


@pytest.mark.parametrize("draw_mode", ["auto", "allowed", "never"])
@pytest.mark.parametrize("study", ["soccer_curve", "soccer_spread", "soccer_scoring"])
def test_soccer_draw_trials_only_use_earlier_draws_and_returning_teams(draw_mode, study):
    from importlib import import_module

    module = import_module(f"research.league_blend.{study}")
    Baseline, Trial, adjust = module.Baseline, module.Trial, module.adjust
    from statseye.any_sport import day_game

    def match(day, h, a, x=1, y=0, **kwargs):
        row = dict(home=h, away=a, home_score=x, away_score=y, **kwargs)
        return day_game(f"2018-07-{day:02}", row, 0)

    for sport in ("soccer", "ice-hockey", "other"):
        old, trial = (cls(sport=sport, draws=draw_mode) for cls in (Baseline, Trial))
        for model in old, trial:
            model.learn_day([match(1, "A", "B"), match(1, "C", "D", 3, 0)])
        c = match(2, "A", "D").contest
        assert old.components(c) == trial.components(c)
        for model in old, trial:
            model.learn_day([match(2, "A", "D", 1, int(draw_mode != "never")), match(2, "B", "C")])
        for fixture in (match(3, "New", "B"), match(3, "C", "D", neutral="1")):
            assert old.components(fixture.contest) == trial.components(fixture.contest)
        c = match(3, "A", "C").contest
        q, a, p = old.components(c)
        quick, adaptive, new = trial.components(c)
        assert (q, a) == (quick, adaptive)
        if sport == "soccer" and draw_mode != "never":
            # Seven goals in four matches. A played in games with three, C with four.
            league = 7 / 4
            pace = np.sqrt((3 + 20 * league) * (4 + 20 * league)) / (22 * league)
            # Squared margins were 1 and 10 for these two teams, 11 overall.
            diff = 9 / (22 * (11 / 4))
            # A scored twice, C three times, with a league mean of 7/8 per side.
            rates = ((20 + 2 * 8 / 7) / 22, (20 + 3 * 8 / 7) / 22)
            inputs = {"soccer_curve": pace, "soccer_spread": diff, "soccer_scoring": rates}
            assert new == pytest.approx(adjust(p, inputs[study]))
            assert p.draw != new.draw
        else:
            assert p == new


def test_soccer_spread_gives_previous_season_half_weight_and_uses_only_margins():
    from research.league_blend.soccer_spread import Margins
    from statseye.any_sport import day_game

    def game(year, h, a, x, y):
        row = dict(home=h, away=a, home_score=x, away_score=y)
        return day_game(f"{year}-05-01", row, 0)._replace(total=None)

    history = Margins()
    query = game(2020, "A", "B", 1, 0).contest
    assert history.difference(query) == 0
    history.learn_day([game(2019, "A", "X", 1, 4), game(2019, "B", "Y", 1, 1)])
    assert history.difference(query) == pytest.approx(-1 / 20.5)
    history.learn_day([game(2020, "Z", "B", 1, 2)])
    league = (9 / 2 + 1) / 2
    assert history.difference(query) == pytest.approx(
        (20 + 1 / league) / 21.5 - (20 + 4.5 / league) / 20.5
    )
    assert history.difference(game(2021, "A", "B", 1, 0).contest) == pytest.approx(0)
    history.learn_day([game(2021, "Z", "B", 1, 1)])
    assert history.difference(game(2022, "A", "B", 1, 0).contest) == 0


@pytest.mark.parametrize("draw", [0.01, 0.18, 0.33, 0.4])
@pytest.mark.parametrize("diff", [-20, -0.5, 0, 0.5, 20])
def test_soccer_spread_is_symmetric_and_capped(draw, diff):
    from research.league_blend.soccer_spread import adjust
    from statseye.adaptive import Chances

    p = Chances(0.8 * (1 - draw), draw, 0.2 * (1 - draw))
    new = adjust(p, diff)
    assert new == pytest.approx(adjust(Chances(*p[::-1]), -diff)[::-1])
    assert sum(new) == pytest.approx(1)
    assert new.home / new.away == pytest.approx(4)
    if draw >= 1 / 3 or not diff:
        assert p == new
    else:
        cap = min(0.025, draw * 0.25)
        assert new.draw == pytest.approx(
            draw + np.clip(draw * 0.06 * diff, -cap, min(cap, (1 / 3 - draw) / 2))
        )
    even = Chances((1 - draw) / 2, draw, (1 - draw) / 2)
    assert adjust(even, diff) == even


@pytest.mark.parametrize("study", ["soccer_curve", "soccer_spread", "soccer_scoring"])
def test_soccer_draw_replays_reconcile_controls_matchups_and_all_eighteen_checks(study):
    import csv
    from pathlib import Path

    def read(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    def key(row):
        return row["group"], row["history"], row["division"]

    previous = "soccer_spread" if study == "soccer_scoring" else "soccer_roles"
    control = {key(row): row for row in read(previous)}
    rows = read(study)
    assert len(rows) == 56
    for row in rows:
        ref = control[key(row)]
        assert row["games"] == ref["games"]
        for k in ("half_brier", "log_loss", "correct"):
            assert row["base_" + k] == ref["trial_" + k]
        assert row["base_draw_brier"] == ref.get("trial_draw_brier", ref.get("draw_brier"))
        assert row["changed_picks"] == row["net_picks"] == "0"
        assert row["base_correct"] == row["trial_correct"]
    details = read(study + "_breakdown")
    checks = 0
    for row in rows:
        group, history, name = key(row)
        if name not in ("all", "2-99"):
            continue
        samples = {
            s["matchup"]: s
            for s in details
            if (s["group"], s["history"]) == ("2-99" if name == "2-99" else group, history)
        }
        assert samples["all"]["games"] == row["games"]
        for pair in (("home or tied", "visitor"), ("below 90%", "90% or more")):
            for count in ("games", "affected"):
                assert sum(int(samples[k][count]) for k in pair if k in samples) == int(
                    samples["all"][count]
                )
        for metric, change in (
            ("half_brier", "half_brier_change"),
            ("log_loss", "log_loss_change"),
            ("draw_brier", "draw_error_change"),
        ):
            difference = float(row["trial_" + metric]) - float(row["base_" + metric])
            assert difference == pytest.approx(float(samples["all"][change]), abs=1.1e-9)
            failed = history == "continuous" and (
                study == "soccer_curve" or (study == "soccer_scoring" and name == "2-99")
            )
            assert (difference < 0) != failed
            checks += 1
        if study == "soccer_curve" and group == "primary" and history == "continuous":
            assert all(
                float(samples["all"][k]) > 0 for k in ("brier_slope", "log_slope", "draw_slope")
            )
    assert checks == 18
    development = read(study + "_development")
    assert sum(int(row["games"]) for row in development if row["division"] == "all") == 12206
    for row in development:
        if row["division"] == "all":
            for metric in ("half_brier", "log_loss", "draw_brier"):
                assert float(row["trial_" + metric]) < float(row["base_" + metric])


def test_v44_changes_only_soccer_and_keeps_archive_picks():
    import csv
    from pathlib import Path

    def read(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.reader(f))[1:]

    for previous, after in zip(read("v43"), read("v44"), strict=True):
        if previous[1] != "soccer":
            assert previous == after
        else:
            assert previous[:3] == after[:3] and previous[-1] == after[-1]
            assert all(float(after[i]) < float(previous[i]) for i in (3, 4))
    changed = set()
    for old, new in zip(read("archive-v42"), read("archive-v44"), strict=True):
        assert old[:3] == new[:3] and old[-1] == new[-1]
        if old != new:
            assert old[1] == "Blend"
            assert all(float(new[i]) < float(old[i]) for i in (3, 4))
            changed.add(old[0])
    assert changed == {
        "restart",
        "continuous",
        "2-19",
        "20-99",
        "100+",
        "swing",
        "both new",
        "restart soccer",
        "continuous soccer",
    }


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_attack_uses_only_prior_complete_scores_this_season(mode):
    from dataclasses import replace

    from research.league_blend.soccer_attack import Baseline, Trial
    from statseye.any_sport import day_game

    def match(h, a, x, y, day=1):
        row = dict(home=h, away=a, home_score=x, away_score=y, season="current")
        return day_game(f"2023-01-{day:02}", row, day)

    batch = [
        match("A", "C", 4, 1),
        match("D", "B", 0, 1),
        match("E", "F", 5, 0)._replace(total=None),
    ]
    game = match("A", "B", 2, 1, 2).contest
    for sport in ("soccer", "handball"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for model in (old, new):
            model.learn_day(batch)
        quick, adaptive, p = old.components(game)
        q, a, revised = new.components(game)
        assert (quick, adaptive, p.draw) == (q, a, revised.draw)
        gap = (p.home - p.away) / (p.home + p.away)
        shift = (1 + gap) / 33 if sport == "soccer" else 0.0
        assert new.offset(game, p) == pytest.approx(shift)
        assert np.log(revised.home / revised.away) - np.log(p.home / p.away) == pytest.approx(shift)
        for fixture in (
            replace(game, neutral=True),
            replace(game, season="next"),
            match("A", "E", 1, 0, 2).contest,
        ):
            assert new.components(fixture) == old.components(fixture)


def test_soccer_attack_bounds_both_directions_and_handles_scoreless_seasons():
    from dataclasses import replace

    from research.league_blend.soccer_attack import Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def match(day, home, away, x):
        row = dict(home=home, away=away, home_score=x, away_score=0)
        return day_game(f"2020-01-0{day}", row, day)

    model = Trial(sport="soccer")
    p = Chances(0.4, 0.2, 0.4)
    model.learn_day([match(1, f"H{i}", f"A{i}", 0) for i in range(10)])
    game = match(3, "H0", "A1", 0).contest
    assert model.offset(game, p) == 0
    model.learn_day([match(2, "H0", "A2", 10)])
    assert model.offset(game, p) == 0.1
    assert model.offset(replace(game, home=game.away, away=game.home), p) == -0.1


def test_soccer_attack_replays_v44_and_rejects_worse_winner_accuracy():
    import csv
    from pathlib import Path

    def read(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return {(r["group"], r["division"], r["history"]): r for r in csv.DictReader(f)}

    old = read("soccer_spread")
    trial = read("soccer_attack")
    assert len(old) == 56 and len(trial) == 58
    for key, v in old.items():
        row = trial[key]
        assert (row["games"], row["draw_brier"]) == (v["games"], v["trial_draw_brier"])
        for metric in ("half_brier", "log_loss", "correct"):
            assert row["base_" + metric] == v["trial_" + metric]
    for history, change in (("restart", -46), ("continuous", -44)):
        pooled = trial["pooled", "all", history]
        divisions = [
            r
            for (group, name, mode), r in trial.items()
            if group in {"primary", "transfer"} and name != "all" and mode == history
        ]
        assert len(divisions) == 22
        for field in ("games", "changed_picks", "net_picks"):
            assert sum(int(r[field]) for r in divisions) == int(pooled[field])
        assert int(pooled["net_picks"]) == change
        for group, name in (("primary", "all"), ("transfer", "all"), ("earlier", "2-99")):
            row = trial[group, name, history]
            for metric in ("half_brier", "log_loss"):
                assert (float(row["trial_" + metric]) < float(row["base_" + metric])) == (
                    (group, history) != ("primary", "continuous")
                )


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
@pytest.mark.parametrize("factor", [1, 10])
def test_baseball_high_recounts_at_todays_threshold_and_expires_old_scores(draws, factor):
    from dataclasses import replace

    from research.league_blend.baseball_high import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, runs):
        row = dict(home=home, away=away, home_score=(runs - 1) * factor, away_score=factor)
        return day_game(f"2024-05-{day:02}", row, 0)

    model = Trial(sport="baseball", draws=draws)
    fixture = game(29, "A", "B", 5).contest

    def check(c, shift):
        q, a, p = Baseline.components(model, c)
        quick, adaptive, new = model.components(c)
        assert (q, a, p.draw) == (quick, adaptive, new.draw)
        assert model.raw_shift(c) == pytest.approx(shift)
        assert new.home / new.away == pytest.approx(np.exp(shift) * p.home / p.away)
        if not shift:
            assert p == new

    # A's games have six runs and B's ten. A doubleheader counts twice.
    for day in range(1, 15):
        model.learn_day([game(day, "A", "C", 6), game(day, "D", "B", 10)])
    check(fixture, 0)
    model.learn_day([game(15, "A", "C", 6), game(15, "D", "B", 10)._replace(total=None)])
    check(fixture, 0)
    model.learn_day([game(16, "D", "B", 10), game(16, "D", "B", 10), game(16, "A", "C", 6)])
    check(fixture, 0.1)
    check(replace(fixture, home=fixture.away, away=fixture.home), -0.1)
    check(replace(fixture, neutral=True), 0)
    check(replace(fixture, season="new"), 0)
    check(game(30, "A", "B", 5).contest, 0.1)
    check(game(31, "A", "B", 5).contest, 0)
    # A third team's result increases the threshold above ten.
    model.learn_day([game(17, "E", "F", 20)])
    check(fixture, 0)


def test_baseball_high_keeps_doubleheader_forecasts_equal_and_skips_other_sports():
    from research.league_blend.baseball_high import Baseline, Trial
    from research.league_blend.sports import paired_models

    def game(day, home, away, runs):
        return dict(
            date=f"2020-05-{day:02}", home=home, away=away, home_score=runs - 1, away_score=1
        )

    earlier = [g for day in range(1, 16) for g in (game(day, "A", "C", 6), game(day, "D", "B", 10))]
    latest = [game(16, "A", "B", 5), game(16, "A", "B", 24)]
    for sport in ("baseball", "basketball"):
        p, _, _ = paired_models(
            sport, {2020: earlier + latest}, 2020, True, Baseline, Trial, check_inputs=True
        )
        assert np.array_equal(p[-1], p[-2])
        assert np.array_equal(p[:-2, 0], p[:-2, 1])
        assert (p[-1, 1, 0] > p[-1, 0, 0]) == (sport == "baseball")


def test_baseball_high_verifies_the_controls_and_swing_decision():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_high, baseball_runs

    source = Path(baseball_high.__file__)
    for dev in (True, False):
        path = (
            source.with_name("baseball_high_development.csv") if dev else source.with_suffix(".csv")
        )
        with path.open(newline="") as f:
            rows = list(csv.reader(f))
        if not dev:
            baseball_runs.check_control(rows)
        for history, net, swings in (
            (("restart", 13, 9), ("continuous", 21, 7))
            if dev
            else (("restart", 11, -15), ("continuous", -5, -6))
        ):
            samples = {
                r[0]: dict(zip(rows[0], r, strict=True)) for r in rows[1:] if r[1] == history
            }
            pooled = samples["pooled-swing"]
            for k in ("games", "net_picks", "changed_picks", "affected"):
                assert int(pooled[k]) == sum(
                    int(samples[t + "-swing"][k]) for t in ("recent", "transfer")
                )
            assert int(pooled["net_picks"]) == swings
            assert sum(int(samples[t + "-all"]["net_picks"]) for t in ("recent", "transfer")) == net
            for label, v in samples.items():
                improves = (
                    dev
                    or label.startswith("transfer")
                    or (label == "recent-all" and history == "restart")
                )
                for metric in ("half_brier", "log_loss"):
                    assert (float(v["trial_" + metric]) < float(v["base_" + metric])) == improves
                if dev and label.endswith("-all"):
                    assert (
                        v["lower_brier_seasons"]
                        == v["lower_log_seasons"]
                        == ("3" if label == "recent-all" else "10")
                    )
            if not dev:
                assert (
                    samples["recent-swing"]["lower_brier_seasons"]
                    == samples["recent-swing"]["lower_log_seasons"]
                    == "0"
                )
                if history == "continuous":
                    assert float(samples["recent-all"]["raw_log_lower_bound"]) > 0


def test_baseball_log_odds_bound_holds_for_mixtures_including_opposite_shifts():
    from research.league_blend.baseball_mixtures import brier_bound

    # Include games where the half Brier curve is locally concave.
    z = np.linspace(-6, 6, 101)
    mass = np.linspace(0.61, 1, len(z))

    def forecast(delta):
        home = mass / (1 + np.exp(-z - delta))
        return np.column_stack([home, 1 - mass, mass - home])

    base = forecast(0)
    moves = np.array([0.2 * np.cos(z), -0.2 * np.ones(len(z)), 0.12 * np.sin(3 * z)])
    weights = np.array([0.45, 0.2, 0.25])
    for outcome in range(3):
        y = np.full(len(z), outcome)
        target = np.eye(3)[y]
        candidate = forecast(weights @ moves)
        delta = (((candidate - target) ** 2 - (base - target) ** 2).sum(1)) / 2
        bounds = np.array(
            [brier_bound(np.stack([base, forecast(move)], axis=1), y) for move in moves]
        )
        assert (delta >= weights @ bounds - 1e-14).all()
    with pytest.raises(ValueError, match="curvature interval"):
        brier_bound(np.stack([base, forecast(0.21)], axis=1), y)


def test_fixed_baseball_averages_cannot_lower_both_required_continuous_brier_scores():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_mixtures

    with Path(baseball_mixtures.__file__).with_suffix(".csv").open(newline="") as f:
        rows = {(r["trial"], r["sample"]): r for r in csv.DictReader(f)}
    assert len(rows) == 15
    for script in baseball_mixtures.TRIALS:
        name = Path(script.__file__).stem
        recent = rows[name, "recent-all"]
        swings = rows[name, "pooled-swing"]
        assert (recent["games"], swings["games"]) == ("7289", "7107")
        for metric in ("probability_brier", "log_odds_brier_bound"):
            assert float(recent[metric]) + float(swings[metric]) / 8 > 1e-9
            if name != "baseball_streak":
                assert float(recent[metric]) + float(swings[metric]) / 4 > 1e-9


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
@pytest.mark.parametrize("factor", [1, 10])
def test_baseball_streak_compares_recent_margins_in_league_units(draws, factor):
    from dataclasses import replace

    from research.league_blend.baseball_streak import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def match(day, h, a, margin):
        row = dict(home=h, away=a, home_score=margin * factor, away_score=0)
        return day_game(f"2021-05-{day:02}", row, day)

    model = Trial(sport="baseball", draws=draws)
    c = match(6, "A", "B", 3).contest
    p = Chances(0.6, 0.1, 0.3)
    for day in range(1, 5):
        model.learn_day([match(day, "A", "C", 6), match(day, "B", "D", 2)])
    assert model.offset(c, p) == 0
    model.learn_day([match(5, "A", "C", 6), match(5, "B", "D", 2)])
    # Both won all five. Margins are 50% above and below the league mean.
    assert model.offset(c, p) == pytest.approx(0.025)
    assert model.offset(replace(c, home=c.away, away=c.home), p) == pytest.approx(-0.025)
    assert model.offset(match(6, "C", "D", 3).contest, p) == pytest.approx(-0.025)
    assert model.offset(c, Chances(0.4, 0.2, 0.4)) == 0
    near = Chances(0.401, 0.2, 0.399)
    assert model.offset(c, near) == pytest.approx(np.log(near.home / near.away) / 2)
    for fixture in (
        replace(c, neutral=True),
        replace(c, season="new"),
        match(6, "A", "X", 1).contest,
    ):
        assert model.components(fixture) == Baseline.components(model, fixture)
    quick, adaptive, old = Baseline.components(model, c)
    q, a, new = model.components(c)
    assert (quick, adaptive, old.draw) == (q, a, new.draw)
    assert new.home / new.away == pytest.approx(old.home / old.away * np.exp(model.offset(c, old)))
    assert [x == max(old) for x in old] == [x == max(new) for x in new]


def test_baseball_streak_averages_doubleheaders_at_the_five_game_boundary():
    from research.league_blend.baseball_streak import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def match(day, h, a, x, y):
        return day_game(f"2020-06-{day:02}", dict(home=h, away=a, home_score=x, away_score=y), day)

    two = [match(1, "A", "C", 7, 0), match(1, "A", "C", 0, 3)]
    p = Chances(0.6, 0.1, 0.3)
    for order in (two, two[::-1]):
        for sport in ("baseball", "basketball"):
            model = Trial(sport=sport)
            model.learn_day([*order, match(1, "B", "D", 1, 0)])
            for day in range(2, 6):
                model.learn_day([match(day, "A", "C", 5, 0), match(day, "B", "D", 1, 0)])
            game = match(6, "A", "B", 2, 1).contest
            if sport == "baseball":
                league = 35 / 11
                assert model.offset(game, p) == pytest.approx(
                    0.025 * (0.8 * (5 / league - 1) - (1 / league - 1))
                )
            else:
                assert model.components(game) == Baseline.components(model, game)


def test_baseball_streak_improves_swing_games_but_misses_recent_seasons():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_runs, baseball_streak

    source = Path(baseball_streak.__file__)
    for development in (False, True):
        path = (
            source.with_name("baseball_streak_development.csv")
            if development
            else source.with_suffix(".csv")
        )
        with path.open(newline="") as f:
            rows = list(csv.reader(f))
        if not development:
            baseball_runs.check_control(rows)
        for history in ("restart", "continuous"):
            data = {r[0]: dict(zip(rows[0], r, strict=True)) for r in rows[1:] if r[1] == history}
            assert len(data) == 5
            for label, row in data.items():
                assert row["base_correct"] == row["trial_correct"]
                assert row["net_picks"] == row["changed_picks"] == "0"
                assert 0 < int(row["affected"]) < int(row["games"])
                for metric in ("half_brier", "log_loss"):
                    assert (float(row["trial_" + metric]) < float(row["base_" + metric])) == (
                        development or label != "recent-all"
                    )
            for metric in ("half_brier", "log_loss"):
                for name in ("base_", "trial_"):
                    field = name + metric
                    pooled = data["pooled-swing"]
                    combined = sum(
                        int(data[tag]["games"]) * float(data[tag][field])
                        for tag in ("recent-swing", "transfer-swing")
                    )
                    assert combined / int(pooled["games"]) == pytest.approx(
                        float(pooled[field]), abs=1e-9
                    )
            if not development:
                assert float(data["recent-all"]["raw_log_lower_bound"]) > 0


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_tour_dates_use_only_other_matches_and_pre_date_ratings(draws):
    from dataclasses import replace

    from research.league_blend.tour_dates import Baseline, Trial
    from statseye.any_sport import DAY, day_game

    def game(day, h, a):
        return day_game(
            f"2025-01-{day:02}", dict(home=h, away=a, home_score=1, away_score=0, neutral="1"), 0
        )

    for sport in ("tennis", "other"):
        old, trial = (cls(sport=sport, draws=draws) for cls in (Baseline, Trial))
        games = [game(1, "A", "C"), game(1, "B", "D")]
        for fit, order in ((old, games), (trial, games[::-1])):
            if sport == "tennis":
                # B crosses the cutoff only after both matches are over.
                fit._tour.elo.update(A=0.60, C=0.60, B=0.59, D=0.0)
            fit.learn_day(order)
        c = game(2, "B", "A").contest
        if sport == "tennis":
            assert trial._tour.elo["B"] > 0.60
            assert trial.average("A", c.at) == 0
            assert trial.average("B", c.at) == 0.25
            assert trial.average("B", c.at + 59 * DAY) == 0.25
            assert trial.average("B", c.at + 60 * DAY) == 0
        for fixture in (game(2, "B", "New").contest, replace(c, neutral=False)):
            assert trial.components(fixture) == old.components(fixture)
        for pairing, sign in ((c, 1), (game(2, "A", "B").contest, -1)):
            q, a, p = old.components(pairing)
            quick, adaptive, new = trial.components(pairing)
            assert (quick, adaptive, new.draw) == (q, a, p.draw)
            shift = 0.15 * sign if sport == "tennis" else 0
            assert np.log(new.home / new.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_dates_count_returns_after_four_clear_days_and_keep_solo_dates():
    from research.league_blend.tour_dates import Trial
    from statseye.any_sport import day_game

    def game(day, h, v):
        return day_game(
            f"2025-01-{day:02}", dict(home=h, away=v, home_score=1, away_score=0, neutral="1"), 0
        )

    model = Trial(sport="tennis")
    model.learn_day([game(1, "A", "B")])
    model.learn_day([game(2, "C", "D")])
    model._tour.elo.update(E=1.0, F=1.0)
    model.learn_day([game(6, "A", "C"), game(6, "E", "F")])
    at = game(7, "A", "C").contest.at
    assert model.average("A", at) == pytest.approx(1 / 5)
    assert model.average("C", at) == 0
    assert len(model.credits["C"]) == 1


def test_tour_dates_recover_previous_scores_and_check_both_failures():
    import csv
    from pathlib import Path

    from research.league_blend import tour_dates

    def read(study):
        with Path(tour_dates.__file__).with_name(study + ".csv").open(newline="") as f:
            return {(r["sample"], r["history"]): r for r in csv.DictReader(f)}

    control = read("tour_balance")
    trial = read("tour_dates")
    timing = read("tour_dates_timing")
    assert len(trial) == 12 and trial.keys() == control.keys()
    for key, row in trial.items():
        assert row["games"] == control[key]["games"]
        for metric in ("half_brier", "log_loss", "correct"):
            assert row["base_" + metric] == control[key]["trial_" + metric]
    for mode, net in (("restart", -6), ("continuous", 11)):
        assert int(trial["both", mode]["net_picks"]) == net
        for lag, suffix in ((1, ""), (3, " delayed")):
            pooled = trial["both" + suffix, mode]
            tours = [trial[t + suffix, mode] for t in ("atp", "wta")]
            parts = [timing[f"{lag}d {k}", mode] for k in ("first 60 days", "later")]
            for field in ("games", "affected", "net_picks", "changed_picks"):
                assert (
                    sum(float(v[field]) for v in tours)
                    == sum(float(v[field]) for v in parts)
                    == float(pooled[field])
                )
            for metric in ("half_brier", "log_loss"):
                for row in [pooled, *tours, parts[1]]:
                    assert (float(row["trial_" + metric]) < float(row["base_" + metric])) == (
                        mode == "restart"
                    )
                assert float(parts[0]["trial_" + metric]) < float(parts[0]["base_" + metric])
    for row in read("tour_dates_development").values():
        assert int(row["net_picks"]) > 0
        for metric in ("half_brier", "log_loss"):
            assert float(row["trial_" + metric]) < float(row["base_" + metric])


def test_tour_rank_excludes_expired_ratings_and_entire_crossing_tie():
    from research.league_blend.tour_rank import Trial
    from statseye.any_sport import DAY

    model = Trial(sport="tennis")
    model._tour.elo.update({f"p{i}": 1.0 for i in range(31)})
    model._tour.elo.update(A=0.1, B=0.1, C=0.0, D=-0.1, Expired=2.0)
    model.last_played.update(dict.fromkeys(model._tour.elo, DAY))
    model.last_played["Expired"] = 0
    at = 61 * DAY
    leaders = {f"p{i}" for i in range(31)}
    assert model.leaders(at) == leaders
    model._tour.elo["B"] = 0.05
    assert model.leaders(at) == leaders | {"A"}
    assert not model.leaders(at + DAY)
    assert model.leaders(at) == leaders | {"A"}


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_tour_rank_counts_other_matches_after_break_and_reduces_weight(mode):
    from dataclasses import replace

    from research.league_blend.tour_rank import Baseline, Trial
    from statseye.any_sport import DAY, day_game

    def game(day, h, a):
        return day_game(
            f"2025-02-{day:02}", dict(home=h, away=a, home_score=1, away_score=0, neutral="1"), 0
        )

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for games in (
            [game(1, "C", "D")],
            [game(2, "A", "F")],
            [game(6, "A", "B"), game(6, "D", "C"), game(6, "X", "Y")],
        ):
            old.learn_day(games)
            new.learn_day(games[::-1])
        c = game(7, "B", "D").contest
        if sport == "tennis":
            # C and A were positive before day six. B sees C in another match.
            # A's return after only four days does not earn a credit.
            assert new.average("A", c.at) == 0
            assert new.average("B", c.at) == pytest.approx(0.25 / 4)
            assert new.average("D", c.at) == pytest.approx(0.25 / 5)
            assert new.average("B", c.at + 59 * DAY) == pytest.approx(0.25 / 4)
            assert new.average("B", c.at + 60 * DAY) == 0
        for fixture in (game(7, "New", "B").contest, replace(c, neutral=False)):
            assert new.components(fixture) == old.components(fixture)
        for fixture, sign in ((c, 1), (game(7, "D", "B").contest, -1)):
            q, a, p = old.components(fixture)
            quick, adaptive, after = new.components(fixture)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            shift = sign * 1.5 * (0.25 / 4 - 0.25 / 5) * 40 / 41 if sport == "tennis" else 0
            assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_rank_matches_v44_and_misses_a_different_requirement_in_each_history():
    import csv
    from pathlib import Path

    from research.league_blend import tour_rank

    def read(name):
        with Path(tour_rank.__file__).with_name(name + ".csv").open(newline="") as f:
            return {(row["sample"], row["history"]): row for row in csv.DictReader(f)}

    control = read("tour_dates")
    trial = read("tour_rank")
    timing = read("tour_rank_timing")
    assert len(trial) == 12 and trial.keys() == control.keys()
    for key, row in trial.items():
        for field in ("games", "base_half_brier", "base_log_loss", "base_correct"):
            assert row[field] == control[key][field]
    for history, net in (("restart", -3), ("continuous", 9)):
        assert float(trial["both", history]["net_picks"]) == net
        for lag, suffix in ((1, ""), (3, " delayed")):
            pooled = trial["both" + suffix, history]
            tours = [trial[key + suffix, history] for key in ("atp", "wta")]
            periods = [timing[f"{lag}d {period}", history] for period in ("first 60 days", "later")]
            for field in ("games", "net_picks", "changed_picks", "affected"):
                assert (
                    sum(float(r[field]) for r in tours)
                    == float(pooled[field])
                    == sum(float(r[field]) for r in periods)
                )
            for metric in ("half_brier", "log_loss"):
                assert (float(pooled["trial_" + metric]) < float(pooled["base_" + metric])) == (
                    history == "restart"
                )
    dev = read("tour_rank_development")
    assert len(dev) == 15
    for row in dev.values():
        for metric in ("half_brier", "log_loss"):
            assert float(row["trial_" + metric]) < float(row["base_" + metric])
    for tag, net in (
        ("development", 30),
        ("reset 03", 31),
        ("reset 05", 2),
        ("reset", 0),
        ("reset 09", 7),
    ):
        assert (
            sum(float(dev[f"{key} {tag}", "restart"]["net_picks"]) for key in ("atp", "wta")) == net
        )


@pytest.mark.parametrize(
    "sport,mode",
    [("handball", "auto"), ("handball", "allowed"), ("handball", "never"), ("soccer", "auto")],
)
def test_handball_balance_uses_final_pregame_odds_and_only_scorable_dates(sport, mode):
    from dataclasses import replace

    from research.league_blend.handball_balance import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, goals, index=0):
        return day_game(
            f"2020-01-0{day}", dict(home=home, away=away, home_score=goals, away_score=20), index
        )

    old, new = (cls(sport=sport, draws=mode, promotion=True) for cls in (Baseline, Trial))
    enabled = sport == "handball" and mode == "auto"
    opening = [game(1, "A", "B", 25), game(1, "C", "D", 21, 1)]
    for model in (old, new):
        model.learn_day(opening)
    assert new.weight == new.ties == 0

    def weight(p):
        return 1 - 0.65 * (2 * p.home / (1 - p.draw) - 1) ** 2

    day = [game(2, "A", "C", 21 if mode == "never" else 20), game(2, "B", "D", 19, 1)]
    before = [old.forecast(g.contest) for g in day]
    assert before == [new.forecast(g.contest) for g in day]
    old.learn_day(day)
    new.learn_day(day[::-1])
    expected = sum(map(weight, before)) if enabled else 0
    assert new.weight == pytest.approx(expected)
    assert new.ties == int(enabled)
    c = game(3, "B", "C", 20).contest
    for skip in (replace(c, neutral=True), game(3, "B", "New", 20).contest):
        assert new.components(skip) == old.components(skip)
    q, a, p = old.components(c)
    quick, adaptive, trial = new.components(c)
    assert (q, a) == (quick, adaptive)
    if enabled:
        target = weight(p) * 45 / (400 + expected)
        assert trial.draw == pytest.approx(p.draw + (target - p.draw) / 4)
        assert trial.draw != p.draw
        assert trial.home * p.away == pytest.approx(p.home * trial.away)
    else:
        assert trial == p


def test_handball_balance_fails_each_continuous_season_and_preserves_picks():
    import csv
    from pathlib import Path

    from research.league_blend import handball_balance

    with Path(handball_balance.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.reader(f))
    handball_balance.control(rows)
    for values in rows[1:]:
        row = dict(zip(rows[0], values, strict=True))
        assert row["changed_picks"] == "0"
        if row["sample"] == "before":
            assert row["games"] == "41"
            assert row["base_expected"] == row["trial_expected"]
            continue
        for metric in ("half_brier", "log_loss", "draw_brier"):
            diff = float(row["trial_" + metric]) - float(row["base_" + metric])
            assert diff < 0 if row["history"] == "restart" else diff > 0


def test_hockey_close_counts_one_goal_decisions_and_discounts_the_previous_season():
    from research.league_blend.hockey_close import Baseline, Trial
    from statseye.any_sport import day_game

    def result(day, h, a, x, y, season):
        row = dict(home=h, away=a, home_score=x, away_score=y, season=season)
        return day_game(f"1990-10-{day:02}", row, 0)

    model = Trial(sport="ice-hockey")
    model.learn_day([result(1, "B", "C", 11, 10, "first")])
    model.learn_day([result(2, "A", "B", 1, 1, "second")])
    model.learn_day([result(3, "A", "C", 3, 4, "second")])
    model.learn_day([result(4, "B", "C", 9, 8, "third")._replace(total=None)])
    model.learn_day([result(5, "C", "B", 5, 3, "third")])
    game = result(6, "A", "B", 1, 2, "third").contest
    q, a, p = Baseline.components(model, game)
    quick, adaptive, after = model.components(game)
    assert (quick, adaptive) == (q, a)
    assert after.home * p.away == pytest.approx(after.away * p.home)
    # Two weighted games, 1.5 decisions, 0.5 one-goal results and 12.5 goals.
    pace = np.sqrt(132 / 132.5)
    excess = (0.5 - 0.28 * pace * 1.5) / 201.5
    gap = (p.home - p.away) / (1 - p.draw)
    target = 0.16 * pace * (1 - 0.30 * gap**2) - 0.75 * excess
    home, away = 0.25 / 21, -0.375 / 21.5
    shift = 0.15 * (target - p.draw) + 0.05 * ((1 - gap) * home + (1 + gap) * away)
    assert after.draw == pytest.approx(p.draw + shift)
    debut = result(6, "A", "New", 1, 2, "third").contest
    assert model.components(debut) == Baseline.components(model, debut)


def test_hockey_close_matches_controls_and_misses_primary_continuous_comparison():
    import csv
    from pathlib import Path

    from research.league_blend import hockey_close

    source = Path(hockey_close.__file__)
    with source.with_suffix(".csv").open(newline="") as f:
        raw = list(csv.reader(f))
    hockey_close.check_control(raw)
    with source.with_name("hockey_close_development.csv").open(newline="") as f:
        dev = list(csv.DictReader(f))
    assert len(raw) == 13 and len(dev) == 6
    for r in dev + [dict(zip(raw[0], row, strict=True)) for row in raw[1:]]:
        assert r["base_correct"] == r["trial_correct"]
        assert r["net_picks"] == "0"
        for metric in ("half_brier", "log_loss", "draw_brier"):
            before, after = (float(r[f"{side}_{metric}"]) for side in ("base", "trial"))
            if r["sample"] in ("modern", "2005"):
                assert before == after and r["affected"] == "0"
            elif (r["sample"], r["history"]) == ("primary", "continuous"):
                assert after > before
            else:
                assert after < before


def test_basketball_variance_shares_the_boundary_date_and_uses_the_team_mean():
    from research.league_blend.basketball_variance import variation

    assert variation([], 3, 2) is None
    assert variation([[1]], 3, 2) is None
    # Use the two latest games and half of each game on the earlier date.
    # Scaled margins 0, 4, 1 and 3 have weighted mean 2 and squared deviations 6.
    for day in ([0, 8], [8, 0]):
        assert variation([[500], day, [2], [6]], 3, 2) == pytest.approx((6 - 0.85 * 2) / 8)
    assert variation([[0, 80], [20], [60]], 3, 20) == pytest.approx((6 - 0.85 * 2) / 8)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_basketball_variance_uses_earlier_margins_and_keeps_training_unchanged(mode):
    from research.league_blend.basketball_variance import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, margin, **options):
        row = dict(home=h, away=v, home_score=100 + margin, away_score=100, season="S")
        return day_game(f"2022-01-{day:02}", row | options, 0)

    old, new = (cls(sport="basketball", draws=mode) for cls in (Baseline, Trial))
    for day in range(1, 13):
        batch = [game(day, "A", "C", 10), game(day, "B", "D", -20 if day % 2 else -2)]
        for model in (old, new):
            model.learn_day(batch)
        if day == 1:
            c = game(2, "A", "B", 0).contest
            assert old.components(c) == new.components(c)
    for other in (
        game(13, "A", "New", 0),
        game(13, "A", "B", 0, neutral="1"),
        game(13, "A", "B", 0, season="T"),
    ):
        assert new.components(other.contest) == old.components(other.contest)
    c = game(13, "A", "B", 0).contest
    q, a, p = old.components(c)
    quick, adaptive, trial = new.components(c)
    assert (quick, adaptive, trial.draw) == (q, a, p.draw)
    assert q.home > q.away and a.home > a.away
    shift = -0.05 * 81 / old._adaptive._scale**2 * (0.75 * 10 / 15 + 0.25 * 12 / 17)
    assert trial.home / trial.away == pytest.approx(p.home / p.away * np.exp(shift))
    for model in (old, new):
        model.learn_day([game(13, "A", "B", 3)])
    assert old._form.totals == new._form.totals
    assert old._gaps.totals == new._gaps.totals


def test_basketball_variance_needs_agreement_and_never_boosts_the_joint_favorite(monkeypatch):
    from research.league_blend.basketball_variance import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    model = Trial(sport="basketball")

    def game(day, h, v):
        return day_game(f"2020-01-0{day}", dict(home=h, away=v, home_score=1, away_score=0), 0)

    model.learn_day([game(1, "A", "B"), game(1, "C", "D")])
    c = game(2, "A", "B").contest
    model.margins[c.season, "A"] = [[100], [-100]]
    model.margins[c.season, "B"] = [[0], [0]]
    p = Chances(0.4, 0.1, 0.5)
    for a in [Chances(0.5, 0, 0.5), Chances(0.7, 0, 0.3), p]:
        monkeypatch.setattr(
            Baseline, "components", lambda self, game, component=a: (p, component, p)
        )
        after = model.forecast(c)
        if a == p:
            assert after.home / after.away == pytest.approx(p.home / p.away * np.exp(0.15))
            assert model.forecast(game(2, "B", "A").contest) == p
        else:
            assert after == p
        assert Trial(sport="soccer").forecast(c) == p


@pytest.mark.parametrize(
    "name,net,archive_net,checks",
    [
        ("variance", (-2, 2), (-13, -14), [True, False, False, False]),
        ("road", (-7, -5), (-10, -11), [True, True, False, False]),
        ("margin_size", (-22, -1), (-25, 0), [True, True, False, False]),
    ],
)
def test_basketball_trials_match_controls_and_fail_the_joint_benchmark(
    name, net, archive_net, checks
):
    import csv
    from pathlib import Path

    from research.league_blend import home_week, surprises
    from research.league_blend.favorites import check_control

    def read(suffix):
        with Path(home_week.__file__).with_name(f"basketball_{name}{suffix}.csv").open() as f:
            return list(csv.reader(f))

    evaluation = read("")
    check_control(evaluation, "basketball_agreement.csv")
    wide = read("-archive")
    home_week.verify_switches(wide, read("-switches"))
    surprises.check_archive(wide[-2:], [("v44", 3)])
    picks = home_week.pick_changes(evaluation, ("nba_recent", "transfer"))
    assert picks == {"restart": net[0], "continuous": net[1]}
    pooled = home_week.pick_changes(wide, ("basketball",))
    assert pooled == {"restart": archive_net[0], "continuous": archive_net[1]}

    def decisions(rows, groups):
        return [all(float(r[i + 3]) < float(r[i]) for i in (3, 4)) for r in rows if r[0] in groups]

    required = decisions(evaluation, ("nba_recent", "transfer"))
    archive_scores = decisions(wide, ("basketball",))
    assert required == checks
    assert archive_scores == [False, True]
    assert not home_week.passed(required, picks, archive_scores, pooled)
    assert [r[2] for r in read("-openings")[1:3]] == ["1692", "7821"]


def test_basketball_mixtures_have_matching_scores_and_positive_joint_slopes():
    import csv
    from pathlib import Path

    from research.league_blend import basketball_mixtures as mix

    def read(name):
        with Path(mix.__file__).with_name(f"basketball_{name}.csv").open() as stream:
            return list(csv.DictReader(stream))

    data = read("mixtures")
    assert len(data) == 40
    trials = {k: {(r["sample"], r["history"]): r for r in read(k)} for k in mix.TRIALS}
    slopes = {}
    for row in data:
        sample, trial = row["sample"].split()
        history = row["history"]
        block = slopes.setdefault((sample, history), {})
        assert trial not in block
        block[trial] = float(row["brier_slope"])
        if trial in trials:
            expected = trials[trial][sample, history]
            for k in (
                "games",
                "base_half_brier",
                "trial_half_brier",
                "trial_log_loss",
                "changed_picks",
                "net_picks",
            ):
                assert expected[k] == row[k]
        assert float(row["new_correct_changed"]) - float(row["old_correct_changed"]) == float(
            row["net_picks"]
        )
        if sample == "transfer" and trial == "variance":
            assert all(float(row[k]) > 0 for k in ("brier_slope", "log_slope", "log_odds_slope"))
    recent = slopes["nba_recent", "continuous"]
    transfer = slopes["transfer", "restart"]
    assert recent["variance"] < 0 < transfer["variance"]
    assert transfer["rematches"] < 0 < recent["rematches"]
    assert min(mix.joint(recent, transfer).values()) > 0
    del recent["variance"]
    with pytest.raises(ValueError, match="Incomplete"):
        mix.joint(recent, transfer)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_hosts_ages_complete_dates_and_counts_only_non_neutral_results(mode):
    from dataclasses import replace

    from research.league_blend.soccer_hosts import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, v, x=1, **options):
        row = dict(home=h, away=v, home_score=x, away_score=1, season="S")
        return day_game(f"2022-01-{day:02}", row | options, 0)

    base, trial = (cls(sport="soccer", promotion=True, draws=mode) for cls in (Baseline, Trial))
    first = [match(1, "A", "B", 2), match(1, "C", "D", 3)]
    second = [
        match(2, "B", "D", 0),
        match(2, "A", "C", 2 if mode == "never" else 1),
        match(2, "E", "F", 4, neutral="1"),
    ]
    base.learn_day(first)
    trial.learn_day(first[::-1])
    for g in second:
        assert trial.components(g.contest)[:2] == base.components(g.contest)[:2]
    assert trial.balance == trial.recent_balance == 2
    base.learn_day(second)
    trial.learn_day(second[::-1])
    decay = 0.5 ** (2 / 50)
    net = 2 if mode == "never" else 1
    recent = 2 * decay + (net - 2)
    mass = 2 * decay + 2
    assert trial.mass == pytest.approx(mass)
    assert trial.recent_balance == pytest.approx(recent)
    assert (trial.matches, trial.balance) == (4, net)
    c = match(3, "A", "E").contest
    q, a, p = base.components(c)
    quick, adaptive, after = trial.components(c)
    assert (q, a, p.draw) == (quick, adaptive, after.draw)
    z = np.log(p.home / p.away)
    shift = 0.4 * ((net + 30) / 204 * mass - recent) / (mass + 60)
    assert after.home != p.home
    assert np.log(after.home / after.away) == pytest.approx(z + shift * min(1, abs(z) / 0.3))
    for g in (replace(c, neutral=True), replace(c, season="next"), match(3, "A", "New").contest):
        assert trial.components(g) == base.components(g)


def test_soccer_hosts_preserves_other_sports_and_fades_without_reversing_favorites(monkeypatch):
    from research.league_blend.soccer_hosts import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    game = day_game("2024-08-10", dict(home="A", away="B", home_score=2, away_score=0), 0)
    trial = Trial(sport="soccer")
    trial.learn_day([game])
    trial.matches = 500
    trial.balance = 0
    trial.mass = trial.recent_balance = 75
    for p in (
        Chances(0.41, 0.2, 0.39),
        Chances(0.4, 0.2, 0.4),
        Chances(0.35, 0.4, 0.25),
        Chances(0.65, 0.2, 0.15),
    ):
        monkeypatch.setattr(Baseline, "components", lambda self, c, forecast=p: (forecast,) * 3)
        after = trial.forecast(game.contest)
        assert p.draw == after.draw
        assert np.argmax(p) == np.argmax(after)
        assert Trial(sport="handball").forecast(game.contest) == p
        if p.home == p.away or p.draw >= 1 / 3:
            assert after == p
        else:
            z = np.log(p.home / p.away)
            assert np.log(after.home / after.away) == pytest.approx(z - 0.1 * min(1, abs(z) / 0.3))


def test_soccer_hosts_matches_v44_and_fails_only_the_primary_probability_comparisons():
    import csv
    from pathlib import Path

    def rows(file):
        with Path(archive.__file__).with_name(file + ".csv").open() as stream:
            return {(r["group"], r["division"], r["history"]): r for r in csv.DictReader(stream)}

    control = rows("soccer_spread")
    trial = rows("soccer_hosts")
    assert len(control) == 56 and len(trial) == 58
    for key, old in control.items():
        row = trial[key]
        assert row["games"] == old["games"] and row["draw_brier"] == old["trial_draw_brier"]
        for metric in ("half_brier", "log_loss", "correct"):
            assert row["base_" + metric] == old["trial_" + metric]
    for row in trial.values():
        assert row["changed_picks"] == row["net_picks"] == "0"
    development = rows("soccer_hosts_development")
    for history in ("restart", "continuous"):
        for group, name in (
            ("primary", "all"),
            ("transfer", "all"),
            ("pooled", "all"),
            ("earlier", "2-19"),
            ("earlier", "20-99"),
            ("earlier", "2-99"),
        ):
            row = trial[group, name, history]
            for metric in ("half_brier", "log_loss"):
                diff = float(row["trial_" + metric]) - float(row["base_" + metric])
                assert diff > 0 if group == "primary" else diff < 0
        for group, name in (("development", "all"), ("earlier", "2-99")):
            row = development[group, name, history]
            for metric in ("half_brier", "log_loss"):
                assert float(row["trial_" + metric]) < float(row["base_" + metric])


def test_other_pace_counts_totals_separately_from_margins_and_skips_missing_scores():
    from research.league_blend.other_pace import Control, adjust
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def played(day, home="A", away="B", a=1, b=0):
        row = dict(home=home, away=away, home_score=a, away_score=b)
        return day_game(f"2025-01-{day:02}", row, 0)

    game = played(5, "A", "C").contest
    p = Chances(0.48, 0.20, 0.32)

    def model(shared, *, sport="other", draws="auto", totals=True):
        control = Control(sport=sport, draws=draws)
        control.learn_day([played(1) if totals else played(1)._replace(total=None)])
        assert adjust(control, game, p) == p
        for g in (played(2, "C", "D"), played(3, "A", "C", shared, shared), played(4, "B", "D")):
            control.learn_day([g if totals else g._replace(total=None)])
        return control

    low, high = model(0), model(3)
    assert low.components(game) == high.components(game)
    assert low.margins.difference(game) == high.margins.difference(game)
    assert low.pace.pace(game) < high.pace.pace(game)
    for control in (model(0, sport="soccer"), model(0, draws="allowed"), model(0, totals=False)):
        assert adjust(control, game, p) == p
    assert adjust(low, played(5, "New").contest, p) == p
    for unchanged in (Chances(0.4, 0.2, 0.4), Chances(0.3, 0.34, 0.36)):
        assert adjust(low, game, unchanged) == unchanged
    slow, fast = adjust(low, game, p), adjust(high, game, p)
    assert slow.draw > fast.draw
    assert slow.draw - fast.draw == pytest.approx(
        0.25 * p.draw * (high.pace.pace(game) - low.pace.pace(game))
    )
    assert fast.home / fast.away == pytest.approx(1.5)


def test_other_pace_withholds_current_scores_and_simulation_labels_and_preserves_favorites():
    from research.league_blend import other_pace, unknown
    from research.league_blend.paired import changed_picks

    games, recent = league(1)

    def run(labels):
        return unknown.replay(
            {0: games},
            0,
            False,
            version="v13",
            recent=labels,
            trial=other_pace.adjust,
            control_factory=other_pace.Control,
        )

    meta, pair = run(recent)
    assert meta[:, 2].any() and not changed_picks(pair).any()
    np.testing.assert_array_equal(run(())[1], pair)
    assert np.any(pair[:, 0, 1] != pair[:, 1, 1])
    assert games[48]["date"] == games[55]["date"] != games[56]["date"]
    for key in ("home_score", "away_score"):
        games[48][key] = str(int(games[48][key]) + 10)
    _, new = run(recent)
    np.testing.assert_array_equal(new[:, 0], pair[:, 0])
    np.testing.assert_array_equal(new[:48], pair[:48])
    assert np.any(new[48:, 1, 1] != pair[48:, 1, 1])


def test_other_pace_v45_matches_the_trial_and_preserves_v13_before_the_change():
    from research.league_blend import other_pace, unknown

    games, recent = league(1)
    options = dict(
        recent=recent,
        version="v13",
        trial=other_pace.verified,
        control_factory=other_pace.VerifiedControl,
    )
    meta, checked = unknown.replay({0: games}, 0, False, **options)
    old, v45 = unknown.replay({0: games}, 0, False, recent=recent, version="v45")
    np.testing.assert_array_equal(old, meta)
    np.testing.assert_array_equal(checked, v45)
    assert (v45[:, 0] != v45[:, 1]).any()
    np.testing.assert_array_equal(v45[meta[:, 1] == 0, 0], v45[meta[:, 1] == 0, 1])


def test_other_pace_snapshot_reproduces_controls_and_passes_every_required_comparison():
    import csv
    from pathlib import Path

    from research.league_blend import draw_frequency, other_pace, pooling

    with Path(other_pace.__file__).with_suffix(".csv").open(newline="") as stream:
        rows = list(csv.reader(stream))
    pooling.check_controls(rows, draw_frequency.__file__)
    data = {(r[0], r[1]): dict(zip(rows[0], r, strict=True)) for r in rows[1:]}
    assert len(data) == len(rows) - 1
    for row in data.values():
        assert row["changed_picks"] == "0" and row["trial_correct"] == row["v13_correct"]
    fresh = other_pace.BANKS["pace_holdout"]
    assert len(fresh) == 384
    assert all(set(fresh).isdisjoint(bank) for bank in draw_frequency.BANKS.values())
    assert int(data["pace_holdout", "all"]["games"]) == 336 * len(fresh)
    banks = set(other_pace.BANKS) - {"development"}
    for mode in banks | {"pooled", "full", "restart", "continuous"}:
        for sample in (
            ["all", "stable", "after-jump"]
            if mode in banks - {"fresh", "validation"} or mode == "pooled"
            else ["all"]
        ):
            row = data[mode, sample]
            for metric in ("half_brier", "log_loss"):
                assert float(row[f"trial_{metric}"]) < float(row[f"v13_{metric}"])
            if mode in ("restart", "continuous"):
                assert float(row["trial_draw_brier"]) < float(row["v13_draw_brier"])
    for key in (("restart", "ice-hockey"), ("opening", "2-19")):
        row = data[key]
        assert float(row["trial_half_brier"]) > float(row["v13_half_brier"])


@pytest.mark.parametrize("scale", [0.01, 1, 100])
def test_other_steps_uses_the_size_of_a_win_and_only_discounts_repeated_surprises(scale):
    from math import sqrt

    from research.league_blend.other_steps import adjust
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game
    from statseye.league_blend import _Recent

    def result(day, shared, margin, home="A"):
        row = dict(
            home=home, away="B", home_score=(shared + margin) * scale, away_score=shared * scale
        )
        return day_game(f"2025-01-{day:02}", row, 0)

    game = result(6, 0, 1).contest
    p = Chances(0.48, 0.20, 0.32)
    for shared in (0, 2, 4):
        model = VERSIONS["v45"][1](sport="other")
        for day in range(1, 5):
            model.learn_day([result(day, shared, 1)])
        assert adjust(model, game, p) == p
        model.learn_day([result(5, shared, 0)])
        assert adjust(model, result(6, 0, 1, "New").contest, p) == p
        level = 2 * shared + 0.8
        x = max(0, min(1, (6 - level) / 3))
        f = 400 / 405
        low = (0.29 - 0.04 * f) * (1 - 0.85 * 0.2**2)
        high = min(0.20, 0.4 / sqrt(level)) * (1 - 0.25 * 0.2**2)
        expected = p.draw + 0.25 * f * (x * low + (1 - x) * high - p.draw)
        revised = adjust(model, game, p)
        assert revised.draw == pytest.approx(expected)
        assert revised.home / revised.away == pytest.approx(1.5)
        model._mix.recent["B"] = _Recent(game.at - 86400, game.season, -1.8)
        assert adjust(model, game, p) == revised
        model._mix.recent["A"] = _Recent(game.at - 86400, game.season, 2.4)
        assert adjust(model, game, p).draw == pytest.approx(expected - f * x * 0.15 * p.draw * 0.5)
        model._mix.recent["A"] = _Recent(game.at - 86400, "older", 4.0)
        assert adjust(model, game, p) == revised
        for tie in (Chances(0.4, 0.2, 0.4), Chances(0.35, 0.35, 0.30)):
            assert adjust(model, game, tie) == tie


@pytest.mark.parametrize("version", ["v45", "v49"])
def test_other_draw_trials_preserve_inputs_and_ignore_today_and_shift_labels(version):
    from research.league_blend import other_history, other_steps, unknown
    from research.league_blend.paired import changed_picks
    from research.league_blend.sports import paired

    adjust = other_steps.adjust if version == "v45" else other_history.adjust
    games, recent = league(1)

    def run(labels):
        return unknown.replay({0: games}, 0, False, recent=labels, version=version, trial=adjust)

    meta, pair = run(recent)
    assert meta[:, 2].any() and not changed_picks(pair).any()
    assert np.any(pair[:, 0, 1] != pair[:, 1, 1])
    np.testing.assert_array_equal(pair, run(())[1])
    control, _ = paired("other", {0: games}, 0, False, version=version)
    np.testing.assert_array_equal(pair[:, 0], control[:, 1])
    assert games[48]["date"] == games[55]["date"] != games[56]["date"]
    games[55] = games[55] | dict(home_score="10", away_score="7")
    _, after = run(recent)
    np.testing.assert_array_equal(pair[:48], after[:48])
    assert (pair[48:, 1] != after[48:, 1]).any()


def test_draw_comparison_checks_the_adopted_column_and_every_earlier_game_count(tmp_path):
    import csv

    from research.league_blend import pooling

    previous = tmp_path / "trial.csv"
    metrics = ["half_brier", "log_loss", "correct", "draw_brier"]
    columns = ["history", "sample", "games"]
    baseline = [f"v13_{m}" for m in metrics]
    trial = [f"trial_{m}" for m in metrics]
    scores = ["0.2", "0.8", "0.5", "0.15"]
    with previous.open("w", newline="") as stream:
        csv.writer(stream).writerows(
            [
                [*columns, *baseline, *trial],
                ["full", "all", "200", "0.3", "0.9", "0.5", "0.2", *scores],
            ]
        )
    current = [
        [*columns, *(f"v45_{m}" for m in metrics), *trial],
        ["full", "all", "200", *scores, *scores],
        ["new", "all", "500", *scores, *scores],
    ]
    pooling.check_controls(current, previous, adopted="v45")
    for i in range(7):
        bad = current[1].copy()
        bad[i] = "changed"
        with pytest.raises(ValueError, match="control"):
            pooling.check_controls([current[0], bad], previous, adopted="v45")
    with pytest.raises(ValueError, match="control"):
        pooling.check_controls(current, previous, adopted="v13")


@pytest.mark.parametrize(
    "sport, mode", [("other", "allowed"), ("soccer", "auto"), ("other", "auto")]
)
@pytest.mark.parametrize("version", ["v45", "v49"])
def test_other_draw_trials_require_other_automatic_and_real_scores(sport, mode, version):
    from research.league_blend import other_history, other_steps
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def result(day):
        row = dict(home="A", away="B", home_score=day % 2, away_score=0)
        return day_game(f"2025-01-{day:02}", row, 0)

    adjust = other_steps.adjust if version == "v45" else other_history.adjust
    model = VERSIONS[version][1](sport=sport, draws=mode)
    for day in range(1, 5):
        g = result(day)
        if (sport, mode) == ("other", "auto"):
            g = g._replace(total=None)
        model.learn_day([g])
    p = Chances(0.48, 0.20, 0.32)
    assert adjust(model, result(5).contest, p) == p


def test_other_steps_snapshot_verifies_v45_short_histories_and_continuous_losses():
    import csv
    from pathlib import Path

    from research.league_blend import other_pace, other_steps, pooling

    with Path(other_steps.__file__).with_suffix(".csv").open(newline="") as source:
        rows = list(csv.reader(source))
    pooling.check_controls(rows, other_pace.__file__, adopted="v45")
    data = {(row[0], row[1]): dict(zip(rows[0], row, strict=True)) for row in rows[1:]}
    assert len(data) == len(rows) - 1
    assert all(
        r["changed_picks"] == "0" and r["trial_correct"] == r["v45_correct"] for r in data.values()
    )

    def change(key, metric):
        scores = data[key]
        return float(scores[f"trial_{metric}"]) - float(scores[f"v45_{metric}"])

    for metric in ("half_brier", "log_loss", "draw_brier"):
        for history in ("restart", "opening"):
            for sample in ("all", "2-19", "20-99"):
                assert change((history, sample), metric) < 0
        for history in ("continuous", "full"):
            assert change((history, "all"), metric) > 0
        for history in ("restart", "continuous"):
            assert change((history, "ice-hockey"), metric) < 0
        assert change(("continuous", "soccer"), metric) > 0
    seeds = other_steps.BANKS["steps_holdout"]
    assert len(seeds) == 384
    assert all(set(seeds).isdisjoint(bank) for bank in other_pace.BANKS.values())
    assert int(data["steps_holdout", "all"]["games"]) == 336 * len(seeds)
    failures = []
    for bank in sorted((other_steps.BANKS.keys() | {"pooled"}) - {"development"}):
        samples = ["all"] if bank in ("validation", "fresh") else ["all", "stable", "after-jump"]
        if any(
            change((bank, sample), metric) >= 0
            for sample in samples
            for metric in ("half_brier", "log_loss")
        ):
            failures.append(bank)
    assert failures == []


def test_tour_starts_uses_whole_earlier_dates_and_checks_the_gap_across_the_window():
    from datetime import date, timedelta

    from research.league_blend.tour_starts import Trial
    from statseye.any_sport import DAY, day_game

    def played(d, opponent):
        day = (date(2025, 1, 1) + timedelta(days=d)).isoformat()
        return day_game(day, dict(home="A", away=opponent, home_score=1, away_score=0), 0)

    for reverse in (False, True):
        model = Trial(sport="tennis")
        model.learn_day([played(0, "B")])
        model.learn_day([played(4, "C")])
        busy = [played(9, "D"), played(9, "E")]
        model.learn_day(busy[::-1] if reverse else busy)
        now = played(0, "B").contest.at
        assert model.frequency("A", now + 9 * DAY) == pytest.approx(1 / 4)
        assert model.frequency("A", now + 10 * DAY) == pytest.approx(3 / 6)
        assert model.frequency("A", now + 90 * DAY) == pytest.approx(3 / 6)
        # Day zero still disqualifies day four even after leaving the window.
        assert model.frequency("A", now + 94 * DAY) == pytest.approx(2 / 5)
        assert model.frequency("A", now + 99 * DAY) == pytest.approx(2 / 4)
        assert model.frequency("A", now + 100 * DAY) == 0
        assert model.frequency("unseen", now) == 0


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("confidence", [False, True])
def test_tour_starts_only_changes_neutral_tennis_win_odds_for_returning_players(draws, confidence):
    from dataclasses import replace

    from research.league_blend import tour_frequency, tour_starts
    from statseye.any_sport import day_game

    Baseline = tour_starts.Baseline
    Trial = tour_frequency.Verified if confidence else tour_starts.Trial

    def game(day, h, a):
        return day_game(
            f"2025-01-{day:02}", dict(home=h, away=a, home_score=1, away_score=0, neutral="1"), 0
        )

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=draws) for cls in (Baseline, Trial))
        for match in [game(1, "A", "C"), game(2, "B", "D"), game(3, "B", "E"), game(7, "A", "C")]:
            old.learn_day([match])
            new.learn_day([match])
        c = game(8, "A", "B").contest
        for fixture in (game(8, "New", "B").contest, replace(c, neutral=False)):
            assert old.components(fixture) == new.components(fixture)
        for sign, fixture in [(1, c), (-1, game(8, "B", "A").contest)]:
            q, a, p = old.components(fixture)
            quick, adaptive, after = new.components(fixture)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            limit = min(0.15, abs(np.log(p.home / p.away)) / 2) if confidence else 0.15
            weight = 0.30 if confidence else 0.75
            shift = (
                sign * min(limit, weight * (2 / 4 - 1 / 4) * 40 / 42) if sport == "tennis" else 0
            )
            assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_starts_reproduces_controls_and_separates_pick_changes_by_history_and_lag():
    import csv
    from pathlib import Path

    from research.league_blend import tour_starts

    def read(name):
        with Path(tour_starts.__file__).with_name(name + ".csv").open(newline="") as stream:
            return {(r["sample"], r["history"]): r for r in csv.DictReader(stream)}

    trial = read("tour_starts")
    control = read("tour_rank")
    timing = read("tour_starts_timing")
    confidence = read("tour_frequency_timing")
    assert confidence.keys() == timing.keys() and len(timing) == 8
    for key, row in confidence.items():
        for field in ("games", "base_half_brier", "base_log_loss", "base_correct", "affected"):
            assert row[field] == timing[key][field]
        assert row["changed_picks"] == row["net_picks"] == "0"
        assert row["trial_correct"] == row["base_correct"]
    assert trial.keys() == control.keys() and len(trial) == 12
    for key, row in trial.items():
        for field in ("games", "base_half_brier", "base_log_loss", "base_correct"):
            assert row[field] == control[key][field]
        for metric in ("half_brier", "log_loss"):
            assert float(row["trial_" + metric]) < float(row["base_" + metric])
    for history, lag, correct, changed in [
        ("restart", 1, -15, 261),
        ("continuous", 1, 34, 164),
        ("restart", 3, 9, 293),
        ("continuous", 3, 39, 195),
    ]:
        suffix = " delayed" if lag == 3 else ""
        both = trial["both" + suffix, history]
        assert (float(both["net_picks"]), int(both["changed_picks"])) == (correct, changed)
        tours = [trial[t + suffix, history] for t in ("atp", "wta")]
        windows = [timing[f"{lag}d {w}", history] for w in ("first 60 days", "later")]
        for field in ("games", "affected", "changed_picks", "net_picks"):
            assert (
                sum(float(r[field]) for r in tours)
                == float(both[field])
                == sum(float(r[field]) for r in windows)
            )
    dev = read("tour_starts_development")
    assert len(dev) == 15
    assert float(dev["both development", "restart"]["net_picks"]) == 9
    for row in dev.values():
        assert float(row["trial_half_brier"]) < float(row["base_half_brier"])


@pytest.mark.parametrize("lag", [1, 3])
def test_tennis_v46_waits_for_released_results_and_measures_breaks_by_date_played(lag):
    from research.league_blend.opponents import model_forecasts
    from research.league_blend.tour_frequency import Baseline, Verified

    rows = [
        dict(
            date=f"2025-01-{day:02}",
            season="2025",
            home=winner,
            away=loser,
            home_score=1,
            away_score=0,
            neutral="1",
        )
        for day, winner, loser in [
            (1, "A", "C"),
            (1, "D", "B"),
            (6, "A", "E"),
            (7, "A", "B"),
            (9, "A", "B"),
        ]
    ]
    forecasts = list(model_forecasts({2025: rows}, 2025, lag, (Baseline, Verified)))
    # On day seven only the next-day replay knows A returned after five days.
    # On day nine the slower replay first sees that return, without day seven.
    gaps = [0, 2 / 4 - 1 / 3, 2 / 5 - 2 / 4] if lag == 1 else [0, 0, 2 / 4 - 1 / 3]
    for (_, old, new, _, seen), gap in zip(forecasts, gaps, strict=True):
        z = np.log(old.home / old.away)
        shift = 0.30 * gap * 40 / (40 + seen)
        assert np.log(new.home / new.away) == pytest.approx(z + shift)


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_afl_shared_opponents_only_compare_matching_roles_and_split_repeat_weight(draws):
    from research.league_blend.afl_shared import Baseline, Trial
    from statseye.any_sport import day_game

    def match(d, h, a, margin=10, season="2021", neutral=False):
        row = dict(
            home=h,
            away=a,
            home_score=80 + margin,
            away_score=80,
            season=season,
            neutral="1" if neutral else "",
        )
        return day_game(f"2021-03-{d:02}", row, 0)

    for sport in ("australian-football", "handball"):
        base, trial = (model(sport=sport, draws=draws) for model in (Baseline, Trial))
        for batch in [
            [match(1, "A", "X", 30), match(1, "B", "X", -20)],
            [match(2, "X", "A"), match(2, "B", "Y", neutral=True)],
            [match(3, "Y", "A")],
        ]:
            base.learn_day(batch)
            trial.learn_day(batch)
        # One of the two pairings against X matches roles. Y has none.
        c = match(4, "A", "B").contest
        shift = 0.10 * 0.5 / 4.5 if sport == "australian-football" and draws == "auto" else 0
        assert trial.shift(c) == pytest.approx(shift)
        assert trial.shift(match(4, "B", "A").contest) == pytest.approx(-shift)
        assert trial.shift(match(1, "A", "B").contest) == 0
        assert trial.shift(match(4, "A", "B", season="2022").contest) == 0
        assert trial.shift(match(4, "A", "New").contest) == 0
        q, a, p = base.components(c)
        quick, adaptive, after = trial.components(c)
        assert (q, a, p.draw) == (quick, adaptive, after.draw)
        assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_runs_share_pre_date_counts_and_keep_wins_through_day_365():
    from datetime import date, timedelta

    from research.league_blend.tour_runs import Trial
    from statseye.any_sport import DAY, day_game

    def game(d, h, a, score=1):
        day = (date(2025, 1, 1) + timedelta(days=d)).isoformat()
        return day_game(day, dict(home=h, away=a, home_score=score, away_score=0, neutral="1"), 0)

    for reverse in (False, True):
        model = Trial(sport="tennis", draws="allowed")
        model.learn_day([game(0, "B", "X", 0), game(0, "Y", "C")])
        busy = [game(4, "A", "B"), game(4, "A", "C")]
        model.learn_day(busy[::-1] if reverse else busy)
        start = busy[0].contest.at
        assert model.count("A", start + 4 * DAY) == 2
        assert model.count("A", start + 5 * DAY) == 0
        assert model.rate("A", start) == 0
        assert model.rate("A", start + 365 * DAY) == 2 / 4
        assert model.rate("A", start + 366 * DAY) == 0
        model.learn_day([game(8, "D", "A", -1)])
        assert model.rate("A", start + 5 * DAY) == 1 / 5
        assert model.count("A", start + 5 * DAY) == 3


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_tour_runs_change_only_final_neutral_odds_for_returning_players(draws):
    from dataclasses import replace

    from research.league_blend.tour_runs import Baseline, Verified
    from statseye.any_sport import day_game

    def game(day, h, a):
        return day_game(
            f"2025-01-{day:02}", dict(home=h, away=a, home_score=1, away_score=0, neutral="1"), 0
        )

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=draws) for cls in (Baseline, Verified))
        for match in [game(1, "C", "B"), game(2, "A", "C"), game(3, "D", "B")]:
            old.learn_day([match])
            new.learn_day([match])
        c = game(4, "A", "B").contest
        for fixture in (game(4, "New", "B").contest, replace(c, neutral=False)):
            assert old.components(fixture) == new.components(fixture)
        for sign, fixture in [(1, c), (-1, game(4, "B", "A").contest)]:
            q, a, p = old.components(fixture)
            quick, adaptive, after = new.components(fixture)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            shift = sign * 0.25 / 3 if sport == "tennis" else 0
            assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_run_development_reset_excludes_december_matches_from_prior_calendar_year(monkeypatch):
    from datetime import date

    from research.league_blend import tour_runs, tour_upsets

    games = [
        dict(date=d, season="2025", home=h, away=a, neutral="1", home_score=1, away_score=0)
        for d, h, a in [
            ("2024-12-30", "A", "B"),
            ("2024-12-30", "C", "D"),
            ("2025-06-30", "E", "F"),
            ("2025-07-01", "A", "C"),
            ("2025-07-01", "B", "D"),
            ("2025-07-03", "A", "B"),
        ]
    ]
    monkeypatch.setattr(tour_upsets, "inputs", lambda *args: ("tennis", {2025: games}))
    days, pair, _ = tour_upsets.july("atp", models=(tour_runs.Baseline, tour_runs.Verified))
    assert days.tolist() == [date(2025, 7, 3).toordinal()]
    np.testing.assert_array_equal(pair[:, 0], pair[:, 1])


def test_tour_runs_snapshot_matches_both_versions_and_checks_each_reporting_delay():
    import csv
    from pathlib import Path

    from research.league_blend import tour_runs

    def read(name):
        with Path(tour_runs.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    rows = {(r["sample"], r["history"]): r for r in read("tour_runs")}
    timing = {(r["sample"], r["history"]): r for r in read("tour_runs_timing")}
    assert len(rows) == 12 and len(timing) == 8
    for old, new in zip(read("v46"), read("v47"), strict=True):
        if old["sport"] != "tennis":
            assert old == new
            continue
        r = rows["both", old["history"]]
        assert r["games"] == old["games"] == new["games"]
        for metric in ("half_brier", "log_loss", "correct"):
            for prefix, result in (("base_", old), ("trial_", new)):
                # The study and the sport snapshot round independently to 9 and 7 places.
                assert abs(float(r[prefix + metric]) - float(result[metric])) <= 5.05e-8
    for history, lag, gain, changed in [
        ("restart", 1, 8, 188),
        ("continuous", 1, 26, 154),
        ("restart", 3, 8, 200),
        ("continuous", 3, 34, 188),
    ]:
        suffix = "" if lag == 1 else " delayed"
        r = rows["both" + suffix, history]
        assert (int(r["net_picks"]), int(r["changed_picks"])) == (gain, changed)
        tours = [rows[tour + suffix, history] for tour in ("atp", "wta")]
        periods = [timing[f"{lag}d {part}", history] for part in ("first 60 days", "later")]
        for field in ("games", "affected", "changed_picks", "net_picks"):
            assert (
                sum(int(t[field]) for t in tours)
                == int(r[field])
                == sum(int(t[field]) for t in periods)
            )
        for record in [r, *tours]:
            for metric in ("half_brier", "log_loss"):
                assert float(record["trial_" + metric]) < float(record["base_" + metric])
    dev = read("tour_runs_development")
    assert len(dev) == 15
    assert all(
        float(r["trial_" + m]) < float(r["base_" + m])
        for r in dev
        for m in ("half_brier", "log_loss")
    )


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_baseball_road_uses_four_whole_dates_and_does_not_change_other_forecasts(draws):
    from dataclasses import replace

    from research.league_blend.baseball_road import Baseline, Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game

    def match(d, h, a, neutral=False):
        row = dict(home=h, away=a, home_score=4, away_score=3, neutral="1" if neutral else "")
        return day_game(f"2022-08-{d:02}", row, d)

    fixture = match(5, "H", "A").contest
    p = Chances(0.4, 0.1, 0.5)
    for sport in ("baseball", "ice-hockey"):
        selected = []
        old = Baseline(sport=sport, draws=draws)
        trial = Trial(sport=sport, draws=draws, shifts=selected)
        for d in (1, 2, 3, 4):
            games = [match(d, "C", "A"), match(d, "H", "D")]
            if d == 2:
                games.append(match(2, "C", "A"))
            old.learn_day(games)
            trial.learn_day(games)
            if d == 3:
                assert trial.offset(match(4, "H", "A").contest, p) == 0
        before = old.components(fixture)
        after = trial.components(fixture)
        assert after[:2] == before[:2] and after[2].draw == before[2].draw
        assert len(selected) == 1
        assert np.log(after[2].home / after[2].away) == pytest.approx(
            np.log(before[2].home / before[2].away) + selected[0]
        )
        for c in (
            replace(fixture, neutral=True),
            replace(fixture, season="2023"),
            match(5, "New", "A").contest,
            match(6, "H", "A").contest,
        ):
            assert trial.components(c) == old.components(c)
        if sport != "baseball":
            assert before == after
            continue
        assert trial.offset(fixture, p) == 0.03
        near = Chances(0.399, 0.2, 0.401)
        assert trial.offset(fixture, near) == pytest.approx(np.log(near.away / near.home) / 2)
        assert trial.offset(fixture, Chances(0.45, 0.1, 0.45)) == 0
        # Hosting even one game on a road date breaks the sequence.
        mixed = [match(5, "C", "A"), match(5, "A", "C")]
        for busy in (mixed, mixed[::-1], [match(5, "C", "A", True)], []):
            check = Trial(sport=sport, draws=draws)
            for d in (2, 3, 4, 5, 6):
                games = [match(d, "H", "D")]
                games.extend(busy if d == 5 else [match(d, "C", "A")])
                check.learn_day(games)
            assert check.offset(match(7, "H", "A").contest, p) == 0


def test_baseball_confidence_ignores_a_change_in_joint_draw_favorites():
    from research.league_blend.baseball_streak import preserve_favorites
    from statseye.adaptive import Chances

    recorded = []
    before = Chances(0.2, 0.4, 0.4)
    assert preserve_favorites(before, 0.03, recorded) == before
    assert recorded == [0.0]


def test_baseball_road_passes_only_the_two_recent_full_comparisons():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_road, baseball_runs

    path = Path(baseball_road.__file__)
    for dev in (True, False):
        source = (
            path.with_name("baseball_road_development.csv") if dev else path.with_suffix(".csv")
        )
        with source.open(newline="") as f:
            rows = list(csv.reader(f))
        if not dev:
            baseball_runs.check_control(rows)
        assert len(rows) == 11
        for history in ("restart", "continuous"):
            samples = {r[0]: dict(zip(rows[0], r, strict=True)) for r in rows if r[1] == history}
            assert len(samples) == 5
            for label, sample in samples.items():
                assert sample["changed_picks"] == sample["net_picks"] == "0"
                assert sample["base_correct"] == sample["trial_correct"]
                for metric in ("half_brier", "log_loss"):
                    assert (float(sample["trial_" + metric]) < float(sample["base_" + metric])) == (
                        dev or label == "recent-all"
                    )
            for key in ("games", "affected"):
                assert int(samples["pooled-swing"][key]) == sum(
                    int(samples[tag][key]) for tag in ("recent-swing", "transfer-swing")
                )
            if not dev:
                assert float(samples["pooled-swing"]["raw_log_lower_bound"]) > 0
                assert float(samples["transfer-all"]["raw_log_lower_bound"]) > 0


def test_baseball_bounds_reproduce_the_original_five_trials_and_limit_the_sixth():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_bounds, baseball_mixtures

    def read(module):
        with Path(module.__file__).with_suffix(".csv").open(newline="") as f:
            return list(csv.reader(f))

    rows = read(baseball_bounds)
    assert len(rows) == 37
    bounds = baseball_bounds.verify(rows)
    assert len(bounds) == 12
    assert min(bounds.values()) == pytest.approx(-2.51458e-6, abs=1e-11)
    old = read(baseball_mixtures)
    assert [r[:1] + r[2:] for r in rows if r[1] == "continuous" and r[0] != "baseball_road"] == old[
        1:
    ]
    for _, history, sample, games, *_ in rows[1:]:
        expected = {
            "recent-all": (7270, 7289),
            "transfer-all": (14539, 14577),
            "pooled-swing": (7107, 7107),
        }
        assert int(games) == expected[sample][history == "continuous"]
    with pytest.raises(ValueError, match="Missing or repeated"):
        baseball_bounds.verify(rows + [rows[-1]])
    with pytest.raises(ValueError, match="Missing or repeated"):
        baseball_bounds.verify(rows[:-1])
    for trial, history, field, err in [
        ("baseball_streak", "continuous", "probability_brier", "without the road"),
        ("baseball_road", "continuous", "log_odds_brier_bound", "without the five"),
        ("baseball_high", "restart", "probability_brier", "worst-score"),
    ]:
        bad = [row.copy() for row in rows]
        row = next(r for r in bad if r[:3] == [trial, history, "recent-all"])
        row[bad[0].index(field)] = "-0.5"
        with pytest.raises(ValueError, match=err):
            baseball_bounds.verify(bad)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_hockey_rates_use_league_mean_and_only_games_with_scores_this_season(mode):
    from research.league_blend.hockey_rates import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, h, v, goals, **options):
        row = dict(home=h, away=v, home_score=goals, away_score=0, season="S")
        return day_game(f"1981-03-{day:02}", row | options, day)

    old, trial = (cls(sport="ice-hockey", draws=mode) for cls in (Baseline, Trial))
    low = 1 if mode == "never" else 0
    for fit in (old, trial):
        fit.learn_day([game(1, "X", "A", 8), game(1, "B", "Y", low)])
        fit.learn_day([game(2, "A", "X", 4), game(2, "Y", "Z", 3)])
        fit.learn_day(
            [game(3, "A", "C", 5)._replace(total=None), game(3, "B", "D", 2)._replace(total=1)]
        )

    mean = (15 + low) / 4
    shift = 0.20 * ((low / mean - 1) / 21 - (12 / mean - 2) / 22)
    for h, v, delta in (("A", "B", shift), ("B", "A", -shift)):
        c = game(4, h, v, 2).contest
        q, a, before = old.components(c)
        quick, adaptive, after = trial.components(c)
        assert (q, a, before.draw) == (quick, adaptive, after.draw)
        assert np.log(after.home / after.away) - np.log(before.home / before.away) == pytest.approx(
            delta
        )

    for options in (dict(neutral="1"), dict(season="T"), dict()):
        c = game(4, "A", "B" if options else "C", 1, **options).contest
        assert old.components(c) == trial.components(c)


def test_hockey_rates_withhold_same_date_and_leave_other_sports_alone():
    from research.league_blend.hockey_rates import Baseline, Trial
    from research.league_blend.sports import paired_models

    def play(sport, goals):
        games = [
            dict(date=f"1992-01-{day:02}", home=h, away=v, home_score=x, away_score=0)
            for day, h, v, x in [
                (1, "A", "X", 2),
                (1, "B", "Y", 2),
                (2, "A", "X", goals),
                (2, "A", "B", 2),
                (3, "A", "B", 2),
            ]
        ]
        return paired_models(sport, {1992: games}, 1992, True, Baseline, Trial, check_inputs=True)[
            0
        ]

    before, after = (play("ice-hockey", goals) for goals in (2, 6))
    np.testing.assert_array_equal(before[:2], after[:2])
    np.testing.assert_array_equal(before[:, 0], before[:, 1])
    assert after[2, 1, 0] < after[2, 0, 0]
    other = play("handball", 6)
    np.testing.assert_array_equal(other[:, 0], other[:, 1])


@pytest.mark.parametrize("sport", ["handball", "soccer"])
def test_handball_shared_results_weight_each_opponent_before_matching_roles(sport):
    from research.league_blend.handball_shared import Baseline, Trial
    from statseye.any_sport import day_game

    def game(d, h, v, margin=1, **options):
        row = dict(home=h, away=v, home_score=25 + margin, away_score=25, season="S")
        return day_game(f"2013-09-{d:02}", row | options, d)

    old, new = (cls(sport=sport, promotion=True) for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day([game(1, "H", "X", 3), game(1, "Y", "V", 4)])
        model.learn_day([game(2, "V", "X", -1), game(2, "H", "Y", -8)])
        model.learn_day([game(3, "X", "H", 2), game(3, "V", "Z", 0, neutral="1")])
        model.learn_day([game(4, "Z", "H", -2, neutral="1")])

    # Only one of two X pairings matches. Y contributes nothing. Z is neutral.
    delta = 0.5 * (0.5 * 2 + 1) / (4 + 0.5 + 1) if sport == "handball" else 0.0
    for h, v, shift in (("H", "V", delta), ("V", "H", -delta)):
        c = game(5, h, v).contest
        q, a, p = old.components(c)
        quick, adaptive, updated = new.components(c)
        assert (quick, adaptive, updated.draw) == (q, a, p.draw)
        assert np.log(updated.home / updated.away) - np.log(p.home / p.away) == pytest.approx(shift)
    for g in (game(5, "H", "V", neutral="1"), game(5, "H", "V", season="T"), game(5, "H", "U")):
        assert old.components(g.contest) == new.components(g.contest)


def test_handball_shared_results_withhold_current_date_and_cap_odds():
    from research.league_blend.handball_shared import Baseline, Trial
    from research.league_blend.sports import paired_models

    def play(score):
        games = [
            dict(date=f"2013-09-{day:02}", home=h, away=v, home_score=x, away_score=25)
            for day, h, v, x in [
                (1, "H", "X", 30),
                (1, "V", "Y", 21),
                (2, "V", "X", 20),
                (2, "H", "Y", score),
                (2, "H", "V", 28),
                (3, "H", "V", 22),
            ]
        ]
        return paired_models(
            "handball", {2013: games}, 2013, True, Baseline, Trial, check_inputs=True
        )[0]

    first, second = play(30), play(20)
    np.testing.assert_array_equal(first[:3], second[:3])
    np.testing.assert_array_equal(first[:3, 0], first[:3, 1])
    for pair, shift in ((first, 0.25), (second, 1 / 6)):
        odds = np.log(pair[-1, :, 0] / pair[-1, :, 2])
        assert odds[1] - odds[0] == pytest.approx(shift)


def test_handball_pick_constraint_includes_ties_and_every_crossing_edge():
    from research.league_blend.handball_bounds import vertices

    points = list(vertices(np.array([0.3, 0.1, -0.1, 0.0])))
    np.testing.assert_allclose(
        points, [[0, 0, 1, 0], [0.25, 0, 0.75, 0], [0, 0.5, 0.5, 0], [0, 0, 0, 1]]
    )
    np.testing.assert_allclose(list(vertices(np.array([-0.3, -0.1, 0.1, 0.0]))), points)
    assert not list(vertices(np.array([-0.3, -0.1])))
    with pytest.raises(ValueError, match="Tied baseline"):
        list(vertices(np.array([0.0, -0.2])))


def test_handball_pick_bound_requires_higher_loss_even_for_the_best_average():
    from research.league_blend.handball_bounds import bounds

    p = np.array([[[0.6, 0.1, 0.3], [0.3, 0.1, 0.6]]])
    # The closest switch is a tie with equal weights on both forecasts.
    expected = scores(p.mean(1, keepdims=True), np.array([0])) - scores(p[:, :1], np.array([0]))
    assert list(bounds(p, np.array([0]))) == pytest.approx([expected[0, 0, 0]])
    with pytest.raises(ValueError, match="Could not certify"):
        list(bounds(p, np.array([2])))
    with pytest.raises(ValueError, match="draws below"):
        list(bounds(np.array([[[0.3, 0.4, 0.3]]]), np.array([1])))


def test_handball_shared_replay_gains_picks_but_raises_brier_with_both_histories():
    import csv
    from pathlib import Path

    from research.league_blend import handball_confidence, handball_shared

    source = Path(handball_shared.__file__).with_suffix(".csv")
    with source.open(newline="") as stream:
        rows = list(csv.reader(stream))
    handball_confidence.check_control(rows)
    for row, games, picks in zip(
        (r for r in rows if r[0] == "all"), (904, 920), (4, 3), strict=True
    ):
        assert int(row[2]) == games and int(row[9]) == picks
        assert float(row[6]) > float(row[3])
        assert int(row[11]) == 671


def test_handball_pick_bound_detects_an_improving_average_between_losing_vertices():
    from research.league_blend.handball_bounds import bounds, vertices

    # The alternatives fix the first pick but err on opposite sides in the second game.
    home = np.array([[0.51, 0.49, 0.49], [0.52, 0.99, 0.05]])
    p = np.stack([home, np.zeros_like(home), 1 - home], axis=2)
    y = np.array([2, 1])
    base = scores(p, y)[:, 0, 0].mean()
    for weights in vertices(p[0, :, 0] - p[0, :, 2]):
        mix = (p * weights[None, :, None]).sum(1, keepdims=True)
        assert scores(mix, y)[:, 0, 0].mean() > base
    assert scores(p[:, 1:].mean(1, keepdims=True), y)[:, 0, 0].mean() < base
    with pytest.raises(ValueError, match="Could not certify"):
        list(bounds(p, y))


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_basketball_road_counts_dates_and_keeps_inputs_and_learning(mode):
    from research.league_blend.basketball_road import Baseline, Trial

    old, new = (cls(sport="basketball", draws=mode) for cls in (Baseline, Trial))
    for day in range(1, 5):
        games = [_venue_game(day, "X", "V", 70, 100), _venue_game(day, "H", "Y", 65, 95)]
        if day == 1:
            games.append(_venue_game(day, "Z", "V", 70, 100))
        for model in (old, new):
            model.learn_day(games)
        if day == 3:
            c = _venue_game(4, "H", "V").contest
            assert old.components(c) == new.components(c)
    for game in (
        _venue_game(5, "N", "V"),
        _venue_game(5, "H", "V", neutral="1"),
        _venue_game(5, "H", "V", season="other"),
        _venue_game(9, "H", "V"),
    ):
        assert old.components(game.contest) == new.components(game.contest)
    for day in (8, 5):
        c = _venue_game(day, "H", "V").contest
        q, a, p = old.components(c)
        quick, adaptive, after = new.components(c)
        assert q.home < q.away or a.home < a.away
        assert (quick, adaptive, after.draw) == (q, a, p.draw)
        assert after.home / after.away == pytest.approx(p.home / p.away * np.exp(-0.15))
    for model in (old, new):
        model.learn_day([_venue_game(5, "H", "V")])
    assert old._form.totals == new._form.totals
    assert old._gaps.totals == new._gaps.totals


@pytest.mark.parametrize("neutral", [False, True])
@pytest.mark.parametrize("reverse", [False, True])
def test_basketball_road_any_home_or_neutral_game_resets_the_run(neutral, reverse):
    from research.league_blend.basketball_road import Trial

    model = Trial(sport="basketball")
    for day in range(1, 6):
        games = [_venue_game(day, "H", "V")]
        if day == 4:
            games.append(
                _venue_game(day, "X", "V", neutral="1") if neutral else _venue_game(day, "V", "X")
            )
        model.learn_day(games[::-1] if reverse else games)
    assert model.road[games[0].contest.season, "V"][1] == 1


def test_basketball_road_requires_a_strict_visitor_preference_in_either_input(monkeypatch):
    from research.league_blend.basketball_road import Baseline, Trial
    from statseye.adaptive import Chances

    model = Trial(sport="basketball")
    other = Trial(sport="handball")
    for day in range(1, 5):
        for m in (model, other):
            m.learn_day([_venue_game(day, "H", "V")])
    c = _venue_game(5, "H", "V").contest
    tie = Chances(0.5, 0, 0.5)
    home = Chances(0.6, 0, 0.4)
    away = Chances(0.4, 0, 0.6)
    for q, a, adjust in [
        (tie, home, False),
        (home, tie, False),
        (away, home, True),
        (home, away, True),
        (away, away, True),
    ]:
        monkeypatch.setattr(
            Baseline, "components", lambda self, game, quick=q, adaptive=a: (quick, adaptive, tie)
        )
        assert other.forecast(c) == tie
        p = model.forecast(c)
        assert (p.away > p.home) == adjust


def test_basketball_road_log_loss_slope_counts_only_changes_but_averages_all_games():
    from research.league_blend.basketball_road_odds import audit

    base = np.array([0.60, 0.25, 0.5])
    selected = np.array([True, True, False])
    y = np.array([0, 2, 2])

    def probabilities(amount):
        away = base / (base + (1 - base) * np.exp(-amount * selected))
        return np.stack((1 - away, np.zeros_like(away), away), axis=1)

    p = np.stack((probabilities(0), probabilities(0.15)), axis=1)
    n, wins, before, after, slope = audit(p, y)
    assert (n, wins) == (2, 1)
    assert before == pytest.approx(0.85)
    assert after > before
    step = 1e-6
    pair = np.stack((probabilities(-step), probabilities(step)), axis=1)
    assert slope == pytest.approx(np.diff(scores(pair, y).mean(0)[:, 1])[0] / (2 * step))
    with pytest.raises(ValueError, match="visitor odds"):
        audit(p[:, ::-1], y)
    with pytest.raises(ValueError, match="two possible winners"):
        audit(p, np.array([1, 2, 2]))


def test_tour_spacing_uses_previous_dates_outside_the_window_and_shares_busy_dates():
    from datetime import date, timedelta

    from research.league_blend.tour_spacing import Trial
    from statseye.any_sport import DAY, day_game

    def game(d, opponent):
        row = dict(home="A", away=opponent, home_score=1, away_score=0, neutral="1")
        return day_game((date(2025, 1, 1) + timedelta(days=d)).isoformat(), row, 0)

    for reverse in (False, True):
        model = Trial(sport="tennis")
        model.learn_day([game(0, "X")])
        busy = [game(10, "B"), game(10, "C")]
        model.learn_day(busy[::-1] if reverse else busy)
        t = busy[0].contest.at
        assert model.spacing("A", t) == 0
        assert model.spacing("A", t + DAY) == 20 / 5
        assert model.spacing("A", t + 365 * DAY) == 20 / 4
        assert model.spacing("A", t + 366 * DAY) == 0
        model.learn_day([game(60, "D")])
        assert model.spacing("A", t + 51 * DAY) == 50 / 6


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_tour_spacing_only_adjusts_neutral_matches_with_previous_results(mode):
    from dataclasses import replace

    from research.league_blend.tour_spacing import Baseline, Trial
    from statseye.any_sport import day_game

    def game(date, h, a):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral="1")
        return day_game(date, row, 0)

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for model in (old, new):
            model.learn_day([game("2025-01-01", "A", "C"), game("2025-01-01", "B", "D")])
            model.learn_day([game("2025-02-15", "C", "A")])
        c = game("2025-02-16", "A", "B").contest
        for other in (replace(c, neutral=False), game("2025-02-16", "A", "New").contest):
            assert old.components(other) == new.components(other)
        for sign, fixture in [(1, c), (-1, game("2025-02-16", "B", "A").contest)]:
            q, a, p = old.components(fixture)
            quick, adaptive, after = new.components(fixture)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            shift = sign * 0.15 if sport == "tennis" else 0
            assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)


def test_tour_follow_uses_only_opponents_matches_strictly_between_the_dates():
    from datetime import date, timedelta

    from research.league_blend.tour_follow import Trial
    from statseye.any_sport import DAY, day_game

    def game(day, h, v, x=1):
        row = dict(home=h, away=v, home_score=x, away_score=0, neutral="1")
        return day_game((date(2025, 1, 1) + timedelta(days=day)).isoformat(), row, 0)

    for reverse in (True, False):
        model = Trial(sport="tennis", draws="allowed")
        busy = [game(0, "A", "B"), game(0, "C", "B")]
        model.learn_day(busy[::-1] if reverse else busy)
        t = busy[0].contest.at
        assert model.rate("A", t + DAY) == 0
        model.learn_day([game(1, "B", "X"), game(1, "B", "Y", 0)])
        assert model.rate("A", t + DAY) == 0
        assert model.rate("A", t + 90 * DAY) == pytest.approx(1 / 10 / 3)
        assert model.rate("A", t + 91 * DAY) == 0
        model.learn_day([game(2, "B", "A")])
        assert model.rate("A", t + 3 * DAY) == pytest.approx(2 / 11 / 4)


@pytest.mark.parametrize(
    "study, control, picks",
    [
        ("tour_spacing", "tour_runs", (-21, -32, -3, -14)),
        ("tour_follow", "tour_runs", (0, 0, 0, 0)),
        ("tour_shared", "tour_follow", (-15, -9, -7, 7)),
        ("tour_entries", "tour_follow", (-15, -11, -4, 0)),
        ("tour_exits", "tour_follow", (0, 0, 0, 0)),
        ("tour_advancement", "tour_exits", (-5, -10, -6, 9)),
    ],
)
def test_tennis_snapshots_keep_controls_and_count_timing_windows(study, control, picks):
    import csv
    from pathlib import Path

    def read(stem):
        with Path(archive.__file__).with_name(stem + ".csv").open(newline="") as stream:
            return {(r["sample"], r["history"]): r for r in csv.DictReader(stream)}

    def read_sports(stem):
        with Path(archive.__file__).with_name(stem + ".csv").open(newline="") as stream:
            return list(csv.DictReader(stream))

    old = read(control)
    trial = read(study)
    timing = read(study + "_timing")
    dev = read(study + "_development")
    assert len(dev) == 15 and len(timing) == 8 and trial.keys() == old.keys()
    for key, r in trial.items():
        assert r["games"] == old[key]["games"]
        for field in ("half_brier", "log_loss", "correct"):
            assert r["base_" + field] == old[key]["trial_" + field]
    periods = [("restart", 1), ("continuous", 1), ("restart", 3), ("continuous", 3)]
    for (history, lag), net in zip(periods, picks, strict=True):
        suffix = "" if lag == 1 else " delayed"
        r = trial["both" + suffix, history]
        parts = [timing[f"{lag}d {period}", history] for period in ("first 60 days", "later")]
        for field in ("games", "affected", "changed_picks", "net_picks"):
            assert sum(int(t[field]) for t in parts) == int(r[field])
        assert int(r["net_picks"]) == net
        if study == "tour_advancement":
            for metric in ("half_brier", "log_loss"):
                assert (float(r["trial_" + metric]) < float(r["base_" + metric])) == (
                    history == "restart"
                )
        if study == "tour_shared" and lag == 1:
            assert all(
                float(r[f"trial_{key}"]) > float(r[f"base_{key}"])
                for key in ("half_brier", "log_loss")
            )
    if study in ("tour_follow", "tour_exits"):
        assert all(r["changed_picks"] == "0" for r in [*dev.values(), *trial.values()])
        previous, current = ("v47", "v48") if study == "tour_follow" else ("v48", "v51")
        for oldrow, newrow in zip(read_sports(previous), read_sports(current), strict=True):
            if oldrow["sport"] != "tennis":
                assert oldrow == newrow
            else:
                row = trial["both", newrow["history"]]
                assert newrow["games"] == row["games"]
                for metric in ("half_brier", "log_loss", "correct"):
                    assert float(row["trial_" + metric]) == pytest.approx(
                        float(newrow[metric]), abs=5.1e-8
                    )
                for metric in ("half_brier", "log_loss"):
                    assert float(row["trial_" + metric]) < float(row["base_" + metric])


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_follow_counts_only_later_dates_and_excludes_rematches(mode):
    from dataclasses import replace

    from research.league_blend.soccer_follow import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, home, away, index=0):
        row = dict(home=home, away=away, home_score=1, away_score=0)
        return day_game(f"2024-03-0{day}", row, index)

    first = [match(1, "A", "C"), match(1, "D", "B", 1), match(1, "C", "E", 2)]
    later = [match(2, "C", "A"), match(2, "C", "E", 1), match(2, "D", "F", 2)]
    game = match(3, "A", "B").contest
    for sport in ("soccer", "handball"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for model in (old, new):
            model.learn_day(first)
        assert new.offset(match(2, "A", "B").contest) == 0
        for model in (old, new):
            model.learn_day(later)
        quick, adaptive, p = old.components(game)
        q, a, revised = new.components(game)
        assert (quick, adaptive, p.draw) == (q, a, revised.draw)
        shift = 2 / 7 * (1 / 32 + 1 / 31) if sport == "soccer" else 0
        assert new.offset(game) == pytest.approx(shift)
        assert np.log(revised.home / revised.away) - np.log(p.home / p.away) == pytest.approx(shift)
        for fixture in (
            replace(game, neutral=True),
            replace(game, season="next"),
            match(3, "A", "debut").contest,
        ):
            assert new.components(fixture) == old.components(fixture)


def test_soccer_follow_shrinks_for_draws_and_caps_the_shift_in_both_directions():
    from dataclasses import replace

    from research.league_blend.soccer_follow import Trial
    from statseye.any_sport import day_game

    def match(day, home, away, score=1, index=0):
        row = dict(home=home, away=away, home_score=score, away_score=0)
        return day_game(f"2024-03-0{day}", row, index)

    model = Trial(sport="soccer")
    game = match(4, "A", "B").contest
    model.learn_day([match(1, "A", "C"), match(1, "A", "B", 0, 1)])
    model.learn_day([match(2, "C", "D", 0), match(2, "C", "E", 1, 1)])
    assert model.offset(game) == pytest.approx(2 / 32 / 8)
    model.learn_day([match(3, "A", "F", index=i) for i in range(10)])
    model.learn_day([match(4, "F", "G", index=i) for i in range(10)])
    fixture = match(5, "A", "B").contest
    assert model.offset(fixture) == 0.10
    assert model.offset(replace(fixture, home=fixture.away, away=fixture.home)) == -0.10


def test_soccer_follow_preserves_v48_controls_and_fails_transfer_and_accuracy():
    import csv
    from pathlib import Path

    def read(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return {(r["group"], r["division"], r["history"]): r for r in csv.DictReader(f)}

    controls = read("soccer_attack")
    trial = read("soccer_follow")
    assert len(trial) == 58 and trial.keys() == controls.keys()
    for key, row in trial.items():
        for name in ("games", "base_half_brier", "base_log_loss", "base_correct", "draw_brier"):
            assert row[name] == controls[key][name]
    for history in ("restart", "continuous"):
        pooled = trial["pooled", "all", history]
        divisions = [
            r
            for (group, name, mode), r in trial.items()
            if group in {"primary", "transfer"} and name != "all" and mode == history
        ]
        assert len(divisions) == 22
        for field in ("games", "changed_picks", "net_picks"):
            assert sum(int(r[field]) for r in divisions) == int(pooled[field])
        assert int(pooled["net_picks"]) == -35
        for group, name in (("primary", "all"), ("transfer", "all"), ("earlier", "2-99")):
            row = trial[group, name, history]
            for metric in ("half_brier", "log_loss"):
                improved = float(row["trial_" + metric]) < float(row["base_" + metric])
                assert improved == (
                    group == "primary" or (group == "earlier" and history == "restart")
                )


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("factor", [1, 10])
def test_baseball_hosts_excludes_direct_games_and_uses_current_scale(draws, factor):
    from dataclasses import replace

    from research.league_blend.baseball_hosts import Baseline, Trial
    from statseye.any_sport import day_game

    def match(d, home, away, margin, i=0, neutral=False):
        row = dict(
            home=home,
            away=away,
            home_score=max(0, margin) * factor,
            away_score=max(0, -margin) * factor,
            neutral="1" if neutral else "",
        )
        return day_game(f"2022-06-0{d}", row, i)

    first = [match(1, "C", "H", 7), match(1, "C", "H", -3, 1), match(1, "A", "D", 1, 2)]
    second = [
        match(2, "C", "E", 3),
        match(2, "C", "E", 2, 1),
        match(2, "D", "F", -4, 2),
        match(2, "G", "D", 2, 3),
        match(2, "C", "G", -4, 4, neutral=True),
    ]
    fixture = match(3, "H", "A", 1).contest
    for sport in ("baseball", "basketball"):
        trial = Trial(sport=sport, draws=draws)
        old = Baseline(sport=sport, draws=draws)
        for model in (trial, old):
            model.learn_day(first)
        assert trial.raw_shift(match(2, "H", "A", 1).contest) == 0
        for model in (trial, old):
            model.learn_day(second)
        s = trial._adaptive._scale
        home = 2 * (5 * factor / s - 0.16) / 17 / 62
        away = (-4 * factor / s - 0.08) / 16 / 61
        shift = home - away if sport == "baseball" else 0
        assert trial.raw_shift(fixture) == pytest.approx(shift)
        q, a, p = old.components(fixture)
        quick, adaptive, after = trial.components(fixture)
        assert (q, a, p.draw) == (quick, adaptive, after.draw)
        assert np.log(after.home / after.away) == pytest.approx(np.log(p.home / p.away) + shift)
        for c in (
            replace(fixture, neutral=True),
            replace(fixture, season="2023"),
            match(3, "H", "New", 1).contest,
        ):
            assert trial.components(c) == old.components(c)


def test_baseball_hosts_limits_both_directions_and_keeps_draw_probability():
    from dataclasses import replace

    from research.league_blend.baseball_hosts import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, a, i):
        row = dict(home=h, away=a, home_score=3, away_score=1)
        return day_game(f"2024-04-0{day}", row, i)

    old, new = Baseline(sport="baseball"), Trial(sport="baseball")
    for model in (old, new):
        model.learn_day([match(1, "A", "D", 0), *[match(1, "H", "C", i + 1) for i in range(30)]])
        model.learn_day([match(2, "C", "E", i) for i in range(30)])
    game = match(3, "H", "A", 0).contest
    for sign, fixture in [(1, game), (-1, replace(game, home=game.away, away=game.home))]:
        assert sign * new.raw_shift(fixture) > 0.10
        p, after = old.forecast(fixture), new.forecast(fixture)
        assert p.draw == after.draw
        assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(
            sign * 0.10
        )


def test_baseball_hosts_gains_picks_but_fails_five_probability_checks():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_hosts, baseball_runs

    source = Path(baseball_hosts.__file__)
    for dev in (True, False):
        path = (
            source.with_name("baseball_hosts_development.csv")
            if dev
            else source.with_suffix(".csv")
        )
        with path.open(newline="") as f:
            rows = list(csv.reader(f))
        if not dev:
            baseball_runs.check_control(rows)
        for history, net, swings in (
            (("restart", 18, 11), ("continuous", 21, 9))
            if dev
            else (("restart", 13, -15), ("continuous", 15, 10))
        ):
            samples = {
                r[0]: dict(zip(rows[0], r, strict=True)) for r in rows[1:] if r[1] == history
            }
            pooled = samples["pooled-swing"]
            for field in ("games", "net_picks", "changed_picks", "affected"):
                assert int(pooled[field]) == sum(
                    int(samples[t + "-swing"][field]) for t in ("recent", "transfer")
                )
            assert int(pooled["net_picks"]) == swings
            assert sum(int(samples[t + "-all"]["net_picks"]) for t in ("recent", "transfer")) == net
            for label, row in samples.items():
                improves = (
                    dev
                    or label == "recent-swing"
                    or (label == "recent-all" and history == "restart")
                )
                for metric in ("half_brier", "log_loss"):
                    assert (
                        float(row["trial_" + metric]) < float(row["base_" + metric])
                    ) == improves
            if not dev:
                assert float(samples["transfer-all"]["brier_low95"]) > 0
                for sample in ("transfer-all", "pooled-swing"):
                    assert float(samples[sample]["raw_log_lower_bound"]) > 0


@pytest.mark.parametrize("factor", [1, 10])
def test_other_schedule_revisits_all_opponents_and_limits_moves_on_busy_dates(factor):
    from dataclasses import replace

    from research.league_blend.other_schedule import Baseline, Trial, predict
    from statseye.adaptive import Chances
    from statseye.any_sport import DAY, day_game
    from statseye.league_blend import _Recent

    def match(day, home, away, margin, i=0, neutral=False):
        row = dict(
            home=home,
            away=away,
            home_score=max(0, margin) * factor,
            away_score=max(0, -margin) * factor,
            neutral="1" if neutral else "",
        )
        return day_game(f"2024-02-{day:02}", row, i)

    first = [match(1, "A", "B", 2), match(1, "C", "D", 1, 1, neutral=True)]
    second = [match(2, "A", "B", -1), match(2, "B", "D", 3, 1)]
    game = match(16, "A", "C", 1).contest
    for sport, mode in (
        ("other", "auto"),
        ("other", "never"),
        ("other", "allowed"),
        ("soccer", "auto"),
    ):
        old, model = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for fit in (old, model):
            fit.learn_day(first)
            fit.learn_day(second)
        p, trial = predict(model, game)
        assert p == old.forecast(game)
        assert p.draw == trial.draw
        if (sport, mode) != ("other", "auto"):
            assert p == trial
            continue
        s = model._adaptive._scale
        a = 2.25 * factor / s - 0.50
        b = 2.25 * 2 * factor / s + 0.25
        c = 2.25 * factor / s
        d = -2.25 * 4 * factor / s + 0.25
        target = 0.25 + (a + 2 * b / 7) / 6 - (c + d / 6) / 5
        flat = Chances(0.4, 0.2, 0.4)
        weight = 100 / 404 / 5
        assert model.offset(game, flat) == pytest.approx(weight * target)
        assert model.offset(replace(game, at=game.at - 7 * DAY), flat) == pytest.approx(
            weight * target / 2
        )
        assert model.offset(replace(game, at=game.at - 8 * DAY), flat) == 0
        assert model.offset(replace(game, neutral=True), flat) == 0
        assert model.offset(match(16, "A", "new", 1).contest, flat) == 0
        model._mix.recent["A"] = _Recent(game.at - 14 * DAY, game.season, 1.8)
        assert model.offset(game, flat) == pytest.approx(weight * target)
        model._mix.recent["A"] = _Recent(game.at - 14 * DAY, game.season, 2.8)
        assert model.offset(game, flat) == pytest.approx(weight * (target + 0.5))
        assert model.offset(replace(game, season="2025"), flat) == pytest.approx(weight * target)
        assert model.offset(game, Chances(0.8, 0.199999, 0.000001)) == -0.25


@pytest.mark.parametrize("study, version", [("other_schedule", "v48"), ("other_interval", "v54")])
def test_other_winner_trials_keep_shift_labels_and_todays_scores_out(study, version):
    from importlib import import_module

    from research.league_blend import other_schedule, stability

    rows, recent = league(1)

    def check(data, labels=()):
        return stability.replay(
            {0: data},
            0,
            False,
            minimum=20,
            recent=labels,
            factory=import_module(f"research.league_blend.{study}").Trial,
            predict=other_schedule.predict,
        )

    meta, p = check(rows, recent)
    unmarked, q = check(rows)
    assert meta[:, 0].any() and not unmarked[:, 0].any()
    np.testing.assert_array_equal(p, q)
    base, _ = paired("other", {0: rows}, 0, False, version=version)
    np.testing.assert_array_equal(p[:, 0], base[16:, 1])
    np.testing.assert_array_equal(p[:, 0, 1], p[:, 1, 1])
    assert np.any(p[:, 0] != p[:, 1])
    rows[24] = rows[24] | dict(home_score="92")
    _, changed = check(rows)
    np.testing.assert_array_equal(changed[:8], p[:8])
    assert np.any(changed[8:] != p[8:])


def test_other_schedule_comparisons_keep_the_same_games_and_separate_new_leagues():
    import csv
    from pathlib import Path

    from research.league_blend import other_schedule, other_steps, stability

    def read(module):
        with Path(module.__file__).with_suffix(".csv").open(newline="") as source:
            return {(r[0], r[1]): r[2:] for r in list(csv.reader(source))[1:]}

    earlier = read(other_steps)
    original = read(stability)
    trial = read(other_schedule)
    assert len(trial) == 2 * 9 + 3 * len(other_schedule.BANKS)
    new = set(other_schedule.BANKS["holdout"])
    used = set().union(
        *stability.SAMPLES.values(),
        *other_steps.BANKS.values(),
        *other_schedule.DEVELOPMENT.values(),
    )
    assert len(new) == 384 and new.isdisjoint(used)
    for (mode, group), row in trial.items():
        assert int(row[0]) > 0
        if mode != "holdout":
            assert row[0] == original[mode, group][0]
        if mode not in ("holdout", "additional", "new"):
            label = "after-jump" if group == "shifted" else group
            assert row[:4] == earlier[mode, label][:4]
        if mode in other_schedule.BANKS and group != "shifted":
            assert int(row[0]) == len(other_schedule.BANKS[mode]) * (336 if group == "all" else 168)
        assert float(row[-1]) == pytest.approx(
            (float(row[6]) - float(row[3])) * int(row[0]), abs=0.0002
        )
    for group in ("all", "stable", "shifted"):
        for col in (0, -1):
            assert float(trial["pooled", group][col]) == sum(
                float(trial[k, group][col]) for k in ("validation", "fresh")
            )


def test_other_schedule_requires_every_probability_gain_and_more_stable_picks():
    import csv
    from pathlib import Path

    from research.league_blend import other_schedule, stability

    source = Path(other_schedule.__file__)
    with source.with_suffix(".csv").open(newline="") as f:
        data = {(r["sample"], r["group"]): r for r in csv.DictReader(f)}
    with source.with_name("v49-generic.csv").open(newline="") as f:
        snapshot = list(csv.DictReader(f))
    assert len(snapshot) == 16
    for row in snapshot:
        trial = data[row["history"], row["sport"]]
        assert row["games"] == trial["games"]
        for metric in ("half_brier", "log_loss", "correct"):
            assert row[metric] == f"{float(trial['trial_' + metric]):.7f}"
    for mode in ("restart", "continuous", "pooled", "additional", "new", "holdout"):
        history = mode in ("restart", "continuous")
        for label in ["all"] if history else ["all", "stable", "shifted"]:
            row = data[mode, label]
            delta = [
                float(row["trial_" + metric]) - float(row["v48_" + metric])
                for metric in ("half_brier", "log_loss")
            ]
            assert stability.passes(
                (*delta, float(row["net_picks"])), history=history, stable=label == "stable"
            )
    assert (data["restart", "all"]["net_picks"], data["continuous", "all"]["net_picks"]) == (
        "9",
        "0",
    )
    # The original development subgroup remains in the report even though
    # forecasts after a change there worsened on both probability scores.
    shifted = data["development", "shifted"]
    assert all(
        float(shifted["trial_" + metric]) > float(shifted["v48_" + metric])
        for metric in ("half_brier", "log_loss")
    )


@pytest.mark.parametrize("sport", ["handball", "other"])
def test_handball_quality_excludes_every_meeting_and_revalues_earlier_wins(sport):
    from research.league_blend.handball_quality import Baseline, Trial
    from statseye.any_sport import day_game

    def game(d, h, v, margin=1, **options):
        row = dict(home=h, away=v, home_score=25 + margin, away_score=25, season="S")
        return day_game(f"2013-09-{d:02}", row | options, d)

    old, new = (cls(sport=sport, promotion=True) for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day([game(1, "H", "X", 8), game(1, "V", "Y", 2)])
        model.learn_day([game(2, "X", "H", -7), game(2, "Y", "Z", -5)])
        model.learn_day([game(3, "H", "Z", 0)])
    assert old.components(game(4, "H", "V").contest) == new.components(game(4, "H", "V").contest)
    for model in (old, new):
        model.learn_day([game(4, "X", "Z", 4)])
    # X has +4 in one game excluding H. Y has a negative margin.
    credit = 2 * (4 / 5) / 7 if sport == "handball" else 0
    for h, v, sign in (("H", "V", 1), ("V", "H", -1)):
        c = game(5, h, v).contest
        q, a, p = old.components(c)
        quick, adaptive, updated = new.components(c)
        assert (quick, adaptive, updated.draw) == (q, a, p.draw)
        delta = np.log(updated.home / updated.away) - np.log(p.home / p.away)
        assert delta == pytest.approx(sign * 2 * credit / old._match(c).scale)
    for g in (game(5, "H", "V", neutral="1"), game(5, "H", "V", season="T"), game(5, "H", "U")):
        assert old.components(g.contest) == new.components(g.contest)


def test_handball_quality_withholds_the_entire_date_and_caps_large_credits():
    from research.league_blend.handball_quality import Baseline, Trial
    from research.league_blend.sports import paired_models

    def play(score):
        games = [
            dict(date=f"2013-09-{day:02}", home=h, away=v, home_score=x, away_score=25)
            for day, h, v, x in [
                (1, "H", "X", 26),
                (1, "V", "Y", 24),
                (2, "X", "Z", score),
                (2, "H", "V", 25),
                (3, "H", "V", 25),
            ]
        ]
        return paired_models(
            "handball", {2013: games}, 2013, True, Baseline, Trial, check_inputs=True
        )[0]

    first, second = play(50), play(20)
    np.testing.assert_array_equal(first[:2], second[:2])
    np.testing.assert_array_equal(second[:, 0], second[:, 1])
    odds = np.log(first[-1, :, 0] / first[-1, :, 2])
    assert odds[1] - odds[0] == pytest.approx(0.25)


def test_handball_quality_replay_raises_half_brier_every_season():
    import csv
    from pathlib import Path

    from research.league_blend import handball_confidence, handball_quality

    with Path(handball_quality.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.reader(f))
    handball_confidence.check_control(rows)
    assert all(float(row[6]) > float(row[3]) for row in rows[1:])
    assert [(r[1], int(r[9]), int(r[11])) for r in rows if r[0] == "all"] == [
        ("restart", -6, 812),
        ("continuous", 0, 812),
    ]


@pytest.mark.parametrize("games, discount", [(100, 1), (200, 1), (400, 0.25), (1000, 0.04)])
def test_other_history_tapers_the_discount_and_preserves_decisive_odds(games, discount):
    from research.league_blend.other_history import adjust
    from research.league_blend.sports import VERSIONS
    from statseye.adaptive import Chances
    from statseye.any_sport import day_game
    from statseye.league_blend import _Recent

    def result(day, margin, team="A"):
        row = dict(home=team, away="B", home_score=1 + margin, away_score=1)
        return day_game(f"2025-01-{day:02}", row, 0)

    model = VERSIONS["v49"][1](sport="other")
    game = result(3, 1).contest
    p = Chances(0.48, 0.20, 0.32)
    model.learn_day([result(1, 1)] * (4 * games // 5))
    assert adjust(model, game, p) == p
    model.learn_day([result(2, 0)] * (games // 5))
    assert adjust(model, result(3, 1, "New").contest, p) == p
    f = 400 / (400 + games)
    target = (0.30 - 0.05 * f) * (1 - 0.85 * 0.2**2)
    expected = p.draw + 0.25 * f * (target - p.draw)
    model._mix.recent["A"] = _Recent(game.at - 86400, game.season, 1.8)
    assert adjust(model, game, p).draw == pytest.approx(expected)
    model._mix.recent["B"] = _Recent(game.at - 86400, game.season, -2.4)
    revised = adjust(model, game, p)
    assert revised.draw == pytest.approx(expected - f * 0.15 * p.draw * 0.5 * discount)
    assert revised.home / revised.away == pytest.approx(1.5)
    for tie in (Chances(0.4, 0.2, 0.4), Chances(0.35, 0.35, 0.30)):
        assert adjust(model, game, tie) == tie


def test_other_history_reuses_v49_odds_preserves_all_favorites_and_checks_each_bank():
    import csv
    from pathlib import Path

    from research.league_blend import other_history, other_schedule, other_steps

    def rows(module):
        with Path(module.__file__).with_suffix(".csv").open(newline="") as f:
            return {(r[0], r[1]): r for r in list(csv.reader(f))[1:]}

    current = rows(other_history)
    previous = rows(other_steps)
    schedule = rows(other_schedule)
    assert {key for key in current if key[0] != "history_holdout"} == previous.keys()
    for key, row in current.items():
        assert row[5] == row[9] and row[12] == "0"
        if key in previous:
            assert row[2] == previous[key][2]
            assert row[6] == previous[key][6]
        if key[0] in ("restart", "continuous", "validation", "fresh", "pooled"):
            if key in schedule:
                assert row[3:6] == schedule[key][6:9]
        if key[1] in ("first-draw", "before-first-draw"):
            assert row[3:7] == row[7:11]
    for mode in ("restart", "continuous", "full", "opening", "pairs"):
        row = current[mode, "all"]
        assert all(float(row[i + 4]) < float(row[i]) for i in (3, 4, 6))
    source = Path(other_history.__file__).with_name("v50-generic.csv")
    with source.open(newline="") as stream:
        snapshot = list(csv.reader(stream))[1:]
    assert len(snapshot) == 16
    for mode, sport, games, *metrics in snapshot:
        row = current[mode, sport]
        assert row[2] == games
        assert [f"{float(x):.7f}" for x in row[7:10]] == metrics
    new = set(other_history.BANKS["history_holdout"])
    assert len(new) == 384
    assert new.isdisjoint(set().union(*other_steps.BANKS.values(), *other_schedule.BANKS.values()))
    for bank in (other_history.BANKS.keys() | {"pooled"}) - {"development"}:
        samples = ["all"] if bank in ("validation", "fresh") else ["all", "stable", "after-jump"]
        for sample in samples:
            row = current[bank, sample]
            assert float(row[7]) < float(row[3]) and float(row[8]) < float(row[4])


def test_hockey_parity_excludes_draws_from_odd_share_and_weights_only_the_last_season():
    from research.league_blend.hockey_parity import Baseline, Trial
    from statseye.any_sport import day_game

    def result(day, season, home, away, team="A"):
        row = dict(home=team, away="B", home_score=home, away_score=away, season=season)
        return day_game(f"1990-10-{day:02}", row, 0)

    model = Trial(sport="ice-hockey")
    model.learn_day([result(1, "first", 9, 2)])
    model.learn_day([result(2, "second", 2, 5)])
    model.learn_day([result(3, "second", 3, 3)])
    model.learn_day([result(4, "third", 4, 3)._replace(total=None)])
    model.learn_day([result(5, "third", 4, 2)])
    game = result(6, "third", 3, 1).contest
    q, a, p = Baseline.components(model, game)
    quick, adaptive, after = model.components(game)
    assert (quick, adaptive) == (q, a)
    assert after.home * p.away == pytest.approx(after.away * p.home)
    # 12.5 goals in two games, 1.5 wins and half an odd total. Both teams
    # played every game so pace relative to the league is exactly one.
    rate = 0.16 * np.sqrt(72 / 72.5)
    excess = (0.5 - 1.5 * 0.5 / (1 - rate)) / 201.5
    gap = (p.home - p.away) / (1 - p.draw)
    target = (rate - 0.75 * excess) * (1 - 0.30 * gap**2)
    assert after.draw == pytest.approx(0.9 * p.draw + 0.1 * target)
    debut = result(6, "third", 1, 2, "New").contest
    assert model.components(debut) == Baseline.components(model, debut)
    model.learn_day([result(6, "third", 3.5, 1.5)])
    for season in ("third", "fourth"):
        fixture = result(7, season, 1, 2).contest
        assert model.components(fixture) == Baseline.components(model, fixture)


def test_hockey_parity_misses_only_primary_restart_log_loss():
    import csv
    from pathlib import Path

    from research.league_blend import hockey_close, hockey_parity

    source = Path(hockey_parity.__file__)
    with source.with_suffix(".csv").open(newline="") as f:
        rows = list(csv.reader(f))
    hockey_close.check_control(rows)
    with source.with_name("hockey_parity_development.csv").open(newline="") as f:
        dev = list(csv.DictReader(f))
    assert len(rows) == 13 and len(dev) == 6
    for r in dev + [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]:
        assert r["base_correct"] == r["trial_correct"]
        assert r["net_picks"] == "0"
        for metric in ("half_brier", "log_loss", "draw_brier"):
            before, after = (float(r[f"{side}_{metric}"]) for side in ("base", "trial"))
            if r["sample"] in ("modern", "2005"):
                assert before == after and r["affected"] == "0"
            elif (r["sample"], r["history"], metric) == ("primary", "restart", "log_loss"):
                assert after > before
            else:
                assert after < before


def test_hockey_log_gain_bound_covers_intermediate_mixtures_and_unchanged_forecasts():
    from research.league_blend.hockey_split import log_gain_bound

    assert log_gain_bound(np.zeros(3)) == 0
    assert log_gain_bound(np.array([0.2, -0.1])) == 0
    for slope in (np.array([-0.9, 0.6]), np.array([-0.1, -0.5])):
        bound = log_gain_bound(slope)
        assert bound > 0
        for w in np.linspace(0, 1, 101):
            assert np.log1p(-w * slope).mean() <= bound


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_tour_shared_separates_losses_and_counts_the_whole_boundary_date(mode):
    from dataclasses import replace
    from datetime import date, timedelta

    from research.league_blend.tour_shared import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, a, win=1):
        row = dict(home=h, away=a, home_score=win, away_score=0, neutral="1")
        return day_game((date(2025, 1, 1) + timedelta(days=day)).isoformat(), row, 0)

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=mode) for cls in (Baseline, Trial))
        for model in (old, new):
            model.learn_day([match(0, "Y", "B")])
            model.learn_day([match(1, "X", "A"), match(1, "A", "X", int(mode == "never"))])
            model.learn_day([match(2, "B", "X"), match(2, "Y", "A")])
            model.learn_day([match(3, "B", "A")])
        fixture = match(61, "A", "B").contest
        for game in (replace(fixture, neutral=False), match(61, "A", "New").contest):
            assert old.components(game) == new.components(game)
        # Y stops being shared on day 61. X stays shared through day 61.
        for day, diff in [(60, 1 / 5 - 2 / 7 + 1 / 6), (61, 2 / 6 - 1 / 6), (62, 2 / 6)]:
            for h, a, sign in (("A", "B", 1), ("B", "A", -1)):
                game = match(day, h, a).contest
                q, adaptive, p = old.components(game)
                quick, other, revised = new.components(game)
                assert (q, adaptive, p.draw) == (quick, other, revised.draw)
                expected = 0.2 * sign * diff if sport == "tennis" else 0
                change = np.log(revised.home / revised.away) - np.log(p.home / p.away)
                assert change == pytest.approx(expected)


def test_tour_shared_excludes_current_date_and_caps_large_differences():
    from research.league_blend.tour_shared import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, h, a):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral="1")
        return day_game(f"2025-01-{day:02}", row, 0)

    model = Trial(sport="tennis")
    for day in range(1, 15):
        model.learn_day([match(day, "X", "A"), match(day, "B", "Y")])
    game = match(15, "A", "B").contest
    p = Baseline.components(model, game)[2]
    q = model.forecast(game)
    assert np.log(q.home / q.away) - np.log(p.home / p.away) == pytest.approx(0.15)
    model.learn_day([match(15, "X", "B")])
    assert "X" not in model.recent("B", game.at)
    assert "X" in model.recent("B", match(16, "A", "B").contest.at)


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
@pytest.mark.parametrize("sport", ["college-football", "american-football"])
def test_college_hosts_revisit_opponents_but_exclude_all_head_to_head_games(draws, sport):
    from research.league_blend.college_hosts import Baseline, Trial
    from statseye.any_sport import day_game

    def fixture(day, home, away, neutral=False, season="2020"):
        row = dict(
            home=home,
            away=away,
            home_score=20,
            away_score=17,
            neutral=str(int(neutral)),
            season=season,
        )
        return day_game(f"2020-10-{day:02}", row, 0)

    old = Baseline(sport=sport, draws=draws)
    new = Trial(sport=sport, draws=draws)

    def learn(*games):
        old.learn_day(list(games))
        new.learn_day(list(games))

    learn(fixture(1, "C", "A"), fixture(1, "B", "D", True))
    learn(fixture(2, "C", "A"), fixture(2, "D", "E", True))
    for n in range(4):
        day = n + 3
        for game in [
            fixture(day, "A", "B", True),
            fixture(day, "A", "New"),
            fixture(day, "A", "B", season="2021"),
        ]:
            assert old.components(game.contest) == new.components(game.contest)
        for home, away, sign in [("A", "B", 1), ("B", "A", -1)]:
            contest = fixture(day, home, away).contest
            q, a, b = old.components(contest)
            quick, adaptive, p = new.components(contest)
            assert (quick, adaptive, p.draw) == (q, a, b.draw)
            shift = sign * 0.25 * min(1, 2 * n / 4) if sport == "college-football" else 0
            assert np.log(p.home / p.away) - np.log(b.home / b.away) == pytest.approx(shift)
            assert p == new.forecast(contest)
        learn(fixture(day, "C", "E"), fixture(day, "F", "D"))


def test_college_hosts_compare_the_same_games_after_different_season_openings():
    from research.league_blend.college_hosts import history_effect

    restart = np.array([[[0.5, 0, 0.5], [0.55, 0, 0.45]], [[0.6, 0, 0.4], [0.55, 0, 0.45]]])
    continuous = np.array(
        [
            [[0.5, 0, 0.5], [0.5, 0, 0.5]],
            [[0.55, 0, 0.45], [121 / 202, 0, 81 / 202]],
            [[0.4, 0, 0.6], [0.4, 0, 0.6]],
            [[0.6, 0, 0.4], [0.55, 0, 0.45]],
        ]
    )

    def data(p, outcomes, seasons):
        shift = np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1).ravel()
        return p, np.array(outcomes), np.array(seasons), shift

    left = data(restart, [0, 2], [2020, 2021])
    right = data(continuous, [2, 0, 0, 2], [2020, 2020, 2021, 2021])
    effects = history_effect(left, right)
    assert effects[0, 0] == pytest.approx(2 * 0.05**2)
    np.testing.assert_array_equal(effects[1], 0)
    diff = scores(continuous[1::2], left[1]) - scores(restart, left[1])
    np.testing.assert_allclose(effects.sum(1), diff[:, 1, 0] - diff[:, 0, 0], atol=1e-15)
    right[1][1] = 2
    with pytest.raises(ValueError, match="differ across histories"):
        history_effect(left, right)
    right[1][1] = 0
    right[3][2] = 0.1
    with pytest.raises(ValueError, match="differ across histories"):
        history_effect(left, right)


def test_college_hosts_require_improvement_in_both_histories():
    import csv
    from pathlib import Path

    from research.league_blend import college_hosts, college_margins

    with Path(college_hosts.__file__).with_suffix(".csv").open() as stream:
        rows = list(csv.reader(stream))
    college_margins.check_control(rows)
    for history, net in [("restart", 5), ("continuous", -3)]:
        groups = {r[0]: r for r in rows if r[1] == history}
        total = groups["all"]
        assert int(total[9]) == net
        assert int(total[11]) == 1840
        assert float(total[7]) < float(total[4])
        for label in ("all", "2024", "2025", "2026", "raised", "lowered"):
            row = groups[label]
            assert (float(row[6]) < float(row[3])) == (history == "restart")
        for col in (9, 10, 11):
            for labels in (("2024", "2025", "2026"), ("raised", "lowered")):
                assert sum(int(groups[key][col]) for key in labels) == int(total[col])


def test_soccer_scoring_uses_complete_scores_and_only_one_previous_season():
    from research.league_blend.soccer_scoring import Scoring
    from statseye.any_sport import day_game

    def game(year, h, a, x, y):
        return day_game(f"{year}-05-01", dict(home=h, away=a, home_score=x, away_score=y), 0)

    history = Scoring()
    query = game(2020, "A", "B", 1, 0).contest
    assert history.rates(query) is None
    history.learn_day([game(2018, "A", "X", 0, 0)])
    assert history.rates(query) is None
    history.learn_day([game(2019, "A", "X", 3, 0), game(2019, "B", "Y", 1, 0)])
    assert history.rates(query) == pytest.approx((21.5 / 20.5, 1))
    history.learn_day([game(2020, "Z", "B", 1, 3), game(2020, "A", "X", 5, 0)._replace(total=None)])
    assert history.rates(query) == pytest.approx((21 / 20.5, (20 + 3.5 / 1.5) / 21.5))
    assert history.rates(game(2021, "A", "B", 1, 0).contest) == pytest.approx((1, 20.75 / 20.5))
    history.learn_day([game(2021, "A", "X", 2, 1)._replace(total=0)])
    assert history.rates(game(2022, "A", "B", 1, 0).contest) is None


@pytest.mark.parametrize("draw", [0.0, 0.01, 0.2, 0.33, 0.4])
@pytest.mark.parametrize("rates", [(0.1, 0.2), (1, 1), (1.5, 0.5), (5, 10)])
def test_soccer_scoring_weights_goals_by_win_probability_and_preserves_favorites(draw, rates):
    from research.league_blend.soccer_scoring import adjust
    from statseye.adaptive import Chances

    p = Chances(0.8 * (1 - draw), draw, 0.2 * (1 - draw))
    new = adjust(p, rates)
    assert new == pytest.approx(adjust(Chances(*p[::-1]), rates[::-1])[::-1])
    assert sum(new) == pytest.approx(1)
    assert new.home / new.away == pytest.approx(4)
    if draw >= 1 / 3:
        assert p == new
    else:
        cap = min(0.025, draw / 4)
        shift = 0.02 * (1 - 0.8 * rates[0] - 0.2 * rates[1])
        assert new.draw == pytest.approx(draw + np.clip(shift, -cap, min(cap, (1 / 3 - draw) / 2)))
    even = Chances((1 - draw) / 2, draw, (1 - draw) / 2)
    assert adjust(even, rates) == even
    assert adjust(p, None) == p


def test_soccer_scoring_ramp_slopes_match_small_changes_to_all_three_losses():
    from research.league_blend.draw_edge import draw_scores
    from research.league_blend.soccer_scoring import ramp_slopes

    pair = np.array(
        [
            [[0.6, 0.2, 0.2], [0.585, 0.22, 0.195]],
            [[0.3, 0.25, 0.45], [0.304, 0.24, 0.456]],
            [[0.45, 0.28, 0.27], [0.4375, 0.3, 0.2625]],
        ]
    )
    y = np.array([1, 0, 2])
    n = np.array([3, 29, 98])
    slopes = ramp_slopes(pair, y, n)
    for k in (1, 2, 25, 50, 98, 99):
        eps = 1e-5
        step = np.minimum(1, n / k)[:, None] * (pair[:, 1] - pair[:, 0])
        path = np.stack([pair[:, 0] + w * step for w in (-eps, eps)], axis=1)
        diff = np.diff(draw_scores(path, y), axis=1)[:, 0, [0, 1, 3]].mean(0)
        np.testing.assert_allclose(slopes[k - 1], diff / (2 * eps), atol=1e-10, rtol=0)


@pytest.mark.parametrize("reverse", [False, True])
def test_tour_entries_include_losses_and_draws_and_share_the_pre_date_counts(reverse):
    from research.league_blend.tour_entries import Trial
    from statseye.any_sport import DAY, day_game

    def game(day, h, a, score=1):
        row = dict(home=h, away=a, home_score=score, away_score=0, neutral="1")
        return day_game(f"2025-01-{day:02}", row, 0)

    model = Trial(sport="tennis", draws="allowed")
    model.learn_day([game(1, "B", "C")])
    busy = [game(5, "B", "A"), game(5, "A", "C", 0)]
    model.learn_day(busy[::-1] if reverse else busy)
    at = busy[0].contest.at
    assert model.rate("A", at) == 0
    assert model.rate("A", at + DAY) == 2 / 4
    assert model.rate("B", at + DAY) == -1 / 4
    assert model.rate("C", at + DAY) == -1 / 4
    assert model.count("A", at + 4 * DAY) == 2
    assert model.count("A", at + 5 * DAY) == 0
    assert model.rate("A", at + 365 * DAY) == 2 / 4
    assert model.rate("A", at + 366 * DAY) == 0
    assert model.rate("A", at + DAY) == 2 / 4


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
@pytest.mark.parametrize("study", ["tour_entries", "tour_exits", "tour_advancement"])
def test_run_length_trials_only_change_returning_neutral_tennis_odds(mode, study):
    from dataclasses import replace
    from importlib import import_module

    from statseye.any_sport import DAY, day_game

    module = import_module(f"research.league_blend.{study}")

    def game(day, h, a):
        row = dict(home=h, away=a, home_score=1, away_score=0, neutral="1")
        return day_game(f"2025-01-{day:02}", row, 0)

    for sport in ("tennis", "other"):
        old, new = (cls(sport=sport, draws=mode) for cls in (module.Baseline, module.Trial))
        for model in (old, new):
            model.learn_day([game(1, "C", "X"), game(1, "B", "Y")])
            model.learn_day([game(5, "C", "A")])
        c = game(6, "A", "B").contest
        for skip in (replace(c, neutral=False), game(6, "B", "New").contest):
            assert old.components(skip) == new.components(skip)
        for sign, f in [(1, c), (-1, game(6, "B", "A").contest)]:
            q, a, p = old.components(f)
            quick, adaptive, after = new.components(f)
            assert (quick, adaptive, after.draw) == (q, a, p.draw)
            z = np.log(p.home / p.away)
            weight = 0.15 * 20 / 21 if study == "tour_advancement" else 0.25
            shift = sign * weight / 3 if sport == "tennis" else 0
            if study == "tour_exits":
                shift = np.clip(shift * 40 / 41, -abs(z) / 2, abs(z) / 2)
                assert np.argmax(after) == np.argmax(p)
            assert np.log(after.home / after.away) == pytest.approx(z + shift)
        if sport == "tennis":
            window = 60 if study == "tour_advancement" else 365
            assert new.rate("A", c.at + (window - 1) * DAY) == 1 / 3
            assert new.rate("A", c.at + window * DAY) == 0
            assert new.rate("C", c.at) == (-1 / 4 if study == "tour_entries" else 0)


def test_tour_exits_skip_draws_and_keep_the_favorite_on_close_matches():
    from research.league_blend.tour_exits import Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import DAY, day_game

    model = Trial(sport="tennis", draws="allowed")
    row = dict(home="A", away="B", home_score=1, away_score=1, neutral="1")
    g = day_game("2025-01-01", row, 0)
    model.learn_day([g])
    assert not model.credits
    assert model.count("B", g.contest.at + DAY) == 1
    for p in (Chances(0.4, 0.2, 0.4), Chances(0.4, 0.35, 0.25)):
        assert model.adjust(p, -1, 2) == p
    for p in (Chances(0.401, 0.2, 0.399), Chances(0.7, 0.2, 0.1)):
        new = model.adjust(p, -1, 2)
        assert new.home > new.away
        assert new.draw == p.draw
        z = np.log(p.home / p.away)
        assert np.log(new.home / new.away) == pytest.approx(z - min(0.15, z / 2))


@pytest.mark.parametrize("sport,weekday", [("australian-football", 5), ("american-football", 1)])
def test_weekday_trial_credits_wins_on_the_designated_utc_day_only(sport, weekday):
    from research.league_blend.football_weekday import Baseline, Current, Trial, recent
    from statseye.any_sport import day_game

    def game(d, h, a, score=7, season="2021"):
        row = dict(home=h, away=a, home_score=score, away_score=4, neutral="1", season=season)
        return day_game(f"2021-03-{d:02}", row, 0)

    old, trial, new = (cls(sport=sport) for cls in (Baseline, Trial, Current))
    for batch in (
        [game(weekday, "A", "C"), game(weekday, "D", "B")],
        [game(weekday + 1, "B", "C")],
    ):
        for model in (old, trial, new):
            model.learn_day(batch)
    for fixture in (game(9, "A", "New"), game(9, "A", "B", season="2022")):
        assert trial.components(fixture.contest) == old.components(fixture.contest)
    c = game(9, "A", "B").contest
    before = old.components(c)
    after = trial.components(c)
    assert before[:2] == after[:2] and before[2].draw == after[2].draw
    assert before[2].home < after[2].home
    expected = after if sport == "american-football" else before
    assert new.forecast(c) == pytest.approx(expected[2])
    assert recent([[True, False], [False], [True]]) == 1.5


def test_v52_keeps_favorites_and_separates_the_playoff_diagnostic_from_selection():
    import csv
    from pathlib import Path

    def read(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    for old, new in zip(read("v51"), read("v52"), strict=True):
        if old["sport"] != "american-football":
            assert old == new
        else:
            assert all(old[k] == new[k] for k in ("sport", "history", "games", "correct"))
            assert all(float(new[m]) < float(old[m]) for m in ("half_brier", "log_loss"))
    affected = {*archive.RELEASE, "restart american-football", "continuous american-football"}
    for old, new in zip(read("archive-v44"), read("archive-v52"), strict=True):
        if old["model"] != "Blend" or old["sample"] not in affected:
            assert old == new
            continue
        assert all(old[k] == new[k] for k in ("sample", "model", "games", "correct"))
        for metric in ("half_brier", "log_loss"):
            delta = float(new[metric]) - float(old[metric])
            assert delta > 0 if old["sample"] in ("2-19", "swing") else delta < 0
    for study, counts in (
        ("nfl_weekday", [520, 511, 520]),
        ("nfl_weekday_postseason", [28, 28, 28]),
        ("afl_weekday", [386, 386]),
    ):
        rows = read(study)
        totals = [r for r in rows if r["sample"] == "all"]
        assert [int(r["affected"]) for r in totals] == counts
        for r in totals:
            if study.startswith("nfl"):
                assert r["base_correct"] == r["trial_correct"]
            for metric in ("half_brier", "log_loss"):
                delta = float(r["trial_" + metric]) - float(r["base_" + metric])
                assert delta > 0 if study.endswith("postseason") else delta < 0
        if study == "afl_weekday":
            assert [(r["net_picks"], r["changed_picks"]) for r in totals] == [
                ("2", "8"),
                ("-2", "6"),
            ]


@pytest.mark.parametrize("factor", [0.01, 1, 100])
def test_hockey_conceded_recomputes_distance_from_the_league_mean(factor):
    from research.league_blend.hockey_conceded import Baseline, Trial
    from statseye.any_sport import day_game

    def game(d, h, v, x=4, y=2, **options):
        row = dict(home=h, away=v, home_score=x * factor, away_score=y * factor, season="S")
        return day_game(f"1992-11-{d:02}", row | options, d)

    old, trial = (cls(sport="ice-hockey") for cls in (Baseline, Trial))
    for model in (old, trial):
        model.learn_day([game(1, "C", "A", 7, 3), game(1, "B", "D", 4, 2)])
        model.learn_day([game(2, "A", "E", 3, 3), game(2, "X", "Y", 1, 1)])
        model.learn_day(
            [game(3, "A", "C")._replace(total=None), game(3, "B", "F")._replace(total=factor)]
        )

    goals = np.array([7, 3, 4, 2, 3, 3, 1, 1])
    residual = (goals - goals.mean()) ** 2 / goals.var() - 1
    shift = 0.075 * (residual[3] / 41 - (residual[0] + residual[5]) / 42)
    for h, v, delta in (("A", "B", shift), ("B", "A", -shift)):
        c = game(4, h, v).contest
        q, a, p = old.components(c)
        quick, adaptive, new = trial.components(c)
        assert (quick, adaptive, new.draw) == (q, a, p.draw)
        assert np.log(new.home / new.away) == pytest.approx(np.log(p.home / p.away) + delta)
        assert trial.forecast(c) == new
    for options in (dict(neutral="1"), dict(season="T"), dict()):
        c = game(4, "A", "B" if options else "F", **options).contest
        assert old.components(c) == trial.components(c)


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_hockey_share_combines_prior_goal_difference_and_total_only_in_auto_mode(mode):
    from research.league_blend.hockey_share import Baseline, Trial

    old, new = (cls(sport="ice-hockey", draws=mode) for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day([_venue_game(1, "A", "X", 6, 2), _venue_game(1, "Y", "B", 3, 1)])
        model.learn_day([_venue_game(2, "A", "Z")._replace(total=None)])
    # League average 6, A's imbalance +4/68, B's imbalance -2/64.
    delta = (2 / 64) ** 2 - (4 / 68) ** 2 + 0.2 * np.log(64 / 68)
    for h, a, shift in (("A", "B", delta), ("B", "A", -delta)):
        c = _venue_game(3, h, a).contest
        q, b, p = old.components(c)
        quick, adaptive, trial = new.components(c)
        assert (q, b, p.draw) == (quick, adaptive, trial.draw)
        if mode == "auto":
            assert np.log(trial.home / trial.away) == pytest.approx(np.log(p.home / p.away) + shift)
        else:
            assert p == trial
    for options in (dict(neutral="1"), dict(season="T"), dict()):
        c = _venue_game(3, "A", "B" if options else "Z", **options).contest
        assert new.components(c) == old.components(c)


@pytest.mark.parametrize("study", ["hockey_conceded", "hockey_share", "hockey_confidence"])
def test_hockey_annual_scores_reconcile_to_benchmark_and_diagnostics(study):
    import csv
    from pathlib import Path

    from research.league_blend.hockey import BLOCKS

    def read(suffix):
        with Path(archive.__file__).with_name(study + suffix + ".csv").open() as f:
            return list(csv.reader(f))[1:]

    annual = read("_annual")
    totals = read("")
    for mode in ("restart", "continuous"):
        seasons = [r for r in annual if r[1] == mode]
        assert len(seasons) == len({r[0] for r in seasons}) == 61
        for key, (_, first, last) in BLOCKS.items():
            years = [r for r in seasons if first <= int(r[0]) <= last]
            assert len(years) == last - first + 1
            total = next(r for r in totals if r[:2] == [key, mode])
            assert sum(int(r[2]) for r in years) == int(total[2])
            assert sum(int(r[9]) for r in years) == int(total[9])
            for i in range(3, 9):
                mean = sum(int(r[2]) * float(r[i]) for r in years) / int(total[2])
                assert mean == pytest.approx(float(total[i]), abs=1e-9)

        transfer = [r for r in seasons if 1970 <= int(r[0]) <= 1979 or 1999 <= int(r[0]) <= 2003]
        log_changes = {r[0]: int(r[2]) * (float(r[7]) - float(r[4])) for r in transfer}
        pooled = sum(log_changes.values())
        assert pooled < 0
        reversals = {k for k, d in log_changes.items() if pooled - d >= 0}
        if study in ("hockey_conceded", "hockey_confidence"):
            assert not reversals
        elif mode == "restart":
            assert reversals == {"1974", "1999", "2000", "2003"}
        else:
            assert reversals == {"1999"}


@pytest.mark.parametrize("sport", ["ice-hockey", "handball"])
def test_hockey_score_trials_skip_zero_scoring_and_withhold_the_entire_date(sport):
    from research.league_blend import hockey_conceded, hockey_confidence, hockey_share
    from research.league_blend.sports import paired_models

    def forecast(study, goals):
        seasons = {
            1991: [
                dict(date="1991-10-01", home=t, away="X", home_score=1, away_score=0, season="A")
                for t in ("A", "B")
            ],
            1992: [
                dict(date=f"1992-10-{d:02}", home=h, away=v, home_score=x, away_score=y, season="B")
                for d, h, v, x, y in [
                    (1, "A", "C", 0, 0),
                    (1, "D", "B", 0, 0),
                    (2, "C", "A", goals, 1),
                    (2, "A", "B", 2, 0),
                    (3, "A", "B", 2, 0),
                ]
            ],
        }
        return paired_models(
            sport, seasons, 1992, False, study.Baseline, study.Trial, check_inputs=True
        )[0]

    for study in (hockey_conceded, hockey_share, hockey_confidence):
        low, high = (forecast(study, x) for x in (1, 8))
        np.testing.assert_array_equal(low[:4], high[:4])
        np.testing.assert_array_equal(high[:4, 0], high[:4, 1])
        if sport == "ice-hockey":
            assert high[4, 1, 0] < high[4, 0, 0]
        else:
            np.testing.assert_array_equal(high[:, 0], high[:, 1])


def test_hockey_confidence_preserves_every_favorite_and_meets_both_loss_targets():
    import csv
    from pathlib import Path

    def rows(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    for table, labels in (
        ("hockey_confidence", {"primary", "transfer"}),
        ("hockey_confidence_development", {"1950", "1980", "2005"}),
    ):
        results = rows(table)
        assert {(r["sample"], r["history"]) for r in results if r["sample"] in labels} == {
            (k, h) for k in labels for h in ("restart", "continuous")
        }
        for r in results:
            assert r["changed_picks"] == r["net_picks"] == "0"
            assert r["trial_correct"] == r["base_correct"]
            if r["sample"] in labels:
                for k in ("half_brier", "log_loss"):
                    assert float(r["trial_" + k]) < float(r["base_" + k])


@pytest.mark.parametrize("sport", ["college-football", "american-football"])
@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_college_gaps_revisit_each_meeting_with_its_own_absolute_margin(sport, draws):
    from research.league_blend.college_gaps import Baseline, Verified
    from statseye.any_sport import day_game

    def game(day, h, a, margin=7, neutral=False, season="2020"):
        row = dict(
            home=h,
            away=a,
            home_score=21 + margin,
            away_score=21,
            neutral=str(int(neutral)),
            season=season,
        )
        return day_game(f"2020-10-{day:02}", row, 0)

    old, trial = (model(sport=sport, draws=draws) for model in (Baseline, Verified))

    def learn(*games):
        for model in (old, trial):
            model.learn_day(list(games))

    def verify(fixture, shift):
        c = fixture.contest
        q, a, p = old.components(c)
        quick, adaptive, new = trial.components(c)
        assert (q, a, p.draw) == (quick, adaptive, new.draw)
        if sport != "college-football" or draws != "auto" or not shift:
            assert p == new
        else:
            assert np.log(new.home / new.away) - np.log(p.home / p.away) == pytest.approx(shift)
        assert trial.forecast(c) == new

    learn(game(1, "C", "A", 14), game(1, "B", "D"))
    learn(game(2, "A", "C", 7, True))
    learn(game(3, "A", "E", -7))
    scale = old._adaptive._scale
    shift = -0.05 * ((1 + 14 / scale) + 3 * (1 + 7 / scale)) / 5
    verify(game(4, "A", "B"), shift)
    verify(game(4, "B", "A"), -shift)
    verify(game(4, "A", "B", neutral=True), 0)
    verify(game(4, "A", "X"), 0)
    verify(game(4, "A", "B", season="2021"), 0)
    learn(game(4, "C", "D"), game(4, "E", "F"))
    verify(game(5, "A", "B"), -0.05 * (1 + 7 / old._adaptive._scale) / 5)
    learn(game(5, "E", "D"))
    verify(game(6, "A", "B"), 0)
    for day in range(6, 13):
        learn(game(day, "A", str(day)))
    verify(game(13, "A", "B"), -0.25)


def test_college_gaps_improve_both_losses_and_winner_picks_in_both_histories():
    import csv
    from pathlib import Path

    from research.league_blend import college_gaps, college_margins

    with Path(college_gaps.__file__).with_suffix(".csv").open() as stream:
        rows = list(csv.reader(stream))
    college_margins.check_control(rows)
    for history, net, changed in [("restart", 6, 20), ("continuous", 4, 28)]:
        groups = {r[0]: r for r in rows if r[1] == history}
        assert list(map(int, groups["all"][9:])) == [net, changed, 1989]
        for key in ("all", "raised", "lowered"):
            row = groups[key]
            assert float(row[6]) < float(row[3])
            assert float(row[7]) < float(row[4])
            assert int(row[9]) > 0
        for col in (9, 10, 11):
            for keys in (("2024", "2025", "2026"), ("raised", "lowered")):
                assert sum(int(groups[k][col]) for k in keys) == int(groups["all"][col])


def test_college_switch_diagnostic_excludes_unchanged_favorites_and_double_misses():
    from research.league_blend.college_gaps import pick_changes

    home, away = [0.6, 0.1, 0.3], [0.3, 0.1, 0.6]
    p = np.array([[home, away]] * 6 + [[home, home]])
    y = np.array([2, 2, 2, 2, 0, 1, 0])
    assert pick_changes(p, y) == (4, 1, 1, 12 / 32)
    assert pick_changes(p[:, ::-1], y) == (1, 4, 1, 12 / 32)
    assert pick_changes(p[5:], y[5:]) == (0, 0, 1, 1.0)
    assert pick_changes(p[6:], y[6:]) == (0, 0, 0, 1.0)
    p[1, 1] = [0.45, 0.1, 0.45]
    with pytest.raises(ValueError, match="unique favorites"):
        pick_changes(p, y)


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_soccer_dates_use_the_whole_previous_date_within_each_season(mode):
    from dataclasses import replace

    from research.league_blend.soccer_dates import Baseline, Trial
    from statseye.any_sport import day_game

    def match(day, home, away, index=0, season="first", neutral=False):
        row = dict(
            home=home,
            away=away,
            home_score=2,
            away_score=1,
            season=season,
            neutral=str(int(neutral)),
        )
        return day_game(f"2024-04-0{day}", row, index)

    # Two appearances for A on a four-match date, plus an unrelated season.
    quiet = [
        match(1, "A", "C", neutral=True),
        match(1, "D", "A", 1),
        match(1, "E", "F", 2),
        match(1, "G", "H", 3),
        match(1, "I", "J", 4, "other"),
    ]
    busy = [match(2, team, "Z" + str(i), i) for i, team in enumerate("ABCDE")]
    for sport in ("soccer", "handball"):
        old, new = (model(sport=sport, draws=mode) for model in (Baseline, Trial))
        for model in (old, new):
            model.learn_day(quiet)
        before = match(2, "A", "B").contest
        assert new.offset(before) == 0
        assert new.components(before) == old.components(before)
        for model in (old, new):
            model.learn_day(busy)
        game = match(3, "A", "B").contest
        for fixture in (
            replace(game, season="next"),
            replace(game, neutral=True),
            match(3, "A", "New").contest,
        ):
            assert old.components(fixture) == new.components(fixture)
        p = new.components(game)
        q, a, b = old.components(game)
        assert (p[0], p[1], p[2].draw) == (q, a, b.draw)
        shift = 0.15 * 1 / 5 * 2 / 3 if sport == "soccer" else 0
        assert new.offset(game) == pytest.approx(shift)
        assert np.log(p[2].home / p[2].away) - np.log(b.home / b.away) == pytest.approx(shift)
        assert new.components(game) == p
        assert new.offset(match(3, "B", "A").contest) == pytest.approx(-shift)


def test_soccer_dates_clip_in_both_directions_and_ignore_equal_shares():
    from research.league_blend.soccer_dates import Trial
    from statseye.any_sport import day_game

    def match(day, h, a, i=0):
        return day_game(f"2024-04-{day:02}", dict(home=h, away=a, home_score=1, away_score=0), i)

    model = Trial(sport="soccer")
    for day in range(1, 19, 2):
        model.learn_day([match(day, "A", "C")])
        model.learn_day([match(day + 1, h, "Z" + str(i), i) for i, h in enumerate("BDEFG")])
    assert model.offset(match(19, "A", "B").contest) == 0.10
    assert model.offset(match(19, "B", "A").contest) == -0.10
    assert model.offset(match(19, "A", "C").contest) == 0


def test_soccer_short_slopes_weight_each_match_equally_only_in_continuous_seasons():
    from research.league_blend.soccer_venue import short_slopes

    def record(restart, prior, slopes):
        details = "transfer", restart, "test", None, np.array(prior), None
        return details, None, None, np.asarray(slopes)

    rows = [
        record(True, [10], [[100, 100, 100]]),
        record(False, [1, 2, 99, 100], [[10] * 3, [0, 1, 2], [1, 2, 3], [10] * 3]),
        record(False, [20], [[2, 3, 4]]),
    ]
    count, slopes = short_slopes(rows)
    assert count == 3
    np.testing.assert_array_equal(slopes, [1, 2, 3])
    with pytest.raises(ValueError, match="Missing short"):
        short_slopes([record(False, [100], [[0] * 3])])


def test_soccer_dates_replay_controls_and_require_each_comparison():
    import csv
    from pathlib import Path

    def read(study):
        with Path(archive.__file__).with_name(study + ".csv").open() as stream:
            return {(r["group"], r["division"], r["history"]): r for r in csv.DictReader(stream)}

    controls = read("soccer_follow")
    trial = read("soccer_dates")
    assert len(trial) == 58 and controls.keys() == trial.keys()
    for key, row in trial.items():
        for field in ("games", "base_half_brier", "base_log_loss", "base_correct", "draw_brier"):
            assert row[field] == controls[key][field]
    for mode, net in (("restart", -5), ("continuous", -13)):
        pooled = trial["pooled", "all", mode]
        assert int(pooled["net_picks"]) == net
        for field in ("games", "changed_picks", "net_picks"):
            for groups in (
                (("primary", "all"), ("transfer", "all")),
                (("earlier", "2-99"), ("earlier", "100+")),
            ):
                assert sum(int(trial[key, name, mode][field]) for key, name in groups) == int(
                    pooled[field]
                )
        for group, name in (
            ("primary", "all"),
            ("transfer", "all"),
            ("earlier", "2-99"),
            ("pooled", "all"),
        ):
            row = trial[group, name, mode]
            for metric in ("half_brier", "log_loss"):
                assert (float(row["trial_" + metric]) < float(row["base_" + metric])) == (
                    mode == "restart" or group in {"transfer", "pooled"}
                )


@pytest.mark.parametrize("draws", ["auto", "allowed", "never"])
def test_one_run_frequency_counts_both_sides_of_doubleheaders_and_ignores_neutral_games(draws):
    from dataclasses import replace

    from research.league_blend.baseball_one_run import Baseline, Trial
    from statseye.any_sport import day_game

    def game(day, home, away, margin, index=0, neutral=False):
        row = dict(
            home=home, away=away, home_score=4 + margin, away_score=4, neutral=str(int(neutral))
        )
        return day_game(f"2024-05-0{day}", row, index)

    first = [game(1, "H", "A", 1), game(1, "H", "A", -1, 1), game(1, "A", "C", 2, 2)]
    second = [game(2, "B", "H", 3), game(2, "A", "B", 1, 1, True)]
    for sport in ("baseball", "basketball"):
        old, new = (model(sport=sport, draws=draws) for model in (Baseline, Trial))
        for model in (old, new):
            model.learn_day(first)
        fixture = game(2, "H", "A", 1).contest
        first_shift = 0.20 * (2 * 1.4 / 22 + 0.3 / 21)
        assert new.raw_shift(fixture) == pytest.approx(first_shift if sport == "baseball" else 0)
        for model in (old, new):
            model.learn_day(second)
        fixture = game(3, "H", "A", 2).contest
        for game_to_skip in (
            replace(fixture, season="2025"),
            replace(fixture, neutral=True),
            game(3, "H", "D", 1).contest,
        ):
            assert old.components(game_to_skip) == new.components(game_to_skip)
        q, a, p = old.components(fixture)
        quick, adaptive, after = new.components(fixture)
        assert (q, a, p.draw) == (quick, adaptive, after.draw)
        shift = 0.40 * (1.4 / 22 + 0.3 / 21) if sport == "baseball" else 0
        assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(shift)
        assert new.forecast(fixture) == after


def test_one_run_shift_caps_large_contrasts_in_either_direction():
    from dataclasses import replace

    from research.league_blend.baseball_one_run import Baseline, Trial
    from statseye.any_sport import day_game

    row = dict(home="H", away="A", home_score=3, away_score=2)
    games = [day_game("2024-05-01", row, i) for i in range(20)]
    game = day_game("2024-05-02", row, 0).contest
    old, new = Baseline(sport="baseball"), Trial(sport="baseball")
    for model in (old, new):
        model.learn_day(games)
    for sign, c in ((1, game), (-1, replace(game, home=game.away, away=game.home))):
        assert new.raw_shift(c) == pytest.approx(sign * 0.14)
        p, after = old.forecast(c), new.forecast(c)
        assert after.draw == p.draw
        assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(
            sign * 0.1
        )


def test_baseball_one_run_improves_development_but_misses_all_six_evaluation_checks():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_one_run, baseball_runs

    source = Path(baseball_one_run.__file__)
    for dev in (True, False):
        filename = (
            source.with_name("baseball_one_run_development.csv")
            if dev
            else source.with_suffix(".csv")
        )
        with filename.open(newline="") as stream:
            rows = list(csv.reader(stream))
        if not dev:
            baseball_runs.check_control(rows)
        for mode, net, post in (
            (("restart", 32, 6), ("continuous", 47, 20))
            if dev
            else (("restart", 17, -12), ("continuous", 13, -9))
        ):
            lookup = {r[0]: dict(zip(rows[0], r, strict=True)) for r in rows[1:] if r[1] == mode}
            swings = lookup["pooled-swing"]
            for field in ("games", "changed_picks", "net_picks", "affected"):
                assert int(swings[field]) == sum(
                    int(lookup[key + "-swing"][field]) for key in ("recent", "transfer")
                )
            assert int(swings["net_picks"]) == post
            assert (
                sum(int(lookup[key + "-all"]["net_picks"]) for key in ("recent", "transfer")) == net
            )
            for name in ("recent-all", "transfer-all", "pooled-swing"):
                record = lookup[name]
                for field in ("half_brier", "log_loss"):
                    assert (float(record["trial_" + field]) < float(record["base_" + field])) == dev
                if not dev and name != "transfer-all":
                    assert float(record["raw_log_lower_bound"]) > 0


def test_baseball_one_run_cannot_get_seven_and_a_half_percent_in_a_passing_average():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_bounds

    def read(name):
        with Path(baseball_bounds.__file__).with_name(name + ".csv").open(newline="") as f:
            return list(csv.reader(f))

    old, extra = read("baseball_bounds"), read("baseball_bounds_additions")
    assert extra[0] == old[0] and len(extra) == 13
    rows = old + extra[1:]
    bounds = baseball_bounds.verify(rows, extended=True)
    assert len(bounds) == 16
    for metric in ("probability_brier", "log_odds_brier_bound"):
        best = min(v for (name, m), v in bounds.items() if m == metric)
        worst = bounds["baseball_one_run", metric]
        assert 0.075 * worst + 0.925 * best > 0
    for name, history, sample, field, value, message in (
        (
            "baseball_hosts",
            "continuous",
            "transfer-all",
            "probability_brier",
            0,
            "without the road",
        ),
        ("baseball_one_run", "restart", "recent-all", "log_odds_brier_bound", 0, "one-run weight"),
    ):
        bad = [r.copy() for r in rows]
        target = next(r for r in bad if r[:3] == [name, history, sample])
        target[bad[0].index(field)] = str(value)
        with pytest.raises(ValueError, match=message):
            baseball_bounds.verify(bad, extended=True)


def test_tour_advancement_credits_each_meeting_only_after_a_different_winning_date():
    from research.league_blend.tour_advancement import Trial
    from statseye.any_sport import DAY, day_game

    def game(date, h, a, margin=1):
        row = dict(home=h, away=a, home_score=margin, away_score=0, neutral="1")
        return day_game(date, row, 0)

    model = Trial(sport="tennis", draws="allowed")
    games = [game("2025-12-28", "B", name) for name in ("A", "C")]
    t = games[0].contest.at
    model.learn_day(games)
    assert model.rate("A", t + DAY) == 0
    model.learn_day([game("2026-01-01", "A", "B", 0)])
    assert model.rate("A", t + 5 * DAY) == 1 / 4
    model.learn_day([game("2026-01-05", "B", "D")])
    assert model.rate("A", t + 8 * DAY) == 1 / 4
    assert model.rate("A", t + 9 * DAY) == 2 / 4
    model.learn_day([game("2026-01-06", "B", "E")])
    assert model.rate("A", t + 10 * DAY) == 2 / 4
    model.learn_day([game("2026-01-11", "F", "B")])
    assert model.rate("F", t + 15 * DAY) == 0
    assert model.rate("A", t + 61 * DAY) == 1 / 3


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
@pytest.mark.parametrize("sport", ["australian-football", "american-football"])
def test_afl_venue_balances_roles_with_pre_date_quick_and_current_scale(sport, draws):
    from research.league_blend.afl_venue import Baseline, Trial
    from statseye.any_sport import day_game

    def game(date, h, v, margin=5, neutral=False):
        row = dict(home=h, away=v, home_score=30 + margin, away_score=30, neutral=str(int(neutral)))
        return day_game(date, row, 0)

    old, new = (cls(sport=sport, draws=draws) for cls in (Baseline, Trial))
    first = [game("2020-07-01", "A", "C", 10), game("2020-07-01", "B", "D", -3)]
    second = [game("2020-07-02", "E", "A", 2), game("2020-07-02", "A", "F", 8)]
    for model in (old, new):
        model.learn_day(first)
    q1, q2 = (old.components(g.contest)[0] for g in second)
    for model in (old, new):
        model.learn_day(second[::-1])
        model.learn_day([game("2020-07-03", "B", "A", -12, True)])
    for skip in (game("2021-01-01", "A", "New"), game("2021-01-01", "A", "B", neutral=True)):
        assert old.components(skip.contest) == new.components(skip.contest)
    c = game("2021-01-01", "B", "A").contest
    if draws != "auto" or sport != "australian-football":
        assert new.venues is None and old.components(c) == new.components(c)
        return
    scale = new._adaptive._scale
    home = (18 / scale - 0.5 * np.log(q2.home / q2.away)) / 2
    away = 2 / scale - 0.5 * np.log(q1.home / q1.away)
    effect = (home + away) / 2 * 8 / (180 + 8)
    assert new.effect("B", scale) == 0
    assert new.effect("A", scale) == pytest.approx(effect)
    for fixture in (c, game("2021-01-01", "A", "B").contest):
        q, a, p = old.components(fixture)
        quick, adaptive, trial = new.components(fixture)
        assert (q, a, p.draw) == (quick, adaptive, trial.draw)
        assert np.log(trial.home / trial.away) == pytest.approx(
            np.log(p.home / p.away) + 0.4 * effect
        )


def test_afl_venue_history_holds_games_and_underlying_forecasts_fixed():
    import csv
    from pathlib import Path

    from research.league_blend import afl_venue_history

    with Path(afl_venue_history.__file__).with_suffix(".csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert [int(r["net_picks"]) for r in rows] == [-2, 4, -3, 5, 0, 5]
    assert [int(r["games"]) for r in rows] == [1345] * 4 + [14, 1359]
    for short, long in ((rows[0], rows[1]), (rows[2], rows[3])):
        for key in ("half_brier", "log_loss"):
            assert short["base_" + key] == long["base_" + key]
            assert (
                float(long["trial_" + key])
                < float(short["base_" + key])
                < float(short["trial_" + key])
            )


@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_basketball_margin_size_balances_venues_and_ignores_sign_and_neutral_margins(draws):
    from research.league_blend.basketball_margin_size import Baseline, Trial

    old, new = (cls(sport="basketball", draws=draws) for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day([_venue_game(1, "H", "V", 60), _venue_game(1, "H", "B", 30)])
        model.learn_day([_venue_game(2, "C", "H", 54), _venue_game(2, "V", "F", 51)])
        model.learn_day([_venue_game(3, "H", "V", 120, neutral="1")])
    scale = old._adaptive._scale
    # Two home games (10 and 20 points) and one away game (4 points).
    assert new.estimate("H", scale) == pytest.approx((9.5 / scale - 0.8) * 8 / 188)
    assert new.estimate("V", scale) == pytest.approx((5.5 / scale - 0.8) * 2 / 62)
    assert new.estimate("B", scale) == 0
    for c in (
        _venue_game(4, "H", "V", neutral="1"),
        _venue_game(4, "H", "V", season="new"),
        _venue_game(4, "H", "New"),
    ):
        assert new.components(c.contest) == old.components(c.contest)
    game = _venue_game(4, "H", "V")
    q, a, p = old.components(game.contest)
    quick, adaptive, trial = new.components(game.contest)
    assert (quick, adaptive, trial.draw) == (q, a, p.draw)
    for model in (old, new):
        model.learn_day([game])
    assert old._form.totals == new._form.totals
    assert old._gaps.totals == new._gaps.totals


@pytest.mark.parametrize("direction", [-1, 1])
def test_basketball_margin_size_only_opposes_two_strict_preferences(monkeypatch, direction):
    from research.league_blend.basketball_margin_size import Baseline, Trial
    from statseye.adaptive import Chances

    model = Trial(sport="basketball")
    other = Trial(sport="baseball")
    for m in (model, other):
        m.learn_day([_venue_game(1, "H", "V"), _venue_game(1, "X", "Y")])
    c = _venue_game(2, "H", "V").contest
    tie = Chances(0.45, 0.10, 0.45)
    preferred = Chances(0.45 - direction * 0.1, 0.10, 0.45 + direction * 0.1)
    for amount in (0.05, 0.25):
        monkeypatch.setattr(model, "estimate", lambda team, scale, x=amount: direction * x)
        for q, a in [
            (tie, preferred),
            (preferred, tie),
            (preferred, Chances(*preferred[::-1])),
            (preferred, preferred),
        ]:
            monkeypatch.setattr(Baseline, "components", lambda self, game, q=q, a=a: (q, a, tie))
            assert other.forecast(c) == tie
            after = model.forecast(c)
            if q == a == preferred:
                assert after.draw == tie.draw
                assert np.log(after.home / after.away) == pytest.approx(
                    direction * min(0.15, 1.2 * amount)
                )
            else:
                assert after == tie


def test_basketball_margin_pick_audit_partitions_loss_changes_and_checks_transfer():
    import csv
    from pathlib import Path

    from research.league_blend import basketball_margin_picks

    folder = Path(basketball_margin_picks.__file__).parent

    def read(name):
        with (folder / f"basketball_{name}.csv").open() as f:
            return {(r["sample"], r["history"]): r for r in csv.DictReader(f)}

    scores_by_game = read("margin_size")
    audit = read("margin_picks")
    assert audit.keys() == {k for k in scores_by_game if not k[0].endswith("-swing")}
    for key, row in audit.items():
        for field, value in scores_by_game[key].items():
            if field != "affected":
                assert row[field] == value
        correct = int(row["new_correct_changed"])
        old = int(row["old_correct_changed"])
        assert correct + old == int(row["changed_picks"])
        assert correct - old == int(row["net_picks"])
        for metric, label in [("half_brier", "brier"), ("log_loss", "log")]:
            delta = float(row["trial_" + metric]) - float(row["base_" + metric])
            parts = sum(float(row[f"{k}_{label}_contribution"]) for k in ("changed", "same"))
            assert abs(delta - parts) <= 2.1e-9
    transfer = audit["transfer", "restart"]
    assert float(transfer["brier_slope"]) > 0
    assert (
        float(transfer["same_brier_contribution"])
        > float(transfer["changed_brier_contribution"])
        > 0
    )
    assert float(transfer["same_log_contribution"]) > 0


@pytest.mark.parametrize(
    "days, allow", [([0, 7, 23], True), ([1, 7, 23], False), ([0, 7, 24], False), ([0, 16], False)]
)
def test_other_interval_requires_both_schedules_to_be_sparse_for_a_switch(days, allow):
    from dataclasses import replace

    from research.league_blend.other_interval import Trial
    from statseye.adaptive import Chances
    from statseye.any_sport import DAY, day_game

    model = Trial(sport="other")
    origin = day_game("2020-01-01", dict(home="A", away="B", home_score=0, away_score=5), 0)
    t = origin.contest.at
    for day in days:
        g = day_game(
            f"2020-01-{1 + day:02}", dict(home="A", away="B", home_score=0, away_score=5), 0
        )
        model.learn_day([g])
    c = replace(origin.contest, at=t + 30 * DAY)
    p = Chances(0.401, 0.2, 0.399)
    half = np.log(p.home / p.away) / 2
    delta = model.offset(c, p)
    if allow:
        assert -0.25 <= delta < -2 * half
    else:
        assert delta == pytest.approx(-half)
    for skip in (
        replace(c, neutral=True),
        replace(c, season="next"),
        replace(c, at=t + days[-1] * DAY),
    ):
        assert model.offset(skip, p) == 0


@pytest.mark.parametrize(
    "sport, mode", [("other", "never"), ("other", "allowed"), ("soccer", "auto")]
)
def test_other_interval_only_uses_automatic_draws_without_a_sport(sport, mode):
    from research.league_blend.other_interval import Trial
    from statseye.adaptive import Chances

    model = Trial(sport=sport, draws=mode)
    for d in range(1, 5):
        model.learn_day([_venue_game(d, "A", "B")])
    assert not model.dates
    assert model.offset(_venue_game(25, "A", "B").contest, Chances(0.25, 0, 0.75)) == 0


@pytest.mark.parametrize("factor", [0.1, 1, 20])
def test_other_interval_combines_season_pace_with_longer_opponent_records(factor):
    from research.league_blend.other_interval import Trial
    from statseye.adaptive import Chances
    from statseye.league_blend import _Recent

    model = Trial(sport="other")
    for day, season in [(1, "old"), (2, "now")]:
        model.learn_day(
            [
                _venue_game(day, "A", "C", factor, 0, season=season),
                _venue_game(day, "B", "D", 0, factor, season=season, neutral="1"),
            ]
        )
    c = _venue_game(9, "A", "B", season="now").contest
    model._mix.recent = {"A": _Recent(c.at - 86400, "now", 2.25)}
    p = Chances(0.3, 0.1, 0.6)
    # Each team played the same opponent twice, with opposite margins for that opponent.
    edge = (6 - 0.8 + 6) * (1 - 2 / 6) / 6
    target = 0.4 + edge + 0.6
    weight = 100 / 404 * 0.5 * (2 / 5) * (1 / 3)
    assert model.offset(c, p) == pytest.approx(weight * (0.15 + 0.75 * (target - np.log(0.5))))


def test_other_interval_verifies_control_scores_and_keeps_each_simulation_requirement():
    import csv
    from pathlib import Path

    from research.league_blend import other_history, other_interval, other_schedule, stability

    def read(module):
        with Path(module.__file__).with_suffix(".csv").open(newline="") as f:
            return {(r[0], r[1]): r for r in list(csv.reader(f))[1:]}

    earlier = read(other_history)
    trial = read(other_interval)
    banks = other_interval.BANKS
    assert len(trial) == 18 + 3 * len(banks)
    used = set().union(
        *other_history.BANKS.values(),
        *other_schedule.BANKS.values(),
        *other_schedule.DEVELOPMENT.values(),
    )
    assert len(banks["interval_holdout"]) == 384
    assert used.isdisjoint(banks["interval_holdout"])
    failed = set()
    for (mode, group), row in trial.items():
        if mode in ("restart", "continuous", "development", "validation", "fresh", "pooled"):
            old = earlier[mode, "after-jump" if group == "shifted" else group]
            assert row[2:6] == [old[2], *old[7:10]]
        if mode in banks and group != "shifted":
            assert int(row[2]) == len(banks[mode]) * (336 if group == "all" else 168)
        if mode in ("development", "validation", "fresh") or (mode not in banks and group != "all"):
            continue
        delta = [float(row[k + 3]) - float(row[k]) for k in (3, 4)]
        assert max(delta) < 0
        if not stability.passes(
            (*delta, int(row[9])), history=mode not in banks, stable=group == "stable"
        ):
            failed.add((mode, group))
    assert failed == {("restart", "all"), ("pooled", "stable")}


def test_other_interval_pick_comparison_accounts_for_draws_and_retained_favorites():
    import csv
    from pathlib import Path

    from research.league_blend import other_interval_picks

    with Path(other_interval_picks.__file__).with_suffix(".csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert [int(r["changed_picks"]) for r in rows] == [2, 2, 134, 565, 699]
    assert [int(r["net_picks"]) for r in rows] == [-2, -2, 2, -27, -25]
    assert int(rows[-1]["draws_changed"]) == 173
    assert int(rows[-1]["old_draw_favorites"]) == 6
    assert int(rows[-1]["new_draw_favorites"]) == 1
    for r in rows:
        assert float(r["new_correct_changed"]) - float(r["old_correct_changed"]) == float(
            r["net_picks"]
        )
        for field, suffix in (("half_brier", "brier"), ("log_loss", "log")):
            delta = float(r["trial_" + field]) - float(r["v54_" + field])
            changed, same = float(r["changed_" + suffix]), float(r["same_" + suffix])
            assert same < 0 < changed
            assert abs(delta - changed - same) <= 2.1e-9


@pytest.mark.parametrize("factor", [0.1, 1, 20])
@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_handball_rematches_use_the_original_expectation_and_todays_margin_scale(draws, factor):
    from research.league_blend.handball_rematches import Baseline, Trial

    def play(day, h, v, x, **kw):
        return _venue_game(day, h, v, factor * (20 + x), factor * 20, **kw)

    old, new = (cls(sport="handball", draws=draws, promotion=True) for cls in (Baseline, Trial))
    first = play(2, "H", "V", 4)
    opening = [play(1, "H", "A", 1), play(1, "V", "X", -3)]
    for m in (old, new):
        m.learn_day(opening)
    q, a, p = old.components(first.contest)
    assert (q, a, p) == new.components(first.contest)
    for m in (old, new):
        m.learn_day([first, play(2, "Z", "B", 7)])
        m.learn_day([play(3, "H", "X", -9)])
    c = play(4, "V", "H", 1).contest
    q, a, before = old.components(c)
    quick, adaptive, after = new.components(c)
    assert (q, a, before.draw) == (quick, adaptive, after.draw)
    expected = 0.5 * np.log(p.home / p.away)
    change = 0.1 * (4 / np.sqrt(156 / 5) - expected)
    assert np.log(after.home / after.away) == pytest.approx(
        np.log(before.home / before.away) + change
    )
    for g in (
        play(4, "V", "H", 1, neutral="1"),
        play(4, "V", "H", 1, season="later"),
        play(4, "H", "V", 1),
    ):
        assert old.components(g.contest) == new.components(g.contest)
    for m in (old, new):
        m.learn_day([play(4, "V", "H", 1)])
    assert old.components(play(5, "V", "H", 2).contest) == new.components(
        play(5, "V", "H", 2).contest
    )


@pytest.mark.parametrize("sign", [-1, 1])
def test_handball_rematches_bound_unrated_games_and_skip_neutral_or_ambiguous_meetings(sign):
    from research.league_blend.handball_rematches import Trial

    first = _venue_game(1, "A", "B", 20 + 10 * sign, 20)
    second = _venue_game(2, "B", "A").contest
    for sport in ("handball", "soccer"):
        for games, shift in (
            ([first], 0.25 * sign),
            ([first, first], 0.0),
            ([_venue_game(1, "A", "B", neutral="1")], 0.0),
        ):
            model = Trial(sport=sport)
            model.learn_day(games + [_venue_game(1, f"H{i}", f"V{i}", 21, 20) for i in range(10)])
            assert model.shift(second) == (shift if sport == "handball" else 0.0)


def test_handball_rematches_keep_the_control_and_lower_losses_but_lose_continuous_picks():
    import csv
    from pathlib import Path

    from research.league_blend import handball_confidence, handball_rematches

    with Path(handball_rematches.__file__).with_suffix(".csv").open() as f:
        rows = list(csv.reader(f))
    handball_confidence.check_control(rows)
    for history, net, swaps in [("restart", 3, 6), ("continuous", -2, 7)]:
        full, affected, *seasons = [r for r in rows if r[1] == history]
        assert [r[0] for r in seasons] == ["2013", "2014", "2015"]
        for row in (full, affected):
            assert float(row[6]) < float(row[3]) and float(row[7]) < float(row[4])
            assert list(map(int, row[9:])) == [net, swaps, 460]
        for col in (2, 9, 10, 11):
            assert sum(int(r[col]) for r in seasons) == int(full[col])


def test_afl_balance_verifies_pre_date_forecasts_without_changing_later_training():
    from research.league_blend.afl_balance import Baseline, Verified
    from research.league_blend.sports import paired_models

    def replay_pair(last_score):
        rows = [
            dict(date=f"2020-05-{d:02}", season="2020", home=h, away=a, home_score=s, away_score=4)
            for d, h, a, s in [
                (1, "A", "C", 5),
                (1, "B", "D", 3),
                (8, "A", "D", last_score),
                (8, "A", "B", 4),
                (8, "A", "New", 6),
                (15, "B", "A", 6),
                (15, "D", "B", 7),
            ]
        ]
        p, _, _ = paired_models(
            "australian-football", {2020: rows}, 2020, True, Baseline, Verified, check_inputs=True
        )
        np.testing.assert_array_equal(
            p[:, 1], compare(rows, "australian-football", opening=True)[1][:, 2]
        )
        return p

    before = replay_pair(8)
    changed = replay_pair(0)
    np.testing.assert_array_equal(before[:3], changed[:3])
    assert np.any(before[3:] != changed[3:])
    assert np.array_equal(before[1, 0], before[1, 1])  # A–D, balanced roles in total.
    assert np.array_equal(before[2, 0], before[2, 1])  # First appearance.
    assert before[0, 1].max() > before[0, 0].max()  # A–B, both previously at home.
    assert before[4, 1].max() < before[4, 0].max()


@pytest.mark.parametrize("development", [False, True])
def test_afl_balance_preserves_picks_and_records_the_effect_of_omitting_the_final_season(
    development,
):
    import csv
    from pathlib import Path

    from research.league_blend import afl_balance, afl_favorites

    path = Path(afl_balance.__file__).with_suffix(".csv")
    if development:
        path = path.with_name("afl_balance_development.csv")
    with path.open() as f:
        rows = list(csv.reader(f))
    if not development:
        afl_favorites.check_control(rows)
    for mode in ("restart", "continuous"):
        full, *annual, supports, opposes = [r for r in rows if r[1] == mode]
        assert all(r[9:11] == ["0", "0"] for r in rows[1:])
        assert int(full[11]) == sum(int(r[11]) for r in annual) == (785 if development else 636)
        assert int(full[11]) == int(supports[2]) + int(opposes[2])
        for field in (3, 4):

            def delta(row, field=field):
                return (float(row[field + 3]) - float(row[field])) * int(row[2])

            assert sum(map(delta, annual)) == pytest.approx(delta(full), abs=4e-6)
            assert delta(full) < 0
            assert delta(supports) < 0
            assert (delta(opposes) < 0) == development
            assert (sum(map(delta, annual[:-1])) < 0) == development


def test_afl_balance_changes_only_australian_football_and_preserves_the_swing_regression():
    import csv
    from pathlib import Path

    def rows(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    # v54 changed college football only, outside both of these archives.
    for prefix in ("", "archive-"):
        for old, new in zip(rows(prefix + "v53"), rows(prefix + "v55"), strict=True):
            if prefix:
                changes = new["model"] == "Blend" and new["sample"] in {
                    *archive.RELEASE,
                    "restart australian-football",
                    "continuous australian-football",
                }
            else:
                changes = new["sport"] == "australian-football"
            if changes:
                for metric in ("half_brier", "log_loss"):
                    a, b = float(old.pop(metric)), float(new.pop(metric))
                    if new.get("sample") == "swing":
                        assert b == a if metric == "half_brier" else b > a
                    else:
                        assert b < a
            assert new == old


def test_afl_archive_only_loses_ground_after_swings():
    import csv
    from pathlib import Path

    path = Path(archive.__file__).with_name("afl_balance_archive.csv")
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert [row["sample"] for row in rows] == list(archive.RELEASE)
    assert [int(r["games"]) for r in rows] == [333, 1333, 1554, 3220, 702, 329, 3240]
    for r in rows:
        assert r["base_correct"] == r["trial_correct"] and r["net_picks"] == "0"
        for metric in ("half_brier", "log_loss"):
            delta = float(r["trial_" + metric]) - float(r["base_" + metric])
            assert delta > 0 if r["sample"] == "swing" else delta < 0


@pytest.mark.parametrize("factor", [0.1, 1, 100])
@pytest.mark.parametrize("draws", ["auto", "never", "allowed"])
def test_baseball_prevention_counts_runs_allowed_at_five_game_intervals(factor, draws):
    from dataclasses import replace

    from research.league_blend.baseball_prevention import Baseline, Trial

    old, new = (model(sport="baseball", draws=draws) for model in (Baseline, Trial))
    for day in range(1, 16):
        # Mean runs per team stays at five. H allows 0, 2 and 9 at the chosen lags.
        runs = {1: 0, 6: 2, 11: 9}.get(day, 4)
        if day % 2:
            game = _venue_game(day, "H", "A", factor * (10 - runs), factor * runs)
        else:
            game = _venue_game(day, "A", "H", factor * runs, factor * (10 - runs))
        for model in (old, new):
            model.learn_day([game])
    c = _venue_game(16, "H", "A").contest
    q, a, p = old.components(c)
    quick, adaptive, after = new.components(c)
    assert (quick, adaptive, after.draw) == (q, a, p.draw)
    assert new.raw_shift(c) == pytest.approx(0.04 * 2 * (1 + 0.6 - 0.8) / 3)
    assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(
        new.raw_shift(c)
    )
    # First the five-game lag and then the ten-game lag becomes too old.
    assert new.raw_shift(_venue_game(19, "H", "A").contest) == pytest.approx(0.08 * 1.6 / 3)
    assert new.raw_shift(_venue_game(22, "H", "A").contest) == pytest.approx(0.08 / 3)
    for skip in (
        replace(c, neutral=True),
        replace(c, season="2021"),
        _venue_game(16, "H", "New").contest,
        _venue_game(23, "H", "A").contest,
    ):
        assert new.components(skip) == old.components(skip)
    assert new.forecast(c) == after


def test_baseball_prevention_counts_but_does_not_choose_a_doubleheader_or_missing_score():
    from research.league_blend.baseball_prevention import Trial

    first = _venue_game(1, "H", "A", 10, 0)
    second = _venue_game(1, "H", "A", 2, 8)
    for pair in ([first, second], [second, first]):
        model = Trial(sport="baseball")
        model.learn_day(pair)
        for i in range(2, 6):
            model.learn_day([_venue_game(i, "H", "A", 10, 0)])
            if i >= 4:
                assert model.raw_shift(_venue_game(7, "H", "A").contest) == 0
        model.learn_day([_venue_game(6, "H", "A", 5, 5)._replace(total=None)])
        # Day two now supplies the fifth game. Day six adds no runs or scored games.
        assert model.raw_shift(_venue_game(7, "H", "A").contest) == pytest.approx(0.08 / 3)
        for i in range(7, 11):
            model.learn_day([_venue_game(i, "H", "A", 5, 5)])
        # Day six has no total. Day one is a doubleheader.
        assert model.raw_shift(_venue_game(11, "H", "A").contest) == 0


def test_baseball_prevention_caps_runs_and_odds_and_leaves_other_sports_unchanged():
    from research.league_blend.baseball_prevention import Baseline, Trial

    for sport in ("baseball", "basketball"):
        old, new = (cls(sport=sport) for cls in (Baseline, Trial))
        for day in range(1, 16):
            batch = [_venue_game(day, "H", "A", 40 if day % 5 == 1 else 1, 0)]
            for model in (old, new):
                model.learn_day(batch)
        for h, a, sign in (("H", "A", 1), ("A", "H", -1)):
            c = _venue_game(16, h, a).contest
            p, after = old.forecast(c), new.forecast(c)
            if sport == "baseball":
                assert new.raw_shift(c) == pytest.approx(sign * 0.16)
                assert np.log(after.home / after.away) - np.log(p.home / p.away) == pytest.approx(
                    sign * 0.10
                )
            else:
                assert after == p


def test_baseball_prevention_improves_both_losses_but_loses_restart_picks_after_swings():
    import csv
    from pathlib import Path

    from research.league_blend import baseball_prevention, baseball_runs

    path = Path(baseball_prevention.__file__).with_suffix(".csv")
    with path.open() as f:
        rows = list(csv.reader(f))
    baseball_runs.check_control(rows)
    with path.with_name("baseball_prevention_picks.csv").open() as f:
        matched = list(csv.DictReader(f))
    for mode, net, swing, switches in (("restart", 22, -7, 193), ("continuous", 15, 6, 156)):
        table = {r[0]: dict(zip(rows[0], r, strict=True)) for r in rows if r[1] == mode}
        for label in ("recent-all", "transfer-all", "pooled-swing"):
            row = table[label]
            for metric in ("half_brier", "log_loss"):
                assert float(row["trial_" + metric]) < float(row["base_" + metric])
        assert sum(int(table[k + "-all"]["net_picks"]) for k in ("recent", "transfer")) == net
        assert int(table["pooled-swing"]["net_picks"]) == swing
        parts = [r for r in matched if r["history"] == mode]
        changed = [r for r in parts if r["switched"] != "unchanged"]
        common = [r for r in changed if r["switched"] == "both"]
        assert sum(int(r["games"]) for r in parts) == 7107
        assert sum(int(r["games"]) for r in changed) == switches
        assert sum(int(r["net_picks"]) for r in changed) == swing
        assert sum(int(r["games"]) for r in common) == 32
        assert sum(int(r["net_picks"]) for r in common) == -4
        for metric in ("half_brier", "log_loss"):

            def contribution(part, metric=metric, table=table):
                return (
                    sum(
                        float(r[metric + "_change"]) * int(table[r["sample"] + "-swing"]["games"])
                        for r in part
                    )
                    / 7107
                )

            full = table["pooled-swing"]
            delta = float(full["trial_" + metric]) - float(full["base_" + metric])
            assert contribution(parts) == pytest.approx(delta, abs=1.1e-9)
            assert contribution(parts) < 0 < contribution(changed)


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_basketball_day_off_uses_prior_odds_and_skips_normal_gaps(mode):
    from research.league_blend.basketball_day_off import Baseline, Trial

    old, new = (cls(sport="basketball", draws=mode) for cls in (Baseline, Trial))
    for model in (old, new):
        model.learn_day([_venue_game(1, "H", "C"), _venue_game(1, "B", "V")])
    meeting = _venue_game(3, "V", "H", 80, 100, neutral="1")
    p = old.forecast(meeting.contest)
    error = 1 - (p.away - p.home)
    for model in (old, new):
        model.learn_day([meeting])
    for day in (13, 12, 6, 5, 4):
        c = _venue_game(day, "H", "V").contest
        q, a, before = old.components(c)
        quick, adaptive, after = new.components(c)
        assert (q, a, before.draw) == (quick, adaptive, after.draw)
        shift = 0.4 * error / 11 if day in (4, 6, 12) else 0
        assert new.shift(c) == pytest.approx(shift)
        assert np.log(after.home / after.away) - np.log(before.home / before.away) == pytest.approx(
            shift
        )
    for skip in (
        _venue_game(4, "H", "New"),
        _venue_game(4, "H", "V", neutral="1"),
        _venue_game(4, "H", "V", season="next"),
    ):
        assert new.components(skip.contest) == old.components(skip.contest)
    # Only H has a one-day gap on day five. Today's result cannot enter its estimate.
    for model in (old, new):
        model.learn_day([_venue_game(4, "A", "H")])
    assert new.shift(_venue_game(5, "H", "V").contest) == pytest.approx(0.2 * error / 11)
    assert old._form.totals == new._form.totals
    assert old._gaps.totals == new._gaps.totals


def test_basketball_day_off_shares_the_pregame_date_and_caps_the_odds_shift():
    from research.league_blend.basketball_day_off import Trial

    for sport in ("basketball", "baseball"):
        for reverse in (False, True):
            model = Trial(sport=sport)
            model.learn_day([_venue_game(1, "H", "A")])
            games = [_venue_game(3, "H", "A", 90, 60), _venue_game(3, "A", "H", 50, 80)]
            model.learn_day(games[::-1] if reverse else games)
            c = _venue_game(4, "H", "A").contest
            expected = 0.2 * 4 / 12 if sport == "basketball" else 0
            assert model.shift(c) == pytest.approx(expected)
            if sport == "basketball":
                for team, sign in (("H", 1), ("A", -1)):
                    model.errors[c.season, team].extend([sign] * 20)
                assert model.shift(c) == 0.15
                assert model.shift(_venue_game(4, "A", "H").contest) == -0.15


def test_basketball_day_off_schedule_groups_are_disjoint():
    from research.league_blend.basketball_day_off_gaps import groups

    gaps = np.array([[2, 0], [2, 10], [1, 2], [1, 1], [3, 9], [10, 9], [1, 3], [9, 1]])
    masks = groups(gaps)
    assert np.flatnonzero(masks["yesterday"]).tolist() == [2, 3]
    assert np.flatnonzero(masks["longer"]).tolist() == [4, 5]
    assert np.flatnonzero(masks["both"]).tolist() == [6, 7]


def test_basketball_day_off_schedule_groups_account_for_scores_and_picks():
    import csv
    from pathlib import Path

    from research.league_blend import (
        basketball_day_off,
        basketball_day_off_gaps,
        favorites,
        home_week,
        surprises,
    )

    path = Path(basketball_day_off.__file__)

    def read(suffix):
        with path.with_name(path.stem + suffix + ".csv").open(newline="") as stream:
            return list(csv.reader(stream))

    rows, archive, groups = read(""), read("-archive"), read("_gaps")
    favorites.check_control(rows, "basketball_agreement.csv")
    surprises.check_archive(archive[-2:], [("v55", 3)])
    home_week.verify_switches(archive, read("-switches"))
    assert home_week.pick_changes(rows, ("nba_recent", "transfer")) == {
        "restart": -5,
        "continuous": 4,
    }
    assert home_week.pick_changes(archive, ("basketball",)) == {"restart": 32, "continuous": 12}
    for row in rows[1:]:
        if row[0] not in ("nba_recent", "transfer"):
            continue
        parts = [r for r in groups[1:] if r[0].startswith(row[0] + "-") and r[1] == row[1]]
        assert len(parts) == 3
        assert sum(int(r[2]) for r in parts) == int(row[11])
        for index in (9, 10):
            assert sum(int(r[index]) for r in parts) == int(row[index])
        for index in (3, 4):
            delta = float(row[index + 3]) - float(row[index])
            assert delta > 0
            total = sum(int(r[2]) * (float(r[index + 3]) - float(r[index])) for r in parts)
            assert total / int(row[2]) == pytest.approx(delta, abs=2e-9)
    slopes = basketball_day_off_gaps.weighted_slopes(groups)
    assert min(np.min(v) for v in slopes.values()) > 0.013


@pytest.mark.parametrize("development", [False, True])
def test_baseball_confidence_replays_and_omitted_seasons(development):
    import csv
    from pathlib import Path

    from research.league_blend import baseball_confidence

    path = Path(baseball_confidence.__file__).with_suffix(".csv")
    if development:
        path = path.with_name("baseball_confidence_development.csv")
    with path.open() as f:
        full = {(r["sample"], r["history"]): r for r in csv.DictReader(f)}
    with path.with_name(path.stem + "_omissions.csv").open() as f:
        omitted = list(csv.DictReader(f))
    assert len(full) == 10
    assert len(omitted) == (52 if development else 36)
    for (sample, history), row in full.items():
        assert row["net_picks"] == row["changed_picks"] == "0"
        assert row["base_correct"] == row["trial_correct"]
        if sample not in ("recent-all", "transfer-all", "pooled-swing"):
            continue
        parts = [
            r
            for r in omitted
            if r["sample"].startswith(sample + "-without-") and r["history"] == history
        ]
        assert sum(int(r["games"]) for r in parts) == (len(parts) - 1) * int(row["games"])
        for metric in ("half_brier", "log_loss"):
            assert float(row["trial_" + metric]) < float(row["base_" + metric])
            for r in parts:
                loses = float(r["trial_" + metric]) >= float(r["base_" + metric])
                assert loses == (
                    development
                    and history == "restart"
                    and r["sample"] == "recent-all-without-2022"
                )
            for key in ("base_" + metric, "trial_" + metric):
                total = sum(int(r["games"]) * float(r[key]) for r in parts)
                assert total / ((len(parts) - 1) * int(row["games"])) == pytest.approx(
                    float(row[key]), abs=1.1e-9
                )
        if not development:
            for key in ("log", "brier"):
                assert float(row[key + "_low95"]) < 0 < float(row[key + "_high95"])


def test_baseball_confidence_archive_and_eight_sports_keep_all_picks_and_controls():
    import csv
    from pathlib import Path

    def rows(name):
        with Path(archive.__file__).with_name(name + ".csv").open() as f:
            return list(csv.DictReader(f))

    baseball = {row["sample"]: row for row in rows("baseball_confidence_archive")}
    assert list(baseball) == list(archive.RELEASE)
    for name, row in baseball.items():
        assert row["base_correct"] == row["trial_correct"] and row["net_picks"] == "0"
        for metric in ("half_brier", "log_loss"):
            delta = float(row["trial_" + metric]) - float(row["base_" + metric])
            if name in ("2-19", "both new"):
                assert delta == 0
            else:
                assert delta > 0 if name == "20-99" else delta < 0

    for prefix in ("", "archive-"):
        for old, new in zip(rows(prefix + "v55"), rows(prefix + "v56"), strict=True):
            if prefix:
                name = new["sample"]
                if new["model"] == "Blend" and (name in baseball or name.endswith(" baseball")):
                    part = baseball[name.removesuffix(" baseball")]
                    for metric in ("half_brier", "log_loss"):
                        delta = float(part["trial_" + metric]) - float(part["base_" + metric])
                        change = float(new.pop(metric)) - float(old.pop(metric))
                        assert change == pytest.approx(
                            delta * int(part["games"]) / int(new["games"]), abs=1.01e-7
                        )
            elif new["sport"] == "baseball":
                for metric in ("half_brier", "log_loss"):
                    assert float(new.pop(metric)) < float(old.pop(metric))
            assert old == new
