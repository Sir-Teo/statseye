import json

import numpy as np
import pytest

from statseye.chances import ChanceModel, Trainer, main, replay


@pytest.fixture
def rows():
    pytest.importorskip("sklearn")
    return [
        dict(
            event=f"e{i}",
            entity="p",
            opponent="other",
            at=t,
            released=release,
            context=dict(home=1),
            chances=a,
            successes=b,
        )
        for i, (t, release, a, b) in enumerate(
            [(0, 2, 2, 1), (1, 8, 1, 0), (2, 5, 3, 1), (4, 6, 2, 2), (5, 7, 2, 1), (9, 11, 0, 0)]
        )
    ]


def test_replay_waits_for_results_and_handles_late_prior_game(rows):
    def outputs(data):
        return list(replay(data, size=5, fit_through=2, first=2))

    ref = outputs(rows)
    np.testing.assert_allclose(ref[1][1], 0.999 * np.eye(5)[2] + 0.001 / 5)
    assert ref[1][2] == pytest.approx(0.5)
    np.testing.assert_allclose(ref[2][1], 0.999 * (np.eye(5)[2] + np.eye(5)[3]) / 2 + 0.001 / 5)
    changed = outputs([dict(r, chances=4, successes=0) if r["released"] > 5 else r for r in rows])
    for i in range(3):
        np.testing.assert_array_equal(changed[i][1], ref[i][1])
        assert changed[i][2] == ref[i][2]
    assert changed[3][2] != ref[3][2]
    with pytest.raises(ValueError, match="precedes fit"):
        list(replay(rows, size=5, fit_through=5, first=2))


def test_closed_file_roundtrip_schema_and_time_checks(rows, tmp_path):
    trainer = Trainer(rows, size=5, fit_through=2)
    with pytest.raises(ValueError, match="partition"):
        trainer.freeze(1)
    m = trainer.freeze(5)
    path = tmp_path / "frozen.npz"
    h = m.save(path)
    dup = ChanceModel.load(path, h)
    cold = dict(rows[-1], entity="new")
    np.testing.assert_array_equal(dup.joint([cold]), m.joint([cold]))
    assert dup.predict([cold])[1][0] == pytest.approx(0.4)
    with pytest.raises(FileExistsError):
        m.save(path)
    with pytest.raises(ValueError, match="digest"):
        ChanceModel.load(path, "0" * 64)
    for invalid in (
        dict(cold, at=4),
        dict(cold, context={}),
        dict(cold, context=dict(home=np.nan)),
        dict(cold, entity=""),
        dict(cold, opponent=None),
    ):
        with pytest.raises(ValueError):
            m.predict([invalid])


def test_duplicates_and_invalid_pairs_fail_closed(rows):
    for example in (
        rows[0],
        dict(rows[0], event="a", successes=3),
        dict(rows[0], event="c", released=0),
        dict(rows[0], event="b", chances=5),
    ):
        with pytest.raises(ValueError):
            Trainer([*rows, example], size=5, fit_through=2)


def test_cli_writes_reusable_model_and_forwards_only_questions(rows, tmp_path, capsys):
    history = tmp_path / "source.jsonl"
    query = tmp_path / "input.jsonl"
    model = str(tmp_path / "model.npz")
    history.write_text("".join(json.dumps(r) + "\n" for r in rows))
    query.write_text(
        json.dumps(
            {k: v for k, v in rows[4].items() if k not in ("successes", "chances", "released")}
        )
    )
    fit = ["--size", "5", "--fit-through", "2"]
    main(["freeze", str(history), model, *fit, "--through", "5"])
    pin = capsys.readouterr().out.strip()
    main(["predict", str(query), model, "--sha256", pin, "--joint"])
    output = json.loads(capsys.readouterr().out)
    assert output["event"] == "e4" and output["rate"] == pytest.approx(0.4)
    main(["replay", str(history), *fit, "--first", "5", "--joint"])
    assert json.loads(capsys.readouterr().out.splitlines()[0]) == output
