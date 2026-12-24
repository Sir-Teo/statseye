"""Predictions kept current from a running service, read only: a whole night on a throwaway
service, with two games under way at once, a game moved across midnight, a time when nothing ran,
a late save, a restart and a correction, beside a watch that never stopped."""

import hashlib
import json
from dataclasses import replace
from datetime import timedelta

import pytest

pytest.importorskip("numpy")

from test_engine_season_live import FIRST, HOUR, NAMES, SECOND, SIX, THIRD, event, provider, write

from statseye import Ledger
from statseye.core import stamp
from statseye.engine.season import current, live, places, recorded, synthetic
from statseye.engine.season.competition import REGULAR
from statseye.engine.season.current import Watch

MIN = timedelta(minutes=1)
STEP = 30 * MIN
DRAWS = 200
DOWN = (SIX + 3 * HOUR, SIX + 5 * HOUR + STEP)
"""Nothing runs after 2 AM until 4:30 AM: not the service, and not the watch."""
LATE = {FIRST + 4 * HOUR: 2 * MIN, DOWN[1]: MIN}
"""When the watch's editions took long to save, and how long."""
ARCHIVE = replace(synthetic.four(), fixtures=tuple(
    replace(f, starts=SIX + STEP) if f.id == "game-11" else f
    for f in synthetic.four().fixtures))  # fmt: skip
"""Alder Bay at home to Dunmere at 11:30 PM, half an hour after Corran's game."""
LISTS = [
    (FIRST, [event("9006", SIX, "CO", "BR"), event("9011", SIX + STEP, "AB", "DU")]),
    # Moved an hour later, and so past midnight.
    (FIRST + 4 * HOUR, [event("9011", SIX + 3 * STEP, "AB", "DU")]),
    (SIX + 2 * HOUR, [
        event("9006", SIX, "CO", "BR", state="in", name="STATUS_IN_PROGRESS", score=(60, 55)),
        event("9011", SIX + 3 * STEP, "AB", "DU", state="in", name="STATUS_IN_PROGRESS",
              score=(20, 22))]),
    (SECOND, [
        event("9006", SIX, "CO", "BR", state="post", name="STATUS_FINAL", score=(101, 99)),
        event("9011", SIX + 3 * STEP, "AB", "DU", state="post", name="STATUS_FINAL",
              score=(97, 95))]),
    # The source takes a point back from the late game the next morning.
    (THIRD, [event("9011", SIX + 3 * STEP, "AB", "DU", state="post", name="STATUS_FINAL",
                   score=(97, 94))]),
]  # fmt: skip
STEPS = [FIRST - HOUR + n * STEP for n in range(49)]


def _bytes(folder):
    """Every file of a folder, by name, size, time and content. Of a ledger's shared-memory
    index only the size: every reader of a ledger marks there which state of it it reads, the
    service's own as well, and the time it was last marked moves with them."""
    return {p.name: (p.stat().st_size,) if p.name.endswith("-shm") else
            (p.stat().st_size, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(folder.iterdir()) if p.is_file()}  # fmt: skip


class Clock:
    def __init__(self):
        self.at = STEPS[0]

    def __call__(self):
        return self.at


def _service(folder):
    def stage(id, value):
        return REGULAR, True

    return live.make(folder / "live", folder / "follower", ARCHIVE, team=NAMES.get, stage=stage,
                     provider=provider())  # fmt: skip


def _opener(into):
    def stage(id, value):
        return REGULAR, True

    return recorded.open(into, ARCHIVE, team=NAMES.get, stage=stage, provider=provider())


def _watch(folder, clock, **more):
    more = {"opener": _opener, "gap": 45 * MIN} | more
    return Watch(folder / "live", folder / "follower", folder / "watch", draws=DRAWS,
                 clock=clock, **more)  # fmt: skip


def _late(watch, clock, by):
    """Saving the editions takes ``by``, from now on."""
    keep = watch.store.keep

    def slow(e, *, now=None):
        clock.at += by / 2
        return keep(e, now=now)

    watch.store.keep = slow


def _stopped_copying(watch):
    """A tick stopped halfway through its copy, which leaves what it had copied."""
    snapshot = recorded.snapshot

    def stopped(service, follower, into, **kw):
        snapshot(service, follower, into, **kw)
        (into / "pinned.json").unlink()
        raise KeyboardInterrupt

    recorded.snapshot = stopped
    try:
        with pytest.raises(KeyboardInterrupt):
            watch.tick()
    finally:
        recorded.snapshot = snapshot


def _down(t):
    return DOWN[0] < t < DOWN[1]


@pytest.fixture(scope="module")
def night(tmp_path_factory):
    """The night, watched twice: once by a watch that ticks at every step and predicts at each,
    and once by one that stops with the service and is started again."""
    top = tmp_path_factory.mktemp("night")
    follower = top / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS)
    service = _service(top)
    ref = top / "ref"
    ref.mkdir()
    for name in ("live", "follower"):
        (ref / name).symlink_to(top / name)
    rclock, wclock = Clock(), Clock()
    reference = _watch(ref, rclock, refresh=timedelta(0))
    watch = _watch(top, wclock, refresh=HOUR)
    told, untouched = [], []
    for t in STEPS:
        if t == DOWN[1]:
            # Started again: the service on the same folders, and the watch with a fresh object,
            # after one stopped while writing a line and another while copying.
            service.close()
            service = _service(top)
            with open(top / "watch" / "checks.jsonl", "a") as log:
                log.write('{"at": "2026-11-05T03')
            wclock.at = t
            watch = _watch(top, wclock, refresh=HOUR)
            _stopped_copying(watch)
            # Somebody's own, beside the watch's pins and under the name its next would take.
            for name in ("kept by hand", f"{t:%Y%m%dT%H%M%S}000000Z-0"):
                (top / "watch" / "pins" / name).mkdir(exist_ok=True)
            (top / "watch" / "pins" / "kept by hand" / "note").write_text("mine")
            watch = _watch(top, wclock, refresh=HOUR)
        if _down(t):
            rclock.at = t
            reference.tick()
            continue
        service.supply.poll(t)
        rclock.at = wclock.at = t
        if t in LATE:
            _late(watch, wclock, LATE[t])
        before = {name: _bytes(top / name) for name in ("live", "follower")}
        reference.tick()
        c = watch.tick()
        after = {name: _bytes(top / name) for name in ("live", "follower")}
        untouched.append((stamp(t), {(name, file): (was, after[name].get(file))
                                     for name in before for file, was in before[name].items()
                                     if after[name].get(file) != was}))  # fmt: skip
        if t in LATE:
            watch.store = type(watch.store)(top / "watch" / "editions")
        told.append((c, watch.status(), watch.coverage()))
    service.close()
    return {"reference": reference, "watch": watch, "told": told, "untouched": untouched,
            "top": top}  # fmt: skip


def test_the_service_and_its_follower_are_never_written(night):
    assert len(night["untouched"]) == len(STEPS) - 4
    assert [(t, changed) for t, changed in night["untouched"] if changed] == []


def test_every_prediction_is_the_reference_s_at_the_same_inputs(night):
    """Stopped, started again, late to save: each prediction is the one the watch that never
    stopped made at the same time, from the same watermarks and cutoff."""
    ref = {r["at"]: r for r in night["reference"].made()}
    made = night["watch"].made()
    assert len(ref) == len(STEPS) and len(made) < len(ref)
    for r in made:
        same = ref[r["at"]]
        assert r["inputs"] == same["inputs"] | {"pin": r["inputs"]["pin"]}
        assert r["answers"] == same["answers"]
    assert [r["inputs"]["cutoff"] for r in made] == [r["at"] for r in made]
    # Only the latest pins are kept: each prediction keeps the watermarks it was made from. What
    # a tick stopped while copying left is gone, and what is not the watch's is not.
    pins = night["top"] / "watch" / "pins"
    assert sorted(p.name for p in pins.iterdir()) == sorted(
        [*(r["inputs"]["pin"] for r in made[-current.KEEP :]), "kept by hand"])  # fmt: skip
    assert (pins / "kept by hand" / "note").read_text() == "mine"
    assert len(list((night["top"] / "watch" / "claims").iterdir())) == current.KEEP


def test_the_watch_predicts_when_anything_came_in_the_day_turned_or_it_grew_old(night):
    checks = night["watch"].checks()
    why = {c["at"][11:16]: c["why"] or "made" for c in checks if c["at"] < "2026-11-05T05"}
    # The day lists came in at noon and 4 PM, and the games were under way at 1 AM; the day
    # turned at midnight; the games began at 11 PM and 12:30 AM; the rest were made an hour
    # after the one before.
    made = [t for t, w in why.items() if w == "made"]
    assert made == ["11:00", "12:00", "13:00", "14:00", "15:00", "16:00", "17:00", "18:00",
                    "19:00", "20:00", "21:00", "22:00", "23:00", "00:00", "00:30", "01:00",
                    "02:00", "04:30"]  # fmt: skip
    assert {w for w in why.values() if w != "made"} == {current.NOTHING}
    assert "02:30" not in why and "04:00" not in why


def test_tonight_tomorrow_and_the_season_are_from_one_simulation(night):
    for r in night["watch"].made():
        a = r["answers"]
        assert (
            a["tonight"]["simulation"] == a["tomorrow"]["simulation"] == a["season"]["simulation"]
        )
        assert (a["season"]["simulation"] is None) == bool(a["season"]["why"])
        assert a["season"]["edition"] == a["tonight"]["edition"]


def test_the_game_moved_past_midnight_is_one_game_on_both_days(night):
    """Known by the schedule's name before noon's list and by the listing's after, it is one
    game: on the day it was first set for, and on the day it was moved to."""
    days = {}
    for r in night["watch"].made():
        for name in ("tonight", "tomorrow"):
            for id in r["answers"][name]["games"]:
                days.setdefault(id, set()).add(r["answers"][name]["day"])
    assert days == {"game-06": {"2026-11-04"}, "game-11": {"2026-11-04"},
                    "9006": {"2026-11-04"}, "9011": {"2026-11-04", "2026-11-05"}}  # fmt: skip
    cover = night["watch"].coverage()
    assert [(g["game"], g["names"]) for g in cover["games"]] == [
        ("9006", ["9006", "game-06"]), ("9011", ["9011", "game-11"])]  # fmt: skip
    late = cover["games"][1]
    assert (late["days"], late["day"], late["starts"], late["left"]) == (
        ["2026-11-04", "2026-11-05"], "2026-11-05", "2026-11-05T00:30:00.000000Z", None)  # fmt: skip


def test_coverage_counts_each_game_once_and_reconciles(night):
    cover = night["watch"].coverage()
    assert cover["delivery"] == "replayed"
    assert cover["total"] == {
        "games": 2, "watched": 2, "there before the start": 2, "forecast before the start": 2,
        "last before the start: forecast": 2, "players projected before the start": 0,
        "forecast before the start, its result read since": 2, "forecast only once under way": 0,
        "perhaps forecast before the start": 0,
        "predictions": len(night["watch"].made())}  # fmt: skip
    # Each day by itself: the moved game is counted on the day it was last named on, and only there.
    assert {day: (x["games"], x["forecast before the start"]) for day, x in cover["days"].items()} == {
        "2026-11-04": (1, 1), "2026-11-05": (1, 1)}  # fmt: skip
    # Both ended while the watch was down, and were read as over by the first prediction after.
    # 9006 had left tonight at midnight, its result not yet in: its latest word is from before.
    back = "2026-11-05T04:31:00.000000Z"
    made = night["watch"].made()
    assert [r["settled"] for r in made if r["at"] >= "2026-11-05T04"] == [["9006", "9011"]] * len(
        [r for r in made if r["at"] >= "2026-11-05T04"])  # fmt: skip
    # The games of the days before, over long since, are not listed.
    assert all(r["settled"] == [] for r in made if r["at"] < "2026-11-05T04")
    assert {g["game"]: (g["status"], g["settled"]) for g in cover["games"]} == {
        "9006": ("unresolved", back), "9011": ("settled", back)}  # fmt: skip
    t = cover["total"]
    apart = t.get("called off", 0) + t.get("named and since on neither day", 0)
    assert t["games"] == apart + t["watched"]
    assert t["watched"] == sum(v for k, v in t.items() if k.startswith("last before the start"))
    early = next(g for g in cover["games"] if g["game"] == "9006")
    assert early["forecast"] == stamp(FIRST - HOUR) and early["last"]["kind"] == "forecast"


def test_a_season_refused_is_shown_beside_the_last_one_simulated(night):
    found = {s["as_of"][:16]: s for c, s, _ in night["told"]}
    under_way = found["2026-11-05T01:30"]["answers"]["season"]
    assert under_way["status"] == "unavailable" and "under way" in under_way["why"]
    assert under_way["last_good"]["made"] == "2026-11-05T00:30:00.000000Z"
    assert under_way["last_good"]["status"] == "stale"
    assert under_way["last_good"]["simulation"]
    # An hour on, refused again: still the last that was simulated, and not the last refused.
    later = found["2026-11-05T02:00"]["answers"]["season"]
    assert later["made"] == "2026-11-05T02:00:00.000000Z"
    assert later["last_good"] == under_way["last_good"]
    assert found["2026-11-05T00:30"]["answers"]["season"]["status"] == "current"


def test_each_answer_says_when_it_was_made_from_what_and_whether_it_is_current(night):
    found = {s["as_of"][:16]: s for c, s, _ in night["told"]}
    a = found["2026-11-04T16:02"]["answers"]["tomorrow"]
    assert (a["status"], a["calculated"], a["available"]) == (
        "current", "2026-11-04T16:00:00.000000Z", "2026-11-04T16:02:00.000000Z")  # fmt: skip
    assert a["inputs"] == night["watch"].made()[5]["inputs"]["watermarks"]
    # Half an hour on, with nothing new, the same prediction is still current: the word on the
    # game that moved is from 4 PM, and on the other from noon, when it was first listed.
    b = found["2026-11-04T16:30"]["answers"]["tomorrow"]
    assert (b["status"], b["made"], b["stale"]) == ("current", "2026-11-04T16:00:00.000000Z", [])
    assert b["games"]["9011"]["since"] == "2026-11-04T16:02:00.000000Z"
    t = found["2026-11-04T16:30"]["answers"]["tonight"]
    assert t["games"]["9006"]["since"] == "2026-11-04T12:00:00.000000Z"


def test_an_answer_not_checked_for_a_while_is_not_said_to_be_current(night):
    s = night["watch"].status(SIX + 4 * HOUR)
    assert s["answers"]["tonight"]["status"] == "unavailable"
    assert "not checked since" in s["answers"]["tonight"]["stale"]
    assert s["answers"]["tonight"]["checked"] == stamp(DOWN[0])
    # By the clock alone, with the same prediction: current as it was made, and not an hour on.
    early = [night["watch"].status(FIRST + n * HOUR)["answers"]["season"] for n in (0, 1)]
    assert [a["status"] for a in early] == ["current", "current"]
    made, checks = night["watch"].made(FIRST), night["watch"].checks(FIRST)
    late = current.status(made, checks, FIRST + HOUR, refresh=2 * HOUR, gap=45 * MIN)
    assert late["answers"]["season"]["status"] == "stale"
    assert late["answers"]["season"]["stale"] == ["not checked since"]


def test_delivery_counts_latency_and_the_time_nothing_ran(night):
    d = night["watch"].status()["delivery"]
    assert (d["unpinned"], d["failed"]) == (0, 0)
    # From what came in to the prediction there: on time, two minutes late to save, and
    # half an hour behind the service's own late save plus a minute.
    assert d["latency"] == {"took_in": 5, "median": 0.0, "most": 31 * 60.0}
    assert d["gaps"] == [{"from": stamp(DOWN[0]), "to": stamp(DOWN[1]), "seconds": 2.5 * 3600,
                          "current_again": stamp(DOWN[1] + MIN), "recovery": 60.0}]  # fmt: skip
    assert d["checks"] == len(STEPS) - 4 and d["predictions"] == len(night["watch"].made())


def test_every_earlier_answer_reads_the_same_after_all_that_came_later(night):
    """Statuses and coverage, read again as of each time they were first read, are what they
    were then: nothing later, the restart, the correction or the line left half written,
    changes them."""
    w = night["watch"]
    for _, s, cover in night["told"]:
        assert w.status(s["as_of"]) == s
        assert w.coverage(s["as_of"]) == cover
    assert len(w.checks()) == len(night["told"])


def test_the_correction_is_taken_in_and_the_earlier_score_stays_what_it_was(night):
    made = night["watch"].made()
    before = [r for r in made if r["at"] < stamp(THIRD)][-1]
    after = next(r for r in made if r["at"] == stamp(THIRD))
    assert after["inputs"]["watermarks"] != before["inputs"]["watermarks"]
    assert after["inputs"]["newest"] == stamp(THIRD)
    assert after["answers"]["season"]["simulation"] != before["answers"]["season"]["simulation"]
    store = night["watch"].store
    results = [
        [
            (g["id"], g["kind"], g["result"])
            for g in store.read("basketball", "four", r["answers"]["tonight"]["edition"])["games"]
        ]
        for r in (before, after)
    ]
    assert results == [[("9011", "over", {"home": 97, "away": 95, "winner": 1})],
                       [("9011", "over", {"home": 97, "away": 94, "winner": 1})]]  # fmt: skip


def test_a_pin_is_copied_again_while_the_service_writes_and_refused_if_it_always_does(
        tmp_path, monkeypatch):  # fmt: skip
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS)
    service = _service(tmp_path)
    service.supply.poll(FIRST)
    clock = Clock()
    clock.at = FIRST
    watch = _watch(tmp_path, clock)
    snapshot, writes = recorded.snapshot, iter([FIRST + 4 * HOUR])

    def written_meanwhile(*args, **kw):
        pin = snapshot(*args, **kw)
        later = next(writes, None)
        if later is not None:
            service.supply.poll(later)
        return pin

    monkeypatch.setattr(recorded, "snapshot", written_meanwhile)
    c = watch.tick()
    marks = {"season": service.season.watermark, "identity": service.names.watermark,
             "plays": service.plays.watermark}  # fmt: skip
    assert c["made"] and c["watermarks"] == marks
    assert watch.made()[-1]["inputs"]["watermarks"] == marks
    assert len(list((tmp_path / "watch" / "pins").iterdir())) == 1

    writes = iter([SIX + 2 * HOUR, SECOND, THIRD])
    clock.at = FIRST + HOUR
    c = watch.tick()
    assert c["made"] is None and "written while it was copied, 3 times" in c["why"]
    s = watch.status()
    assert s["delivery"]["unpinned"] == 1
    assert s["answers"]["season"]["status"] == "stale"
    assert s["answers"]["season"]["behind"] == {"seen": stamp(FIRST + HOUR),
                                                "watermarks": c["watermarks"]}  # fmt: skip
    assert c["watermarks"]["season"] == service.season.watermark
    assert {"newer input", "too old"} <= set(s["answers"]["season"]["stale"])
    service.close()


def test_a_watch_keeps_its_own_folder_and_terms(tmp_path):
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS[:1])
    service = _service(tmp_path)
    service.supply.poll(FIRST)
    with pytest.raises(ValueError, match="is in the service's folder"):
        Watch(tmp_path / "live", follower, tmp_path / "live" / "w", opener=_opener)
    clock = Clock()
    clock.at = FIRST
    _watch(tmp_path, clock).tick()
    with pytest.raises(ValueError, match="watches on other terms"):
        Watch(tmp_path / "live", follower, tmp_path / "watch", opener=_opener, draws=DRAWS + 1,
              clock=clock).tick()  # fmt: skip
    service.close()


def test_a_watch_goes_on_with_the_forecast_it_was_begun_with(tmp_path):
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS[:1])
    service = _service(tmp_path)
    service.supply.poll(FIRST)
    clock = Clock()
    clock.at = FIRST
    for name, own, other in (("old", None, "doubted"), ("new", "doubted", None)):
        def made(forecast, name=name):
            return Watch(tmp_path / "live", follower, tmp_path / name, opener=_opener,
                         draws=DRAWS, clock=clock, forecast=forecast)  # fmt: skip

        assert made(own).tick()["made"]
        held = json.loads((tmp_path / name / "watch.json").read_text())
        # One begun before there was a choice says nothing of it, and neither does this.
        assert held.get("forecast") == own and ("forecast" in held) == (own is not None)
        assert current.forecast(tmp_path / name) == own
        with pytest.raises(ValueError, match="watches on other terms.*and forecast"):
            made(other).tick()
        made(own).tick()
    service.close()


def test_a_watch_predicts_nothing_by_another_forecast_than_its_folder_s(tmp_path):
    """Else one folder would hold two forecasts, and what it published could not be read beside
    what came before it, or made again."""
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS[:1])
    service = _service(tmp_path)
    service.supply.poll(FIRST)
    clock = Clock()

    def tick(name, forecast, provider):
        def opener(into):
            return replace(_opener(into), provider=provider)

        return Watch(tmp_path / "live", follower, tmp_path / name, opener=opener, draws=DRAWS,
                     clock=clock, forecast=forecast).tick()  # fmt: skip

    for name, own, right, wrong, how in (
            ("old", None, places.learned, places.unsure, "keeps"),
            ("new", "doubted", places.unsure, places.learned, "leaves out")):  # fmt: skip
        clock.at = FIRST
        assert tick(name, own, right)["made"]
        clock.at = FIRST + HOUR
        c = tick(name, own, wrong)
        assert (c["made"], c["stage"]) == (None, "predict")
        assert f"the opener {how} the doubt about each team" in c["why"]
        assert tick(name, own, right)["made"]
        assert len(list((tmp_path / name / "made").iterdir())) == 2
        for path in (tmp_path / name / "editions").rglob("*.json"):
            assert json.loads(path.read_text())["edition"].get("forecast") == own
    service.close()


def test_a_prediction_that_fails_is_said_and_tried_again(tmp_path):
    follower = tmp_path / "follower"
    (follower / "kept").mkdir(parents=True)
    Ledger(follower / "follow.sqlite").close()
    write(follower / "kept", LISTS[:1])
    service = _service(tmp_path)
    service.supply.poll(FIRST)
    clock = Clock()
    clock.at = FIRST
    broken = _watch(tmp_path, clock,
                    opener=lambda into: (_ for _ in ()).throw(OSError("no room left")))  # fmt: skip
    c = broken.tick()
    assert (c["made"], c["why"]) == (None, "OSError: no room left")
    s = broken.status()
    assert s["answers"]["tonight"] == {"status": "unavailable", "why": "OSError: no room left"}
    clock.at = FIRST + MIN
    assert _watch(tmp_path, clock).tick()["made"]
    d = _watch(tmp_path, clock).status()["delivery"]
    assert (d["failed"], d["failures"], d["predictions"]) == (1, {"OSError: no room left": 1}, 1)
    assert json.loads((tmp_path / "watch" / "watch.json").read_text())["replay"] is True
    service.close()


def test_the_command_reads_what_the_watch_made_as_of_a_time(night, capsys):
    from statseye.engine.season.__main__ import main

    top, w = night["top"], night["watch"]
    base = [str(top / "live"), str(top / "follower"), "--into", str(top / "watch"),
            "--draws", str(DRAWS)]  # fmt: skip
    at = stamp(SIX + 4 * HOUR)
    assert main(["current", "status", *base, "--as-of", at]) == 0
    assert json.loads(capsys.readouterr().out) == w.status(SIX + 4 * HOUR)
    assert main(["current", "coverage", *base]) == 0
    # Read by the terms the folder was watched on, a replay, not by the command's own.
    assert json.loads(capsys.readouterr().out) == w.coverage()
    assert w.coverage()["delivery"] == "replayed"
    assert main(["current", "tick", *base, "--as-of", at]) == 2
    assert "--as-of goes with status, coverage and report" in capsys.readouterr().err
    assert main(["current", "tick", *base]) == 2
    assert "watches on other terms" in capsys.readouterr().err


def test_a_prediction_from_before_midnight_is_not_current_after_it(night):
    """With nothing new, no game begun and the prediction not old, the day turning alone makes
    it stale."""
    w, until = night["watch"], SIX + HOUR - MIN
    s = current.status(w.made(until), w.checks(until), SIX + HOUR + 5 * MIN, refresh=2 * HOUR,
                       gap=45 * MIN)  # fmt: skip
    assert s["answers"]["tomorrow"]["stale"] == ["the day turned"]
    assert s["answers"]["tomorrow"]["status"] == "stale"


def test_a_game_s_word_is_dated_from_when_it_last_changed_on_its_day(night):
    found = {s["as_of"][:16]: s for c, s, _ in night["told"]}
    games = found["2026-11-04T23:30"]["answers"]["tonight"]["games"]
    # Begun at 11 PM with nothing heard, it is no longer forecast from then.
    assert games["9006"] == {"kind": "unsupported", "why": games["9006"]["why"],
                             "since": "2026-11-04T23:00:00.000000Z"}  # fmt: skip


def _made(at, tonight, tomorrow, *, day="2026-11-04", settled=()):
    """A prediction as the watch keeps one, with only what coverage reads."""

    def answer(d, games):
        return {"day": d, "edition": "e", "simulation": "s", "why": None, "accounted": {},
                "games": {id: {"kind": kind, "status": status, "starts": starts, "why": None,
                               "under_way": False, "players": None, "names": [id],
                               "digest": kind} for id, (kind, status, starts) in games.items()}}  # fmt: skip

    return {"at": at, "available": at, "replay": False, "settled": settled,
            "answers": {"tonight": answer(day, tonight),
                        "tomorrow": answer("2026-11-05", tomorrow),
                        "players": {name: {"games": {id: {"status": "uncovered", "why": "none"}
                                                     for id in games}}
                                    for name, games in (("tonight", tonight),
                                                        ("tomorrow", tomorrow))}}}  # fmt: skip


def test_a_game_that_left_the_days_watched_or_was_called_off_is_counted_apart():
    early, late = "2026-11-04T12:00:00.000000Z", "2026-11-04T16:00:00.000000Z"
    after = "2026-11-05T02:00:00.000000Z"
    starts = "2026-11-05T20:00:00.000000Z"
    d = ("unsupported", "upcoming", "2026-11-04T23:00:00.000000Z")
    made = [
        _made(early, {"a": ("forecast", "upcoming", "2026-11-04T23:00:00.000000Z"), "d": d},
              {"b": ("forecast", "upcoming", starts), "c": ("forecast", "upcoming", starts)}),
        # b moved to a day not watched; c called off. A result read before a game began is
        # another's of its name; only one read after it counts.
        _made(late, {"a": ("forecast", "upcoming", "2026-11-04T23:00:00.000000Z"), "d": d},
              {"c": ("unsupported", "postponed", starts)}, settled=["a"]),
        _made(after, {"a": ("settled", "settled", "2026-11-04T23:00:00.000000Z"), "d": d},
              {"c": ("unsupported", "postponed", starts)}, settled=["a", "d"]),
    ]  # fmt: skip
    cover = current.coverage(made)
    assert {g["game"]: g["left"] for g in cover["games"]} == {
        "a": None, "d": None, "b": late, "c": None}  # fmt: skip
    # d's result is read too, but it was never forecast: nothing could be checked against it.
    assert {g["game"]: g["settled"] for g in cover["games"]} == {
        "a": after, "d": after, "b": None, "c": None}  # fmt: skip
    assert cover["total"] == {
        "games": 4, "called off": 1, "named and since on neither day": 1, "watched": 2,
        "there before the start": 2, "forecast before the start": 1,
        "last before the start: forecast": 1, "last before the start: unsupported": 1,
        "players projected before the start": 0,
        "forecast before the start, its result read since": 1, "forecast only once under way": 0,
        "perhaps forecast before the start": 0, "predictions": 3}  # fmt: skip
    for k in ("games", "watched", "called off", "named and since on neither day"):
        assert cover["total"][k] == sum(x.get(k, 0) for x in cover["days"].values()), k
    assert (
        current.coverage(made[:2])["total"]["forecast before the start, its result read since"] == 0
    )
    assert cover["delivery"] == "by receipt"


def test_a_service_at_rest_read_as_of_a_time_gone_by_is_a_replay_of_what_was_there_then(
        night, tmp_path):  # fmt: skip
    """The night over and the service stopped, a watch on a clock of its own reads it as of the
    morning before: from what had been received by then, and no later."""
    top, clock = night["top"], Clock()
    clock.at = FIRST + STEP
    w = Watch(top / "live", top / "follower", tmp_path / "again", opener=_opener, draws=DRAWS,
              clock=clock)  # fmt: skip
    assert w.tick()["made"]
    r = w.made()[0]
    assert (r["inputs"]["cutoff"], r["inputs"]["newest"]) == (stamp(FIRST + STEP), stamp(FIRST))
    assert r["inputs"]["watermarks"] == night["reference"].made()[-1]["inputs"]["watermarks"]
    same = next(x for x in night["reference"].made() if x["at"] == stamp(FIRST + STEP))
    # Read from all that came later, it is what was there at the time, game by game and from the
    # same simulation; its editions differ from those made then only in the watermarks they
    # say they were read from.
    for name in ("tonight", "tomorrow"):
        a, b = r["answers"][name], same["answers"][name]
        assert {k: v for k, v in a.items() if k != "edition"} == {
            k: v for k, v in b.items() if k != "edition"}  # fmt: skip
        then, now = (x.store.read("basketball", "four", y["answers"][name]["edition"])
                     for x, y in ((night["reference"], same), (w, r)))  # fmt: skip
        assert then["confidence"]["fresh"]["watermarks"] != now["confidence"]["fresh"]["watermarks"]
        for e in (then, now):
            del e["id"], e["confidence"]["fresh"]["watermarks"]
        assert then == now
    assert w.coverage()["delivery"] == "replayed"
