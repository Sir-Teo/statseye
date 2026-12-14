import base64
from types import SimpleNamespace

import pytest

from research.capacity import collect as c
from statseye.journal import Journal


def info():
    return c.origin(
        "pregame",
        "0",
        "event",
        100.25,
        "abc",
        [
            dict(
                key="KXNBA1",
                pid="a",
                strike=3,
                asks=[0.45, 0.56],
                expires=131,
                forecasts={"informed": 0.54},
            ),
            dict(
                key="KXNBA2",
                pid="b",
                strike=3,
                asks=[0.45, 0.56],
                expires=255,
                forecasts={"informed": 0.4},
            ),
        ],
    )


def test_validity_and_label_only():
    i = info()
    assert c.request_spec(i, 10)["keys"] == ["KXNBA1", "KXNBA2"]
    assert c.request_spec(i, 40)["keys"] == ["KXNBA2"]
    assert c.request_spec(i, 300)["keys"] == ["KXNBA1", "KXNBA2"]
    with pytest.raises(ValueError):
        c.request_spec(i, 1)


def test_first_issue_and_validity():
    r = c.slate()
    event = min(r["events"])
    line = dict(
        kind="prop",
        mid=0.545,
        width=0.01,
        price=0.55 / 1.01,
        expires=c.stamp_at(c.START + 50),
        stat="pts",
        key="KXNBA1",
        line=4.5,
        player="a",
        **dict.fromkeys(c.ARMS, 0.6),
    )
    row = dict(
        event=event,
        starts=r["events"][event],
        cutoff=c.stamp_at(c.START - 1),
        finished=c.stamp_at(c.START),
        lines=[line, dict(line, key="KXNBA2", width=0.03)],
    )
    source = SimpleNamespace(rows=lambda *args: iter([row]))
    i = c.pregame(source, r, 0)
    assert i["lines"][0]["asks"] == [0.55, 0.46] and len(i["lines"]) == 1
    with pytest.raises(ValueError):
        c.pregame(source, r, 1)
    row["finished"] = c.stamp_at(c.START + 60)
    with pytest.raises(ValueError):
        c.pregame(source, r, 0)


def test_halftime_binding_and_duplicates():
    r = c.slate()
    event = min(r["events"])
    payload = dict(
        event=event,
        tip=c.instant(r["events"][event]).timestamp(),
        cut=100,
        finished=101,
        lines=[
            dict(key="KXNBAPTS-1", width=0.01, pid="p", strike=3, asks=[0.35, 0.66], quarter=0.4)
        ],
    )
    entry = SimpleNamespace(kind="halftime", key=event, head="pinned", payload=payload)
    issue = c.halftime(entry, r)
    assert issue["parent"] == "pinned" and issue["lines"][0]["expires"] is None
    payload["lines"] *= 2
    with pytest.raises(ValueError, match="duplicate"):
        c.halftime(entry, r)


def test_reserve_then_fetch_then_replay(tmp_path):
    path = tmp_path / "tape"
    i = info()
    spec = c.request_spec(i, 2)
    with Journal(path, "version") as db:
        log = c.Inventory(db)
        log.append("issue", i["key"], i)

        def receive(keys):
            assert keys == spec["keys"] and spec["key"] in log.attempts
            return b"{}", 104, "date"

        c.attempt(spec, log.append, receive, lambda: 102.99)
        assert not log.attempts
        c.attempt(spec, log.append, receive, lambda: 103.2)
        assert base64.b64decode(log.responses[spec["key"]]["body"]) == b"{}"

        def fail(_):
            raise TimeoutError("timeout")

        c.attempt(c.request_spec(i, 10), log.append, fail, lambda: 111.3)
        c.attempt(c.request_spec(i, 40), log.append, receive, lambda: 145.25)
    with Journal(path, "version", read_only=True) as db:
        log = c.Inventory(db)
        assert len(log.attempts) == 3 and len(log.responses) == 2
        assert log.responses[i["key"] + "-10"]["error"] == "timeout"
        assert log.attempts[i["key"] + "-40"]["state"] == "late"
        recorder = object.__new__(c.Recorder)
        recorder.log, recorder.jobs = log, {}
        recorder.schedule(i)
        assert sorted(s["delay"] for s in recorder.jobs.values()) == [120, 300]
