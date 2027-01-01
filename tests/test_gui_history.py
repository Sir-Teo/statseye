"""A file's scorecard must see only results from earlier days."""

import json
from datetime import date, timedelta
from statistics import mean

import pytest

pytest.importorskip("numpy")

from statseye.gui import history
from statseye.gui.history import check, replay
from statseye.gui.read import read, summary
from statseye.gui.work import WORK


def games(n=27):
    sides = ("Ash", "Birch", "Elm", "Fir", "Oak")
    scores = (("2", "0"), ("1", "1"), ("0", "3"), ("1", "0"))
    rows = []
    for i in range(n):
        home, away = scores[i % len(scores)]
        rows.append(dict(date=str(date(2025, 1, 1) + timedelta(days=i)),
                         home=sides[i % 5], away=sides[(i + 1) % 5],
                         home_score=home, away_score=away))  # fmt: skip
    return rows


def test_the_last_day_cannot_change_a_forecast_on_or_before_it():
    rows = games()
    rows[-1]["date"] = rows[-2]["date"]
    original = list(replay(rows))
    # Both scores change, well beyond the first fit and at the same time as one another.
    changed = rows[:-2] + [r | dict(home_score="99", away_score="0") for r in rows[-2:]]
    other = list(replay(changed))
    assert len(original) == len(other) == 7
    assert original[:-2] == other[:-2]
    assert [g.outcome for g in original[-2:]] == [1, 2]
    for old, new in zip(original[-2:], other[-2:], strict=True):
        assert new.outcome == 0
        assert old.prediction == new.prediction
        assert old.baseline == new.baseline
        assert old.rating == new.rating
        assert old.prior == new.prior == 25


def test_ratings_learn_from_warmup_and_apply_each_days_changes_together():
    # On the first day Ash beats Elm twice on neutral ground. Both start at
    # zero for both matches, so Ash gains 20 and Elm loses 20 across the day.
    match = dict(date="2025-01-01", home="Ash", away="Elm", home_score="1",
                 away_score="0", neutral="1", season="1")  # fmt: skip
    rows = [match, match | {"home_score": "9"}]
    other = match | dict(home="Fir", away="Oak", neutral="0")
    rows += [other] * 8 + [other | {"away_score": "2"}] * 6 + [other | {"away_score": "1"}] * 4

    # At home and then at a neutral site in a new season. Earlier non-neutral
    # wins contribute 9:7 odds at home. The four draws count in either venue.
    first = match | dict(date="2025-01-02T09:00", away_score="99", neutral="0", season="2")
    second = first | dict(date="2025-01-02T16:00", away_score="1", neutral="1")
    later = first | {"date": "2025-01-03"}
    home, neutral, next_day = replay([*rows, first, second, later])

    def chances(gap, odds, draw):
        ratio = 10 ** (gap / 400) * odds
        return ((1 - draw) * ratio / (1 + ratio), draw, (1 - draw) / (1 + ratio))

    p, q = chances(40, 9 / 7, 4 / 20), chances(40, 1, 4 / 20)
    assert home.rating == pytest.approx(p)
    assert neutral.rating == pytest.approx(q)
    # Both changes use the forecasts made before either result. Elm's changes
    # have the opposite sign, so the gap moves by twice Ash's total change.
    loss = 20 * (0 - (p[0] + p[1] / 2))
    draw = 20 * (0.5 - (q[0] + q[1] / 2))
    assert next_day.rating == pytest.approx(chances(40 + 2 * (loss + draw), 9 / 8, 5 / 22))


def test_rating_odds_work_in_both_directions_even_for_extreme_gaps():
    game = history._game("2025-01-01", games(1)[0], 0)
    ratings = history._Ratings()
    for gap, p in ((400, 10 / 11), (-400, 1 / 11), (200_000, 1), (-200_000, 0)):
        ratings.points["Ash"] = gap
        chances = ratings.forecast(game.contest, 0.25)
        assert chances == pytest.approx((0.75 * p, 0.25, 0.75 * (1 - p)))


def test_unscored_games_and_optional_columns_cannot_change_the_replay():
    rows = games()
    plain = list(replay(rows))
    extra = [r | dict(home_odds="1.01", away_odds="80", draw_odds="25",
                      home_known_rank=str(10**i), away_known_rank="2",
                      home_shots="40", away_shots="1", home_players="A;B", away_players="C;D")
             for i, r in enumerate(rows)]  # fmt: skip
    extra.extend([rows[0] | dict(home_score="", away_score=""), rows[-1] | {"away_score": ""}])
    assert list(replay(extra[::-1])) == plain
    assert list(replay([r | {"line": "-25"} for r in extra])) == plain


def test_new_partners_carry_their_earlier_results_on_neutral_ground():
    # A and B always won, each with someone else. At 32 games Live has
    # enough repeat pairings to recognise doubles on its next fit.
    pairs = ("A / X", "C / Z", "B / Y", "D / W")
    rows = games(32)
    for i, r in enumerate(rows):
        r.update(home=pairs[i % 4], away=pairs[(i % 4) ^ 1], neutral="1",
                 home_score=str(1 - i % 2), away_score=str(i % 2))  # fmt: skip
    first = dict(date="2025-02-02", home="A / B", away="C / D", neutral="1",
                 home_score="1", away_score="0")  # fmt: skip
    second = first | dict(home="C / D", away="A / B", home_score="0", away_score="1")
    rows.extend([first, second])
    issued = list(replay(rows))
    a, b = issued[-2:]
    assert (a.home, a.away, a.prior, a.outcome) == ("A / B", "C / D", 32, 0)
    assert (b.home, b.away, b.prior, b.outcome) == ("C / D", "A / B", 32, 2)
    assert a.prediction[0] > 0.8
    assert b.prediction == pytest.approx(a.prediction[::-1])
    # The rating comparison treats each new partnership as a new side.
    assert a.rating == b.rating == (0.5, 0, 0.5)
    events = check(rows, details=True)["events"]
    assert [e["appearances"] for e in events[-2:]] == [[0, None, 0]] * 2

    # A later singles result must not switch off the earlier doubles fit.
    single = first | dict(date="2025-02-03", home="Ash", away="Elm")
    assert list(replay([*rows, single]))[:-1] == issued
    extra = [r | dict(home_players="C;D", away_players="A;B") for r in rows]
    assert list(replay(extra)) == issued


def test_a_future_fixture_cannot_choose_the_competition():
    rows = games()
    fixture = dict(date="2025-02-01", competition="Cup", home="Ash", away="Elm",
                   home_score="", away_score="")  # fmt: skip
    assert check([*rows, fixture]) == check(rows)
    file = read(
        b"date,competition,home,away,home_score,away_score\n"
        b"2025-01-01,,Ash,Elm,2,0\n2025-02-01,Cup,Ash,Elm,,\n"
    )
    found = summary(file)
    assert found["to_come"] == ["Cup"]
    assert found["scored_competitions"] == []
    assert found["unlabelled_results"] == 1


def test_kickoff_times_and_file_order_cannot_split_a_days_results():
    rows = games(30)
    for i, row in enumerate(rows):
        row["date"] = f"2025-01-{1 + i // 5:02}"
    with_times = [r | {"date": f"{r['date']}T{10 + i % 5}:00:00"} for i, r in enumerate(rows)]
    plain = list(replay(rows))
    assert len(plain) == 10
    assert [g.prior for g in plain] == [20] * 5 + [25] * 5
    assert list(replay(with_times[::-1])) == list(replay(rows[::-1])) == plain


def test_the_warmup_and_all_later_results_are_of_one_competition():
    cup = [r | {"competition": "Cup"} for r in games()]
    league = [r | dict(competition="League", home_score="50") for r in games(19)]
    together = league + cup
    with pytest.raises(ValueError):
        check(together)
    with pytest.raises(ValueError):
        check(together, about="League")
    assert list(replay(together, about="Cup")) == list(replay(cup))
    assert check(together, about="Cup") == check(cup)


def test_twenty_earlier_scores_and_a_decisive_game_are_needed():
    with pytest.raises(ValueError):
        check(games(20))
    same_day = games(22)
    for row in same_day[20:]:
        row["date"] = same_day[19]["date"]
    with pytest.raises(ValueError):
        check(same_day)
    draws = [r | {"home_score": r["away_score"]} for r in games(22)]
    with pytest.raises(ValueError):
        check(draws)
    draws[20]["home_score"] = "5"
    assert [g.prior for g in replay(draws)] == [21]


def test_a_first_draw_counts_as_a_draw_even_if_the_model_never_saw_one():
    rows = games(26)
    for r in rows[:20]:
        r.update(home_score="2", away_score="1")
    rows[20].update(home_score="1", away_score="1")
    first, second, *later = replay(rows)
    assert first.outcome == 1
    assert first.prediction[1] == 0
    assert first.baseline == (1, 0, 0)
    assert first.rating[1] == 0
    assert second.baseline == pytest.approx((20 / 21, 1 / 21, 0))
    assert second.rating[1] == pytest.approx(1 / 21)
    assert second.prediction[1] > 0
    assert all(g.prediction[1] > 0 for g in later)
    json.dumps(check(rows), allow_nan=False)


def test_a_first_draw_does_not_change_another_match_on_the_same_date():
    rows = [r | dict(home_score="2", away_score="1") for r in games(23)]
    rows[20]["date"] += "T09:00"
    rows[21]["date"] = "2025-01-21T18:00"
    before = list(replay(rows))
    rows[20]["away_score"] = "2"
    after = list(replay(rows))
    assert [g.prediction for g in after[:2]] == [g.prediction for g in before[:2]]
    assert before[2].prediction[1] == 0 < after[2].prediction[1]


def test_paired_scores_and_calibration_can_be_rebuilt_from_the_games():
    rows = games()
    issued = list(replay(rows[::-1], shown=True))
    report = check(rows)
    json.dumps(report, allow_nan=False)
    assert (report["warmup"], report["scored"]) == (20, 7)
    assert (report["first"], report["last"]) == (rows[20]["date"], rows[-1]["date"])
    previous = [10, 5, 5]
    for g, r, y in zip(issued, rows[20:], (0, 1, 2, 0, 0, 1, 2), strict=True):
        assert (g.date, g.home, g.away, g.outcome) == (r["date"], r["home"], r["away"], y)
        assert g.prior == sum(previous)
        assert g.baseline == pytest.approx([x / g.prior for x in previous])
        assert len(g.prediction) == 3 and min(g.prediction) >= 0
        assert sum(g.prediction) == pytest.approx(1)
        previous[y] += 1

    def loss(p, y):
        return sum((v - int(i == y)) ** 2 for i, v in enumerate(p)) / 2

    assert report["brier"] == pytest.approx(mean(loss(g.prediction, g.outcome) for g in issued))
    assert report["baseline"] == pytest.approx(mean(loss(g.baseline, g.outcome) for g in issued))
    assert report["rating"] == pytest.approx(mean(loss(g.rating, g.outcome) for g in issued))
    calibration = report["calibration"]
    assert set(calibration) == {"home", "draw", "away"}
    for i, name in enumerate(("home", "draw", "away")):
        assert sum(b["n"] for b in calibration[name]) == len(issued)
        for b in calibration[name]:
            assert set(b) == {"low", "high", "n", "forecast", "observed"}
            band = [
                g
                for g in issued
                if b["low"] <= g.prediction[i] < b["high"] or g.prediction[i] == b["high"] == 1
            ]
            assert b["n"] == len(band) > 0
            assert type(b["observed"]) is int
            assert b["observed"] == sum(g.outcome == i for g in band)
            assert b["forecast"] == pytest.approx(mean(g.prediction[i] for g in band))
    # Earlier clients read home wins under their original keys.
    assert report["bands"] == [
        dict(low=b["low"], high=b["high"], n=b["n"], forecast=b["forecast"], wins=b["observed"])
        for b in calibration["home"]
    ]


def test_periods_keep_dates_together_and_weight_each_game_equally():
    rows = games()
    for row, d in zip(rows[20:], (21, 21, 21, 21, 21, 23, 25), strict=True):
        row["date"] = f"2025-01-{d}"
    report = check(rows[::-1])
    issued = list(replay(rows, shown=True))
    early, late = report["periods"]
    assert report["dates"] == 3
    assert (early["dates"], early["scored"]) == (1, 5)
    assert (late["dates"], late["scored"]) == (2, 2)
    assert early["first"] == early["last"] == "2025-01-21"
    assert (late["first"], late["last"]) == ("2025-01-23", "2025-01-25")
    for key in ("brier", "baseline", "rating"):
        assert report[key] == pytest.approx((early[key] * 5 + late[key] * 2) / 7)
        source = "prediction" if key == "brier" else key
        losses = [history._error(getattr(g, source), g.outcome) for g in issued]
        assert early[key] == pytest.approx(mean(losses[:5]))
        assert late[key] == pytest.approx(mean(losses[5:]))
        assert report["by_date"][key] == pytest.approx(mean([mean(losses[:5]), *losses[5:]]))
    assert check(rows[:25])["periods"] == []


def test_equal_date_scores_can_reverse_the_event_comparison_and_keep_the_first_busiest_date():
    scores = history.Scores()
    for day, n, brier, baseline, rating in [
        ("2025-01-01", 3, 0, 3 / 8, 1 / 2),
        ("2025-01-02", 1, 1, 3 / 8, 0),
        ("2025-01-03", 1, 1 / 2, 1 / 4, 1 / 2),
        ("2025-01-04", 3, 1 / 4, 1 / 4, 1),
    ]:
        for _ in range(n):
            scores.add(day, brier, baseline, rating, [(0.5, 1), (0.5, 0)])
    report = scores.summary()
    early, late = report["periods"]
    # The two busy days give StatsEye a lower event mean, but the baseline wins by date.
    assert (report["brier"], report["baseline"]) == (9 / 32, 5 / 16)
    for part, busiest, brier, baseline, rating in [
        (report, "2025-01-01", 7 / 16, 5 / 16, 1 / 2),
        (early, "2025-01-01", 1 / 2, 3 / 8, 1 / 4),
        (late, "2025-01-04", 3 / 8, 1 / 4, 3 / 4),
    ]:
        assert part["by_date"] == dict(
            busiest=3,
            busiest_date=busiest,
            lightest=1,
            brier=brier,
            baseline=baseline,
            rating=rating,
        )


def test_balanced_schedules_have_exactly_the_same_means_under_both_weightings():
    scores = history.Scores()
    for day, loss in [("2025-01-01", 0.1), ("2025-01-02", 0.2)]:
        for _ in range(5):
            scores.add(day, loss, loss, loss, [(1, 1), (0, 0)])
    report = scores.summary()
    for part in [report, *report["periods"]]:
        daily = part["by_date"]
        assert daily["lightest"] == daily["busiest"] == 5
        assert daily["busiest_date"] == part["first"]
        for key in ("brier", "baseline", "rating"):
            assert daily[key] == part[key]


def test_top_pick_gaps_omit_whole_dates_and_weight_each_game_once():
    scores = history.Scores()
    # Two games on the first date, a tied pick on the second and a draw on the last.
    for day, outcomes in [
        ("2025-01-01", [(0.75, 1), (0.0, 0), (0.25, 0)]),
        ("2025-01-01", [(0.25, 1), (0.0, 0), (0.75, 0)]),
        ("2025-01-02", [(0.5, 1), (0.0, 0), (0.5, 0)]),
        ("2025-01-03", [(0.15, 0), (0.5, 1), (0.35, 0)]),
    ]:
        scores.add(day, 0.0, 0.0, 0.0, outcomes)
    report = scores.summary()
    early, late = report["periods"]
    assert early["top"] == dict(n=2, forecast=0.75, observed=1, tied=0)
    assert late["top"] == dict(n=2, forecast=0.5, observed=1.5, tied=1)
    # Early and late cancel. Dropping day 1 leaves +0.5 credit over two
    # games, dropping day 3 leaves -0.5 over three.
    top = report["top"]
    assert top["forecast"] == top["observed"] / top["n"] == 0.625
    assert top["leave_one_date"] == pytest.approx(dict(low=-1 / 6, high=0.25))
    assert early["pick_groups"]["tied"] is None
    assert late["pick_groups"] == {
        "single": dict(n=1, forecast=0.5, observed=1),
        "tied": dict(n=1, forecast=0.5, observed=0.5),
    }
    assert report["shared_wins"] == 0  # A draw is a single possible result.


def test_separate_pick_groups_even_when_the_overall_rate_matches_perfectly():
    scores = history.Scores()
    for day in range(1, 21):
        for _ in range(4):
            scores.add(f"2025-04-{day:02d}", 0.28, 0.3, 0.3, [(0.4, 1), (0.2, 0), (0.4, 0)])
        scores.add(f"2025-04-{day:02d}", 0.37, 0.3, 0.3, [(0.4, 0), (0.3, 0), (0.3, 1)])
    report = scores.summary()
    assert report["top"]["observed"] == 40
    assert report["top"]["forecast"] == pytest.approx(0.4)
    for part in [report, *report["periods"]]:
        groups = part["pick_groups"]
        assert groups["single"] == pytest.approx(dict(n=part["dates"], forecast=0.4, observed=0))
        assert groups["tied"] == pytest.approx(
            dict(n=4 * part["dates"], forecast=0.4, observed=2 * part["dates"])
        )


def test_paired_differences_match_direct_omission_for_each_period_and_both_references():
    rows = games(31)
    for day, row in zip((1, 1, 1, 1, 1, 1, 2, 3, 3, 4, 5), rows[20:], strict=True):
        row["date"] = f"2025-02-{day:02d}"
    report = check(rows[::-1], details=True)
    for part in [report, *report["periods"]]:
        events = [e for e in report["events"] if part["first"] <= e["date"] <= part["last"]]
        for key in ("rating", "baseline"):
            comp = part["comparisons"][key]
            pairs = [(e["date"], e["brier"] - e[key + "_error"]) for e in events]
            assert comp["difference"] == pytest.approx(mean(d for _, d in pairs))
            omitted = {date: mean(d for other, d in pairs if other != date) for date, _ in pairs}
            for edge, value in [("low", min(omitted.values())), ("high", max(omitted.values()))]:
                assert comp["omission"][edge] == pytest.approx(value)
                assert omitted[comp["omission"][edge + "_date"]] == pytest.approx(value)


def test_omitting_a_busy_day_preserves_small_differences_and_a_reversal():
    scores = history.Scores()
    for _ in range(200):
        scores.add("2025-04-01", 0, 0.25, 0.25, [(1.0, 1), (0.0, 0)])
    delta = 2**-50
    scores.add("2025-04-02", 0.25, 0.25, 0.25 - delta, [(0.5, 0), (0.5, 1)])
    report = scores.summary()
    assert report["comparisons"]["rating"]["omission"] == {
        "low": -0.25,
        "high": delta,
        "low_date": "2025-04-02",
        "high_date": "2025-04-01",
    }
    assert all(c["omission"] is None for p in report["periods"] for c in p["comparisons"].values())


def test_a_quiet_date_can_also_mask_a_reversal_smaller_than_rounding_in_the_total():
    scores = history.Scores()
    scores.add("2025-01-01", 0, 1, 1, [(1, 1), (0, 0)])
    delta = 2**-55
    scores.add("2025-01-02", 0.25, 0.25, 0.25 - delta, [(0.5, 0), (0.5, 1)])
    scores.add("2025-01-02", 0.25, 0.25, 0.25, [(0.5, 0), (0.5, 1)])
    omission = scores.summary()["comparisons"]["rating"]["omission"]
    assert omission["high_date"] == "2025-01-01"
    assert omission["high"] == delta / 2


def test_game_details_use_the_same_replay_and_keep_start_times_only_for_display(monkeypatch):
    rows = games(23)
    for row in rows[:21]:
        row.update(home_score="0", away_score="0")
    rows[5]["home_score"] = "1"
    rows[20].update(date="2025-01-21T09:30", neutral="1")
    rows[21].update(date="2025-01-21T18:45", home_score="1", away_score="0")
    rows.append(rows[0] | dict(home_score="", away_score=""))
    plain = check(rows)
    assert "events" not in plain
    issued = list(replay(rows, shown=True))
    passes = []

    def tracked(*args, **kwargs):
        passes.append(1)
        yield from replay(*args, **kwargs)

    monkeypatch.setattr(history, "replay", tracked)
    report = WORK["history"](rows[::-1])
    assert len(passes) == 1
    json.dumps(report, allow_nan=False)
    events = report.pop("events")
    assert report == plain
    assert [e["prior"] for e in events] == [20, 20, 22]
    assert [e["appearances"] for e in events] == [[8, None, 8], [8, None, 8], [9, None, 8]]
    assert [e["when"] for e in events] == [r["date"] for r in rows[20:23]]
    assert events[0]["picks"] == [1] and events[0]["credit"] == [0.0, 1.0, 0.0]
    assert events[0]["neutral"] and not events[1]["neutral"]
    for e, g in zip(events, issued, strict=True):
        assert e["date"] == g.date == e["when"][:10]
        assert e["event"] == "" and e["names"] == [g.home, "", g.away]
        assert e["credit"] == [float(i == g.outcome) for i in range(3)]
        for method, key in (("prediction", "brier"), ("rating", "rating_error"),
                            ("baseline", "baseline_error")):  # fmt: skip
            p = e[method]
            assert p == list(getattr(g, method))
            loss = (1 - 2 * p[g.outcome] + sum(x * x for x in p)) / 2
            assert e[key] == pytest.approx(loss)
    for method, key in (
        ("brier", "brier"),
        ("rating", "rating_error"),
        ("baseline", "baseline_error"),
    ):
        assert mean(e[key] for e in events) == pytest.approx(report[method])


def test_appearances_follow_the_side_across_venues_in_one_competition():
    rows = [r | {"competition": "Cup"} for r in games(20)]
    early = rows[0] | dict(date="2025-01-21T09:00", away="New", neutral="1")
    late = early | dict(date="2025-01-21T18:00", home="New", away="Ash", neutral="0")
    rows += [early, late, late | dict(date="2025-01-22", season="Next")]
    rows += [early | dict(date="2025-01-10", competition="League"),
             early | dict(date="2025-01-11", home_score="", away_score="")]  # fmt: skip
    first, second, after = check(rows[::-1], about="Cup", details=True)["events"]
    assert first["appearances"] == [8, None, 0]
    assert second["appearances"] == [0, None, 8]
    assert after["appearances"] == [2, None, 10]


def test_no_draws_still_counts_every_game_in_the_zero_chance_band():
    rows = [r | {"home_score": "2"} if r["home_score"] == r["away_score"] else r for r in games()]
    (band,) = check(rows)["calibration"]["draw"]
    # Without a draw so far one stays possible, until the file says that it is not.
    assert band["n"] == 7 and 0 < band["forecast"] < 0.02 and band["observed"] == 0
    report = check([r | {"decided": "1"} for r in rows])
    assert report["calibration"]["draw"] == [
        dict(low=0.0, high=0.2, n=report["scored"], forecast=0.0, observed=0)
    ]


@pytest.mark.parametrize("position", ["home", "away"])
def test_winner_order_warning_uses_every_date_of_the_selected_competition(position):
    rows = [r | dict(competition="Singles", neutral="1", home_score="0", away_score="0")
            | {position + "_score": "1"} for r in games(23)]  # fmt: skip
    other = [r | dict(competition="League") for r in games()]
    result = check(rows + other, "Singles")
    assert result["any_neutral"] and result["winner_position"] == position
    assert result["winner_order"] == dict(position=position, wins=23, draws=0)
    for i in (0, -1):
        different = list(rows)
        different[i] = rows[i] | {"home_score": "1", "away_score": "1"}
        result = check(different)
        assert not result["winner_position"]
        assert result["winner_order"] == dict(position=position, wins=22, draws=1)
        opposite = "away" if position == "home" else "home"
        different[i][opposite + "_score"] = "2"
        assert check(different)["winner_order"] is None


def test_few_decisive_results_do_not_trigger_the_order_warning():
    rows = [r | dict(home_score="1", away_score="0" if i < 19 else "1")
            for i, r in enumerate(games(26))]  # fmt: skip
    assert check(rows)["winner_order"] is None
    rows[-1]["away_score"] = "0"
    assert check(rows)["winner_order"] == dict(position="home", wins=20, draws=6)


def test_bands_keep_fractional_credit_for_shared_wins():
    bands = history.Bands()
    bands.add(0.3, 0.5)
    bands.add(0.25, 1)
    assert bands.rows() == [dict(low=0.2, high=0.4, n=2, forecast=0.275, observed=1.5)]


@pytest.mark.parametrize("offset, tied", [(0, True), (4e-13, True), (6e-13, False)])
def test_top_pick_averages_only_outcomes_within_tolerance_regardless_of_order(offset, tied):
    # The correct side has the lower forecast. The gap is twice the offset.
    outcomes = [(0.5 - offset, 1), (0, 0), (0.5 + offset, 0)]
    for order, best in ((outcomes, 2), (outcomes[::-1], 0)):
        picks = history.TopPicks()
        assert picks.add(order).indices == ([0, 2] if tied else [best])
        top = picks.summary()
        assert (top["n"], top["tied"], top["observed"]) == (1, int(tied), 0.5 if tied else 0)
        expected = 0.5 if tied else 0.5 + offset
        assert top["forecast"] == pytest.approx(expected, abs=1e-15, rel=0)
        (band,) = top["bands"]
        assert (band["low"], band["high"]) == (0.5, 0.6)


def test_top_pick_ranges_include_exact_thresholds_and_certainty():
    edges = (0, 0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1)
    picks = history.TopPicks()
    for p in (0.01, *edges[1:]):
        picks.add([(p, 1)] + [((1 - p) / 100, 0)] * 100)
    bands = picks.summary()["bands"]
    assert [b["low"] for b in bands] == list(edges[:-1])
    assert [b["high"] for b in bands] == list(edges[1:])
    assert [b["n"] for b in bands] == [1] * (len(edges) - 2) + [2]


def test_top_pick_can_be_a_draw_and_the_bands_reconstruct_the_match_totals():
    rows = games(34)
    for row in rows[:21]:
        row.update(home_score="0", away_score="0")
    rows[5]["home_score"] = "1"
    issued = list(replay(rows, shown=True))
    top = check(rows[::-1])["top"]
    # Rebuild from the probabilities, including draws as possible top choices.
    picks = [(max(g.prediction), g.prediction[g.outcome] == max(g.prediction)) for g in issued]
    assert issued[0].outcome == 1 and picks[0][1]
    assert top["tied"] == 0 and top["n"] == len(picks)
    assert top["forecast"] == pytest.approx(mean(p for p, _ in picks))
    assert top["observed"] == sum(hit for _, hit in picks)
    bands = top["bands"]
    assert len(bands) > 1
    assert sum(b["n"] for b in bands) == top["n"]
    assert sum(b["observed"] for b in bands) == top["observed"]
    assert sum(b["forecast"] * b["n"] for b in bands) / top["n"] == pytest.approx(top["forecast"])


@pytest.mark.parametrize("outcome, name", [(0, "home"), (1, "draw"), (2, "away")])
def test_each_boundary_starts_a_band_except_one_which_ends_the_last(monkeypatch, outcome, name):
    def issued(*args, **options):
        for i, p in enumerate((0.0, 0.2, 0.4, 0.6, 0.8, 1.0)):
            chances = [0.0, 0.0, 0.0]
            chances[outcome] = p
            chances[(outcome + 1) % 3] = 1 - p
            yield history.Checked(
                "2025-01-31",
                "Ash",
                "Elm",
                30,
                tuple(chances),
                (0.5, 0, 0.5),
                i % 3,
                False,
                (0.5, 0, 0.5),
            )

    monkeypatch.setattr(history, "replay", issued)
    bands = check([])["calibration"][name]
    assert [b["low"] for b in bands] == [0.0, 0.2, 0.4, 0.6, 0.8]
    assert [b["high"] for b in bands] == [0.2, 0.4, 0.6, 0.8, 1.0]
    assert [b["n"] for b in bands] == [1, 1, 1, 1, 2]
    assert [b["forecast"] for b in bands] == pytest.approx([0.0, 0.2, 0.4, 0.6, 0.9])
    assert sum(b["observed"] for b in bands) == 2
