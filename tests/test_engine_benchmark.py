"""Forecasts spoiled on purpose are found out by the check meant for it, and sound ones pass."""

import json
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
import numpy as np

from statseye.engine import benchmark as bm
from statseye.engine.benchmark import FAULTS, LEVELS, PROTOCOLS, UNSEEN, Case, Row, Sampled, Span

ROOT = Path(__file__).resolve().parent.parent
SECOND = timedelta(seconds=1)


@pytest.fixture(scope="module")
def cases():
    return {level: bm.case(level) for level in LEVELS}


def checks(case):
    return {f.check for f in bm.audit(case)}


@pytest.mark.parametrize("level", LEVELS)
def test_sound_forecasts_pass_and_each_fault_is_found_by_its_own_check(cases, level):
    held = cases[level]
    assert bm.audit(held) == []
    assert any(r.both for r in held.rows) and any(r.group for r in held.rows)
    assert held.spans and len(held.sampled) == 120
    for fault in FAULTS:
        assert fault.check in checks(fault.put(held)), fault.name
    # Putting one in leaves the case it came from as it was.
    assert bm.audit(held) == []


@pytest.mark.parametrize("level", LEVELS)
def test_what_no_audit_can_find_is_not_claimed(cases, level):
    for fault, why in UNSEEN.values():
        spoiled = fault.put(cases[level])
        assert spoiled.rows != cases[level].rows and bm.audit(spoiled) == [], why


def test_every_kind_has_faults_and_every_fault_a_check_there_is():
    assert {f.kind for f in FAULTS} == set(bm.KINDS) == set(bm.CHECKS)
    assert len({(f.kind, f.name) for f in FAULTS}) == len(FAULTS) == 29
    assert {f.check for f in FAULTS} == {
        "range", "sums", "calibration", "names", "sides", "repeats", "inputs", "issue", "results",
        "bounds", "together", "clusters", "coverage", "sampling", "outcomes", "enough", "errors",
        "intervals",
    }  # fmt: skip


def test_the_same_seed_gives_the_same_case_and_another_seed_another():
    one, two, other = bm.case("transfer", 3), bm.case("transfer", 3), bm.case("transfer", 4)
    assert one == two and one.rows != other.rows
    with pytest.raises(ValueError, match="the levels are"):
        bm.case("quarter")


# One thing at a time, by hand.

NOW = datetime(2030, 1, 1, tzinfo=UTC)


def row(n=0, **how):
    said = dict(
        question="home wins", unit=f"u{n}", whole=f"u{n}", cluster=f"u{n}", sides=("a", "b"),
        chance=0.5, happened=n % 2 == 0, used=NOW, issued=NOW + SECOND,
        begins=NOW + SECOND * (2 + n), known=NOW + SECOND * (9 + n), result_of=f"u{n}",
        result_sides=("a", "b"),
    )  # fmt: skip
    return Row(**{**said, **how})


def found(*rows, spans=(), sampled=()):
    """What is wrong with a few records, leaving out that they are few."""
    return checks(Case("game", rows, tuple(spans), tuple(sampled))) - {bm.THIN}


def test_records_that_meet_exactly_are_in_order():
    # Used, made, begun and known at one instant is the latest that is still in time.
    assert found(row(used=NOW, issued=NOW, begins=NOW, known=NOW)) == set()
    assert found(row(used=NOW + 2 * SECOND)) == {"inputs"}
    assert found(row(issued=NOW + 3 * SECOND)) == {"issue"}
    assert found(row(known=NOW + SECOND)) == {"results"}


def test_what_belongs_to_what():
    assert found(row(), row(1)) == set()
    assert found(row(result_of="u1")) == {"names"}
    # One without an outcome has none to be wrong.
    assert found(row(result_of="u1", happened=None, void="called off")) == set()
    assert found(row(result_sides=("b", "a"))) == {"sides"}
    assert found(row(), row()) == {"repeats"}
    assert found(row(), row(unit="other", result_of="other")) == {"repeats"}
    assert found(row(), row(question="away wins")) == set()
    assert found(row(whole="night"), row(1, whole="night")) == {"clusters"}
    assert found(row(whole="night", cluster="n"), row(1, whole="night", cluster="n")) == set()


def test_chances_by_themselves_and_together():
    assert found(row(chance=-0.01)) == found(row(chance=1.01)) == {"range"}
    assert found(row(chance=0.0), row(1, chance=1.0)) == set()
    pair = dict(group="g")
    assert found(row(chance=0.4, **pair), row(1, chance=0.6, **pair)) == set()
    assert found(row(chance=0.4, **pair), row(1, chance=0.5, **pair)) == {"sums"}
    # Branches, each as often as it comes about, give back the chance without them.
    branch = dict(group="g", total=0.35)
    both = row(chance=0.5, weight=0.4, **branch), row(1, chance=0.25, weight=0.6, **branch)
    assert found(*both) == set()
    assert found(both[0], both[1]._replace(chance=0.3)) == {"sums"}
    # Two things together: no more than the rarer, and no less than they must overlap.
    for chance, fine in ((0.6, True), (0.3, True), (0.61, False), (0.29, False)):
        assert (found(row(chance=chance, both=(0.6, 0.7))) == set()) is fine


def test_something_rare_that_never_came_is_no_proof_against_its_chance():
    # Forty things of one in fifty, none of which came about: likely, at 0.45.
    rare = [row(n, chance=0.02, happened=False) for n in range(40)]
    assert found(*rare) == set()
    assert bm.judged(np.array([(n, 0.02, 0) for n in range(40)], float))[0] > 6
    # Four hundred is another matter only once the chance is larger.
    assert found(*(row(n, chance=0.1, happened=False) for n in range(400))) == {"calibration"}


def test_chances_that_add_up_miss_by_nothing_in_all_and_that_is_no_evidence():
    draws, rows = np.random.default_rng(1), []
    for n in range(300):
        p = draws.dirichlet(np.ones(3))
        came = draws.choice(3, p=p)
        rows += [row(n, question=f"q{k}", chance=float(p[k]), happened=bool(came == k), group=f"g{n}")
                 for k in range(3)]  # fmt: skip
    assert found(*rows) == set()
    told = np.array([(int(r.unit[1:]), r.chance, r.happened) for r in rows], float)
    assert bm.judged(told)[1][0]["errors"] == 0.0


def test_a_lean_too_small_for_any_bin_shows_in_all_of_them():
    # Each of five chances comes up short by a little, two or three errors' worth.
    rows = []
    for k, (p, came) in enumerate([(0.1, 27), (0.3, 98), (0.5, 176), (0.7, 258), (0.9, 346)]):
        rows += [row(1_000 * k + n, chance=p, happened=n < came) for n in range(400)]
    told = np.array([(n, r.chance, r.happened) for n, r in enumerate(rows)], float)
    worst, table = bm.judged(told, floor=True)
    assert 2 < worst < 3 < bm.LIMIT < abs(table[0]["errors"])
    assert found(*rows) == {"calibration"}


def test_a_game_told_many_times_over_is_still_one():
    # One night out of two went another way than said, a hundred questions of each.
    rows = [row(100 * n + k, whole=f"n{n}", cluster=f"n{n}", chance=0.5, happened=n < 8)
            for n in range(10) for k in range(100)]  # fmt: skip
    assert found(*rows) == set()
    assert found(*(r._replace(whole=r.unit, cluster=r.unit) for r in rows)) == {"calibration"}


def test_intervals_and_errors_are_held_to_what_they_say():
    draws = np.random.default_rng(2)
    value = draws.normal(size=400)

    def spans(width, clusters=400):
        return [
            Span(f"u{n}", f"c{n % clusters}", -width, width, 0.8, v) for n, v in enumerate(value)
        ]

    assert found(spans=spans(1.2816)) == set()
    assert found(spans=spans(0.9)) == found(spans=spans(2.5)) == {"coverage"}
    # Of too few clusters nothing is said.
    assert found(spans=spans(0.9, clusters=29)) == set()
    miss = draws.normal(0, 0.02, 200)
    told = lambda error: [Sampled(0.5 + m, error, 0.5) for m in miss]  # noqa: E731
    assert found(sampled=told(0.02)) == set()
    assert found(sampled=told(0.01)) == found(sampled=told(0.04)) == {"sampling"}
    assert found(sampled=told(0.01)[:29]) == set()
    with np.errstate(all="raise"):
        for error in (0.0, -0.02, float("nan"), float("inf"), 1.5):
            assert found(sampled=told(error)) == {"errors"}
            # One is enough, and it keeps nothing else from being looked at.
            one = [told(error)[0], *told(0.02)[1:]]
            assert found(sampled=one, spans=spans(0.9)) == {"errors", "coverage"}
        for said, exact in ((float("nan"), 0.5), (0.5, float("nan")), (1.1, 0.5), (0.5, -0.1)):
            assert found(sampled=[Sampled(said, 0.02, exact)]) == {"errors"}
        # All draws one way have no error of their own, and may be right.
        assert found(sampled=[Sampled(1.0, 0.0, 1.0)] * 40) == set()
        assert found(sampled=[Sampled(1.0, 0.0, 0.99)] * 40) == {"sampling"}


@pytest.mark.parametrize(
    "bad",
    [dict(low=2), dict(low=float("nan")), dict(high=float("inf")), dict(value=float("nan")),
     dict(share=0.0), dict(share=1.1), dict(share=float("nan"))],
)  # fmt: skip
def test_an_interval_is_two_ends_in_order_and_a_share(bad):
    fine = Span("u", "c", 0, 1, 1 + 1e-12, 0)
    assert found(spans=[fine]) == found(spans=[fine._replace(high=0)]) == set()
    assert found(spans=[fine._replace(**bad)]) == {"intervals"}


def enough(n=30):
    """A little of everything, as much of each as it takes to be judged."""
    draws = np.random.default_rng(5)
    rows = [row(k) for k in range(n)]
    rows += [row(k, question="both", both=(0.7, 0.7), chance=0.5) for k in range(n)]
    spans = [Span(f"u{k}", f"u{k}", 0, 1, 0.8, float(k % 5 == 0) * 2) for k in range(n)]
    drawn = [Sampled(0.5 + m, 0.02, 0.5) for m in draws.normal(0, 0.02, n)]
    return Case("game", tuple(rows), tuple(spans), tuple(drawn))


def test_too_little_to_judge_by_is_neither_wrong_nor_passed():
    whole = enough()
    assert bm.audit(whole) == [] and bm.verdict([]) == "passed"
    single = [r for r in whole.rows if r.both is None]
    pairs = [r for r in whole.rows if r.both is not None]
    for change, what in (
        (dict(rows=(*single[1:], *pairs)), "chances were not judged: 29 apart"),
        (dict(rows=(*single, *pairs[1:])), "chances of two things were not judged: 29 apart"),
        (dict(spans=whole.spans[1:]), "intervals were not judged: 29 apart"),
        (dict(sampled=whole.sampled[1:]), "sampled chances were not judged: 29 apart"),
    ):
        (told,) = bm.audit(replace(whole, **change))
        assert (told.kind, told.check) == ("evidence", bm.THIN) and what in told.why
        assert bm.verdict([told]) == "insufficient"
        worse = [told, bm.Finding("identities", "names", "wrong")]
        assert bm.verdict(worse) == bm.verdict(worse[1:]) == "failed"
    # Many questions of one night are one.
    night = tuple(r._replace(whole="n", cluster="n") for r in whole.rows)
    told = bm.audit(replace(whole, rows=night))
    assert [f.why.partition(" were")[0] for f in told] == ["chances", "chances of two things"]
    (told,) = bm.audit(replace(whole, spans=tuple(s._replace(cluster="n") for s in whole.spans)))
    assert told.why.startswith("intervals were not judged: 1 apart")


def test_an_outcome_is_there_or_there_is_a_reason_why_not():
    whole = enough(40)
    held = whole.rows
    gone = (held[0]._replace(happened=None), *held[1:])
    (told,) = bm.audit(replace(whole, rows=gone))
    assert told.check == "outcomes" and "1 of 80 forecasts" in told.why
    said = (gone[0]._replace(void="it was called off"), *held[1:])
    assert bm.audit(replace(whole, rows=said)) == []
    (told,) = bm.audit(replace(whole, rows=(held[0]._replace(void="called off"), *held[1:])))
    assert told.check == "outcomes" and "a reason for none" in told.why
    # With a reason for every one nothing is wrong, and nothing was shown.
    none = tuple(r._replace(happened=None, void="it was called off") for r in held)
    assert bm.verdict(bm.audit(replace(whole, rows=none))) == "insufficient"


def test_what_is_not_a_number_passes_nothing():
    nan = float("nan")
    assert "range" in found(row(chance=nan)) and "range" in found(row(both=(nan, 0.5)))
    assert "range" in found(row(both=(1.2, 0.5)))
    for how in (dict(weight=nan), dict(total=nan)):
        assert found(row(group="g", chance=1.0, **how)) == {"sums"}


def test_a_fault_that_is_missed_or_a_false_alarm_fails_the_run(monkeypatch, capsys, tmp_path):
    out = tmp_path / "told.json"
    assert bm.main(["--level", "possession", "--out", str(out)]) == 0
    text, told = capsys.readouterr().out, json.loads(out.read_text())
    assert (
        "29 of 29 caught, 0 false alarms" in text
        and told["ok"]
        and set(told["unseen"]) == set(UNSEEN)
    )
    least = {t["fault"]: t["smallest"] for t in told["trials"]}
    assert 0 < least["too sure"] <= 1 and least["counted twice"] is None
    with monkeypatch.context() as m:
        m.setitem(bm.CHECKS, "identities", lambda case: iter(()))
        found = bm.benchmark(["possession"], degrees=False)
        assert not found.ok and "missed at possession" in str(found)
        assert {t.fault for t in found.missed()} == {
            f.name for f in FAULTS if f.kind == "identities" and f.check != "calibration"
        }
        assert bm.main(["--level", "possession"]) == 1
    sound = bm.benchmark(["possession"], degrees=False)
    alarm = replace(sound, sound={"possession": [bm.Finding("timestamps", "issue", "late")]})
    assert sound.ok and not alarm.ok and "1 false alarms" in str(alarm)


# The designs.


def test_every_level_has_a_design_and_none_has_been_run(capsys):
    assert LEVELS == ("action", "possession", "period", "game", "season", "tournament", "scenario",
                      "transfer")  # fmt: skip
    for level, p in PROTOCOLS.items():
        assert p.level == level and all(asdict(p).values())
        assert replace(p, apart="a play").id != p.id
    assert len({p.id for p in PROTOCOLS.values()}) == 8
    assert bm.main(["--protocols"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("Designs for the review after E1. No real forecast is graded here.")
    assert all(p.apart in text and p.id[:12] in text for p in PROTOCOLS.values())
    assert all(rule in text for rule in bm.ALWAYS)


def test_the_guide_gives_the_designs_as_they_are():
    guide = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
    for p in PROTOCOLS.values():
        assert f"`{p.id[:12]}`" in guide, f"{p.level} was changed, and the guide was not"
