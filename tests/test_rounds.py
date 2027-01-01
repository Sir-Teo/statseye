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
    "previous",
    [
        rounds.MODEL_SET,
        rounds.SOCCER_SET,
        rounds.BALANCE_SET,
        rounds.DRAW_HOME_SET,
        rounds.DRAW_ODDS_SET,
        rounds.SOCCER_HISTORY_SET,
        rounds.SOCCER_PACE_SET,
        rounds.SOCCER_ROLES_SET,
    ],
)
def test_soccer_draw_revision_is_separate_from_prior_rounds_and_other_sports(clock, previous):
    record = save()
    assert record["model_set"] == rounds.SOCCER_SPREAD_SET
    old = reseal(record | dict(model_set=previous))
    clock(15, 12)
    assert rounds.grade(file(FINALS), [old])["scored"] == 4
    with pytest.raises(ValueError, match="versions separately"):
        rounds.grade(file(FINALS), [old, canonical(record)])
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(file(FINALS), [reseal(record | dict(sport="handball"))])


@pytest.mark.parametrize(
    "previous",
    [
        rounds.ORIGINAL_SET,
        rounds.BASKETBALL_SET,
        rounds.MARGIN_SET,
        rounds.MODEL_SET,
        rounds.RECORD_SET,
        rounds.WORKLOAD_SET,
        rounds.SURPRISE_SET,
        rounds.BASKETBALL_GAPS_SET,
        rounds.BASKETBALL_STANDINGS_SET,
    ],
)
def test_previous_rounds_remain_gradable_but_separate(clock, previous):
    record = save(settings=dict(sport="basketball"))
    assert record["model_set"] == "league-debut-basketball-v35"
    new = canonical(record)
    old = reseal(record | dict(model_set=previous))
    clock(15, 12)
    assert rounds.grade(file(FINALS), [old])["scored"] == 4
    assert rounds.grade(file(FINALS), [new])["scored"] == 4
    with pytest.raises(ValueError, match="versions separately"):
        rounds.grade(file(FINALS), [old, new])
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(
            file(FINALS), [reseal(record | dict(sport="soccer", model_set=rounds.BASKETBALL_SET))]
        )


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
                file(FINALS.splitlines()[0].replace("2025-01-10,", f"{day}{at},")),
                [canonical(live)],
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


def test_college_round_has_its_own_version_and_cannot_be_relabelled_as_pro(clock):
    record = save(settings=dict(sport="college-football"))
    assert record["model_set"] == rounds.COLLEGE_GAPS_SET
    assert save(settings=dict(sport="american-football"))["model_set"] == rounds.NFL_MONDAY_SET
    clock(15, 12)
    assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4
    for changed in (dict(sport="american-football"), dict(model_set=rounds.MODEL_SET)):
        with pytest.raises(ValueError, match="unsupported forecast models"):
            rounds.grade(file(FINALS), [reseal(record | changed)])


@pytest.mark.parametrize(
    "sport, previous, current",
    [
        ("college-football", rounds.COLLEGE_SET, rounds.COLLEGE_GAPS_SET),
        ("college-football", rounds.COVERAGE_SET, rounds.COLLEGE_GAPS_SET),
        ("college-football", rounds.COLLEGE_MIX_SET, rounds.COLLEGE_GAPS_SET),
        ("college-football", rounds.COLLEGE_HOME_SET, rounds.COLLEGE_GAPS_SET),
        ("tennis", rounds.MODEL_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TENNIS_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.CONFIDENCE_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.OPPONENT_GAPS_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_RECORDS_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_FIELD_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_LOSSES_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_BREAKS_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_ACTIVITY_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_BALANCE_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_FREQUENCY_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_RUNS_SET, rounds.TOUR_EXITS_SET),
        ("tennis", rounds.TOUR_FOLLOW_SET, rounds.TOUR_EXITS_SET),
        ("american-football", rounds.MODEL_SET, rounds.NFL_MONDAY_SET),
        ("american-football", rounds.OPENING_SET, rounds.NFL_MONDAY_SET),
        ("american-football", rounds.NFL_EXPERIENCE_SET, rounds.NFL_MONDAY_SET),
        ("ice-hockey", rounds.HOCKEY_PACE_SET, rounds.HOCKEY_CONFIDENCE_SET),
        ("ice-hockey", rounds.HOCKEY_LOSSES_SET, rounds.HOCKEY_CONFIDENCE_SET),
        ("ice-hockey", rounds.MODEL_SET, rounds.HOCKEY_CONFIDENCE_SET),
        ("ice-hockey", rounds.HOCKEY_SPLIT_SET, rounds.HOCKEY_CONFIDENCE_SET),
        ("ice-hockey", rounds.HOCKEY_ODDS_SET, rounds.HOCKEY_CONFIDENCE_SET),
        ("baseball", rounds.MODEL_SET, rounds.BASEBALL_CONFIDENCE_SET),
        ("baseball", rounds.BASEBALL_RECORDS_SET, rounds.BASEBALL_CONFIDENCE_SET),
        ("baseball", rounds.BASEBALL_SCHEDULE_SET, rounds.BASEBALL_CONFIDENCE_SET),
        ("australian-football", rounds.MODEL_SET, rounds.AFL_BALANCE_SET),
        ("australian-football", rounds.AFL_DRAW_ODDS_SET, rounds.AFL_BALANCE_SET),
        ("australian-football", rounds.AFL_MONTH_SET, rounds.AFL_BALANCE_SET),
    ],
)
def test_revisions_keep_historical_rounds_separate(clock, sport, previous, current):
    record = save(settings=dict(sport=sport))
    assert record["model_set"] == current
    old = reseal(record | dict(model_set=previous))
    clock(15, 12)
    assert rounds.grade(file(FINALS), [old])["scored"] == 4
    assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4
    with pytest.raises(ValueError, match="versions separately"):
        rounds.grade(file(FINALS), [old, canonical(record)])
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(file(FINALS), [reseal(record | dict(sport="handball"))])


@pytest.mark.parametrize("mode", ["auto", "allowed", "never"])
def test_promoted_soccer_round_requires_matching_version_and_promotion_setting(clock, mode):
    record = save(settings=SETTINGS | dict(promotion=True, draws=mode))
    plain = save(settings=SETTINGS | dict(draws=mode))
    if mode == "never":
        assert record["model_set"] == rounds.PROMOTED_SOCCER_ROLES_SET
        assert plain["model_set"] == rounds.SOCCER_ROLES_SET
    else:
        assert record["model_set"] == rounds.PROMOTED_SOCCER_SPREAD_SET
        assert plain["model_set"] == rounds.SOCCER_SPREAD_SET
    now = canonical(record)
    clock(15, 12)
    assert rounds.grade(file(FINALS), [now])["scored"] == 4
    for version in (
        rounds.SOCCER_SET,
        rounds.PROMOTION_SET,
        rounds.PROMOTED_BALANCE_SET,
        rounds.PROMOTED_DRAW_HOME_SET,
        rounds.PROMOTED_DRAW_ODDS_SET,
        rounds.PROMOTED_SOCCER_PACE_SET,
        rounds.PROMOTED_SOCCER_SPREAD_SET if mode == "never" else rounds.PROMOTED_SOCCER_ROLES_SET,
        rounds.PROMOTED_SOCCER_HISTORY_SET,
    ):
        old = reseal(record | dict(model_set=version))
        if mode == "never" and version not in (
            rounds.SOCCER_SET,
            rounds.PROMOTION_SET,
            rounds.PROMOTED_SOCCER_HISTORY_SET,
        ):
            with pytest.raises(ValueError, match="unsupported forecast models"):
                rounds.grade(file(FINALS), [old])
            continue
        assert rounds.grade(file(FINALS), [old])["scored"] == 4
        with pytest.raises(ValueError, match="versions separately"):
            rounds.grade(file(FINALS), [now, old])
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(file(FINALS), [reseal(plain | dict(promotion=True))])
    for changed in (dict(promotion=False), dict(sport="handball")):
        with pytest.raises(ValueError, match="unsupported forecast models"):
            rounds.grade(file(FINALS), [reseal(record | changed)])


@pytest.mark.parametrize("mode", ["auto", "never", "allowed"])
def test_other_versions_keep_previous_rounds_separate_and_enforce_draw_modes(clock, mode):
    record = save(settings=dict(sport="other", draws=mode))
    assert record["model_set"] == (
        rounds.OTHER_HISTORY_SET if mode == "auto" else rounds.MIXTURE_SET
    )
    v4 = reseal(record | dict(model_set=rounds.MODEL_SET))
    v10 = reseal(record | dict(model_set=rounds.UNKNOWN_SET))
    v11 = reseal(record | dict(model_set=rounds.MIXTURE_SET))
    v12 = reseal(record | dict(model_set=rounds.SPACING_SET))
    v13 = reseal(record | dict(model_set=rounds.WIDTH_SET))
    v45 = reseal(record | dict(model_set=rounds.OTHER_PACE_SET))
    v49 = reseal(record | dict(model_set=rounds.OTHER_SCHEDULE_SET))
    clock(15, 12)
    assert rounds.grade(file(FINALS), [v4])["scored"] == 4
    assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4
    with pytest.raises(ValueError, match="versions separately"):
        rounds.grade(file(FINALS), [v4, canonical(record)])
    assert rounds.grade(file(FINALS), [v11])["scored"] == 4
    if mode == "auto":
        for previous in (v10, v11, v12, v13, v45, v49):
            assert rounds.grade(file(FINALS), [previous])["scored"] == 4
            with pytest.raises(ValueError, match="versions separately"):
                rounds.grade(file(FINALS), [previous, canonical(record)])
    else:
        for unsupported in (
            v10,
            v12,
            v13,
            v45,
            v49,
            reseal(record | dict(model_set=rounds.OTHER_HISTORY_SET)),
        ):
            with pytest.raises(ValueError, match="unsupported forecast models"):
                rounds.grade(file(FINALS), [unsupported])
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(file(FINALS), [reseal(record | dict(sport="handball"))])


def test_saved_tennis_round_uses_the_updated_odds_only_for_neutral_returning_players(clock):
    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    past = "2025-01-01,Cup,S1,C,E,1,0,1\n2025-01-02,Cup,S1,A,C,0,1,1\n2025-01-05,Cup,S1,B,D,1,0,1\n"
    past += "2025-01-07,Cup,S1,A,E,1,0,1\n2025-01-08,Cup,S1,C,X,1,0,1\n"
    fixtures = "2025-01-10,Cup,S1,A,B,,,1\n2025-01-11,Cup,S1,A,B,,,0\n2025-01-12,Cup,S1,A,New,,,1\n"
    record = save(past + fixtures, dict(sport="tennis", draws="never"))
    assert record["model_set"] == "league-debut-tennis-v51"
    rows = file(past + fixtures).rows
    games = [day_game(row["date"], row, i) for i, row in enumerate(rows[:5])]
    model = Blend(games, sport="tennis", draws="never")
    for i, (row, saved) in enumerate(zip(rows[5:], record["games"], strict=True)):
        game = day_game(row["date"], row | dict(home_score="1", away_score="0"), i)
        m = model._match(game.contest)
        original = model._mix.profile
        model._mix.profile = original._replace(tour_exits=False)
        old = model._mix.forecast(m)
        model._mix.profile = original
        p = saved["probabilities"]["blend"]
        assert p == pytest.approx(model.forecast(game.contest))
        assert (p != list(old)) == (i == 0)
    clock(13)
    results = fixtures.replace(",,,", ",1,0,")
    report = rounds.grade(file(results), [canonical(record)])
    assert report["scored"] == 3
    assert report["groups"]["all"]["blend"]["log"] == pytest.approx(
        -sum(math.log(g["probabilities"]["blend"][0]) for g in record["games"]) / 3
    )


def test_saved_soccer_round_uses_final_odds_only_for_eligible_fixtures(clock):
    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    past = PAST.replace("C,B,1,0,0", "C,B,1,1,0")
    record = save(past + FIXTURES)
    rows = file(past + FIXTURES).rows
    model = Blend([day_game(row["date"], row, i) for i, row in enumerate(rows[:7])], sport="soccer")
    assert record["model_set"] == "league-debut-soccer-v44"
    for i, (row, saved) in enumerate(zip(rows[7:], record["games"], strict=True)):
        match = day_game(row["date"], row | dict(home_score="1", away_score="0"), i)
        forecast = model.forecast(match.contest)
        assert saved["probabilities"]["blend"] == pytest.approx(forecast)
        before_spread = model._match(match.contest)._replace(soccer_spread=0)
        v41 = model._mix.forecast(before_spread)
        assert (v41.draw != forecast.draw) == (i in (1, 3))
        assert v41.home * forecast.away == pytest.approx(forecast.home * v41.away)
        before_venue = before_spread._replace(soccer_venue=0)
        v40 = model._mix.forecast(before_venue)
        assert v40.draw == v41.draw
        assert (v40 != v41) == (i in (1, 3))
        profile = model._mix.profile
        model._mix.profile = profile._replace(soccer_pace=False)
        v23 = model._mix.forecast(before_venue)
        assert (v23.draw != v40.draw) == (i in (1, 3))
        assert v23.home * v40.away == pytest.approx(v23.away * v40.home)
        model._mix.profile = profile._replace(soccer_history=False, soccer_pace=False)
        v22 = model._mix.forecast(before_venue)
        assert v22.draw == v23.draw
        assert (v22 != v23) == (i in (1, 3))
        model._mix.profile = profile._replace(draw_odds=False, soccer_pace=False)
        previous = model._mix.forecast(before_venue)
        model._mix.profile = profile
        assert (v23.draw != previous.draw) == (i in (1, 3))


def test_only_automatic_hockey_rounds_use_the_revised_draw_forecast(clock):
    from datetime import timedelta

    start = datetime(2024, 10, 1)
    past = "".join(
        f"{(start + timedelta(days=i)).date()},Cup,S1,A,B,{i % 2},{1 - i % 2},0\n"
        for i in range(70)
    )
    upcoming = "2025-01-10,Cup,S1,A,B,,,0\n"
    records = {
        mode: save(past + upcoming, dict(sport="ice-hockey", draws=mode))
        for mode in ("auto", "allowed", "never")
    }
    assert records["auto"]["model_set"] == "league-debut-ice-hockey-v53"
    assert (
        records["never"]["model_set"] == records["allowed"]["model_set"] == rounds.HOCKEY_LOSSES_SET
    )
    chances = {key: r["games"][0]["probabilities"]["blend"] for key, r in records.items()}
    assert chances["never"][1] == 0
    assert chances["auto"][1] == pytest.approx(0.55 * chances["allowed"][1])
    clock(15)
    result = file(upcoming.replace(",,,", ",1,1,"))
    graded = rounds.grade(result, [canonical(records["auto"])])
    assert graded["groups"]["all"]["blend"]["log"] == pytest.approx(-math.log(chances["auto"][1]))
    for mode in ("allowed", "never"):
        for version in rounds.AUTO_DRAW_SETS["ice-hockey"]:
            invalid = reseal(records[mode] | dict(model_set=version))
            with pytest.raises(ValueError, match="unsupported forecast models"):
                rounds.grade(result, [invalid])


def test_saved_hockey_round_uses_v53_after_a_tie_and_grades_the_issued_forecast(clock):
    data = PAST.replace("C,B,1,0", "C,B,1,1") + FIXTURES
    auto = save(data, dict(sport="ice-hockey", draws="auto"))
    allowed = save(data, dict(sport="ice-hockey", draws="allowed"))
    assert auto["model_set"] == rounds.HOCKEY_CONFIDENCE_SET
    for i, (issued, explicit) in enumerate(zip(auto["games"], allowed["games"], strict=True)):
        new = issued["probabilities"]["blend"]
        old = explicit["probabilities"]["blend"]
        if i in (0, 2):
            assert new == old  # Unseen team.
            continue
        win = old[0] / (1 - old[1])
        target = 0.16 * (1 - 0.65 * (2 * win - 1) ** 2)
        draw = old[1] + 0.40 * 400 / 407 * (target - old[1])
        # Eight goals across seven games. B appeared in all seven games.
        total, games = (2, 1) if i == 1 else (6, 6)
        pace = math.sqrt((total * 7 / 8 + 20) / (games + 20))
        target = 0.16 * math.sqrt(6 * 17 / (68 * pace)) * (1 - 0.30 * (2 * win - 1) ** 2)
        assert new[1] == pytest.approx(draw + 100 / 407 * (target - draw))
        # B's scoring rate equals the league mean. B hosts C and visits A.
        relative = (total * 7 / 8 + 5) / (games + 5)
        shift = (0.20 if i == 1 else -0.20) * math.log(relative)
        z = math.log(old[0] / old[2])
        assert 0 < shift < min(0.10, abs(z) / 2)
        assert math.log(new[0] / new[2]) == pytest.approx(z + shift)
        assert new[1] != old[1]
    clock(15)
    report = rounds.grade(file(FINALS), [canonical(auto)])
    assert report["scored"] == 4
    assert (
        report["games"][1]["probabilities"]["blend"] == auto["games"][1]["probabilities"]["blend"]
    )


def test_only_automatic_australian_football_rounds_use_v55(clock):
    records = {
        mode: save(settings=dict(sport="australian-football", draws=mode))
        for mode in ("auto", "allowed", "never")
    }
    assert records["auto"]["model_set"] == "league-debut-australian-football-v55"

    def predictions(mode):
        return [g["probabilities"]["blend"] for g in records[mode]["games"]]

    auto, allowed = predictions("auto"), predictions("allowed")
    assert auto[0] == allowed[0]  # First appearance.
    assert auto[1][1] > allowed[1][1]
    # B has six more recent games than C. The automatic adjustment caps at one.
    z = math.log(allowed[1][0] / allowed[1][2]) - 0.15
    # B played seven away games, C one at home. This reduces confidence.
    shift = min(0.2 * (7 / 11 - 1 / 5), abs(z) / 2)
    assert math.log(auto[1][0] / auto[1][2]) == pytest.approx(z - math.copysign(shift, z))
    assert all(p[1] == 0 for p in predictions("never"))
    clock(15)
    report = rounds.grade(file(FINALS), [canonical(records["auto"])])
    assert report["games"][1]["probabilities"]["blend"] == auto[1]
    for mode in ("allowed", "never"):
        assert records[mode]["model_set"] == rounds.MODEL_SET
        for label in (rounds.AFL_DRAW_ODDS_SET, rounds.AFL_MONTH_SET, rounds.AFL_BALANCE_SET):
            invalid = reseal(records[mode] | dict(model_set=label))
            with pytest.raises(ValueError, match="unsupported forecast models"):
                rounds.grade(file(FINALS), [invalid])


@pytest.mark.parametrize("mode", ["allowed", "never"])
def test_american_football_explicit_draw_rules_keep_v33(clock, mode):
    record = save(settings=dict(sport="american-football", draws=mode))
    assert record["model_set"] == "league-debut-american-football-v33"
    invalid = reseal(record | dict(model_set=rounds.NFL_MONDAY_SET))
    clock(15, 12)
    with pytest.raises(ValueError, match="unsupported forecast models"):
        rounds.grade(file(FINALS), [invalid])


def test_saved_american_football_round_uses_v52_only_for_returning_teams(clock):
    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    record = save(settings=dict(sport="american-football"))
    assert record["model_set"] == "league-debut-american-football-v52"
    rows = file(PAST + FIXTURES).rows
    model = Blend(
        [day_game(row["date"], row, i) for i, row in enumerate(rows[:7])], sport="american-football"
    )
    changed = []
    margin_changes = []
    for i, (row, saved) in enumerate(zip(rows[7:], record["games"], strict=True)):
        c = day_game(row["date"], row | dict(home_score=1, away_score=0), i).contest
        m = model._match(c)
        old = model._mix.forecast(m._replace(monday_wins=0))
        if old != model._mix.forecast(m._replace(monday_wins=0, nfl_target=None)):
            margin_changes.append(i)
        now = saved["probabilities"]["blend"]
        assert now == pytest.approx(model.forecast(c))
        assert now[1] == old.draw
        if abs(now[0] - old.home) > 1e-12:
            changed.append(i)
    assert changed == [1, 3]
    assert 3 in margin_changes and not set(margin_changes) & {0, 2}
    clock(15, 12)
    assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4


def test_saved_basketball_round_uses_the_new_season_adjustment(clock):
    from datetime import date, timedelta

    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    start = date(2024, 10, 1)
    history = "".join(
        f"{start + timedelta(days=i)},Cup,S1,A,X,{i % 2},{1 - i % 2},0\n"
        f"{start + timedelta(days=i)},Cup,S1,C,B,{int(i % 10 >= 3)},{int(i % 10 < 3)},0\n"
        for i in range(70)
    )
    record = save(history + FIXTURES, settings=dict(sport="basketball"))
    assert record["model_set"] == "league-debut-basketball-v35"
    model = Blend(
        [day_game(row["date"], row, i) for i, row in enumerate(file(history).rows)],
        sport="basketball",
    )
    row = file(FINALS).rows[-1]
    fixture = day_game(row["date"], row, 0).contest
    match = model._match(fixture)
    previous = model._mix.forecast(match._replace(basketball_standings=0))
    saved = record["games"][-1]["probabilities"]["blend"]
    assert saved == pytest.approx(model.forecast(fixture))
    assert saved[1] == previous.draw
    assert saved[0] * previous.away == pytest.approx(saved[2] * previous.home * math.exp(0.20))


def test_saved_basketball_round_preserves_the_component_agreement_decision(clock):
    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    history = "".join(
        f"2025-01-0{i},Cup,S1,A,X,90,100,0\n2025-01-0{i},Cup,S1,B,Y,90,100,0\n" for i in range(1, 7)
    )
    record = save(history + FIXTURES, settings=dict(sport="basketball"))
    assert record["model_set"] == "league-debut-basketball-v35"
    model = Blend(
        [day_game(row["date"], row, i) for i, row in enumerate(file(history).rows)],
        sport="basketball",
    )
    row = file(FINALS).rows[-1]
    fixture = day_game(row["date"], row, 0).contest
    match = model._match(fixture)
    previous = model._mix.forecast(match._replace(basketball_venue=0))
    saved = record["games"][-1]["probabilities"]["blend"]
    assert saved == pytest.approx(model.forecast(fixture))
    assert saved[1] == previous.draw
    assert saved[0] * previous.away == pytest.approx(saved[2] * previous.home * math.exp(-0.15))
    clock(15, 12)
    assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4


def test_saved_other_round_uses_v50_draws_and_retains_v49_winner_odds(clock):
    from copy import copy

    from statseye.any_sport import day_game
    from statseye.league_blend import Blend

    past = PAST.replace("C,B,1,0,0", "C,B,1,1,0").replace("A,B,0,1,0", "A,B,0,0,0", 1)
    record = save(past + FIXTURES, dict(sport="other", draws="auto"))
    assert record["model_set"] == "league-debut-other-v50"
    rows = file(past + FIXTURES).rows
    model = Blend([day_game(row["date"], row, i) for i, row in enumerate(rows[:7])])
    previous = copy(model._mix)
    previous.profile = previous.profile._replace(draw_totals=False)
    changed = 0
    for row, saved in zip(rows[7:], record["games"], strict=True):
        fixture = day_game(row["date"], row | dict(home_score="0", away_score="0"), 0).contest
        match = model._match(fixture)
        old = previous.forecast(match)
        p = saved["probabilities"]["blend"]
        assert p == pytest.approx(model.forecast(fixture))
        assert p[0] * old.away == pytest.approx(p[2] * old.home)
        if not min(match.seen):
            assert p == pytest.approx(old)
        changed += p[1] != old.draw
    assert changed
    clock(15)
    graded = rounds.grade(file(FINALS), [canonical(record)])
    assert graded["groups"]["all"]["blend"]["log"] == pytest.approx(
        -sum(
            math.log(g["probabilities"]["blend"][y])
            for g, y in zip(record["games"], (0, 1, 2, 0), strict=True)
        )
        / 4
    )


def test_college_round_v54_only_changes_automatic_draws_for_returning_teams(clock):
    records = {
        mode: save(settings=dict(sport="college-football", draws=mode))
        for mode in ("auto", "allowed", "never")
    }
    assert records["auto"]["model_set"] == "league-debut-college-football-v54"
    # B played A six times and C once. No opponent has a shorter record for A or C.
    penalty = 0.05 * (6 + 6) * 2 / 9
    for new, old, shift in zip(
        records["auto"]["games"],
        records["allowed"]["games"],
        (0, -penalty, 0, penalty),
        strict=True,
    ):
        h, d, a = new["probabilities"]["blend"]
        x, y, z = old["probabilities"]["blend"]
        assert d == y
        assert math.log(h / a) - math.log(x / z) == pytest.approx(shift)
    clock(15, 12)
    for mode in ("allowed", "never"):
        record = records[mode]
        assert record["model_set"] == rounds.COLLEGE_HOME_SET
        assert rounds.grade(file(FINALS), [canonical(record)])["scored"] == 4
        with pytest.raises(ValueError, match="unsupported forecast models"):
            rounds.grade(file(FINALS), [reseal(record | dict(model_set=rounds.COLLEGE_GAPS_SET))])


def test_baseball_automatic_round_saves_the_adjusted_forecast_only_in_v56(clock):
    # On January 10, B's fifth earlier game was on January 3, with one run allowed.
    fixtures = "2025-01-10,Cup,S1,B,C,,,0\n"
    records = {
        mode: save(PAST + fixtures, settings=dict(sport="baseball", draws=mode))
        for mode in ("auto", "allowed", "never")
    }
    auto = records["auto"]
    assert auto["model_set"] == "league-debut-baseball-v56"
    clock(15)
    finals = file("2025-01-10,Cup,S1,B,C,1,0,0\n")
    report = rounds.grade(finals, [canonical(auto)])
    assert (
        report["games"][0]["probabilities"]["blend"] == auto["games"][0]["probabilities"]["blend"]
    )

    def odds(record):
        h, _, a = record["games"][0]["probabilities"]["blend"]
        return math.log(h / a)

    for mode in ("allowed", "never"):
        old = records[mode]
        assert old["model_set"] == "league-debut-baseball-v36"
        z = odds(old)
        assert odds(auto) == pytest.approx(z - min(0.04 / 3, abs(z) / 2))
        with pytest.raises(ValueError, match="unsupported forecast models"):
            rounds.grade(finals, [reseal(old | dict(model_set=rounds.BASEBALL_CONFIDENCE_SET))])
