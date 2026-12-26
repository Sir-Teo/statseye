"""A date, event name and starter can all recur in another competition."""

import pytest

pytest.importorskip("numpy")

from statseye.gui.read import Refused, read, summary


@pytest.mark.parametrize(
    ("column", "values"),
    [
        ("place", ("1", "2", "2", "1")),
        ("high_score", ("97", "20", "95", "32")),
        ("low_score", ("65", "89", "70", "86")),
        ("elapsed", ("1:01", "55", "63", "54")),
    ],
)
def test_each_competition_has_its_own_fields_and_latest_results(column, values):
    a, b, c, d = values
    raw = (
        f"date,race,name,{column},Competition,on,team\n"
        f"2025-03-02,Final,A,{a}, West ,road,Red\n"
        f"2025-03-02,Final,A,{b},East,track,Blue\n"
        f"2025-03-02,Final,B,{c},West,road,Blue\n"
        f"2025-03-02,Final,B,{d}, East ,track,Red\n"
        f"2025-03-02,Final,B,{c},West,road,Blue\n"  # An exact duplicate within West.
        "2025-03-02,Final,A,,North,snow,Red\n"
        "2025-03-02,Final,C,,North,snow,Blue\n"
        "2025-04-01,Next,C,,West,oval,Blue\n"
        "2025-04-01,Next,D,,West,oval,Red\n"
        "2025-01-01,First,A,4,East,track,Blue\n"
        "2025-01-01,First,B,5,East,track,Red\n"
    )
    file = read(raw.encode())
    assert file.lines == [2, 3, 4, 5, 7, 8, 9, 10, 11, 12]
    assert len(file.told) == 1 and file.told[0]["lines"] == [6]
    assert [r["competition"] for r in file.rows[:4]] == ["West", "East", "West", "East"]
    assert [r["place"] for r in file.rows[:6]] == ["1", "2", "2", "1", "", ""]
    found = summary(file)
    assert found["competitions"] == ["East", "North", "West"]
    assert (found["races"], found["over"], found["ahead"], found["sides"]) == (5, 3, 2, 4)
    assert (found["from"], found["to"], found["until"]) == (
        "2025-01-01",
        "2025-03-02",
        "2025-04-01",
    )
    assert found["extra"] == ["team"]
    assert "competition" in found["columns"] and not found["unused"]
    assert file.preview is None and "preview" not in found

    groups = found["by_competition"]
    for label in found["competitions"]:
        # The same summary and preview as opening just that competition, even
        # with the same starter on the same day in an upcoming event elsewhere.
        header, *rows = raw.splitlines()
        only = [line for line in rows if line.split(",")[4].strip() == label]
        alone = summary(read("\n".join([header, *only]).encode()))
        keys = {"races", "over", "ahead", "sides", "from", "to", "until", "on"}
        if column != "place":
            keys.add("preview")
        assert groups[label] == {key: alone[key] for key in keys}
        assert alone["by_competition"] == {label: groups[label]}
    assert groups["West"]["on"] == ["oval", "road"]
    assert groups["East"]["to"] == "2025-03-02"
    assert groups["North"]["over"] == 0 and groups["North"]["until"] == "2025-03-02"
    if column == "place":
        assert "ranked_by" not in found
    else:
        assert found["ranked_by"] == column
        assert groups["North"]["preview"] is None
        assert groups["West"]["preview"]["leaders"] == [(1, "A", a), (2, "B", c)]
        assert groups["East"]["preview"]["leaders"] == [(1, "B", d), (2, "A", b)]


@pytest.mark.parametrize("column", ["place", "elapsed"])
def test_unnamed_events_keep_their_summary_and_reject_partly_named_files(column):
    raw = f"date,race,name,{column}\n2025-02-01,Cup,A,1\n2025-02-01,Cup,B,2\n"
    with_labels = (
        f"date,race,name,{column},competition\n2025-02-01,Cup,A,1,   \n2025-02-01,Cup,B,2,\n"
    )
    plain = summary(read(raw.encode()))
    assert "competitions" not in plain and "by_competition" not in plain
    blank = summary(read(with_labels.encode()))
    assert blank == plain | {"columns": [*plain["columns"], "competition"]}
    with pytest.raises(Refused, match="competition"):
        read(with_labels.replace("   ", "Open").encode())


@pytest.mark.parametrize("column", ["place", "elapsed"])
def test_single_starters_do_not_count_or_displace_a_preview(column):
    raw = (
        f"date,race,name,{column},competition,on\n"
        "2025-01-01,First,A,1,East,track\n"
        "2025-01-01,First,B,DNF,East,track\n"
        "2025-02-01,Cup,C,1,East,road\n"
        "2025-02-01,Cup,D,1,West,road\n"
        "2025-03-01,Next,E,,West,road\n"
    )
    found = summary(read(raw.encode()))
    east, west = (found["by_competition"][label] for label in ("East", "West"))
    for info in (found, east):
        assert (info["races"], info["over"], info["ahead"], info["sides"]) == (1, 1, 0, 2)
        assert info["from"] == info["to"] == "2025-01-01" and not info["until"]
        assert info["on"] == ["track"]
    assert west["races"] == west["over"] == west["ahead"] == west["sides"] == 0
    assert not any(west[key] for key in ("from", "to", "until", "on"))
    if column == "elapsed":
        assert east["preview"]["event"] == "First"
        assert east["preview"]["finishers"] == 1
        assert west["preview"] is None


def test_another_competitions_winner_cannot_make_a_dnf_valid():
    raw = (
        b"date,race,name,elapsed,competition\n"
        b"2025-01-01,Cup,A,52,West\n2025-01-01,Cup,B,54,West\n"
        b"2025-01-01,Cup,A,DNF,East\n2025-01-01,Cup,B,,East\n"
    )
    with pytest.raises(Refused, match="DNF"):
        read(raw)
