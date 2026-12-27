"""Freeze on the issue date. Evaluate the saved probabilities without re-learning."""

import json
import math
import subprocess
import sys
import threading
from datetime import UTC, datetime
from http.client import HTTPConnection
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye import adaptive, cli, rounds
from statseye.core import canonical, digest
from statseye.gui.league import forecast
from statseye.gui.read import read
from statseye.gui.server import Server

HEADER = "date,competition,season,home,away,home_score,away_score,neutral\n"
PAST = "".join(f"2025-01-0{i},Cup,S1,A,B,{i % 2},{1 - i % 2},0\n" for i in range(1, 7))
PAST += "2025-01-07,Cup,S1,C,B,1,0,0\n"
FIXTURES = (
    "2025-01-10,Cup,S1,新,A,,,1\n"
    "2025-01-11,Cup,S1,B,C,,,0\n"
    "2025-01-12,Cup,S1,新,C,,,0\n"
    "2025-01-13,Cup,S1,A,B,,,0\n"
)
FINALS = (
    "2025-01-10,Cup,S1,新,A,1,0,1\n"
    "2025-01-11,Cup,S1,B,C,1,1,0\n"
    "2025-01-12,Cup,S1,新,C,1,2,0\n"
    "2025-01-13,Cup,S1,A,B,2,1,0\n"
)
SETTINGS = dict(sport="soccer", draws="auto", promotion=False)


def file(data):
    return read((HEADER + data).encode(), "games.csv")


def save(data=PAST + FIXTURES, settings=SETTINGS, **kwargs):
    opened = file(data)
    return rounds.issue(opened, forecast(opened.rows, **settings), **settings, **kwargs)


@pytest.fixture
def clock(monkeypatch):
    def change(day, hour=0):
        monkeypatch.setattr(rounds, "_now", lambda: datetime(2025, 1, day, hour, tzinfo=UTC))

    change(9, 23)
    return change


def test_forecasts_use_one_cutoff_and_survive_without_the_model(clock, monkeypatch):
    record = save()
    assert record["mode"] == "prospective"
    assert record["saved_at"] == "2025-01-09T23:00:00.000000Z"
    assert record["through"] == "2025-01-07" and record["prior"] == 7
    assert record["about"] == "Cup" and record["version"]
    assert [(g["home_games"], g["away_games"]) for g in record["games"]] == [
        (0, 6),
        (7, 1),
        (0, 1),
        (6, 7),
    ]
    baseline = adaptive.upcoming(file(PAST + FIXTURES).rows, **SETTINGS)
    for g, expected in zip(record["games"], baseline, strict=True):
        ps = g["probabilities"]
        assert ps["blend"] == [expected[k] for k in ("win", "level", "lose")]
        assert (ps["blend"] != ps["challenger"]) == (g["date"] == "2025-01-10")
        assert ps["blend"][1] == ps["challenger"][1]
    text = canonical(record)
    assert rounds.grade(file(FIXTURES), [text])["unplayed"] == 4
    with pytest.raises(ValueError, match="future"):
        rounds.grade(file(FINALS), [text])

    clock(13)
    monkeypatch.setattr(adaptive.Adaptive, "__init__", lambda *a, **kw: pytest.fail("refit"))
    report = rounds.grade(file(FINALS), ["\ufeff" + text])
    assert report["scored"] == 4 and report["changed"] == 1
    assert [g["outcome"] for g in report["games"]] == ["home", "draw", "away", "home"]
    assert {k: v["n"] for k, v in report["groups"].items()} == dict(
        all=4, early=4, changed=1, debut=1, limited=1, both_new=1, established=1
    )
    for method in rounds.METHODS:
        pairs = [
            (g["probabilities"][method], y)
            for g, y in zip(record["games"], (0, 1, 2, 0), strict=True)
        ]
        metrics = report["groups"]["all"][method]
        assert metrics["brier"] == pytest.approx(
            sum(1 - 2 * p[y] + sum(x * x for x in p) for p, y in pairs) / 8
        )
        assert metrics["log"] == pytest.approx(
            -sum(math.log(max(p[y], 1e-9)) for p, y in pairs) / 4
        )
        assert metrics["accuracy"] == pytest.approx(
            sum((p[y] == max(p)) / p.count(max(p)) for p, y in pairs) / 4
        )


def test_fractional_picks_and_surprise_draw_under_no_draw_rule(clock):
    record = save(settings=SETTINGS | dict(draws="never"), practice=True)
    for g in record["games"]:
        g["probabilities"]["quick"] = [0.5, 0, 0.5]
    report = rounds.grade(file(FINALS), [reseal(record)])
    assert report["groups"]["all"]["quick"]["accuracy"] == 3 / 8
    assert report["groups"]["all"]["quick"]["log"] == pytest.approx(-math.log(0.5**3 * 1e-9) / 4)
    assert any("tied" in text for text in report["warnings"])
    assert any("Practice" in text for text in report["warnings"])


def test_date_gate_and_strict_separation(clock):
    before = save()
    clock(7)
    with pytest.raises(ValueError, match="clock"):
        rounds.grade(file(FIXTURES), [canonical(before)])
    clock(6)
    with pytest.raises(ValueError, match="future"):
        save()
    clock(10)
    with pytest.raises(ValueError, match="after today"):
        save()
    with pytest.raises(ValueError, match="upcoming"):
        save(day="2025-02-01")
    assert len(save(day="2025-01-11")["games"]) == 1
    for alternate in [
        save(practice=True),
        save(settings=SETTINGS | dict(draws="allowed"), day="2025-01-11"),
        save(settings=SETTINGS | dict(promotion=True), day="2025-01-11"),
        save(settings=SETTINGS | dict(sport="other"), day="2025-01-11"),
        save(data=(PAST + FIXTURES).replace("Cup", "Other"), day="2025-01-11"),
    ]:
        with pytest.raises(ValueError, match="same competition"):
            rounds.grade(file(FIXTURES), [canonical(before), canonical(alternate)])
    with pytest.raises(ValueError, match="after|earlier"):
        save(PAST + FIXTURES.replace("01-10", "01-07"), practice=True)


def test_overlap_counts_once_and_order_does_not_select_a_winner(clock):
    first = canonical(save())
    one = canonical(save(day="2025-01-11"))
    another = PAST + "2025-01-08,Cup,S1,C,B,3,1,0\n" + FIXTURES
    simultaneous = canonical(save(data=another))
    with pytest.raises(ValueError, match="same save time"):
        rounds.grade(file(FIXTURES), [one, simultaneous])
    clock(10)
    later = canonical(save(data=another, day="2025-01-11"))
    clock(13)
    for other in (one, later, first):
        forward = rounds.grade(file(FINALS), [first, other])
        assert forward == rounds.grade(file(FINALS), [other, first])
        assert forward["scored"] == 4 and forward["repeated"] == (4 if other == first else 1)
        assert forward["groups"] == rounds.grade(file(FINALS), [first])["groups"]
        assert {g["prior"] for g in forward["games"]} == {7}


def test_results_match_exactly_and_reject_ambiguous_play(clock):
    first = canonical(save())
    clock(15)
    row = FINALS.splitlines()[0] + "\n"
    partial = row + FIXTURES.splitlines()[1] + "\n" + FINALS.replace("Cup", "Another")
    report = rounds.grade(file(partial), [first])
    assert (report["scored"], report["unplayed"], report["unmatched"]) == (1, 1, 2)
    for mismatch in (
        row.replace("新,A", "A,新"),
        row.replace("01-10", "01-14"),
        row.replace("新", "New"),
    ):
        assert rounds.grade(file(mismatch), [first])["unmatched"] == 4
    for bad in [
        row + row,
        row.replace("S1", "S2"),
        row.replace(",0,1\n", ",0,0\n"),
        FINALS + "oops,Cup,S1,A,B,1,0,0\n",
    ]:
        with pytest.raises(ValueError):
            rounds.grade(file(bad), [first])
    with pytest.raises(ValueError, match="Ambiguous"):
        save(PAST + FIXTURES * 2, practice=True)


def reseal(record):
    record.pop("id")
    record["id"] = digest(canonical(record))
    return canonical(record)


@pytest.mark.parametrize(
    "bad",
    [
        {"home_games": True},
        {"away_games": 8},
        {"neutral": 1},
        {"home": "A"},
        {"season": None},
        {"date": "2025-01-09"},
        {"unknown": "extra"},
    ],
)
def test_bad_game_is_rejected_even_with_recomputed_digest(clock, bad):
    record = save()
    record["games"][0].update(bad)
    with pytest.raises(ValueError, match="Round 1"):
        rounds.grade(file(FIXTURES), [reseal(record)])


def test_reject_corrupt_rounds_and_overlarge_exports(clock, monkeypatch):
    record = save()
    text = canonical(record)
    for invalid in [
        [],
        [None],
        ["{"],
        ["{}"],
        [text.replace("Cup", "Cup 2")],
        ['{"id":"x",' + text[1:]],
        [text.replace('"prior":7', '"prior":NaN')],
    ]:
        with pytest.raises(ValueError):
            rounds.grade(file(FIXTURES), invalid)
    for p in [[0, 0, 1.1], [False, 0, 1], [0.5, 0.49, 0], [0, 0, 1], [0.5, 0.5]]:
        changed = json.loads(text)
        changed["games"][0]["probabilities"]["challenger"] = p
        with pytest.raises(ValueError):
            rounds.grade(file(FIXTURES), [reseal(changed)])
    size = len(canonical([text + "\r\n"]).encode())
    monkeypatch.setattr(rounds, "LARGEST", size)
    assert save() == record
    monkeypatch.setattr(rounds, "LARGEST", size - 1)
    with pytest.raises(ValueError, match="too large"):
        save()


def test_cli_practice_round_is_portable_and_never_overwrites(tmp_path, capsys):
    example = Path(__file__).resolve().parents[1] / "examples"
    path = tmp_path / "round.json"
    save_args = [
        "save-round",
        str(example / "adaptive.csv"),
        "--sport",
        "soccer",
        "--promotion",
        "--practice",
        "--output",
        str(path),
    ]
    assert cli.main(save_args) == 0
    original = path.read_bytes()
    assert cli.main(save_args) == 1
    assert "already exists" in capsys.readouterr().err
    assert path.read_bytes() == original
    args = ["score-rounds", str(example / "adaptive-results.csv"), str(path)]
    assert cli.main(args + ["--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "practice" and report["scored"] == 3 and report["changed"] == 1
    assert cli.main(args) == 0
    out = capsys.readouterr().out
    assert "Half Brier" in out and "Debut" in out
    assert cli.main(args + [str(example / "adaptive.csv")]) == 1
    assert "Round 2" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["save-round", "score-rounds"])
def test_without_fit_extra_prints_install_hint(command):
    import statseye

    path = Path(statseye.__file__).resolve().parent.parent
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            "import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); "
            "sys.modules['numpy'] = None; runpy.run_module('statseye', run_name='__main__')",
            str(path),
            command,
            "--help",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 1 and "statseye[fit]" in result.stderr
    assert "Traceback" not in result.stderr


def test_server_requires_local_post_and_computed_forecasts(clock):
    with Server(port=0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(path, body=b"", header="1"):
            conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            try:
                conn.request("POST", "/api/" + path, body, {"X-StatsEye": header})
                result = conn.getresponse()
                return result.status, json.loads(result.read())
            finally:
                conn.close()

        try:
            code, opened = post("open?name=league.csv", (HEADER + PAST + FIXTURES).encode())
            assert code == 200
            query = "file=" + opened["file"] + "&sport=soccer"
            assert post("round?" + query, header="0")[0] == 403
            assert post("round?" + query, b"{}")[0] == 422
            assert post("round?" + query + "&promotion=2")[0] == 422
            assert post("score-rounds?" + query, b"{}")[0] == 422
            status, reply = post("round?" + query)
            assert status == 422 and "Finish calculating" in reply["refused"]
        finally:
            server.shutdown()


def test_scoring_cannot_reverse_the_score_convention(clock):
    low = HEADER.replace("_score", "_low_score")
    before = read((low + PAST + FIXTURES).encode(), "golf.csv")
    record = rounds.issue(before, forecast(before.rows, **SETTINGS), **SETTINGS)
    higher = canonical(save())
    clock(15)
    finals = read((low + FINALS).encode(), "golf.csv")
    assert rounds.grade(finals, [canonical(record)])["games"][0]["outcome"] == "away"
    with pytest.raises(ValueError, match="same scoring rule"):
        rounds.grade(file(FINALS), [canonical(record)])
    with pytest.raises(ValueError, match="same scoring rule"):
        rounds.grade(finals, [higher])


def test_distinguish_first_scheduled_date_from_zero_history_at_save_time(clock):
    # The first date must come from the saved schedule, never from which scores arrived.
    extra = "2025-01-15,Cup,S1,B,新,,,0\n"
    final = extra.replace(",,,", ",2,1,")
    earlier = canonical(save(day="2025-01-10"))
    later = canonical(save(PAST + extra))
    clock(15)
    full = rounds.grade(file(FINALS + final), [later, earlier])
    assert full["groups"]["debut"]["n"] == 2
    assert full["groups"]["first_scheduled"]["n"] == 1
    assert [g["first_scheduled"] for g in full["games"]] == [True, False]
    assert any("multiple dates" in warning for warning in full["warnings"])
    assert full == rounds.grade(file(FINALS + final), [earlier, later])
    for other in ("", FIXTURES):
        partial = rounds.grade(file(other + final), [later, earlier])
        assert partial["groups"]["debut"]["n"] == 1
        assert "first_scheduled" not in partial["groups"]
        assert not partial["games"][-1]["first_scheduled"]


def test_earlier_match_with_another_newcomer_counts_as_first_scheduled(clock):
    all_games = FIXTURES.replace("新,A", "X,A").replace("A,B,,,", "B,新,,,")
    scored = FINALS.replace("新,A", "X,A").replace("A,B,2,1", "B,新,2,1")
    record = canonical(save(PAST + all_games))
    clock(14)
    result = rounds.grade(file(scored), [record])
    assert result["groups"]["debut"]["n"] == 2
    assert result["groups"]["first_scheduled"]["n"] == 1
    assert not result["games"][-1]["first_scheduled"]


@pytest.mark.parametrize("day", ["2025-01-10T", "2025-1-10T", "2025/01/10 ", "10 Jan 2025 "])
def test_offset_start_overrides_a_misleading_calendar_date(clock, day):
    # At 23:00 UTC on the ninth, these games on the tenth have already started.
    for at in ("01:00:00+13:00", "01:00:00+02:00"):
        fixture = FIXTURES.replace("2025-01-10,", f"{day}{at},")
        with pytest.raises(ValueError, match="start time has passed"):
            save(PAST + fixture)
        assert save(PAST + fixture, day="2025-01-11")["mode"] == "prospective"
        practice = save(PAST + fixture, practice=True)
        final = FINALS.splitlines()[0].replace("2025-01-10,", f"{day}{at},")
        assert rounds.grade(file(final), [canonical(practice)])["scored"] == 1
    live = save(PAST + FIXTURES.replace("2025-01-10,", f"{day}01:00:01+02:00,"))
    assert live["games"][0]["date"] == "2025-01-10"
    with pytest.raises(ValueError, match="future start"):
        save(PAST.replace("01-07,", "01-09T22:00:00-05:00,") + FIXTURES)
    clock(10, 6)
    for at, error in [("01:00:00+13:00", "precedes"), ("05:00:00-05:00", "future")]:
        with pytest.raises(ValueError, match=error):
            rounds.grade(
                file(FINALS.splitlines()[0].replace("2025-01-10,", f"{day}{at},")), [canonical(live)]
            )
    report = rounds.grade(
        file(FINALS.splitlines()[0].replace("2025-01-10,", f"{day}01:00:01+02:00,")),
        [canonical(live)],
    )
    assert report["scored"] == 1


@pytest.mark.parametrize(
    "bad",
    ["2025/02/30 01:00", "2025-01-10T25:00+14:00", "2025/1/10 01:00+01:60", "2025-01-10+14:00"],
)
def test_round_cannot_drop_an_invalid_date_or_time(clock, bad):
    with pytest.raises(ValueError, match="date cannot be read"):
        save(PAST + FIXTURES.replace("2025-01-10", bad))
    with pytest.raises(ValueError, match="date cannot be read"):
        rounds.grade(file(FINALS.replace("2025-01-10", bad)), [canonical(save(practice=True))])


def test_next_round_keeps_unresolved_fixtures_out_of_training_and_issue(tmp_path, clock):
    from statseye.gui.work import WORK

    old = "2025-01-06,Cup,S1,Old,New,,,0\n2025-01-07,Cup,S1,Other,A,,,0\n"
    mixed = file(PAST + old + FIXTURES)
    for job in ("adaptive", "adaptive_promotion"):
        report = WORK[job](mixed.rows, "Cup", "soccer")
        clean = WORK[job](file(PAST + FIXTURES).rows, "Cup", "soccer")
        assert report == clean | {"earlier_blanks": 2}
        assert WORK[job](file(PAST + old).rows, "Cup", "soccer")["games"] == []
    # Preserve strict full-file behavior. Selecting a later day must be explicit.
    with pytest.raises(ValueError, match="after"):
        forecast(mixed.rows, **SETTINGS)
    path = tmp_path / "matches.csv"
    path.write_text(HEADER + PAST + old + FIXTURES, encoding="utf-8")
    target = tmp_path / "next.json"
    args = ["save-round", str(path), "--sport", "soccer", "--output", str(target), "--date"]
    assert cli.main(args + ["2025-01-07"]) == 1
    assert not target.exists()
    assert cli.main(args + ["2025-01-10"]) == 0
    assert json.loads(target.read_text("utf-8")) == save(day="2025-01-10")
