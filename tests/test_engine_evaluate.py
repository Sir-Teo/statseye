"""One run that checks the engine, pins of what it read, and a run from a possession to the title."""

import hashlib
import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from statseye.engine import evaluate as ev
from statseye.engine.manifest import Manifest, load, save

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def quick():
    return ev.evaluate(quick=True)


def test_every_area_is_looked_at_and_holds(quick):
    assert quick.ok, str(quick)
    for area in ev.AREAS:
        assert quick.area(area), area
    # What a machine is timed at is never passed or failed.
    assert all(c.ok is None for a in ("timing", "resources") for c in quick.area(a))
    assert all(c.ok for a in ("identity", "coherence", "integrity", "accuracy", "calibration", "coverage", "faults")
               for c in quick.area(a))  # fmt: skip
    with pytest.raises(ValueError, match="the areas are"):
        quick.area("luck")
    with pytest.raises(ValueError, match="no area"):
        ev.evaluate(areas=["luck"])


def test_an_evaluation_is_named_by_what_it_found_and_not_by_the_machine(quick):
    slower = tuple(
        replace(c, value=999.0) if c.area in ("timing", "resources") else c for c in quick.checks
    )
    assert replace(quick, checks=slower, machine={}).id == quick.id
    first, *others = quick.checks
    other = replace(quick, checks=(replace(first, ok=False), *others))
    assert other.id != quick.id and not other.ok
    assert "FAIL" in str(other) and "1 failed" in str(other)
    assert json.loads(json.dumps(quick.to_dict()))["id"] == quick.id


def test_a_moved_pin_is_seen(tmp_path, monkeypatch):
    held = json.loads(ev.FROZEN.read_text())
    held["seasons"]["four"]["contents"] = "0" * 64
    held["games"]["tennis"]["trajectory"] = "0" * 64
    other = tmp_path / "frozen.json"
    other.write_text(json.dumps(held))
    monkeypatch.setattr(ev, "FROZEN", other)
    found = {c.name: c for c in ev.identity(True)}
    bad = {name for name, c in found.items() if not c.ok}
    assert bad == {"four is as it was frozen", "tennis is as it was frozen"}
    assert found["four is as it was frozen"].value == "contents moved"


def test_contents_change_with_any_number_in_any_season():
    future = ev.synthetic.four().simulate(50, seed=1)
    before = ev.contents(future)
    future._held["wins"][17, 2] += 1
    assert ev.contents(future) != before


def test_a_calibration_check_counts_seasons_and_not_questions():
    draws = np.random.default_rng(4)
    p = draws.uniform(0.05, 0.95, 4_000)
    fair = np.c_[np.arange(4_000), p, draws.random(4_000) < p]
    worst, table = ev._judged(fair)
    assert worst < 3 and len(table) == 6 and sum(b["n"] for b in table[1:]) == 4_000
    tilted = fair.copy()
    tilted[:, 1] = np.clip(p + 0.1, 0, 1)
    assert ev._judged(tilted)[0] > 5
    # The same season told a hundred times over is no more evidence than once.
    many = np.repeat(fair[:200], 100, axis=0)
    assert abs(ev._judged(many)[1][0]["errors"] - ev._judged(fair[:200])[1][0]["errors"]) < 1e-9


def test_wrong_chances_fail_coverage(monkeypatch):
    # Truth and forecast no longer come from one place, as if the sampler were at fault.
    real, calls = ev._known, {"n": 0}

    def skewed(doubt, seed):
        season, provider = real(doubt, seed)

        def given(scale):
            calls["n"] += 1
            return provider(scale if calls["n"] % 2 else -2.0)

        return season, given

    monkeypatch.setattr(ev, "_known", skewed)
    # The first asked for is the truth, and each forecast after it has the sides turned round.
    assert not _named(ev.coverage(True), "where wins fall").ok


def test_answers_that_disagree_fail_coherence(monkeypatch):
    real = ev.mix
    # What may come next with one part of it counted twice.
    monkeypatch.setattr(ev, "mix", lambda parts: real([*(p := list(parts)), p[0]]))
    bad = [c.name for c in ev.coherence(True) if not c.ok]
    assert "basketball chances are the mean of what may come next" in bad


def test_an_interval_that_stops_short_fails_coverage(monkeypatch):
    from statseye.engine.season.outlook import Chance

    monkeypatch.setattr(Chance, "interval", property(lambda self: (0.0, self.probability)))
    assert not _named(ev.coverage(True), "a sampled chance").ok


def test_an_error_that_is_too_small_fails_coverage(monkeypatch):
    from statseye.engine.season.change import SeasonComparison

    real = SeasonComparison._change
    monkeypatch.setattr(
        SeasonComparison, "_change",
        lambda self, *given: (c := real(self, *given))._replace(standard_error=c.standard_error / 2),
    )  # fmt: skip
    assert not _named(ev.coverage(True), "a difference").ok


def test_a_season_that_breaks_a_property_fails_integrity(monkeypatch):
    from statseye.engine.season import integrity

    monkeypatch.setattr(integrity, "_names", lambda *_: ["something is wrong"])
    assert not any(c.ok for c in ev.integrity(True))


def test_a_fault_let_by_and_a_false_alarm_fail_the_run(monkeypatch):
    from statseye.engine import benchmark as bm

    real = bm.CHECKS["timestamps"]
    monkeypatch.setitem(bm.CHECKS, "timestamps", lambda case: iter(()))
    bad = [c for c in ev.faults(True) if not c.ok]
    assert [c.name for c in bad] == ["timestamps spoiled"] and bad[0].value == "0 of 8 found"
    monkeypatch.setitem(bm.CHECKS, "timestamps", lambda case: [*real(case), ("issue", "a guess")])
    (alarm,) = [c for c in ev.faults(True) if not c.ok]
    assert alarm.name == "sound forecasts of 2 levels" and "a guess" in alarm.note


def _named(checks, part):
    (found,) = [c for c in checks if part in c.name]
    return found


def test_pins_hold_names_numbers_and_bytes(tmp_path):
    for name, text in (("a.json", "1"), ("b.json", "2"), ("note.txt", "kept")):
        (tmp_path / name).write_text(text)
    made = Manifest.of("toy", tmp_path, ["note.txt", "*.json"], source="made up", covers="nothing")
    assert made.verify(tmp_path) == [] and [p.files for p in made.pins] == [2, 1]
    save([made], tmp_path / "pins")
    assert load(tmp_path / "pins") == {"toy": made}
    # A file more, a file renamed, a byte changed and a file gone are each told apart.
    (tmp_path / "c.json").write_text("3")
    assert made.verify(tmp_path) == ["*.json has 3 files, and had 2"]
    (tmp_path / "b.json").unlink()
    assert made.verify(tmp_path) == ["*.json has changed"]
    (tmp_path / "c.json").rename(tmp_path / "b.json")
    (tmp_path / "b.json").write_text("2")
    assert made.verify(tmp_path) == []
    (tmp_path / "b.json").rename(tmp_path / "bb.json")
    assert made.verify(tmp_path) == ["*.json has changed"]
    (tmp_path / "bb.json").rename(tmp_path / "b.json")
    (tmp_path / "note.txt").write_text("lost")
    assert made.verify(tmp_path) == ["note.txt has changed"]
    (tmp_path / "note.txt").unlink()
    assert len(made.verify(tmp_path)) == 1 and "holds no note.txt" in made.verify(tmp_path)[0]
    with pytest.raises(FileNotFoundError, match="nothing like"):
        Manifest.of("toy", tmp_path, ["*.csv"], source="", covers="")


def test_a_manifest_altered_by_hand_is_refused(tmp_path):
    (tmp_path / "a").write_text("1")
    made = Manifest.of("toy", tmp_path, ["a"], source="here", covers="one file")
    assert replace(made, source="elsewhere").id == made.id
    body = made.to_dict()
    body["pins"][0]["sha256"] = "0" * 64
    with pytest.raises(ValueError, match="altered"):
        Manifest.read(body)
    (tmp_path / "pins").write_text('{"format": 9, "archives": []}')
    with pytest.raises(ValueError, match="not a manifest of format"):
        load(tmp_path / "pins")


def test_an_archive_that_is_not_here_is_no_failure_and_a_changed_one_is(tmp_path, capsys):
    (tmp_path / "a").write_text("1")
    (tmp_path / "b").write_text("2")
    made = Manifest.of("toy", tmp_path, ["a", "b"], source="here", covers="two files")
    save([made], tmp_path / "pins")
    look = lambda root: ev.data(root, tmp_path / "pins")[0]  # noqa: E731
    assert look(tmp_path).ok is True and look(tmp_path).value == "2 files"
    assert look(tmp_path / "nowhere").ok is None and look(tmp_path / "nowhere").value == "not here"
    (tmp_path / "a").unlink()
    assert look(tmp_path).ok is False
    out = tmp_path / "told.json"
    args = ["--area", "data", "--manifest", str(tmp_path / "pins"), "--root", str(tmp_path)]
    assert ev.main([*args, "--out", str(out)]) == 1
    assert "FAIL toy" in capsys.readouterr().out and json.loads(out.read_text())["ok"] is False
    (tmp_path / "a").write_text("1")
    assert ev.main(args) == 0


def test_the_committed_manifest_is_whole_and_names_no_data_of_its_own():
    held = load(ROOT / "manifests" / "archives.json")
    assert set(held) == {"nba", "nba-plays", "nfl-plays", "soccer-events", "tennis-points"}
    # The package's own older pins of the same NBA files say the same.
    older = dict(
        reversed(line.split()) for line in
        (ROOT / "src" / "statseye" / "nba.sha256").read_text().splitlines()
    )  # fmt: skip
    mine = {Path(p.path).name: p.sha256 for p in held["nba"].pins}
    assert len(mine) == 20 and all(older[name] == pin for name, pin in mine.items())


@pytest.mark.skipif(not (ROOT / ".data" / "nba").is_dir(), reason="local NBA archive")
def test_the_local_nba_archive_is_the_one_that_was_pinned():
    held = load(ROOT / "manifests" / "archives.json")["nba"]
    # The source has published some files again. An import takes those the package lists, and
    # nothing else may differ. The manifest goes on telling them from the ones it pinned.
    listed = (ROOT / "src" / "statseye" / "nba-reissued.sha256").read_text().splitlines()
    again = {tuple(line.split()) for line in listed}
    files = {p.path: ROOT / p.path for p in held.pins}
    reissued = {
        f"{path} has changed"
        for path, file in files.items()
        if file.is_file() and (hashlib.sha256(file.read_bytes()).hexdigest(), file.name) in again
    }
    assert set(held.verify(ROOT)) == reissued


def _tour():
    path = ROOT / "examples" / "possession_to_title.py"
    spec = importlib.util.spec_from_file_location("possession_to_title", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_possession_leads_to_the_title_and_the_title_back_to_possessions(capsys):
    told = _tour().main(["--draws", "4000"])
    assert told["wrong"] == [] and told["champion"] == told["team"] and told["same"]
    assert told["total"] == pytest.approx(1) and told["weighted"] == pytest.approx(told["now"])
    # Read off the season directly, and through who wins the game: the same within the noise.
    for stake, (name, through, error) in zip(told["stakes"], told["through"], strict=True):
        assert stake.name == name
        assert abs(stake.change.delta - through) < 4 * (stake.change.standard_error + error) + 1e-12
    assert "differ in: nothing" in capsys.readouterr().out


@pytest.mark.skipif(
    not (ROOT / ".data" / "realtime" / "plays" / "401810672.gz").exists()
    or not (ROOT / ".data" / "nba").is_dir(),
    reason="local NBA archives",
)
def test_a_real_season_is_read_as_of_a_moment_inside_one_of_its_games():
    tour = _tour()
    season, fixture, recorded, *_ = tour.archived(
        ROOT / ".data" / "nba", ROOT / ".data" / "realtime" / "plays", 540
    )
    assert season.audit().in_progress == (fixture,)
    assert season.fixture(fixture).result is None
    assert max(a.period for a in recorded) == 4
    assert all(a.clock is None or a.clock >= 540 for a in recorded if a.period == 4)
    assert all(a.available_at is None or a.available_at < season.cutoff for a in recorded)
