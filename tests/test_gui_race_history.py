"""Race checks use earlier days only and count each field once, including ties."""

import json

import pytest

pytest.importorskip("numpy")

from statseye import any_race, race
from statseye.gui.race_history import check, replay
from statseye.gui.read import read, summary


def field(day, places, event="Sprint", time=""):
    return [
        dict(date=f"2025-01-{day:02d}{time}", race=event, name=name, place=str(place))
        for name, place in zip("ABCDE", places, strict=False)
    ]


def past(n=10):
    return [row for day in range(1, n + 1) for row in field(day, (1, 2, 3))]


def test_only_finite_places_mark_races_as_finished_on_the_page():
    file = read(
        b"date,race,name,place\n2025-01-02,A,Fir,inf\n2025-01-02,A,Oak,DNF\n"
        b"2025-01-03,B,Fir,0\n2025-01-03,B,Oak,2\n",
        "places.csv",
    )
    assert file.told[0]["lines"] == [2]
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
