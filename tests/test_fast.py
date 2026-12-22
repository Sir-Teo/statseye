"""The compiled loop tells the same as numpy and as the plain filter, or is not used at all."""

import os
import random
import shutil
from dataclasses import replace

import pytest

from statseye import _fast
from statseye._rerun import Rerun, plan
from statseye.adapt import ENDS, Played, begin, fit, replay, surprise
from statseye.skill import Box, Contest

DAY = 86400.0


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if shutil.which(os.environ.get("CC", "cc")) is None:
        pytest.skip("no C compiler")
    folder = tmp_path_factory.mktemp("fast")
    _fast.build(folder)
    return _fast.load(folder)


def games(sides, count=700, level=True, seed=5):
    """Sides that come and go, two seasons and a bit, some games at nobody's home, some boxes missing."""
    rng, out = random.Random(seed), []
    skill = [rng.gauss(0, 5) for _ in range(sides)]
    for i in range(count):
        a, b = rng.sample(range(max(2, sides * i // count // 2), max(4, sides * (i + count) // count // 2)), 2)
        margin = float(round(skill[a] - skill[b] + rng.gauss(0, 6))) or (0.0 if level else 1.0)
        numbers = None if i % 11 == 0 else {"shots": skill[a] - skill[b] + rng.gauss(0, 2), "fouls": rng.gauss(0, 2)}
        at = i * DAY / 3 + 200 * DAY * (i // 300)
        out.append(Played(Contest(f"g{i}", at, str(i // 300), {f"team:{a}": 1.0}, {f"team:{b}": 1.0}, i % 5 == 0,
                                  where="cup" if i % 3 else "league"), margin, at + DAY * rng.choice((0.1, 2, 9)), None, numbers))
    return out


@pytest.mark.parametrize("sides", [8, 150])
@pytest.mark.parametrize("level", [True, False])
def test_the_compiled_loop_tells_what_the_filter_tells(built, monkeypatch, sides, level):
    past = games(sides, level=level)
    s = begin(past)
    team = s.kinds["team"]
    s = replace(s, ends=ENDS if s.band else (), kinds={"team": replace(team, new=-team.sd / 3, meet=0.2)},
                box=Box(0.6, {"shots": (0.3, 5.0), "fouls": (-0.1, 2.0)}, s.noise * 1.1))
    for one in (s, replace(s, box=None), replace(s, ends=())):
        told, seen = {}, {}
        for name, kernel in (("numpy", None), ("compiled", built)):
            monkeypatch.setattr(_fast, "kernel", kernel)
            seen[name] = []
            told[name] = plan(past).loss(one, 100), plan(past).loss(one, 0, seen[name]), plan(past, "cup").loss(one, 100)
        slow = replay(past, one)[0]
        assert told["compiled"] == pytest.approx(told["numpy"], rel=1e-11)
        assert told["compiled"][0] == pytest.approx(sum(surprise(g, f) for g, f in slow[100:]), rel=1e-11)
        assert seen["compiled"] == pytest.approx([f.mean / one.scale for _, f in slow], abs=1e-10)


def test_a_fit_finds_the_same_settings(built, monkeypatch):
    past, found = games(12, 300), []
    for kernel in (None, built):
        monkeypatch.setattr(_fast, "kernel", kernel)
        found.append(fit(past))
    slow, fast = found
    assert slow.settings.box and slow.tries == fast.tries and fast.after == pytest.approx(slow.after, rel=1e-11)
    assert fast.settings.kinds == slow.settings.kinds
    assert fast.settings.box.worth["shots"] == pytest.approx(slow.settings.box.worth["shots"], rel=1e-9)


def test_settings_that_no_filter_can_have_are_refused(built, monkeypatch):
    monkeypatch.setattr(_fast, "kernel", built)
    past = games(8, 120)
    monkeypatch.setattr(Rerun, "shown", lambda self, s: ([0.0] * self.games, [float("nan")] * self.games))
    with pytest.raises(ValueError, match="no filter"):
        plan(past).loss(begin(past))


def test_nothing_is_built_or_read_unless_asked_for(tmp_path, monkeypatch, built):
    assert _fast.load(tmp_path) is None and not any(tmp_path.iterdir())
    _fast.place(tmp_path).write_bytes(b"not a library")
    assert _fast.load(tmp_path) is None
    monkeypatch.setenv("STATSEYE_PLAIN", "1")
    assert _fast.load(_fast.SOURCE.parent) is None
