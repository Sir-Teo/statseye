"""The list, the detail and the forecast made with only prior games must agree."""

import json
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye import any_sport
from statseye.gui import answer
from statseye.gui.read import read, summary
from statseye.gui.samples import climbing, written


def schedule():
    rows = list(climbing())
    for i in [0, 13, 14, 35, 55]:
        rows[i].update(home_elapsed="", away_elapsed="")
    return rows


def test_matches_keep_their_own_cutoff_while_an_ad_hoc_game_uses_all_results(monkeypatch):
    rows = schedule()
    calls = []
    learn = any_sport.learned

    def record(file, about):
        calls.append(len(file.past))
        return learn(file, about)

    monkeypatch.setattr(any_sport, "learned", record)
    model = answer.who(rows)
    assert calls == [11, 30, 50, 52]  # Just one fit for the two matches in the second batch.
    results = model.coming()
    json.dumps(results, allow_nan=False)
    assert len(results["skipped"]) == 1
    assert results["skipped"][0]["date"] == rows[0]["date"]
    assert "two earlier results" in results["skipped"][0]["reason"]
    assert [g["n"] for g in results["games"]] == list(range(7))
    completed = [r for r in rows if r["home_elapsed"]]
    latest = answer.who(completed)
    assert model.game("Emma Rill", "Cleo Moss") == latest.game("Emma Rill", "Cleo Moss")
    assert model.ranked() == latest.ranked()
    for game in results["games"]:
        day = game["date"]
        before = [r for r in completed if r["date"] < day]
        index = game["n"]
        detail = model.one(index)
        assert (
            game["appearances"]
            == detail["appearances"]
            == [
                sum(game[side] in (r["home"], r["away"]) for r in before)
                for side in ("home", "away")
            ]
        )
        assert game["through"] == detail["through"] == max(r["date"] for r in before)
        assert game["prior"] == detail["prior"] == len(before)
        assert game["rough"] == detail["rough"] == (len(before) if len(before) < 20 else None)
        assert game["late"] == (index < 4)
        assert not game["margin"] and detail["total"] is None
        assert not game["warning"]
        fixture = next(
            r
            for r in rows
            if r["date"] == day and (r["home"], r["away"]) == (game["home"], game["away"])
        )
        expected = answer.who([*before, fixture]).one(0)
        for key in ("home", "away", "win", "level", "lose", "neutral", "date", "mean"):
            assert game[key] == detail[key] == expected[key]
        assert all(detail[k] == v for k, v in expected.items() if k != "n")
    assert model.coming() == results


def test_same_day_and_later_goals_cannot_create_totals_or_draw_support():
    earlier = [
        dict(date=f"2025-02-{i:02d}", home="A", away="B", home_score=i % 2, away_score=1 - i % 2)
        for i in range(1, 21)
    ]
    fixture = earlier[0] | dict(date="2025-02-21T17:00", home_score="", away_score="")
    later = [
        fixture | dict(date="2025-02-21T08:00", home_score=4, away_score=4),
        fixture | dict(date="2025-02-21T19:00", home_score=1, away_score=3),
    ]
    rows = [*earlier, fixture, *later]
    assert summary(read(written(rows).encode()))["late"] == 1
    new = fixture | dict(date="2025-02-22")
    fitted = answer.who([*rows, new])
    earlier_game, later_game = fitted.one(0), fitted.one(1)
    assert earlier_game["total"] is None
    assert earlier_game["level"] < 0.005 < later_game["level"]
    assert not earlier_game["margin"] and earlier_game["through"] == "2025-02-20"
    assert later_game["total"] and later_game["level"] > 0 and later_game["margin"]
    assert later_game["through"] == "2025-02-21"
    assert earlier_game["appearances"] == [20, 20]
    assert later_game["appearances"] == fitted.game("B", "A")["appearances"] == [22, 22]
    assert "20 games" in earlier_game["notes"][0]
    assert "22 games" in fitted.notes[0]
    assert [r["margin"] for r in fitted.coming()["games"]] == [False, True]


def test_warned_same_side_match_still_counts_as_just_one_game_per_name():
    from statseye.gui.history import check

    rows = [
        dict(
            date=f"2025-02-{i:02d}",
            home="A",
            away="A" if i == 1 else "B",
            home_score=i % 2,
            away_score=1,
        )
        for i in range(1, 22)
    ]
    (game,) = check(rows, details=True)["events"]
    assert game["prior"] == 20 and game["appearances"] == [20, None, 19]
    assert answer.who(rows).game("A", "B")["appearances"] == [21, 20]


def test_early_results_from_another_competition_cannot_rescue_the_first_day_of_a_cup():
    rows = [row | {"competition": "League"} for row in climbing()]
    for i in [23, 24, 28, 35, 37]:
        rows[i]["competition"] = "Cup"
    for i in [23, 35]:
        rows[i].update(home_elapsed="", away_elapsed="")
    prediction = answer.who(rows, "Cup")
    (game,) = prediction.coming()["games"]
    assert len(prediction.coming()["skipped"]) == 1
    assert game["about"] == "Cup" and game["rough"] == game["prior"] == 2
    assert game["date"] == rows[35]["date"]
    assert game["appearances"] == [
        sum(game[side] in (rows[i]["home"], rows[i]["away"]) for i in (24, 28))
        for side in ("home", "away")
    ]
    assert prediction.one(0)["through"] == rows[32]["date"]
    assert prediction.ranked()["rough"] == 3


def test_new_partnership_has_no_previous_games_together_even_after_individual_starts():
    rows = [
        dict(
            date=f"2025-03-{i:02d}",
            home="A / B",
            away="C / D",
            home_score=i % 2,
            away_score=1 - i % 2,
        )
        for i in range(1, 22)
    ]
    rows.append(
        dict(
            date="2025-03-22", home="A / C", away="B / D", home_score="", away_score="", neutral="1"
        )
    )
    fitted = answer.who(rows)
    assert fitted.one(0)["appearances"] == fitted.coming()["games"][0]["appearances"] == [0, 0]
    assert fitted.game("C / D", "A / B", neutral=True)["appearances"] == [21, 21]


def test_season_is_explicitly_current_and_ignores_later_seasons():
    rows = schedule()
    late = [dict(r, date=r["date"].replace("2025", "2026")) for r in rows if r["home_elapsed"]]
    current = answer.rest(rows).end("1-0-0")
    assert "put off" in current["postponed"] and "2025-05-17" in current["postponed"]
    assert current["through"] == "2025-05-17" and current["coming"] == 8
    assert answer.rest(rows + late).end("1-0-0") == current


def test_a_name_on_a_skipped_match_is_in_the_file_but_has_no_results():
    rows = schedule()
    rows[0]["home"] = "Newcomer"
    fitted = answer.who(rows)
    with pytest.raises(SystemExit, match="Newcomer has no game with a score yet.*Unscored matches"):
        fitted.game("Newcomer", "Emma Rill")


def test_first_match_example_uses_only_the_history_before_laurels_debut():
    path = Path(__file__).resolve().parents[1] / "examples" / "first-match.csv"
    rows, _ = any_sport.read_csv(path)
    first = answer.who(rows).one(0)
    assert (first["home"], first["away"]) == ("Ashwick", "Laurel")
    assert first["through"] == "2025-09-03"
    assert first["appearances"] == [2, 0]
    assert first["prior"] == first["rough"] == 2
    assert first["win"] + (first["level"] or 0) + first["lose"] == pytest.approx(1)

    # Even a decisive result for Laurel on the same day must stay out of this forecast.
    for day in ("2025-09-06", "2025-09-07"):
        result = dict(date=day, home="Laurel", away="Briar", home_score="8", away_score="0")
        replay = answer.who([*rows, result]).one(0)
        for key in ("through", "appearances", "prior", "rough", "win", "level", "lose"):
            assert replay[key] == first[key]
