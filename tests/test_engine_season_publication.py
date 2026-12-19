"""What a watch published stays what it was: there from the time its receipt gives and no earlier,
as it was kept or not at all, and counted the same whatever comes later or is taken away."""

import json
import os
import shutil
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("numpy")

from test_engine_season_current import DRAWS, HOUR, MIN, SIX, _opener, _watch
from test_engine_season_frozen import made
from test_engine_season_watched import noon

from statseye.core import instant, stamp
from statseye.engine.future import Unsupported
from statseye.engine.season import nightly, published
from statseye.engine.season.application import Application
from statseye.engine.season.current import (
    ANSWERS,
    LOST,
    NOTHING,
    Watched,
    coverage,
    manifest,
    status,
)
from statseye.engine.season.frozen import Frozen

__all__ = ["noon"]  # Used by name, as a fixture.


def _start(noon, tmp_path, ticks=1, **more):
    _, clock = noon
    w = _watch(tmp_path, clock, **more)
    for n in range(ticks):
        clock.at += HOUR if n else timedelta(0)
        assert w.tick()["made"]
    return w, clock


def _app(w, tmp_path):
    place = _opener(published.latest(w.folder, tmp_path / "opened"))
    return Application([place], watch=w, opener=_opener, patience=None)


def _published(app, **asked):
    return published.published(app, app.select({"draws": DRAWS}), **asked)


def _file(w, n=-1):
    return w.folder / "made" / f"{w.made()[n]['name']}.json"


def _unproved(w):
    """The folder as one watched before receipts had digests: what was kept proves itself by its
    editions or not at all."""
    path = w.folder / "checks.jsonl"
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    path.write_text("".join(json.dumps({k: v for k, v in x.items() if k != "records"}) + "\n"
                            for x in lines))  # fmt: skip
    terms = json.loads((w.folder / "watch.json").read_text())
    (w.folder / "watch.json").write_text(json.dumps(terms | {"format": 2}))


def _change(path, change):
    r = json.loads(path.read_text())
    change(r)
    path.write_text(json.dumps(r))


# A copy goes to a new folder.


def test_a_copy_never_touches_what_is_there_already(noon, tmp_path):
    w, _ = _start(noon, tmp_path)
    out = tmp_path / "there"
    out.mkdir()
    (out / "mine.txt").write_text("mine")
    empty = tmp_path / "empty"
    empty.mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "nowhere")
    for into in (out, empty, tmp_path / "link"):
        with pytest.raises(ValueError, match="is there already: the copy is made in a new folder"):
            published.latest(w.folder, into)
    assert (out / "mine.txt").read_text() == "mine" and list(empty.iterdir()) == []
    with pytest.raises(ValueError, match="is in the watch's folder, which is only read"):
        published.latest(w.folder, w.folder / "copy")
    before = sorted(p.name for p in tmp_path.iterdir())
    into = published.latest(w.folder, tmp_path / "new" / "copy")
    assert (into / "pinned.json").exists()
    assert [p.name for p in into.parent.iterdir()] == ["copy"]  # Nothing is left beside it.
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([*before, "new"])


def test_a_pin_taken_away_as_it_is_copied_gives_the_one_before_it(noon, tmp_path, monkeypatch):
    w, _ = _start(noon, tmp_path, ticks=2)
    first, last = (w.folder / "pins" / r["inputs"]["pin"] for r in w.made())
    real = shutil.copytree

    def halfway(source, target, *more, **how):
        if Path(source) == last:
            Path(target).mkdir()
            (Path(target) / "part").write_text("part")
            raise FileNotFoundError(source)
        return real(source, target, *more, **how)

    monkeypatch.setattr(published.shutil, "copytree", halfway)
    into = published.latest(w.folder, tmp_path / "copy")
    assert json.loads((into / "pinned.json").read_text()) == json.loads(
        (first / "pinned.json").read_text())  # fmt: skip
    assert not (into / "part").exists()


def test_a_folder_that_comes_to_be_there_during_the_copy_is_left_as_it_is(
        noon, tmp_path, monkeypatch):  # fmt: skip
    w, _ = _start(noon, tmp_path)
    real, out = published._taken, tmp_path / "copy"

    def taken(pin, into):
        out.mkdir()
        (out / "mine.txt").write_text("mine")
        return real(pin, into)

    monkeypatch.setattr(published, "_taken", taken)
    with pytest.raises(ValueError, match="is there already"):
        published.latest(w.folder, out)
    assert [p.name for p in out.iterdir()] == ["mine.txt"]


# A prediction is published when its receipt says it is there.


@pytest.mark.parametrize(("early", "credit"), [(timedelta(seconds=1), False), (MIN, True)])
def test_a_prediction_kept_late_is_there_from_then_and_no_earlier(
        noon, tmp_path, monkeypatch, early, credit):  # fmt: skip
    """Five seconds pass before what was made is on the disk: past the start, or not yet."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    clock.at = SIX - early
    real, seen = os.link, []

    def slow(source, target, **how):
        if Path(target).parent == w.folder / "made":
            clock.at += timedelta(seconds=5)
            seen.append((w.made(), w.unconfirmed()))
        return real(source, target, **how)

    monkeypatch.setattr(os, "link", slow)
    assert w.tick()["made"]
    assert seen == [([], [])]
    (r,) = w.made()
    assert (r["available"], r["uncertain"]) == (stamp(clock.at), None)
    assert r["ready"] == r["written"] == stamp(SIX - early)  # Its editions were, and it was not.
    assert len(w.made(SIX)) == credit
    cover = {g["game"]: g for g in w.coverage()["games"]}
    assert cover["9006"]["forecast"] == (stamp(clock.at) if credit else None)
    assert cover["9006"]["perhaps"] is None
    (game,) = [g for g in nightly.report(w)["games"] if g["game"] == "9006"]
    assert (game["forecasts"], game["forecast"] is not None) == (int(credit), credit)


def test_one_that_may_have_been_there_before_the_start_is_counted_as_that(
        noon, tmp_path, monkeypatch):  # fmt: skip
    """Stopped a minute before the start with its prediction kept, and found a minute after it."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    clock.at = SIX - MIN
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", lambda told: (_ for _ in ()).throw(KeyboardInterrupt))
        w.tick()
    assert w.made() == [] and len(w.unconfirmed()) == 1
    clock.at = SIX + MIN
    w = _watch(tmp_path, clock)
    c = w.tick()
    first, second = w.made()  # It began since, so it is predicted again too, by the same tick.
    assert first["available"] == second["available"] == c["written"]
    assert (first["uncertain"], second["uncertain"]) == (stamp(SIX - MIN), None)
    cover = w.coverage()
    game = next(g for g in cover["games"] if g["game"] == "9006")
    assert (game["forecast"], game["perhaps"]) == (None, stamp(SIX - MIN))
    assert cover["days"]["2026-11-04"]["perhaps forecast before the start"] == 1
    # The later game had not started, and its forecast counts.
    assert cover["days"]["2026-11-04"]["forecast before the start"] == 1
    said = nightly.text(nightly.report(w))
    assert "| Perhaps forecast before it, with nothing that proves it | 1 | 0 |" in said
    assert "| Published only by a later tick, the one that made it stopped | 1 |" in said


def test_what_a_stopped_tick_left_is_published_only_if_it_is_what_its_editions_say(
        noon, tmp_path, monkeypatch):  # fmt: skip
    _, clock = noon
    w = _watch(tmp_path, clock)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", lambda told: (_ for _ in ()).throw(KeyboardInterrupt))
        w.tick()
    (path,) = (w.folder / "made").glob("*.json")
    _change(path, lambda r: r["answers"]["tonight"]["games"]["9006"].update(kind="cancelled"))
    clock.at += MIN
    c = w.tick()
    assert c["because"] == ["nothing was predicted yet"] and path.stem not in c["records"]
    assert [r["name"] for r in w.made()] == [c["made"]]
    app = _app(w, tmp_path)
    now = published.timeline(app, app.select({"draws": DRAWS}))
    assert [x["name"] for x in now["unconfirmed"]] == [path.stem]
    assert [x["available"] for x in now["times"]] == [c["written"]]


def test_the_receipt_is_written_after_everything_it_is_for_is_on_the_disk(
        noon, tmp_path, monkeypatch):  # fmt: skip
    from statseye.engine.season import current

    _, clock = noon
    w = _watch(tmp_path, clock)
    order, real, check = [], current._settled, w._check
    monkeypatch.setattr(current, "_settled", lambda p: (order.append(p.parent.name), real(p)))
    monkeypatch.setattr(w, "_check", lambda told: (order.append("receipt"), check(told))[1])
    w.tick()
    # Both editions, each in the folder of its day; the prediction; and then its receipt.
    # Then the folder the log was begun in, or the log itself might not be found again.
    assert order == ["2026-11-04", "2026-11-05", "made", "receipt", "watch"]


# What was changed since is not what was published.


CHANGES = {
    "kind": ("tonight", lambda r: r["answers"]["tonight"]["games"]["9006"].update(kind="cancelled")),
    "starts": ("tonight", lambda r: r["answers"]["tonight"]["games"]["9006"].update(
        starts=stamp(SIX + HOUR))),
    "day": ("tonight", lambda r: r["answers"]["tonight"].update(day="2026-11-03")),
    "competition": ("tonight", lambda r: r.update(competition="other")),
    "cutoff": ("tonight", lambda r: r["inputs"].update(cutoff=stamp(SIX))),
    "zone": ("tonight", lambda r: r.update(zone="Pacific/Auckland")),
    "simulation": ("season", lambda r: r["answers"]["season"].update(simulation="other")),
    "season's day": ("season", lambda r: r["answers"]["season"].update(day="2026-11-05")),
    "players": ("players", lambda r: r["answers"]["players"]["tonight"]["games"]["9006"].update(
        status="projected")),
    "players' word": ("players", lambda r: r["answers"]["players"]["tomorrow"].update(
        status="available")),
}  # fmt: skip


@pytest.mark.parametrize("what", CHANGES)
def test_a_summary_changed_since_is_never_shown_or_counted(noon, tmp_path, what):
    """Twice: where the receipt has the digest of what was published, and where, as in a folder
    watched before receipts had one, only the editions can say."""
    w, clock = _start(noon, tmp_path, ticks=2)
    app = _app(w, tmp_path)
    first, _ = w.made()
    whole = w.status()
    name, change = CHANGES[what]
    path, kept = _file(w), _file(w).read_text()
    _change(path, change)
    (lost,) = w.lost()
    assert lost["why"] == f"{path} was changed since it was published"
    assert [r["name"] for r in w.made()] == [first["name"]]
    s = w.status()
    for n in ANSWERS:
        a = s["answers"][n]
        assert (a["status"], a["why"]) == ("unavailable", f"{LOST}: {lost['why']}")
        assert a["available"] == lost["available"]
    good = s["answers"]["season"]["last_good"]
    assert (good["available"], good["status"]) == (first["available"], "stale")
    d = _published(app)
    assert d["why"] == f"{LOST}: {lost['why']}" and d["prediction"] is d["tonight"] is None
    assert published.again(app, app.select({"draws": DRAWS}))["why"] == d["why"]
    told = nightly.report(w)
    assert told["checks"]["lost"] == [lost]
    assert f"- {lost['name']}: {lost['why']}" in nightly.text(told)
    assert {g["predictions"] for g in told["games"]} == {1}
    assert nightly.report(w, first["available"])["checks"]["lost"] == []
    # What was published earlier is as it was, and the next tick predicts again.
    assert _published(app, at=first["available"])["prediction"]["name"] == first["name"]
    path.write_text(kept)
    assert w.status() == whole
    _unproved(w)
    reader = Watched(w.folder, clock=clock)
    assert all(
        reader.served(r, n) is None for r in reader.made() for n in ANSWERS if n != "players"
    )
    _change(path, change)
    assert reader.lost() == []
    why = reader.served(reader.made()[-1], name)
    assert why is not None
    a = reader.status()["answers"][name]
    assert (a["status"], a["why"]) == ("unavailable", why)
    assert a.get("simulation") is None and a.get("days") is None
    if name == "tonight":
        game = next(g for g in reader.coverage()["games"] if g["game"] == "9006")
        assert (game["status"], game["starts"]) == ("upcoming", stamp(SIX))
        assert game["last"]["kind"] == "not read" and why in game["last"]["why"]
    spans = [x for x in nightly.report(reader)["unavailable"] if x["answer"] == name]
    assert {"why": why, "predictions": 1} in spans[-1]["whys"]


def test_a_prediction_cut_short_or_taken_away_is_said_and_made_again(noon, tmp_path):
    w, clock = _start(noon, tmp_path, ticks=2)
    path = _file(w)
    path.write_text(path.read_text()[:200])
    assert "was changed since it was published" in w.lost()[0]["why"]
    path.unlink()
    (lost,) = w.lost()
    assert "cannot be read" in lost["why"]
    assert w.status()["answers"]["tonight"]["status"] == "unavailable"
    clock.at += MIN
    c = w.tick()
    assert c["because"] == [LOST] and c["made"]
    assert w.status()["answers"]["tonight"]["status"] == "current"
    assert w.status()["delivery"]["lost"] == [lost]
    # With none left that reads back, it is still not said that none was published.
    for p in (w.folder / "made").iterdir():
        p.unlink()
    assert published._watch(Application([_opener(published_pin(w, tmp_path))], watch=w), None) == (
        None, f"{LOST}: {w.lost()[-1]['why']}")  # fmt: skip
    clock.at += MIN
    assert w.tick()["because"] == [LOST]


def published_pin(w, tmp_path):
    """The latest pin itself, for where no prediction is left to find it by."""
    pin = sorted(x for x in (w.folder / "pins").iterdir())[-1]
    return shutil.copytree(pin, tmp_path / "by hand")


def test_a_prediction_with_a_part_gone_is_lost_though_no_receipt_has_its_digest(noon, tmp_path):
    w, clock = _start(noon, tmp_path, ticks=2)
    _unproved(w)
    kept = _file(w).read_text()
    path, reader = _file(w), Watched(w.folder, clock=clock)
    for take, said in ((lambda r: r["answers"].pop("season"), "it has no season"),
                       (lambda r: r.pop("inputs"), "it has no inputs"),
                       (lambda r: r.update(name="another"), "it is of another name")):  # fmt: skip
        path.write_text(kept)
        _change(path, take)
        assert said in reader.lost()[0]["why"] and len(reader.made()) == 1
        assert reader.status()["answers"]["season"]["status"] == "unavailable"


# What was said of an earlier time stays the same.


def _lasting(told):
    return {k: v for k, v in told.items() if k != "operational"}


def test_all_that_is_said_of_a_time_is_the_same_whatever_comes_later(noon, tmp_path):
    service, clock = noon
    g = next(x for x in service.records.read(clock.at).season.fixtures if x.id == "9006")
    w, clock = _start(noon, tmp_path, frozen=Frozen([made(g, SIX)]))
    app = _app(w, tmp_path)
    at = stamp(clock.at)
    (pin,) = (w.folder / "pins").iterdir()
    before = nightly.report(w, at), _published(app, at=at), w.status(at), w.coverage(at)
    assert before[0]["schedule"]["listed"] == 2 and before[0]["teams"]["corran"] == "Corran"
    for _ in range(3):
        clock.at += HOUR
        assert w.tick()["made"]
    assert not pin.exists()
    after = nightly.report(w, at), _published(app, at=at), w.status(at), w.coverage(at)
    assert _lasting(before[0]) == _lasting(after[0]) and before[1:] == after[1:]
    assert [x["available"] for x in after[1]["times"]] == [at]
    assert after[0]["operational"]["bytes"] > before[0]["operational"]["bytes"]
    now = published.timeline(app, app.select({"draws": DRAWS}))
    assert len(now["times"]) == 4 and now["read"] == stamp(clock.at)


def test_a_folder_watched_before_predictions_kept_their_schedule_is_read_from_its_last_pin(
        noon, tmp_path):  # fmt: skip
    w, _ = _start(noon, tmp_path)
    _unproved(w)
    for p in (w.folder / "made").iterdir():
        _change(p, lambda r: r.update(available=r.pop("ready")) or r.pop("manifest"))
    reader = Watched(w.folder)
    assert "nothing was given to open a pin with" in nightly.report(reader)["schedule"]["why"]
    reader.opener = _opener
    told = nightly.report(reader)
    assert told["schedule"]["listed"] == 2 and told["teams"]["corran"] == "Corran"
    (r,) = reader.made()
    assert (r["proved"], r["available"]) == (False, w.checks()[0]["written"])
    for pin in (w.folder / "pins").iterdir():
        (pin / "pinned.json").unlink()
    told = nightly.report(reader)
    assert told["schedule"]["listed"] is None
    assert "no pin is kept to read one from" in told["schedule"]["why"]
    assert [x["listed"] for x in told["days"]] == [None, None]
    with pytest.raises(Unsupported, match="keeps no pin"):
        published.latest(w.folder, tmp_path / "none")
    # Another watch does not go on in it: what it would keep is not kept the same way.
    with pytest.raises(ValueError, match="watches on other terms"):
        w.tick()


def test_each_day_is_counted_by_itself_and_its_players_apart(noon, tmp_path):
    """The first prediction comes as the first game is under way, and the other is still to come."""
    service, clock = noon
    games = {x.id: x for x in service.records.read(clock.at).season.fixtures}
    clock.at = SIX + MIN
    w = _watch(tmp_path, clock, frozen=Frozen([made(games["9011"], SIX + HOUR / 2)]))
    assert w.tick()["made"]
    told = nightly.report(w)
    today, after = told["days"]
    assert (today["day"], today["listed"], after["listed"]) == ("2026-11-04", 2, 0)
    t = today["total"]
    assert (t["watched"], t["there before the start"]) == (2, 1)
    assert t["last before the start: not there"] == 1
    assert today["players"] == {"games": 2, "projected": 1, "whys": [
        {"why": "no prediction was there before it started", "games": 1}]}  # fmt: skip
    assert after["players"] == {"games": 0, "projected": 0, "whys": []}
    assert NOTHING == w.tick()["why"] and instant(told["to"]) == SIX + MIN


def test_a_game_is_counted_once_by_what_was_there_before_its_start_and_on_its_own_day():
    at = "2026-11-04T{}:00.000000Z".format

    def word(when, games, uncertain=None, tomorrow=()):
        told = lambda kind, under_way=False: {  # noqa: E731
            "kind": kind, "why": None, "status": "upcoming", "starts": at("18:00"),
            "players": None, "under_way": under_way}  # fmt: skip
        return {
            "at": at(when), "available": at(when), "uncertain": uncertain and at(uncertain),
            "earliest": at(uncertain or when),
            "replay": False, "settled": [], "answers": {"players": {}, "tonight": {
                "day": "2026-11-04", "games": {g: told(*how) | {"names": [g]}
                                              for g, how in games.items()}},
                "tomorrow": {"day": "2026-11-05", "games": {
                    g: told("unsupported") | {"starts": "2026-11-05T18:00:00.000000Z", "names": [g]}
                    for g in tomorrow}}}}  # fmt: skip

    none, live, set_ = ("unsupported",), ("forecast", True), ("forecast",)
    made = [
        word("10:00", {"both": set_, "live": none, "late": none, "unsure": none}, None, ["next"]),
        # Kept by a tick that stopped: perhaps there at 17:00, and at 18:30 perhaps no longer.
        word("19:00", {"both": live, "live": live, "late": set_, "unsure": set_}, "17:00", ["next"]),
        word("19:30", {"both": live, "live": live, "late": set_, "unsure": set_}, "18:30", ["next"]),
    ]  # fmt: skip
    told = coverage(made)
    rows = {g["game"]: g for g in told["games"]}
    assert [rows[g]["forecast"] for g in ("both", "live", "late")] == [at("10:00"), None, None]
    # Forecast after its start though not yet under way is not called under way.
    assert [rows[g]["under_way"] for g in ("both", "live", "late")] == [
        at("19:00"), at("19:00"), None]  # fmt: skip
    assert {g: rows[g]["perhaps"] for g in ("both", "late")} == dict.fromkeys(
        ("both", "late"), at("17:00"))  # fmt: skip
    assert coverage([made[0], made[2]])["games"][0]["perhaps"] is None
    one, two = told["days"]["2026-11-04"], told["days"]["2026-11-05"]
    assert (one["games"], two["games"], told["total"]["games"]) == (4, 1, 5)
    # The one forecast before its start is not counted again as anything less.
    assert one["forecast before the start"] == one["forecast only once under way"] == 1
    assert one["perhaps forecast before the start"] == 3
    assert two["last before the start: unsupported"] == two["watched"] == 1


def test_a_schedule_is_kept_with_every_name_a_game_is_known_by():
    f = lambda id, hour, listed=(): SimpleNamespace(  # noqa: E731
        id=id, starts=None if hour is None else SIX + hour * HOUR, listed=listed, home="a", away="b",
        status="upcoming")  # fmt: skip
    season = SimpleNamespace(
        fixtures=[f("late", 1), f("one", 0, (("espn", "401"), ("nba", "22"))), f("none", None),
                  f("next", 24)],
        competition=SimpleNamespace(teams=[SimpleNamespace(id="a", name="Ay")]))  # fmt: skip
    told = manifest(season, ZoneInfo("America/New_York"), ["2026-11-04", "2026-11-06"])
    assert [(g["id"], g["names"]) for g in told["days"]["2026-11-04"]] == [
        ("one", ["22", "401", "one"]), ("late", ["late"])]  # fmt: skip
    assert told["days"]["2026-11-06"] == [] and told["teams"] == {"a": "Ay"}


def test_a_prediction_lost_since_takes_nothing_from_what_stood_before_it(noon, tmp_path):
    w, _ = _start(noon, tmp_path, ticks=2)
    first, _ = w.made()
    at = instant(first["available"])
    whole = status(w.made(), w.checks(), at)
    _file(w).write_text("{}")
    assert len(w.lost()) == 1
    assert status(w.made(), w.checks(), at, lost=w.lost()) == whole
    assert whole["answers"]["tonight"]["status"] == "current" and whole["delivery"]["lost"] == []


# When it was there. The time passes, or a write goes wrong, at each step on its way out.


SECONDS = 5 * timedelta(seconds=1)
EARLY = SIX - timedelta(seconds=1)


def _before(monkeypatch, folder, step, do):
    """Have something happen just before one step of publishing, the first time it comes to it."""
    from statseye.engine.season import current

    write, sync, settled = os.write, os.fsync, current._settled
    state = {"written": False, "done": False}

    def now(which):
        if which == step and not state["done"]:
            state["done"] = True
            do()

    def slow_write(held, data):
        line = b'"made"' in data and b'"watermarks"' in data
        now("line" if line else "confirmation" if b'"confirms"' in data else None)
        n = write(held, data)
        state["written"] |= line
        return n

    def slow_sync(held):
        now("sync" if state["written"] else None)
        return sync(held)

    def slow_settled(path):
        kind = "folder" if path.name == "checks.jsonl" else path.parent.name
        now({"made": "prediction", "folder": "folder"}.get(kind, "edition"))
        return settled(path)

    monkeypatch.setattr(os, "write", slow_write)
    monkeypatch.setattr(os, "fsync", slow_sync)
    monkeypatch.setattr(current, "_settled", slow_settled)
    return state


STEPS_ = ("edition", "prediction", "line", "sync", "folder", "confirmation")


@pytest.mark.parametrize("step", STEPS_)
def test_a_stall_at_any_step_never_makes_it_there_before_the_start(
        noon, tmp_path, monkeypatch, step):  # fmt: skip
    """Five seconds pass before one step, and the game starts in the first of them. Only once its
    receipt is on the disk was it there: that the second line comes late takes nothing from it."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    clock.at = EARLY

    def stall():
        clock.at += SECONDS

    with monkeypatch.context() as m:
        state = _before(m, w.folder, step, stall)
        c = w.tick()
    assert state["done"] and c["made"]
    there = EARLY if step == "confirmation" else EARLY + SECONDS
    (r,) = w.made()
    assert (r["available"], r["proof"], r["uncertain"]) == (stamp(there), "confirmed", None)
    assert c["there"] == stamp(there) and len(w.made(SIX)) == (there < SIX)
    # As of the start it is there for every reader, or for none.
    assert len(w.stand(SIX).made) == len(w.stand(SIX).checks) == (there < SIX)
    assert (w.status(SIX)["answers"] is not None) == (there < SIX)
    game = next(g for g in w.coverage()["games"] if g["game"] == "9006")
    assert game["forecast"] == (stamp(there) if there < SIX else None)
    # It may have been there where its line was under way before the start, and that is said.
    perhaps = step in ("line", "sync", "folder")
    assert game["perhaps"] == (stamp(EARLY) if perhaps else None)
    assert (r["earliest"] == stamp(EARLY)) == (step not in ("edition", "prediction"))
    # A reader that was not here, and one after another tick, say the same.
    clock.at += MIN
    w.tick()
    for reader in (Watched(w.folder, clock=clock), Watched(w.folder)):
        assert reader.made()[0] == r and len(reader.made(SIX)) == (there < SIX)


@pytest.mark.parametrize("step", ["line", "confirmation"])
def test_a_reader_during_a_stall_is_told_only_what_is_there(noon, tmp_path, monkeypatch, step):
    """Before its line there is nothing to read. Between the two lines there is, and it is said to
    be there from when it was read, and from no time before."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    clock.at, seen = EARLY, []

    def look():
        clock.at += SECONDS
        seen.append((w.made(), w.made(SIX), [x["name"] for x in w.unconfirmed()]))

    with monkeypatch.context() as m:
        _before(m, w.folder, step, look)
        c = w.tick()
    ((made_, by_six, waiting),) = seen
    assert by_six == []
    if step == "line":
        assert (made_, waiting) == ([], [c["made"]])
    else:
        (r,) = made_
        assert waiting == [] and r["proof"] is None
        assert (r["available"], r["uncertain"]) == (stamp(EARLY + SECONDS), stamp(EARLY))


def test_a_line_written_in_pieces_is_written_whole(noon, tmp_path, monkeypatch):
    _, clock = noon
    w, real = _watch(tmp_path, clock), os.write
    with monkeypatch.context() as m:
        m.setattr(os, "write", lambda held, data: real(held, bytes(data[:7])))
        assert w.tick()["made"]
        clock.at += HOUR
        assert w.tick()["made"]
    log = w.folder / "checks.jsonl"
    assert [("confirms" in json.loads(x)) for x in log.read_bytes().splitlines()] == [
        False, True] * 2  # fmt: skip
    with log.open("ab") as held:  # What is no line of a watch's is passed over.
        held.write(b"7\n[]\nnone\n")
    assert [r["proof"] for r in w.made()] == ["confirmed"] * 2


@pytest.mark.parametrize("step", ["line", "sync", "confirmation"])
def test_a_write_that_fails_proves_nothing_and_the_next_tick_says_when(
        noon, tmp_path, monkeypatch, step):  # fmt: skip
    """The disk is full, or will not say that it has it, a minute before the start. A part of a
    line may be left. The next tick is a minute after."""
    _, clock = noon
    w = _watch(tmp_path, clock)
    clock.at = SIX - MIN
    log, real = w.folder / "checks.jsonl", os.write

    def fail():
        if step != "sync":
            with log.open("ab") as held:
                real(held.fileno(), b'{"confirms": "ab' if step == "confirmation" else b'{"at": "2')
        raise OSError("no space left on the disk")

    with monkeypatch.context() as m, pytest.raises(OSError, match="no space left"):
        _before(m, w.folder, step, fail)
        w.tick()
    for clock.at in (SIX - MIN / 2, SIX + MIN):
        for reader in (w, Watched(w.folder, clock=clock)):
            if step == "line":
                assert reader.made() == [] and len(reader.unconfirmed()) == 1
                continue
            # It can be read, and nothing says since when: so since now, whenever that is.
            (r,) = reader.made()
            assert (r["proof"], r["available"]) == (None, stamp(clock.at))
            assert r["earliest"] == r["uncertain"] == stamp(SIX - MIN)
    c = w.tick()
    first = w.made()[0]
    assert first["available"] == (c["there"] if step == "line" else c["at"]) == stamp(SIX + MIN)
    assert first["proof"] == ("confirmed" if step == "line" else "next check")
    assert (first["uncertain"], w.made(SIX)) == (stamp(SIX - MIN), [])
    game = next(g for g in w.coverage()["games"] if g["game"] == "9006")
    assert (game["forecast"], game["perhaps"]) == (None, stamp(SIX - MIN))
    # What was left of the line that failed is no tick, and spoils none after it.
    assert len(w.checks()) == (1 if step == "line" else 2)


@pytest.mark.parametrize("format", [2, 3])
def test_a_folder_of_an_older_format_is_read_by_what_it_proves(noon, tmp_path, format):
    """It has no second lines. Each prediction was there when the next check began, and the last
    when it is read: no time is taken from its own line, which was written before it was there."""
    w, clock = _start(noon, tmp_path, ticks=3)
    log, terms = w.folder / "checks.jsonl", w.folder / "watch.json"
    lines = [x for x in log.read_text().splitlines() if "confirms" not in json.loads(x)]
    log.write_text("".join(x + "\n" for x in lines))
    terms.write_text(json.dumps(json.loads(terms.read_text()) | {"format": format}))
    before, checks = log.read_bytes(), [json.loads(x) for x in lines]
    clock.at += MIN
    made_ = Watched(w.folder, clock=clock).made()
    assert [(r["available"], r["proof"]) for r in made_] == [
        (checks[1]["at"], "next check"),
        (checks[2]["at"], "next check"),
        (stamp(clock.at), None),
    ]
    assert [r["earliest"] for r in made_] == [c["written"] for c in checks]
    assert log.read_bytes() == before  # And nothing is added to it.


def test_a_clock_set_back_never_makes_it_there_before_it_was_written(noon, tmp_path, monkeypatch):
    _, clock = noon
    w = _watch(tmp_path, clock)

    def back():
        clock.at -= HOUR

    with monkeypatch.context() as m:
        _before(m, w.folder, "sync", back)
        c = w.tick()
    assert c["there"] == c["written"] == w.made()[0]["available"]


# One prediction, by its name.


def test_two_that_came_to_be_there_at_one_time_are_told_apart_by_name(noon, tmp_path, monkeypatch):
    _, clock = noon
    w = _watch(tmp_path, clock)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", lambda told: (_ for _ in ()).throw(KeyboardInterrupt))
        w.tick()
    clock.at += HOUR
    w.tick()
    first, second = w.made()
    assert first["available"] == second["available"]
    app = _app(w, tmp_path)
    for r, n in ((first, 1), (second, 2)):
        stood = w.stand(r["name"])
        assert [x["name"] for x in stood.made] == [x["name"] for x in (first, second)[:n]]
        d = _published(app, at=r["name"])
        assert d["prediction"]["name"] == r["name"]
        assert w.status(r["name"])["answers"]["tonight"]["made"] == r["at"]
        own = published.again(app, app.select({"draws": DRAWS}), at=r["name"])
        assert own["published"]["name"] == r["name"]
    assert _published(app, at=first["available"])["prediction"]["name"] == second["name"]


def test_the_seasons_of_a_prediction_are_never_given_with_something_put_in(noon, tmp_path):
    w, _ = _start(noon, tmp_path)
    app, terms = _app(w, tmp_path), {"draws": DRAWS}
    put = app.select(terms | {"scenario": {"cancel": ["9006"]}})
    with pytest.raises(Unsupported, match="put in"):
        published.seasons(app, put)
    with pytest.raises(Unsupported, match="put in"):
        app.answer("ask", put, question="chance of champion(corran)", at=w.made()[0]["name"])
    assert published.seasons(app, app.select(terms)).to_dict()["name"] == w.made()[0]["name"]


def test_a_prediction_named_is_that_one_or_none(noon, tmp_path, monkeypatch):
    w, clock = _start(noon, tmp_path, ticks=2)
    app, (first, second) = _app(w, tmp_path), w.made()
    s = app.select({"draws": DRAWS})
    clock.at += HOUR
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):
        m.setattr(w, "_check", lambda told: (_ for _ in ()).throw(KeyboardInterrupt))
        w.tick()
    (waiting,) = w.unconfirmed()
    _change(w.folder / "made" / f"{second['name']}.json", lambda r: r.update(replay=None))
    for name, why in ((waiting["name"], "nothing to prove it was published"),
                      ("20200101T000000000000Z", "is not here"),
                      (second["name"], "no longer reads back as it was published")):  # fmt: skip
        for look in (w.stand, w.status, w.coverage):
            with pytest.raises(ValueError, match=why):
                look(name)
        d = _published(app, at=name)
        assert d["prediction"] is None and why in d["why"]
        assert d["tonight"] is d["tomorrow"] is d["season"] is None
        with pytest.raises(ValueError, match=why):
            published.seasons(app, s, name)
    # The one before the one lost stands as it did.
    assert _published(app, at=first["name"])["prediction"]["name"] == first["name"]
