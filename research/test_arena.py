"""Offline checks for the optional architecture experiments."""

import numpy as np
import pytest
from threadpoolctl import threadpool_limits

from research.arena import followup, games, metrics, players, rotation
from statseye import Ledger
from statseye.core import canonical, digest
from statseye.learn import ROLE
from statseye.predict import distribution, forecast
from tests.test_forecasts import data, features, season


def timeline():
    return dict(
        year=np.full(4, 2025),
        cut=np.array([0, 9, 10, 12]),
        ready=np.array([10, 20, 21, 24]),
        released=np.array([12, 19, 22, 24]),
        home=["x"] * 4,
        away=["y"] * 4,
        bonus=np.zeros(4),
        margin=np.array([10.0, 0.0, 0.0, 1.0]),
        spread=np.array([2.0, 3.0, 4.0, 5.0]),
        freeze=np.full(4, 40),
    )


def test_releases_are_inclusive_and_no_current_price():
    d = timeline()
    old = games.kalman(d)
    d["margin"][0] = -15.0
    new = games.kalman(d)
    np.testing.assert_equal(old[:2], new[:2])
    assert new[2] < 0 < old[2]
    blind = games.kalman(d, prices=False)
    d["spread"][0] = 90
    np.testing.assert_equal(games.kalman(d)[:3], new[:3])
    assert games.kalman(d)[3] > new[3]
    np.testing.assert_equal(games.kalman(d, prices=False), blind)


@pytest.mark.parametrize("field", ["released", "ready", "cut"])
def test_invalid_clock(field):
    d = timeline()
    d[field][1] = 0 if field != "cut" else 11
    with pytest.raises(ValueError):
        games.kalman(d)


def test_fold_fences():
    d = timeline()
    d["year"][2:] += 1
    with pytest.raises(ValueError, match="overlaps"):
        metrics.fold_indices(d, 2026)
    d["freeze"][:2] = 9
    with pytest.raises(ValueError, match="unavailable"):
        metrics.fold_indices(d, 2026)
    d["ready"][:2] = 9
    train, test = metrics.fold_indices(d, 2026)
    np.testing.assert_equal(train, [True, False, False, False])
    np.testing.assert_equal(test, [False, False, False, True])


def test_pool_scores_only_released_real_history():
    d = timeline()
    probs = np.tile([0.9, 0.1], (4, 1))
    actual = np.array([1, 0, 0, 1])

    def predict(current):
        return games.pool(probs, actual, d["cut"], d["ready"], current=current)

    normal = predict(probs)
    np.testing.assert_allclose(normal[:2], 0.5)
    assert normal[2] > 0.5
    outage = probs.copy()
    outage[0] = [0.05, 0.95]
    np.testing.assert_equal(predict(outage)[1:], normal[1:])
    actual[0] = 0
    assert predict(probs)[2] < 0.5


def test_shared_player_embeddings_and_news_removal():
    px = np.ones((4, len(ROLE)))
    px[:, ROLE.index("home")] = [0, 1, 1, 0]
    px[:, ROLE.index("role_min")] = [21, 30, 8, 14]
    pg = np.array([1, 0, 1, 0])

    def embed(x, idx):
        f, m = games.membership(x, idx, 2)
        return m @ np.tanh(f)

    original = embed(px, pg)
    np.testing.assert_allclose(embed(px[::-1], pg[::-1]), original)
    px[:, ROLE.index("home")] = 1 - px[:, ROLE.index("home")]
    np.testing.assert_allclose(embed(px, pg), -original)
    stripped = games.no_report(px)
    assert (px[:, ROLE.index("out")] == 1).all()
    assert {k for j, k in enumerate(ROLE) if (stripped[:, j] == 0).all()} == {
        "team_report",
        "out",
        "doubtful",
        "questionable",
        "probable",
        "available",
        "other_minutes",
        "other_max",
        "other_points",
    }


def test_weekly_pairs_stratified():
    years = np.array([2024, 2024, 2024, 2025])
    cuts = np.array([0, 10, 86400 * 7, 86400 * 400])
    group, draw = metrics.weeks(years, cuts)
    np.testing.assert_equal(group, [0, 0, 1, 2])
    np.testing.assert_equal(draw[:, 2], 1)
    np.testing.assert_equal(draw[:, :2].sum(1), 2)
    a = np.array([1.0, 1.0, 4.0, 10.0])
    # Offsetting within-week errors must cancel on every draw.
    paired = metrics.intervals(years, cuts, a, {"m": a + [1, -1, 0, 0]})
    assert paired["pairs"]["m"]["simultaneous"] == [0.0, 0.0]
    z = np.column_stack([a, a * 2])
    ratio = metrics.intervals(years, cuts, z, {"m": z * [0.5, 1.0]}, relative=True)
    assert ratio["pairs"]["m"]["interval95"] == [-0.25, -0.25]


def test_discrete_scores_match_scalar_and_handle_beyond_support():
    bins = [[0, [1.0, 0.0, 0.0]], [1, [0.25, 0.5, 0.25]], [4, [0.0, 0.0, 1.0]]]
    bundle = {"distributions": {"pts": bins}}
    x = np.array([-0.5, 0, 0.5, 1, 2, 4, 5])
    pmf = players.probabilities(bins, x)
    np.testing.assert_allclose(pmf, [distribution(bundle, "pts", v) for v in x])
    y = np.array([0, 1, 2, 3, 4, 5, 9])
    exact = [
        sum((sum(row[: i + 1]) - float(i >= obs)) ** 2 for i in range(12))
        for row, obs in zip(pmf, y, strict=True)
    ]
    np.testing.assert_allclose(players.rps(pmf, y), exact)
    with pytest.raises(ValueError, match="bad count"):
        players.rps(pmf * 2, y)


def test_shadow_and_portable_inference(tmp_path):
    with Ledger(tmp_path / "test.sqlite") as db:
        for year in (2024, 2025, 2026):
            db.append(season(year))
        control, _ = data(db)
        frame = features(db)[5]
    rng = np.random.default_rng(95)
    x = rng.normal(size=(950, len(ROLE)))
    y = np.where(x[:, 0] > -0.5, 20 + x[:, 1], 0.0)
    with threadpool_limits(limits=1):
        pair = followup.fit_pair(x, y)
        blind = followup.fit_pair(games.no_report(x), y)
        package = followup.trainers(pair, blind, control)
        for model, flag in [(pair, False), (blind, True)]:
            followup.check_parity(package, x, np.full(len(x), flag), followup.infer(model, x))
    sample = rotation.shadow(package, control, frame, route="linear")["players"]
    assert sample["a0"]["branch"] == "reported"
    assert sample["b0"]["branch"] == "linear"
    assert sample["b0"]["minutes"] == pytest.approx(
        forecast(control, frame)["players"]["b0"]["expected"]["min"]
    )
    forced = rotation.shadow(package, control, frame, overrides={"a0": "Out", "b0": "Available"})[
        "players"
    ]
    assert forced["a0"]["minutes"] == forced["a0"]["play"] == 0
    assert forced["b0"]["play"] == 1 and forced["b0"]["branch"] == "no_report"
    with pytest.raises(ValueError):
        rotation.shadow(package, control, frame, overrides={"unknown": "Out"})
    with pytest.raises(ValueError):
        rotation.shadow(package, control, frame | {"event_id": "tamper"})
    with pytest.raises(ValueError):
        rotation.shadow(package | {"keys": []}, control, frame)
    wrong = {k: v for k, v in package.items() if k != "id"} | {"control": "other"}
    with pytest.raises(ValueError):
        rotation.shadow(wrong | {"id": digest(canonical(wrong))}, control, frame)


def test_newly_out_and_unchanged_peers_are_disjoint():
    from research.late_news import select

    roster = {k: {"role_min": 25} for k in "abcdef"}
    roster["b"]["role_min"] = 24.9
    before = {"a": "Questionable", "c": "Out", "e": "Probable"}
    after = dict.fromkeys("abcf", "Out")
    out, peers = select(roster, before, after)
    assert out == {"a", "f"}
    assert peers == {"c", "d"}
    assert select(roster, after, after) == (set(), set())


def test_published_scorecards_match_source_and_decision_rules():
    import json
    from pathlib import Path

    from research.arena.data import HERE, PROTOCOL, checksum
    from research.arena.verify import gates
    from research.late_news import PLAN

    root = Path(__file__).parent
    r = json.loads((HERE / "results.json").read_text())
    c = json.loads((root / "late-news-results.json").read_text())
    assert r["screens"] == gates(r)
    assert PROTOCOL == checksum(HERE / "plan.md")
    assert followup.HASH == checksum(HERE / "followup.md")
    assert PLAN == c["protocol"] == checksum(root / "late-news.md")
    assert c["source"] == checksum(root / "late_news.py")
    assert c["input"] == r["games-nba"]["input"]
    for k, obj in r.items():
        if "source" in obj:
            assert all(checksum(HERE / name) == sha for name, sha in obj["source"].items()), k
    for group in ["primary", "partial"]:
        observed = c[group]
        b = r["b1-nba"]["players"][group]["total"]
        assert observed["candidates"]["n"] == b["count"]
        for key, target in (("linear", "base"), ("tree", "linear_gate")):
            assert observed["candidates"][key]["fresh"] == pytest.approx(b["minutes"][target])
        g = r["games-nba"]["reports"][group]["total"]
        assert observed["all_games"]["log_loss"]["fresh"] == pytest.approx(
            g["models"]["incumbent"]["log_loss"]
        )
