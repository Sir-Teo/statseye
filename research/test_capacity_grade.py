import base64
import hashlib
import json
from email.utils import formatdate
from types import SimpleNamespace

import numpy as np
import pytest

from research.capacity import collect as c
from research.capacity import grade, verify
from research.halftime import pilot
from research.reconcile.limits import cap
from research.test_capacity_capture import info
from research.test_halftime import GAME, mark, setup, summary
from statseye_lab.depth import Book


def fake(h=2):
    i = info()
    spec = c.request_spec(i, h)
    k = spec["key"]
    data = {"yes_dollars": [["0.44", "11"]], "no_dollars": [["0.55", "1.25"], ["0.54", "9"]]}
    raw = json.dumps({"orderbooks": [dict(ticker="KXNBA1", orderbook_fp=data)]}).encode()
    at = 101 + h
    response = dict(
        start=at + 0.2,
        received=at + 0.9,
        server=formatdate(at, usegmt=True),
        body=base64.b64encode(raw).decode(),
        sha=hashlib.sha256(raw).hexdigest(),
    )
    log = SimpleNamespace(
        attempts={k: dict(spec, state="reserved", at=at + 0.1)}, responses={k: response}
    )
    return i, log, response


def test_wait_for_complete_window_and_keep_absence():
    i, log, row = fake()
    assert verify.observe(i, 2, log, 110)[0] == "pending"
    state, data, at = verify.observe(i, 2, log, 110.25)
    assert state == "confirmed" and at == 103.9
    assert isinstance(data["KXNBA1"], Book) and data["KXNBA2"] == "absent"
    row["sha"] = "changed"
    with pytest.raises(ValueError, match="drift"):
        verify.observe(i, 2, log, 111)
    log.responses.clear()
    assert verify.observe(i, 2, log, 111)[0] == "incomplete"
    log.attempts.clear()
    assert verify.observe(i, 2, log, 111)[0] == "missed"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (dict(received=110.25), "late receipt"),
        (dict(start=103), "late receipt"),
        (dict(server=formatdate(102)), "stale"),
        (dict(server=formatdate(104)), "stale"),
        (dict(server=None), "invalid date"),
        (dict(error="timeout"), "error"),
    ],
)
def test_clock_rejections(change, reason):
    i, log, row = fake()
    row.update(change)
    assert verify.observe(i, 2, log, 111)[0] == reason


def test_fail_closed_and_isolate_invalid_books():
    def read(*items):
        return verify.decode(json.dumps(dict(orderbooks=items)), {"k", "x"})

    a = dict(ticker="k", orderbook_fp=dict(yes_dollars=[], no_dollars=[]))
    assert read(a, dict(ticker="x")) == {"k": "one sided", "x": "invalid book"}
    with pytest.raises(ValueError):
        read(a, a)
    with pytest.raises(ValueError):
        read(dict(ticker="y"))
    with pytest.raises(ValueError):
        verify.decode('{"orderbooks":[],"orderbooks":[]}', set())


def test_validity_and_mark_only():
    i, log, _ = fake()
    i["lines"][0]["expires"] = 103.9
    assert verify.observe(i, 2, log, 111)[1]["KXNBA1"] == "expired"
    i, late, _ = fake(300)
    log.attempts.update(late.attempts)
    log.responses.update(late.responses)
    stats = grade.summarize([i], {}, log, 410)["delays"]
    assert stats[300]["groups"] == {} and stats[300]["lines"]["confirmed"] == 1
    assert stats[40]["lines"] == {"expired": 1, "missed": 1}
    both = stats[2]["groups"]["both"]
    assert both["missing"] == 2 and both["sizes"][10]["partial"] == 1
    assert both["paired_full"] == 2 and both["sizes"][1]["full"] == 2
    assert both["mean_later_mid_minus_debit"] == pytest.approx(-0.025)


def test_signal_and_flexible_limits_before_observation():
    i = info()
    i["lines"].append(dict(i["lines"][0], key="KXNBA0"))
    i["lines"].append(dict(i["lines"][0], key="KXNBA3", pid="x", forecasts={"informed": 0.445}))
    groups = grade.intents(i)
    assert len(groups["both"]) == 8 and len(groups["informed"]) == 3
    assert {o.key for o in groups["informed_selected"]} == {"KXNBA0", "KXNBA2"}
    estimates = np.linspace(0, 1, 1001)
    np.testing.assert_array_equal([grade.flexible(v) for v in estimates], cap(estimates))
    assert all(o.limit > o.ask for o in groups["informed_flex"])


def test_confirm_first_play_only_and_veto_restart():
    track, src, models = setup()
    row = pilot.issue(track, src, models, 3, lambda: 3182)
    check = mark(3220, summary())

    def run(*plays):
        return verify.confirm((row, GAME, [track.first, *plays, check]), 3200)

    assert run() == "confirmed"
    assert run(mark(3205, None)) == "failed confirmation"
    assert run(mark(3195, summary(period=3))) == "resumed"
    assert run(mark(3201, None)) == "confirmed"
    assert (
        verify.confirm((row, GAME, [track.first, mark(3245, summary())]), 3200)
        == "missing confirmation"
    )


def test_display_preserves_pending_and_label_only():
    from research.capacity.board import display

    i, log, _ = fake()
    r = dict(
        at=101,
        trial="test",
        missed_captures=[],
        no_forecast=[],
        pregame=grade.summarize([i], {}, log, 101),
        halftime=grade.summarize([], {}, log, 101),
    )
    status = dict(at=0, completed=False, error=None, trial="test", failures=0)
    lines = list(display(r, status))
    assert "stale" in lines[0] and "0 confirmed   2 pending" in "\n".join(lines)
    assert next(line for line in lines if "both" in line).split()[3:5] == ["0", "4"]
    with pytest.raises(ValueError):
        list(display(r, dict(status, trial="other")))
