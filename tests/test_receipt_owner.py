import json
import sqlite3
from contextlib import closing
from urllib.error import HTTPError

import pytest

from tools import receipts as owner

ROWS = {"42": dict(home="TOR", away="CHA", tip=0, markets=["KXNBAGAME-26DEC14CHATOR-TOR"])}


@pytest.fixture
def paths(tmp_path):
    result = {}
    for key in ("half", "game"):
        folder = tmp_path / key
        folder.mkdir()
        result[key] = folder / "receipts.sqlite"
        owner.game.connect(result[key]).close()
    return result


class Feed:
    def __init__(self, now=5400):
        self.now = now
        self.calls = []

    def sleep(self, seconds):
        self.now += seconds

    def clock(self):
        return self.now

    def request(self, url):
        self.calls.append(url)
        self.now += 0.25
        if "summary?" in url:
            competitors = [
                dict(homeAway=k, team=dict(abbreviation=ROWS["42"][k])) for k in ("home", "away")
            ]
            data = dict(
                header=dict(id="42", competitions=[dict(competitors=competitors)]), plays=[]
            )
        else:
            data = dict(markets=[])
        return json.dumps(data).encode(), self.now, "clock"

    def run(self, db, request=None):
        return owner.cycle(db, ROWS, request or self.request, clock=self.clock, sleep=self.sleep)


def test_exact_boundaries_and_full_slate_counts():
    for t, expected in [
        (2699, []),
        (2700, [("half",), ("half",)]),
        (5400, [("game",), ("half", "game"), ("half",)]),
        (5999, [("game",), ("half", "game"), ("half",)]),
        (6000, [("game",), ("game",)]),
        (14400, []),
    ]:
        assert [targets for _, _, targets in owner.schedule(ROWS, t)] == expected
    rows = owner.fixtures()
    w = owner.windows(rows)
    total = saved = 0
    for t in range(w["half"][0], w["game"][1], 30):
        jobs = list(owner.schedule(rows, t))
        assert len({url for _, url, _ in jobs}) == len(jobs)
        for key, url, names in jobs:
            if len(names) > 1:
                assert key != "prices" and url.startswith(owner.game.ESPN)
                saved += 1
            total += 1
    assert (total, saved) == (6160, 220)


def test_one_get_delivered_to_both_original_auditors(tmp_path, paths):
    f = Feed()
    root = tmp_path / "owner"
    with owner.owner(root, paths) as db:
        out = f.run(db)
        assert out["counts"] == dict(requests=3, game=2, half=2, shared=1)
        assert len(f.calls) == 3
        assert sum("summary?" in u for u in f.calls) == 1
        assert owner.validate(db, ROWS) == dict(observations=3, shared=1, deliveries=4)
        with pytest.raises(BlockingIOError), owner.owner(root, paths):
            pytest.fail("two owners")
    with owner.owner(root, paths) as db:
        assert f.run(db) is None and len(f.calls) == 3
        with (
            closing(sqlite3.connect(paths["half"])) as h,
            closing(sqlite3.connect(paths["game"])) as g,
        ):
            report = owner.half.audit(h, ROWS)["rows"]["42"]
            assert report["plays"] == report["prices"] == 1
            assert owner.game.audit(g, ROWS)["snapshots"] == 1
        with db:
            db.execute("UPDATE half.receipts SET received=received+1")
        with pytest.raises(ValueError, match="drift"):
            owner.validate(db, ROWS)


def test_error_is_shared_and_overdue_slots_stay_missing(tmp_path, paths):
    f = Feed()

    def request(url):
        if "summary?" in url:
            f.sleep(31)
            raise OSError("slow")
        return f.request(url)

    with owner.owner(tmp_path / "owner", paths) as db:
        report = f.run(db, request)
        assert report["missed"] == 1
        assert report["errors"]["half"] == report["errors"]["game"]
        assert owner.validate(db, ROWS)["shared"] == 1
        assert db.execute("SELECT received-start FROM half.receipts").fetchone()[0] == 31
        gaps = owner.coverage(db, ROWS, 5460)
        assert gaps["incomplete_slots"] == [5400] and 5430 in gaps["missed_slots"]


def test_host_cooldown_does_not_stop_plays():
    f = Feed()
    calls = []

    def limited(url):
        calls.append(url)
        if "summary?" not in url:
            raise HTTPError(url, 429, "slow", {"Retry-After": "90"}, None)
        return f.request(url)

    request = owner.Transport(limited, f.clock)
    url = owner.half.url(ROWS["42"])
    with pytest.raises(HTTPError):
        request(url)
    request(owner.game.ESPN + "summary?event=42")
    f.sleep(60)
    with pytest.raises(OSError, match="cooling"):
        request(url)
    assert calls.count(url) == 1
    f.sleep(30)
    with pytest.raises(HTTPError):
        request(url)


def test_committed_slot_survives_process_failure(tmp_path, paths):
    root = tmp_path / "owner"
    f = Feed()

    def crash(_):
        raise RuntimeError("interrupted")

    with owner.owner(root, paths) as db, pytest.raises(RuntimeError):
        f.run(db, crash)
    with owner.owner(root, paths) as db:
        assert f.run(db) is None
        assert not f.calls
        assert owner.coverage(db, ROWS, 5430)["incomplete_slots"] == [5400]
