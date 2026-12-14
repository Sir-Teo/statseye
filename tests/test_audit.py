import json
from datetime import timedelta

import pytest
from test_forecasts import END, SOURCE, data, features, season

from statseye import Fact, Ledger
from statseye.audit import audit, binary_scores, paired_weeks
from statseye.cli import main
from statseye.core import canonical, stamp
from statseye.predict import forecast


@pytest.fixture
def run(ledger):
    for n in (2024, 2025, 2026):
        ledger.append(season(n))
    model, _ = data(ledger)
    forecasts = [forecast(model, row) for row in features(ledger)]
    return model, forecasts


def test_model_audit_as_of_and_regrade(ledger, run):
    model, rows = run
    full = audit(ledger, model, rows, until=END, as_of=END)
    assert full["verified"] == full["graded"] == 16
    assert full["paired"][0]["interval_95"] is None
    tip = rows[0]["cutoff"]
    early = audit(ledger, model, rows[:1], until=tip, as_of=tip)
    assert early["graded"] == 0 and early["pending_or_unavailable"] == 1
    later = audit(ledger, model, rows[:1], until=tip, as_of=END)
    assert later["graded"] == 1 and later["minutes_mae_including_dnp"] is None
    raw = next(f for f in season(2026) if f.event_id == "1" and f.kind == "result").to_dict()
    raw["value"]["teams"]["a"]["plus_minus"] = 100
    raw.update(revision=2, received_at=stamp(END))
    ledger.append([Fact.from_dict(raw)])
    new = audit(ledger, model, rows, until=END, as_of=END)
    assert new["run_id"] == full["run_id"] and new["grade_id"] != full["grade_id"]
    assert new["game_models"] != full["game_models"]
    assert full == audit(ledger, model, rows, until=END, as_of=END, watermark=3)
    assert new["label_watermark"] == 4 and new["forecast_watermark"] == 3


def test_invalid_runs(ledger, run):
    model, rows = run
    for broken in ([], rows[1:], rows[:-1], rows + [rows[0]], [rows[0] | {"forecast_id": "x"}]):
        with pytest.raises(ValueError):
            audit(ledger, model, broken, until=END, as_of=END)
    with pytest.raises(ValueError):
        audit(ledger, model, rows, until=END, as_of=END, watermark=2)
    with pytest.raises(ValueError):
        audit(ledger, model, rows, until=END, as_of=END - timedelta(hours=1))


def test_binary_and_paired():
    with pytest.raises(ValueError):
        binary_scores([(1, True)])
    assert binary_scores([]) == {}
    assert paired_weeks([], "a", "b") == {}
    seq = [(END + timedelta(weeks=i), {"a": 0.75, "b": 0.5}, True) for i in range(12)]
    stats = paired_weeks(seq, "a", "b")
    assert stats["interval_95"][1] < 0
    assert stats["interval_95"][0] == pytest.approx(stats["delta_log_loss"])


def test_audit_cli(tmp_path, capsys):
    path = tmp_path / "db"
    with Ledger(path) as db:
        for n in (2024, 2025, 2026):
            db.append(season(n))
        model, _ = data(db)
    bundle = tmp_path / "model"
    bundle.write_text(canonical(model))
    out = tmp_path / "rows"
    args = ["2026", "--source", SOURCE, "--model", str(bundle), "--until", stamp(END)]
    assert main(["--db", str(path), "nba-predict", *args, "--output", str(out)]) == 0
    assert (
        main(
            [
                "--db",
                str(path),
                "nba-audit",
                *args,
                "--predictions",
                str(out),
                "--as-of",
                stamp(END),
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["verified"] == 16
