"""What is told of other leagues beside "Never measured", and where."""

import json

import pytest

pytest.importorskip("numpy")

from research.owned import evaluate  # noqa: E402
from research.owned import others as making  # noqa: E402
from statseye.engine.season import others, own, places, trust  # noqa: E402
from statseye.engine.season.application import Application  # noqa: E402
from tests.test_engine_season_own import league  # noqa: E402


def test_what_is_told_is_what_was_counted():
    told = others.told()
    assert json.loads(others.COUNTED.read_text("utf-8")) == making.made()
    assert [(x["what"], x["share"]) for x in told["lines"]] == [
        (what, share) for what in others.ASKS for share in others.GONE]  # fmt: skip
    # The page gives each question one word, and one star to what is not clearly nearer.
    for what in others.ASKS:
        assert len({x["word"] for x in told["lines"] if x["what"] == what}) == 1
    assert all(x[w][0] < 0 for x in told["lines"] for w in ("alike", "carried"))
    assert sum(told["over"].values()) == 91 and told["seasons"] == 93


def test_what_went_less_well_is_what_was_counted():
    lines = json.loads(evaluate.RESULTS.read_text("utf-8"))["lines"]
    of = {(x["scope"], x["what"], x["share"]): x for x in lines}
    over = lambda *k: 100 * (of[k]["score"] / of[k]["right"] - 1)  # noqa: E731
    pct = lambda x: f"{100 * x['said']:.0f}, {100 * x['held'] / x['answers']:.0f}"  # noqa: E731
    text = " ".join(others.LESS)
    assert [round(over("all", "last", s)) for s in (0.1, 0.5, 0.9)] == [6, 13, 30]
    assert max(over("all", "last", s) for s in (0.25, 0.75)) < 5
    assert "6%, 13% and 30%" in text and "5 to 24%" in text
    top = [over("basketball", "top", s) for s in others.GONE]
    assert (round(min(top)), round(max(top))) == (5, 24)
    assert pct(of["American football", "points", 0.1]) == "86, 79"
    assert pct(of["basketball", "points", 0.5]) == "85, 80"
    assert "86% stated, 79% held" in text and "85% and 80%" in text


def test_only_a_file_of_ones_own_is_told_of_it_and_it_stays_never_measured(tmp_path):
    app = Application([own.place(league()), places.league(tmp_path / "made-up")])
    mine, made_up = (app.select({"sport": p.sport, "competition": p.competition})
                     for p in app.places.values())  # fmt: skip
    board = trust.board(app, mine)
    assert board["others"] == others.told() and board["here"] is None
    assert board["why"] == "no season of this competition was ever counted"
    assert trust.look(app, app.place(mine), "winner", 1)["word"] == "never"
    assert "others" not in trust.board(app, made_up) and "others" not in trust.board(app)
