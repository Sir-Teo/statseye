"""Blend stays frozen while v7 and v56 are compared on games saved before play."""

import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import pytest

from research.freeze import compare
from statseye import any_sport

ROOT = Path(__file__).resolve().parents[1]
ROUNDS = sorted((ROOT / "research/freeze/rounds").glob("*.json"))
FROZEN = "4e451e3d11c36c7e5a02b6503f4991d716b1037f6601f9ea4a270440dc5d2c88"
NOW = datetime(2025, 3, 1, 12, tzinfo=UTC)


def league():
    sides, rows = ["Ash", "Birch", "Cedar", "Dogwood"], []
    for n in range(24):
        home, away = sides[n % 4], sides[(n + 1 + n // 4 % 3) % 4]
        rows.append(
            dict(date=f"2025-02-{n + 1:02}", season="2025", home=home, away=away)
            | dict(home_score=n * 7 % 31, away_score=n * 5 % 23)
        )
    blank = dict(season="2025", home_score="", away_score="")
    rows.append(dict(date="2025-03-01", home="Ash", away="Birch") | blank)
    rows.append(dict(date="2025-03-02", home="Ash", away="Birch") | blank)
    rows.append(dict(date="2025-03-03", home="Cedar", away="Ash") | blank)
    return rows


def test_neither_frozen_version_has_changed_its_forecasts():
    # After a bug fix, start new rounds and record why in research/freeze/README.md.
    assert compare.behaviour() == FROZEN


def test_every_saved_round_is_whole_and_from_the_frozen_models():
    assert ROUNDS
    for path in ROUNDS:
        record = compare.load(path.read_text("utf-8"))
        assert record["behaviour"] == FROZEN, path.name
        for game in record["games"]:
            for p in game["probabilities"].values():
                assert min(p) >= 0 and sum(p) == pytest.approx(1)


def test_a_round_leaves_out_today_and_ignores_later_results():
    rows = league()
    record = compare.issue(rows, "american-football", NOW)
    assert [g["date"] for g in record["games"]] == ["2025-03-02", "2025-03-03"]
    assert record["through"] == "2025-02-24" and record["prior"] == 24
    # A result from today may be partial. It changes nothing.
    rows[24] = rows[24] | dict(home_score=40, away_score=0)
    assert compare.issue(rows, "american-football", NOW)["games"] == record["games"]
    rows[25] = rows[25] | dict(home_score=40, away_score=0)
    with pytest.raises(ValueError, match="dated in the future"):
        compare.issue(rows, "american-football", NOW)


def test_the_earliest_forecast_counts_and_an_edited_round_is_refused():
    rows = league()
    first = compare.issue(rows, "american-football", NOW)
    assert compare.load(json.dumps(first)) == first
    later = json.loads(json.dumps(first)) | {"saved_at": "2025-03-01T13:00:00.000000Z"}
    later["games"][0]["probabilities"]["v56"] = [0.0, 0.0, 1.0]
    with pytest.raises(ValueError, match="changed since"):
        compare.load(json.dumps(later))
    rows[25] = rows[25] | dict(home_score=20, away_score=10)
    report = compare.grade(rows, [later, first])
    assert report["games"] == 1 and report["waiting"] == 1
    old, new = (first["games"][0]["probabilities"][v] for v in ("v7", "v56"))
    gap = sum((x - y) ** 2 for x, y in zip(new, (1, 0, 0), strict=True)) / 2
    gap -= sum((x - y) ** 2 for x, y in zip(old, (1, 0, 0), strict=True)) / 2
    assert report["v56 minus v7"]["half_brier"][0] == pytest.approx(gap)
    # The first NFL round has no Quick forecast. It still counts for v7 against v56.
    del first["games"][0]["probabilities"]["quick"]
    report = compare.grade(rows, [first])
    assert report["games"] == 1 and "v56 minus quick" not in report


def test_the_installed_package_does_not_need_the_study_models():
    build = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["hatch"]["build"]
    assert build["targets"]["wheel"]["packages"] == ["src/statseye"]
    for path in (ROOT / "src/statseye").rglob("*.py"):
        assert "statseye_lab" not in path.read_text("utf-8"), path


def test_the_default_forecast_says_when_there_is_too_little_to_go_on(tmp_path, capsys):
    any_sport.main(str(ROOT / "examples/first-match.csv"))
    assert "Fewer than 20 results" in capsys.readouterr().out
    path = tmp_path / "games.csv"
    lines = ["date,home,away,home_score,away_score"]
    lines += [
        f"{r['date']},{r['home']},{r['away']},{r['home_score']},{r['away_score']}" for r in league()
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    any_sport.main(str(path))
    assert "Fewer than" not in capsys.readouterr().out
