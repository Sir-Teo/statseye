"""Race checks use earlier days only and count each field once, including ties."""

import json
from math import exp

import pytest

pytest.importorskip("numpy")

from statseye import any_race, race
from statseye.gui import race_history
from statseye.gui.race_history import check, replay
from statseye.gui.read import Refused, read, summary
from statseye.gui.samples import written
from statseye.gui.work import WORK


def field(day, places, event="Sprint", time=""):
    return [
        dict(date=f"2025-01-{day:02d}{time}", race=event, name=name, place=str(place))
        for name, place in zip("ABCDE", places, strict=False)
    ]


def past(n=10):
    return [row for day in range(1, n + 1) for row in field(day, (1, 2, 3))]


def test_nonfinite_places_cannot_turn_a_dnf_into_an_upcoming_race():
    header = b"date,race,name,place\n"
    complete = b"2025-01-03,B,Fir,0\n2025-01-03,B,Oak,2\n"
    invalid = b"2025-01-02,A,Fir,inf\n2025-01-02,A,Oak,DNF\n"
    with pytest.raises(Refused, match="place on line 2"):
        read(header + invalid + complete)
    unscored = b"2025-01-02,A,Fir,\n2025-01-02,A,Oak,\n"
    file = read(header + unscored + complete)
    assert summary(file)["over"] == summary(file)["ahead"] == 1
    assert [p for _, p in any_race.read(file.rows)] == [{}, {"Fir": 0, "Oak": 2}]


def test_earlier_races_need_a_result_and_a_later_day_to_check():
    for rows in (
        [],
        past(10),
        past(10) + field(10, (1, 2), "Final"),
        past(10) + field(11, ("", "DNF")) + field(12, (1,)),
    ):
        with pytest.raises(ValueError, match="10 earlier races"):
            check(rows)


def test_shared_first_and_nonfinishers_count_against_the_whole_field():
    # The second race is smaller. It should have the same weight as the first.
    first = field(11, (1, "DNF", 1, ""))
    second = field(11, ("DNF", 1), "Trial")
    rows = past() + first + second
    report = check(rows)
    json.dumps(report, allow_nan=False)
    assert report["kind"] == "race_history"
    assert (report["warmup"], report["scored"], report["entries"], report["ties"]) == (10, 2, 6, 1)
    assert report["first"] == report["last"] == "2025-01-11"
    assert report["dates"] == 1 and report["periods"] == []
    assert report["top"]["leave_one_date"] is None
    daily = report["by_date"]
    assert daily["lightest"] == daily["busiest"] == 2
    assert daily["busiest_date"] == report["first"]
    for key in ("brier", "rating", "baseline"):
        assert daily[key] == report[key]
    # Compute the expected losses independently using the underlying race model.
    history, _ = any_race.split(any_race.read(past()))
    model = race.fit(history).model()
    records = []
    for rows_, credits in ((first, [0.5, 0, 0.5, 0]), (second, [0, 1])):
        ((event, _),) = any_race.read(rows_)
        probs = model.forecast(event).win
        assert sum(probs.values()) == pytest.approx(1)
        records.extend(zip(probs.values(), credits, strict=True))
    assert report["brier"] == pytest.approx(sum((p - y) ** 2 for p, y in records) / 4)
    assert report["baseline"] == pytest.approx((0.125 + 0.25) / 2)
    first_race, second_race = replay(rows)
    losses = []
    for result in (first_race, second_race):
        losses.append(
            sum(
                (p - (starter in result.winners) / len(result.winners)) ** 2
                for starter, p in result.rating.items()
            )
            / 2
        )
    assert report["rating"] == pytest.approx(sum(losses) / 2)
    bands = report["calibration"]["winner"]
    assert sum(b["n"] for b in bands) == 6
    assert sum(b["observed"] for b in bands) == pytest.approx(2)
    for b in bands:
        band = [(p, y) for p, y in records if b["low"] <= p < b["high"]]
        assert b["n"] == len(band)
        assert b["forecast"] == pytest.approx(sum(p for p, _ in band) / len(band))
        assert b["observed"] == pytest.approx(sum(y for _, y in band))


def test_same_day_results_are_unavailable_even_when_start_times_are_known():
    early = field(11, (1, 2, 3), "Heat", "T09:00")
    later = field(11, (2, 1, 3), "Final", "T16:00")
    changed = field(11, ("DNF", 2, 1), "Heat", "T09:00")
    last = field(12, (2, 3, 1))
    original = list(replay(past() + early + later + last))
    other = list(replay(past() + changed + later + last))
    assert [r.prior for r in original] == [10, 10, 12]
    assert [r.prediction for r in original[:2]] == [r.prediction for r in other[:2]]
    assert original[2].prediction != other[2].prediction


def test_first_nonfinish_enables_dropout_on_the_next_date_without_delaying_regular_fits():
    first = field(11, ("DNF", 1, 2), "Heat", "T09:00")
    second = field(11, (1, 2, 3), "Final", "T18:00")
    rows = past() + first + second + field(12, (2, 1, 3)) + field(13, (1, 2, 3))
    log = []
    early, late, following, regular = replay(rows, log.append)
    assert early.prediction == late.prediction
    assert log == [f"Learning from {n} of 14 completed races" for n in (10, 12, 13)]
    history = race_history._past(rows, "")
    for result in (following, regular):
        model = race.fit(history[: result.prior]).model()
        prediction = model.forecast(history[result.prior].race)
        assert prediction.out["A"] > 0
        assert result.prediction == pytest.approx(prediction.win)


def test_a_large_event_earlier_in_the_alphabet_cannot_change_a_same_day_forecast():
    def forecast(title):
        other = [
            dict(date="2025-01-11", race=title, name=f"New {i}", place=str(i))
            for i in range(1, 201)
        ]
        events = replay(past() + other + field(11, (2, 3, 1)))
        return next(r for r in events if r.event.endswith(" Sprint"))

    earlier = forecast("Open")
    later = forecast("Trial")
    assert earlier.prior == later.prior == 10
    assert earlier.prediction == later.prediction


@pytest.mark.parametrize("places", [(1, 3, 1), (3, 1, 1)])
def test_tied_favourites_share_one_pick_even_when_a_winner_also_ties(places):
    # A and B always shared first. Only one of them shares first with C today.
    rows = [r for day in range(1, 11) for r in field(day, (1, 1, 3))] + field(11, places)
    (event,) = replay(rows)
    a, b, c = (event.prediction[name] for name in "ABC")
    assert abs(a - b) <= 1e-12 and a > c
    report = check(rows[::-1])
    top = report["top"]
    assert (top["n"], top["tied"], report["ties"]) == (1, 1, 1)
    assert top["forecast"] == pytest.approx((a + b) / 2)
    assert top["observed"] == top["bands"][0]["observed"] == 0.25  # Half of a shared win.
    assert report["pick_groups"]["single"] is None
    assert report["pick_groups"]["tied"] == pytest.approx(
        dict(n=1, forecast=(a + b) / 2, observed=0.25)
    )
    assert report["shared_wins"] == 1


def test_a_large_field_of_newcomers_has_one_pick_and_sub_percent_win_chances():
    final = [
        dict(date="2025-01-11", race="Final", name=f"New {i}", place=str(i))
        for i in range(1, 102)
    ]
    report = check(past() + final)
    (band,) = report["calibration"]["winner"]
    assert (band["low"], band["high"], band["n"], band["observed"]) == (0.005, 0.01, 101, 1)
    assert band["forecast"] == pytest.approx(1 / 101)
    top = report["top"]
    assert top["n"] == top["tied"] == 1
    assert (top["forecast"], top["observed"]) == pytest.approx((1 / 101, 1 / 101))
    assert top["bands"][0]["low"] == 0 and top["bands"][0]["high"] == 0.02


def test_field_details_preserve_entrant_order_and_credit_in_the_same_fit(monkeypatch):
    rows = [r for day in range(1, 11) for r in field(day, (1, 1, 3))]
    rows += field(11, (1, 3, 1), "Heat", "T09:00") + field(11, ("DNF", 1), "Final", "T15:00")
    rows += field(12, (1, 2, 3)) + field(13, ("", "", ""))
    plain, issued = check(rows), list(replay(rows))
    assert "events" not in plain
    fits = []

    def tracked(past):
        fits.append(len(past))
        return fit(past)

    fit = race.fit
    monkeypatch.setattr(race, "fit", tracked)
    report = WORK["race_history"](rows[::-1])
    assert fits == [10, 12]  # Initial fit and first DNF. Details require no separate replay.
    json.dumps(report, allow_nan=False)
    events = report.pop("events")
    assert report == plain
    assert [e["prior"] for e in events] == [10, 10, 12]
    assert [e["appearances"] for e in events] == [[10, 10, 10], [10, 10], [12, 12, 11]]
    assert events[0]["event"] == "2025-01-11T09:00 Heat"
    assert events[0]["picks"] == [0, 1] and events[0]["credit"] == [0.5, 0, 0.5]
    assert events[1]["credit"] == [0, 1]  # A non-finisher is still a starter.
    for e, r in zip(events, issued, strict=True):
        assert e["date"] == r.date and e["event"] == r.event
        assert e["names"] == list(r.prediction)
        assert e["prediction"] == list(r.prediction.values())
        assert e["rating"] == [r.rating[n] for n in e["names"]]
        assert e["baseline"] == [1 / len(e["names"])] * len(e["names"])
        for method, key in (("prediction", "brier"), ("rating", "rating_error"),
                            ("baseline", "baseline_error")):  # fmt: skip
            pairs = zip(e[method], e["credit"], strict=True)
            assert e[key] == pytest.approx(sum((p - y) ** 2 for p, y in pairs) / 2)
    observed = sum(sum(e["credit"][i] for i in e["picks"]) / len(e["picks"]) for e in events)
    assert observed == pytest.approx(report["top"]["observed"])
    early, late = report["periods"]
    assert (early["top"]["n"], late["top"]["n"]) == (2, 1)
    # Heat and final share a calendar date despite their different times and field sizes.
    # Equal-chance errors are 1/12 (shared first), 1/4 and 1/3.
    daily = report["by_date"]
    assert (daily["busiest_date"], daily["busiest"], daily["lightest"]) == ("2025-01-11", 2, 1)
    assert report["baseline"] == pytest.approx(2 / 9)
    assert daily["baseline"] == pytest.approx(1 / 4)
    for key in ("brier", "rating", "baseline"):
        assert daily[key] == pytest.approx((early[key] + late[key]) / 2)
    # Two tied favourites share the pick in both fields. In the heat one
    # shares first place. In the final one wins outright.
    assert early["top"]["observed"] == 0.25 + 0.5
    for part, fields in [(report, events), (early, events[:2]), (late, events[2:])]:
        assert part["shared_wins"] == sum(max(e["credit"]) < 1 for e in fields)
        for key in ("single", "tied"):
            group = [e for e in fields if (len(e["picks"]) == 1) == (key == "single")]
            if group:
                credit = sum(
                    sum(e["credit"][i] for i in e["picks"]) / len(e["picks"]) for e in group
                )
                assert part["pick_groups"][key]["observed"] == pytest.approx(credit)
            else:
                assert part["pick_groups"][key] is None
    for period, group in ((early, events[:2]), (late, events[2:])):
        picks = period["top"]
        assert picks["tied"] == sum(len(e["picks"]) > 1 for e in group)
        expected = sum(max(e["prediction"]) for e in group) / len(group)
        assert picks["forecast"] == pytest.approx(expected)
    gaps = [p["top"]["observed"] / p["scored"] - p["top"]["forecast"] for p in (early, late)]
    assert report["top"]["leave_one_date"] == pytest.approx(dict(low=min(gaps), high=max(gaps)))


def test_field_appearances_count_starts_including_dnfs_only_on_earlier_dates():
    rows = past(9) + field(10, (1, 2, 3, "DNF", "DNS"))
    rows += field(10, ("", "", "", "", ""), "Postponed")
    rows += field(11, (1, 2, 3, "DNS", "DNF"), "Heat", "T09:00")
    rows += field(11, (1, "DNS", "DNF", 2, 3), "Final", "T16:00")
    rows += field(12, (1, 2, 3, 4, 5))
    cup = [r | {"competition": "Cup"} for r in rows]
    other = [r | {"competition": "League"} for r in field(10, (1, 2, 3, 4, 5))]
    file = read(written(other + cup[::-1]).encode())
    early, late, after = check(file.rows, about="Cup", details=True)["events"]
    assert early["names"] == list("ABCE") and early["appearances"] == [10, 10, 10, 0]
    assert late["names"] == list("ACDE") and late["appearances"] == [10, 10, 1, 0]
    assert after["names"] == list("ABCDE") and after["appearances"] == [12, 11, 12, 2, 2]


def test_field_band_boundaries_include_the_lower_edge_and_every_win(monkeypatch):
    edges = (0, 0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.6, 0.8, 1)

    def issued(*args, **kwargs):
        for i, p in enumerate(edges):
            prediction = {"A": p, "B": 1 - p}
            yield race_history.Checked(
                "2025-01-11", str(i), 10, prediction, frozenset({"A"}), {"A": 0.5, "B": 0.5}
            )

    monkeypatch.setattr(race_history, "replay", issued)
    report = check([])
    bands = report["calibration"]["winner"]
    assert [b["low"] for b in bands] == list(edges[:-1])
    assert [b["high"] for b in bands] == list(edges[1:])
    # A wins every event. Its forecasts are exactly the edges, including 0 and 1.
    assert [b["observed"] for b in bands] == [1] * (len(edges) - 2) + [2]
    assert sum(b["n"] for b in bands) == report["entries"] == 2 * len(edges)
    assert sum(b["forecast"] * b["n"] for b in bands) == pytest.approx(report["scored"])


def test_rating_uses_all_places_and_keeps_new_starters_at_zero_across_seasons():
    rows = [r | dict(name="Other " + r["name"]) for r in past(9)]
    rows += field(10, (1, 1, 3, "DNF", ""))
    final = field(11, (1, 2, 3, 4, 5))
    final.append(final[-1] | dict(name="F", place="6"))
    (result,) = replay(rows + [r | dict(season="New") for r in final])
    # A and B beat three and tied once. C split wins and losses. D and E
    # tied for last. F hasn't appeared before.
    weights = dict(A=exp(3 / 8), B=exp(3 / 8), C=1, D=exp(-3 / 8), E=exp(-3 / 8), F=1)
    total = sum(weights.values())
    assert result.rating == pytest.approx({n: w / total for n, w in weights.items()})


def test_rating_uses_frozen_expectations_for_both_starts_on_one_day():
    rows = [r | dict(name="Other " + r["name"]) for r in past(9)]
    rows += field(10, (1, 2))
    rows += field(11, (1, 2), "Heat", "T09:00") + field(11, (2, 1), "Final", "T16:00")
    early, later, following = replay(rows + field(12, (2, 1)))
    p = 1 / (1 + exp(-1))  # After A's first win, the ratings are +0.5 and -0.5.
    assert early.rating == later.rating == pytest.approx({"A": p, "B": 1 - p})
    # A's two changes are (1 - p) and -p. B receives the opposite changes.
    gap = 1 + 2 * (1 - 2 * p)
    assert following.rating["A"] == pytest.approx(1 / (1 + exp(-gap)))


def test_optional_columns_future_races_and_row_order_do_not_affect_the_check():
    rows = past(14)
    changed = [r | dict(known_grid=r["place"], crew=r["place"], on="road") for r in rows]
    changed += field(15, ("", "", "")) + field(16, ("DNF", "DNF"))
    assert list(replay(rows)) == list(replay(changed[::-1]))


def test_refits_only_use_results_already_available(monkeypatch):
    fit, used = race.fit, []

    def record(history):
        used.append(len(history))
        assert all(
            not r.race.on and not r.race.facts and not any(r.race.entries.values()) for r in history
        )
        return fit(history)

    monkeypatch.setattr(race, "fit", record)
    rows = [r | dict(on="oval", known_rank="5", team="Green") for r in past(14)]
    rows += field(14, (2, 1, 3), "Second")
    report = check(rows)
    assert used == [10, 13]
    assert report["scored"] == 5
    early, late = report["periods"]
    assert early["dates"] == late["dates"] == 2
    assert (early["scored"], late["scored"]) == (2, 3)
    for key in ("brier", "rating", "baseline"):
        assert report[key] == pytest.approx((2 * early[key] + 3 * late[key]) / 5)
