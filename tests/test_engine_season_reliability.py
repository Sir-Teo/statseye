"""Every sport through the service the same way, and what is said when something did not hold."""

import copy
import json
from dataclasses import replace
from datetime import timedelta

import pytest

from statseye.core import Fact, instant, stamp
from statseye.engine.season import places, reliability
from statseye.engine.season.__main__ import main
from statseye.engine.season.service import incidents
from statseye.engine.season.timeline import Store


@pytest.fixture(scope="module")
def tennis(tmp_path_factory):
    (place,) = places.invented(tmp_path_factory.mktemp("records"), ["tennis"])
    return place


def test_every_sport_runs_killed_or_not_and_holds(tmp_path):
    found = reliability.report(tmp_path, ["soccer", "tennis", "football"], days=0.5, draws=40)
    assert found["held"] and set(found["sports"]) == {"soccer", "tennis", "football"}
    assert "no season in a ledger" in found["sports"]["football"]["unavailable"]
    for sport in ("soccer", "tennis"):
        told = found["sports"][sport]
        for name in ("straight", "killed"):
            assert all(v is None for v in told[name]["checks"].values()), (sport, name)
            assert told[name]["figures"]["projections"] > 0
        assert "recovered service" in told["killed"]["figures"]["incidents"]
        assert "recovered service" not in told["straight"]["figures"]["incidents"]
        # Killed or not, the season comes to the same last projection.
        assert (
            told["killed"]["figures"]["projections"] == told["straight"]["figures"]["projections"]
        )
        # It was killed while news came in, and went on with it.
        assert told["from"] < told["news"] < told["killed at"] < told["until"]
        for name in ("straight", "killed"):
            assert told[name]["figures"]["brought in"] > 0
        made = Store(tmp_path / sport / "killed" / "projections", reads=True).lines()
        assert any(line["record"]["at"] > told["killed at"] for line in made)
    assert json.loads((tmp_path / "reliability.json").read_text()) == found
    text = reliability.text(found)
    assert "football: unavailable" in text and text.endswith("everything held")


def test_a_check_says_what_did_not_hold(tmp_path, tennis):
    until = reliability.first_news(tennis) + timedelta(hours=6)
    run = reliability.rehearse(tennis, tmp_path / "run", until=until, draws=40)
    try:
        assert all(v is None for v in reliability.checks(run, killed=False).values())
        # A run that was never killed has no recovery to show.
        assert reliability.checks(run, killed=True)["recovered"] == (
            "the service said: started, stopped"
        )
        # Something the source told by then that never reached the service's ledger.
        run.supply.facts.insert(
            0, Fact.from_dict({**run.supply.facts[0].to_dict(), "event_id": "x"})
        )
        assert "1 of" in reliability.checks(run, killed=False)["nothing lost"]
        run.supply.facts.pop(0)
        # And something in the service's ledger that the source never told.
        last = max(i for i, f in enumerate(run.supply.facts) if f.received_at <= run.until)
        told = run.supply.facts.pop(last)
        assert "1 are that were not told" in reliability.checks(run, killed=False)["nothing lost"]
        run.supply.facts.insert(last, told)
        # Other numbers to play the season with are found out.
        other = copy.copy(tennis.provider)
        other.base = tennis.provider.base + 0.02
        run.place = replace(tennis, provider=other)
        found = reliability.checks(run, killed=False)
        assert "the chances are not what they were" in found["made again"]
        assert found["as if nothing happened"] == "its chances are others"
    finally:
        run.close()


def test_a_run_goes_on_in_recorded_time_after_its_sign_of_life_is_lost(tmp_path, tennis):
    news = reliability.first_news(tennis)
    until, kill = news + timedelta(hours=20), news + timedelta(hours=3)
    # Projections far apart, so that the last one is long before the last news brought in.
    pace = replace(reliability.PACE, gap=8 * 3600.0, every=12 * 3600.0)
    run = reliability.rehearse(tennis, tmp_path / "run", until=until, kill=kill, draws=40,
                               pace=pace)  # fmt: skip
    try:
        said = [i for i in incidents(run.folder) if i["about"] == "service"]
        assert [i["kind"] for i in said] == ["started", "recovered", "stopped"]
        # It knew its sign of life was lost, and not only that it ended.
        assert "status.json" in said[1]["why"]
        # Nothing was brought in twice, and nothing out of order.
        times = [b["provenance"]["replay"] for b in run.own.batches()]
        assert times == sorted(times) and len(set(times)) == len(times)
        assert any(t > stamp(kill) for t in times)
        # Recorded time never went back: it began again after the last news it held.
        assert said[1]["at"] >= max(t for t in times if t <= stamp(kill))
    finally:
        run.close()


def test_the_command_reports_and_says_whether_everything_held(tmp_path, capsys, monkeypatch):
    assert main(["reliability", str(tmp_path / "a"), "--sport", "tennis", "--days", "0.25",
                 "--draws", "30"]) == 0  # fmt: skip
    assert capsys.readouterr().out.rstrip().endswith("everything held")
    # With a live service's folder, its nights are told beside the sports.
    from statseye.engine.season import live

    monkeypatch.setattr(
        live, "report", lambda folder, follower: {"asked": [str(folder), str(follower)]}
    )
    monkeypatch.setattr(live, "text", lambda found: f"nights of {found['asked'][0]}")
    # Football alone runs nothing, so nothing is said to have held.
    assert main(["reliability", str(tmp_path / "b"), "--sport", "football", "--live", "L",
                 "--follower", "F", "--json"]) == 1  # fmt: skip
    told = json.loads(capsys.readouterr().out)
    assert told["live"] == {"asked": ["L", "F"]} and told["ran"] == [] and not told["held"]
    assert main(["reliability", str(tmp_path / "b2"), "--sport", "football"]) == 1
    assert "no sport was run, so nothing was checked" in capsys.readouterr().out
    monkeypatch.setattr(reliability, "checks", lambda run, killed: {"made again": "no"})
    assert main(["reliability", str(tmp_path / "c"), "--sport", "tennis", "--days", "0.25"]) == 1
    assert capsys.readouterr().out.rstrip().endswith("something did not hold")
    assert main(["reliability", str(tmp_path / "d"), "--live", "L"]) == 2
    assert "--live and --follower go together" in capsys.readouterr().err


def test_news_that_never_reached_the_service_is_missed_up_to_the_end_asked(
    tmp_path, monkeypatch, tennis
):
    from statseye.engine.season.service import Replay

    news = reliability.first_news(tennis)
    end = news + timedelta(hours=4)
    original = Replay.poll
    # The service stops taking anything in after the first news, and goes on projecting.
    monkeypatch.setattr(Replay, "poll", lambda self, now: original(self, min(now, news)))
    run = reliability.rehearse(tennis, tmp_path / "run", until=end, draws=30)
    try:
        found = reliability.checks(run, killed=False)
        assert "are not there" in found["nothing lost"]
        assert found["made again"] is None and found["on time"] is None
    finally:
        run.close()


def test_a_service_that_projects_too_seldom_is_not_fresh(tmp_path, tennis):
    news = reliability.first_news(tennis)
    run = reliability.rehearse(tennis, tmp_path / "run", until=news + timedelta(hours=6), draws=30)
    try:
        assert reliability.checks(run, killed=False)["fresh"] is None
        # The longest stretch without a projection, to the end asked for.
        made = [
            line["record"]["at"] for line in Store(run.folder / "projections", reads=True).lines()
        ]
        times = [tennis.start, *map(instant, made), run.until]
        longest = max((b - a).total_seconds() for a, b in zip(times, times[1:], strict=False))
        # A pace that allows just that holds. One a second shorter does not.
        run.pace = replace(run.pace, every=longest - run.pace.turn)
        assert reliability.checks(run, killed=False)["fresh"] is None
        run.pace = replace(run.pace, every=longest - run.pace.turn - 1)
        assert "hours without a projection from" in reliability.checks(run, killed=False)["fresh"]
    finally:
        run.close()


def test_a_service_killed_is_opened_anew_and_must_take_in_what_came_after(
    tmp_path, monkeypatch, tennis
):
    from statseye.engine.season.service import Replay

    news = reliability.first_news(tennis)
    kill, until = news + timedelta(hours=2), news + timedelta(hours=8)
    opened = []
    original_init, original_poll = Replay.__init__, Replay.poll

    def counting(self, *a, **kw):
        opened.append(self)
        original_init(self, *a, **kw)

    monkeypatch.setattr(Replay, "__init__", counting)
    run = reliability.rehearse(tennis, tmp_path / "run", until=until, kill=kill, draws=30)
    try:
        # A replay of its own for each program, the second from what the first had written.
        assert len(opened) == 2 and run.supply is opened[1] and opened[1].n > 0
        assert run.killed == kill and run.until == until
        assert reliability.checks(run, killed=True)["recovered"] is None
    finally:
        run.close()
    # One that took nothing in once it was started again is found out.
    monkeypatch.setattr(Replay, "poll", lambda self, now: original_poll(self, min(now, kill)))
    run = reliability.rehearse(tennis, tmp_path / "stuck", until=until, kill=kill, draws=30)
    try:
        assert "came after the kill, and none was brought in" in reliability.checks(
            run, killed=True)["recovered"]  # fmt: skip
    finally:
        run.close()
