"""Check the direction of head-to-head results from import through replay."""

import csv
import io

import pytest

pytest.importorskip("numpy")

from statseye import any_sport
from statseye.gui import answer, history
from statseye.gui.read import Refused, read, summary
from statseye.gui.samples import csv_of


@pytest.mark.parametrize(
    ("key", "one", "two", "winner"),
    [
        ("elapsed", "1:00.002", "60.001", "B"),
        ("elapsed", "60.1", "1:00.10", ""),
        ("elapsed", "59", "DNF", "A"),
        ("low_score", "-3", "-1", "A"),
        ("low_score", "DNF", "0", "B"),
        ("low_score", "0", "-0.0", ""),
    ],
)
def test_read_scores_in_the_original_order_and_preview_one_result(key, one, two, winner):
    header = f"date,home,away,home_{key},away_{key},neutral"
    data = f"{header}\n2025-01-01,A,B,{one},{two},1\n2025-01-02,B,A,,,1\n"
    file = read(data.encode())
    found = summary(file)
    assert found["ranked_by"] == key and found["preview"] == {
        "date": "2025-01-01",
        "sides": [("A", one), ("B", two)],
        "winner": winner,
    }
    assert found["extra"] == found["unused"] == [] and not found["told"]
    assert found["neutral"] and found["over"] == found["ahead"] == 1
    assert found["level"] == (not winner)
    assert any_sport.score(file.rows[0]) == {"A": 1, "B": -1, "": 0}[winner]
    assert any_sport.score(file.rows[1]) is None
    assert all(set(row) == set(found["columns"]) for row in file.rows)
    assert not any(k.endswith(key) for k in found["columns"])


def test_alternate_column_and_date_mapping_keep_the_selected_rule():
    raw = b"Day,Player1,Player2,Lane A,Lane B\n03/04/2025,A,B,6.89,7.23\n"
    with pytest.raises(Refused) as error:
        read(raw)
    form = error.value.more
    assert set(form["match_rules"]) == {"score", "elapsed", "low_score"}
    names = dict(form["near"], home_elapsed="Lane A", away_elapsed="Lane B")
    file = read(raw, names=names, way="dmy")
    assert file.preview["winner"] == "A"
    assert file.rows[0]["date"] == "2025-04-03"
    assert file.ranked_by == "elapsed"


@pytest.mark.parametrize(
    "columns",
    [
        "home_elapsed,away_low_score",
        "home_elapsed,away_elapsed,home_score,away_score",
        "home_elapsed,away_elapsed,Home Elapsed",
        "home_elapsed,away_elapsed,home_elapsed",
        "home_low_score,away_score",
    ],
)
def test_mixed_and_duplicated_result_columns_are_rejected(columns):
    with pytest.raises(Refused, match="one result pair"):
        read(f"date,home,away,{columns}\n2025-01-01,A,B,1,2\n".encode())


@pytest.mark.parametrize("cells", ["6.9,", "6.9,0", "DNF,dnf", "fall,6", "6,NaN", "inf,5"])
def test_unclear_result_never_creates_a_future_match_or_gives_away_the_win(cells):
    data = (
        f"date,home,away,home_elapsed,away_elapsed\n2025-01-01,A,B,5,6\n\n2025-01-02,B,A,{cells}\n"
    )
    with pytest.raises(Refused, match="elapsed on line 4"):
        read(data.encode())


def test_climbing_forecasts_and_replay_equal_manually_scored_games():
    data = csv_of("climbing")
    rows = list(csv.DictReader(io.StringIO(data)))
    assert len(rows) == 60 and "DNF" in data
    reference = []
    for row in rows:
        a, b = row.pop("home_elapsed"), row.pop("away_elapsed")
        # Seconds have a fixed width in this example. DNF sorts after a time.
        reference.append(
            row
            | dict(home_score=str(int(a < b)) if a else "", away_score=str(int(b < a)) if b else "")
        )
    imported = read(data.encode())
    assert imported.rows == reference
    forecast = answer.who(imported.rows)
    assert forecast.coming() == answer.who(reference).coming()
    assert not forecast.coming()["margin"] and ", by " not in forecast.coming()["text"]
    assert forecast.one(0)["total"] is None
    assert list(history.replay(imported.rows)) == list(history.replay(reference))
