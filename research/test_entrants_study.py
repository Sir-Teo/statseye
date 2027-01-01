"""Guard the historical comparison, especially cutoff integrity and small groups."""

from datetime import date

import numpy as np
import pytest

from research.adaptive.simulation import league
from research.entrants.replay import METHODS, replay
from research.entrants.report import CANDIDATE, check, groups, intervals, observations
from research.entrants.sources import History, _match
from research.owned.data import _row


def test_changing_a_debut_outcome_can_only_change_later_forecasts():
    rows = [_row(date(2021, 9, i), 2021, "A", "B", i % 2, (i + 1) % 2) for i in range(1, 6)]
    rows.extend(
        [
            _row(date(2021, 9, 6), 2021, "C", "A", 1, 0),
            _row(date(2021, 9, 6), 2021, "D", "B", 0, 0),
            _row(date(2021, 9, 7), 2021, "E", "A", 0, 1),
        ]
    )
    history = History("original", "test", "other", rows, {2021})
    before = replay(history)
    assert before["games"] == 0  # these are all earlier than the 20-result comparison
    assert [r["prior"] for r in before["events"]] == [5, 5, 7]
    assert replay(history._replace(rows=rows[::-1])) == before
    rows[5] = dict(rows[5], home_score="0", away_score="1")
    after = replay(history)
    assert before["events"][0]["outcome"] != after["events"][0]["outcome"]
    for a, b in zip(before["events"], after["events"], strict=True):
        assert (a["probabilities"] == b["probabilities"]) == (a["prior"] == 5)


def test_earlier_overlap_is_training_only_and_new_seasons_are_required():
    rows, _ = league(2400)
    history = History("synthetic", "2400", "other", rows, {2022})
    result = replay(history)
    assert result["coverage"] == {2022: 120}
    assert result["games"] == 120
    assert {event["prior"] for event in result["events"]} == {240}
    with pytest.raises(ValueError, match="Incomplete history"):
        replay(history._replace(years={2022, 2023}))


def test_debut_tied_favorites_and_invalid_forecasts():
    p = [[0.5, 0.0, 0.5] for _ in METHODS]
    _, result = observations([dict(probabilities=p, outcome=0)])
    assert result[0, CANDIDATE] == pytest.approx([0.25, np.log(2), 0.5])
    with pytest.raises(ValueError, match="Invalid"):
        observations([dict(probabilities=p, outcome=-1)])
    for invalid in ([float("nan"), 0, 0.5], [0.4, 0, 0.5], [0.3, 0.2, 0.5], [-0.1, 0, 1.1]):
        p[CANDIDATE] = invalid
        with pytest.raises(ValueError, match="Invalid"):
            observations([dict(probabilities=p, outcome=0)])


def test_paired_interval_preserves_league_and_game_weights():
    v = np.zeros((3, len(METHODS), 3))
    v[:, CANDIDATE, 0] = [0.1, 0.3, 0.8]
    v[:, METHODS.index("blend"), 0] = [0.2, 0.6, 0.3]
    ci = next(
        r
        for r in intervals(v, ["a", "a", "b"])
        if r["control"] == "blend" and r["measure"] == "brier"
    )
    assert [ci["clusters"], ci["games"], ci["better_clusters"]] == [2, 3, 1]
    assert (ci["delta"], ci["low95"], ci["high95"]) == pytest.approx((0.1 / 3, -0.2, 0.5))
    one = next(intervals(v, ["a"] * 3))
    assert one["low95"] == one["high95"] == ""


def test_reserve_labels_match_balanced_synthetic_generator():
    sample = [dict(source="synthetic", league=str(k), peers=0) for k in range(2400, 2592)]
    subsets = dict(groups(sample, set()))
    for i, label in enumerate(("weaker", "average", "stronger")):
        assert len(subsets[label]) == 64
        assert {int(r["league"]) % 6 for r in subsets[label]} == {2 * i, 2 * i + 1}


def test_incomplete_and_repeated_sources_fail_closed():
    with pytest.raises(ValueError, match="Expected 213"):
        check([])
    sample = dict(source="original", league="hl", events=[], coverage={"2011": 22})
    with pytest.raises(ValueError, match="Duplicate"):
        check([sample, sample])


def test_soccer_csv_and_workbook_dates_agree_and_inconsistent_results_fail():
    row = dict(Div="F2", Date="01/03/2022", FTR="A", FTHG="0", FTAG="2", HomeTeam="A", AwayTeam="B")
    csv = _match(row, "F2", 2022, False)
    assert csv["date"] == "2022-03-01"
    assert csv == _match(dict(row, Date="44621"), "F2", 2022, True)
    assert _match(dict(row, FTR=""), "F2", 2022, False) is None
    for invalid in [dict(FTR="H"), dict(FTAG="-2"), dict(AwayTeam="A"), dict(Div="F3")]:
        with pytest.raises(ValueError, match="historical soccer"):
            _match(row | invalid, "F2", 2022, False)


def test_replay_matches_the_four_predictions_saved_by_the_app():
    from statseye.adaptive import projections
    from statseye.league_blend import Blend

    earlier = [_row(date(2021, 9, i), 2021, "A", "B", i % 3, 1) for i in range(1, 25)]
    earlier.append(_row(date(2022, 9, 1), 2022, "C", "A", 2, 0))
    actual = _row(date(2022, 9, 2), 2022, "B", "D", 0, 3)
    history = History("original", "test", "soccer", earlier + [actual], {2022})
    original = replay(history)["events"][-1]
    observed = replay(history, model_type=Blend)["events"][-1]
    assert original["probabilities"][2].home == pytest.approx(0.427011487960374)
    assert original["probabilities"][:2] == observed["probabilities"][:2]
    assert original["probabilities"][2].draw != observed["probabilities"][2].draw
    assert observed["prior"] == 25 and observed["peers"] == 1 and observed["promoted"]
    future = dict(actual, home_score="", away_score="")
    _, (saved,) = projections(earlier + [future], sport="soccer", promotion=True, compare=True)
    for i, method in enumerate(("quick", "adaptive", "blend", "challenger")):
        assert list(observed["probabilities"][i]) == saved["probabilities"][method]


def test_promotion_decision_requires_both_losses_and_checks_picks_in_each_history():
    from research.entrants.promotion import decision

    games = np.array([[[0.3, 1.0, 0.5]] * 4 + [[0.29, 0.99, 0.5]]])
    samples = {k: {"division": games.copy()} for k in ("original", "extension", "soccer")}
    assert not list(decision(samples))
    samples["original"]["division"][0, 4, 2] = 0.4
    samples["extension"]["division"][0, 4, 0] = 0.31
    samples["soccer"]["division"][0, 4, 1] = 1.0
    issues = list(decision(samples))
    assert len(issues) == 3
    assert "Pick accuracy" in issues[0] and "original" in issues[0]
    assert "extension" in issues[1] and "soccer" in issues[2]


def test_promotion_trial_uses_the_app_and_preserves_original_study_controls():
    from research.entrants.promotion import compare, verify
    from research.league_blend.report import scores
    from statseye.league_blend import Blend

    rows = [_row(date(2021, 9, i), 2021, "A", "B", i % 2, (i + 1) % 2) for i in range(1, 25)]
    rows.append(_row(date(2022, 9, 1), 2022, "C", "A", 1, 0))
    history = History("original", "test", "soccer", rows, {2021, 2022})
    first = replay(history)["events"][0]
    current = replay(history, model_type=Blend)["events"][0]
    # No draws, no venue changes, no previous newcomers. The two models
    # differ only in their starting record for peers in the promotion group.
    for event, wins in [(first, 4), (current, 5)]:
        base, adjusted = event["probabilities"][2:4]
        assert adjusted.home == pytest.approx((base.home + (1 - base.draw) * wins / 12) / 2)
    sample = compare(history)
    actual = sample[-1][0, 4]
    expected = scores(np.array([[current["probabilities"][3]]]), np.array([0]))
    np.testing.assert_array_equal(actual, expected[0, 0])
    with pytest.raises(ValueError, match="Missing or unexpected source"):
        verify([sample])


def test_promotion_controls_verify_calendar_overlap_and_simulation_coverage(monkeypatch):
    import csv
    from pathlib import Path

    from research.entrants import promotion

    with Path(promotion.__file__).with_name("controls.csv").open() as stream:
        targets = [row for row in csv.DictReader(stream) if row["group"] == "debut"]
    records = []
    for row in targets:
        source = row["source"]
        monkeypatch.setitem(promotion.HISTORIES, source, (1, 300))
        means = [
            [float(row[f"{method}_{metric}"]) for metric in promotion.MEASURES]
            for method in ("quick", "adaptive")
        ]
        values = np.tile(means, (int(row["games"]), 1, 1))
        records.append((source, source, {2021: 300}, values))
    monkeypatch.setattr(promotion, "SEEDS", range(3600, 3601))
    records.append(("simulation", "3600", {2020: 120, 2021: 120, 2022: 120}, np.zeros((1, 5, 3))))
    promotion.verify(records)
    records[-1][2][2021] = 119
    with pytest.raises(ValueError, match="simulation coverage"):
        promotion.verify(records)
    records[-1][2][2021] = 120
    soccer = next(r for r in records if r[0] == "soccer")
    soccer[3][0, 0, 1] += 0.01
    with pytest.raises(ValueError, match="controls changed"):
        promotion.verify(records)
    soccer[3][0, 0, 1] -= 0.01
    records[0] = ("original", "soccer", {2020: 300}, records[0][3])
    with pytest.raises(ValueError, match="Duplicate"):
        promotion.verify(records)
