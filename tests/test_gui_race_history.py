"""Race checks use earlier days only and count each field once, including ties."""

import json
from math import exp

import pytest

pytest.importorskip("numpy")

from statseye import any_race, race
from statseye.gui.race_history import check, replay
from statseye.gui.read import Refused, read, summary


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
