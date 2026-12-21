"""One doubt for all games of a team, in seasons nobody has looked at: the games are played as
before, nothing later is known, and no result is read without leave. No real result is read here."""

import csv
import hashlib
import json
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("scipy")
import numpy as np

from statseye.engine.season import matched, replays, unseen
from statseye.engine.season.matched import HELPED, HURT, UNTOLD
from statseye.engine.season.streams import normal
from statseye.engine.season.unseen import (
    ALIKE,
    APART,
    RATED,
    RULES,
    SEASONS,
    SHARED,
    WARM,
    World,
    verdict,
)
from statseye.engine.study import Decision
from statseye.strength import Strength

TEAMS = [f"T{i:02d}" for i in range(17)]
COLUMNS = ("game_id", "season", "game_type", "week", "gameday", "home_team", "away_team",
           "location", "home_score", "away_score", "result")  # fmt: skip


def made(seed=1):
    """Eleven invented seasons of seventeen teams. Each has one week off, and so sixteen games."""
    rng, rows = np.random.default_rng(seed), []
    for year in range(WARM, SEASONS[-1] + 1):
        for week in range(17):
            for k in range(1, 9):
                a, b = TEAMS[(week + k) % 17], TEAMS[(week - k) % 17]
                home, away = (a, b) if k % 2 else (b, a)
                x, y = rng.integers(0, 45, 2).tolist()
                day = date(year, 9, 7) + timedelta(days=7 * week + (k == 8))
                rows.append(dict(zip(COLUMNS, (
                    f"{year}_{week + 1:02d}_{away}_{home}", year, "REG", week + 1, day, home, away,
                    "Neutral" if week == 4 and k == 1 else "Home", x, y, x - y), strict=True)))  # fmt: skip
        rows.append(rows[-1] | {"game_id": f"{year}_18_cup", "game_type": "SB", "week": 18})
    return rows


@pytest.fixture
def file(tmp_path, monkeypatch):
    def write(rows):
        path = tmp_path / "games.csv"
        with path.open("w", newline="") as f:
            out = csv.DictWriter(f, COLUMNS)
            out.writeheader()
            out.writerows(rows)
        monkeypatch.setattr(unseen, "PIN", hashlib.sha256(path.read_bytes()).hexdigest())
        return path

    return write


# Who plays whom.


def test_the_schedule_is_read_and_no_result(file):
    rows = made()
    games = unseen.schedule(file(rows))
    assert len(games) == 11 * 17 * 8 and sum(g.neutral for g in games) == 11
    # With nonsense for every score it is the same, so none was looked at.
    blind = [r | dict.fromkeys(("home_score", "away_score", "result"), "?") for r in rows]
    assert unseen.schedule(file(blind)) == games


@pytest.mark.parametrize("change, why", [
    (lambda r: r.pop(), None), (lambda r: r.pop(0), "not every team plays 16 games in 1999"),
    (lambda r: r.append(r[0]), "a game is there twice"),
    (lambda r: r[9].update(home_team=r[10]["home_team"]), "a team plays twice in week 2 of 1999"),
    (lambda r: r[0].update(gameday="1999-09-20"), "week 2 of 1999 begins before the last"),
    (lambda r: r.__setitem__(slice(137), []), "a season of the plan is missing"),
])  # fmt: skip
def test_a_schedule_that_is_not_whole_is_refused(file, change, why):
    rows = made()
    change(rows)
    if why is None:
        assert unseen.schedule(file(rows))
    else:
        with pytest.raises(ValueError, match=why):
            unseen.schedule(file(rows))


def test_another_file_is_refused(file, monkeypatch):
    path = file(made())
    monkeypatch.setattr(unseen, "PIN", "0" * 64)
    with pytest.raises(ValueError, match="not the file the plan is about"):
        unseen.schedule(path)


def test_the_file_that_is_here_is_whole_and_its_results_stay_shut():
    path = Path(".data/nfl.csv")
    if not path.is_file():
        pytest.skip("the file is not here")
    games = unseen.schedule(path)
    assert len(games) == 2792 and {g.season for g in games} == {WARM, *SEASONS}
    assert [sum(len({g.home for g in games if g.season == y}) for y in SEASONS)] == [
        2 * 31 + 8 * 32
    ]


# The games.


def test_three_ways_are_played_as_they_were_for_the_nba():
    rng = np.random.default_rng(1)
    n, k, draws = 8, 60, 1500
    home = rng.integers(0, n, k)
    away = (home + rng.integers(1, n, k)) % n
    rating, error, edge = (
        rng.normal(0, 6, n),
        rng.uniform(2, 6, n),
        np.where(np.arange(k) % 9, 2.0, 0),
    )
    luck, own = rng.random((draws, k)), rng.standard_normal((draws, n))
    mine = unseen.points(home, away, edge, rating, error, normal(luck), own)
    games = dict(home=home, away=away, edge=edge, sd=RULES.scale, rating=rating, error=error,
                 rated=np.full(k, 0.5))  # fmt: skip
    theirs = matched.seasons(games, luck, own, matched.Curve(np.zeros((25, 25))))
    for way, other in ((RATED, matched.MARGIN), (APART, matched.APART), (SHARED, matched.DOUBT)):
        level = mine[way] == 0.5
        assert 0 < level.mean() < 0.01 and set(np.unique(mine[way])) == {0, 0.5, 1}
        assert np.array_equal(mine[way][~level], theirs[other][~level])
        wins = unseen.totals(mine[way], home, away, np.arange(n))
        assert (wins.sum(1) == k + n * (n - 1) / 2).all()


def test_each_game_is_as_likely_as_the_rule_says():
    n, draws = 4, 60_000
    rng = np.random.default_rng(2)
    home, away, edge = np.array([0, 2]), np.array([1, 3]), np.array([2.0, 0.0])
    rating, error = np.array([5.0, -3, 0, 1]), np.array([5.6, 4, 5, 3])
    got = unseen.points(home, away, edge, rating, error, rng.standard_normal((draws, 2)),
                        rng.standard_normal((draws, n)))  # fmt: skip
    for k in (0, 1):
        i, j, s = home[k], away[k], RULES.scale
        sure = RULES.probabilities((rating[i] - rating[j] + edge[k]) / s)
        unsure = RULES.probabilities((rating[i] - rating[j] + edge[k]) / s,
                                     (error[i] ** 2 + error[j] ** 2) / s**2)  # fmt: skip
        for way, right in ((RATED, sure), (APART, unsure), (SHARED, unsure),
                           (ALIKE, RULES.probabilities(edge[k] / s))):  # fmt: skip
            told = [(got[way][:, k] == x).mean() for x in (0, 0.5, 1)]
            assert told == pytest.approx(right, abs=0.009), way


def test_the_score_is_the_one_that_was_used_before():
    rng = np.random.default_rng(3)
    wins, came = rng.integers(3, 27, (400, 9)) / 2, rng.integers(0, 33, 9) / 2
    right = [replays.ranked(unseen.spread(wins[:, i]), came[i]) for i in range(9)]
    assert unseen.scored(wins, came) == pytest.approx(right)


# What is known, and when.


def results(rows):
    return {r["game_id"]: r["result"] for r in rows if r["game_type"] == "REG"}


def test_nothing_of_a_week_or_a_later_one_is_known_before_it(file):
    rows = made()
    games, margins = unseen.schedule(file(rows)), results(rows)
    first = list(unseen.weeks(games, margins))
    assert [(s, w) for s, w, *_ in first] == [(s, w) for s in SEASONS for w in range(1, 18)]
    late = {g.id for g in games if (g.season, g.week) >= (2003, 6)}
    other = {i: -m - 1 if i in late else m for i, m in margins.items()}
    for a, b in zip(first, unseen.weeks(games, other), strict=True):
        same = all(np.array_equal(a[3][k], b[3][k]) for k in a[3]) and np.array_equal(a[4], b[4])
        assert same == ((a[0], a[1]) <= (2003, 6)), a[:2]


def test_what_is_known_is_the_ratings_of_the_repository_and_the_wins_so_far(file):
    rows = made()
    games, margins = unseen.schedule(file(rows)), results(rows)
    model, start = Strength(RULES), None
    for g in games:
        if (g.season, g.week) >= (2001, 5):
            break
        unseen.learn(model, g, margins[g.id])
    season, week, teams, left, before, won = next(
        x for x in unseen.weeks(games, margins) if x[:2] == (2001, 5))  # fmt: skip
    start = [model.ratings["american-football", "nfl", t].for_season("2001") for t in teams]
    assert left["rating"] == pytest.approx([14 * r.mean for r in start])
    assert left["error"] == pytest.approx([14 * r.variance**0.5 for r in start])
    assert (left["edge"] == 0).sum() == 1 and len(left["edge"]) == 13 * 8
    for i, t in enumerate(teams):
        mine = [(g.week, (margins[g.id] > 0) - (margins[g.id] < 0) if g.home == t
                 else (margins[g.id] < 0) - (margins[g.id] > 0))
                for g in games if g.season == 2001 and t in (g.home, g.away)]  # fmt: skip
        assert before[i] == sum((s + 1) / 2 for w, s in mine if w < 5)
        assert won[i] == sum((s + 1) / 2 for _, s in mine)


# The verdict.


def told(rated, apart, shared=1.0):
    """Ten seasons, with what each way was off by more than ``shared``."""
    return {str(s): {RATED: shared + a, APART: shared + b, SHARED: shared, ALIKE: 2.0}
            for s, a, b in zip(SEASONS, rated, apart, strict=True)}  # fmt: skip


def test_it_has_to_be_nearer_than_both_by_more_than_the_seasons_differ():
    clear, unsure = [0.02, 0.03] * 5, [0.03, -0.028] * 5
    assert verdict(told(clear, clear)) == HELPED
    assert verdict(told(clear, unsure)) == verdict(told(unsure, clear)) == UNTOLD
    assert verdict(told([-x for x in clear], unsure)) == HURT
    assert verdict(told([-x for x in clear], clear)) == HURT
    assert verdict(told(unsure, [-x for x in clear])) == UNTOLD
    # Nine seasons of ten are not enough where the tenth is far the other way.
    assert verdict(told([0.01] * 9 + [-0.2], clear)) == UNTOLD


def test_the_rule_finds_what_is_so_in_a_world_that_was_made(file):
    rows = made()
    games = unseen.schedule(file(rows))
    wide, sure = World(9.0, 1.0), World(9.0, told=True)
    for kind, right in ((wide, HELPED), (sure, HURT)):
        assert verdict(unseen._tried(games, kind, 300, 1)) == right, kind


# The results, once and with leave.


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A repository of its own, with the plan published as this one would be."""
    root = tmp_path / "repository"
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "src" / "code.py").write_text("1\n")
    (root / unseen.PAGE).write_text("the plan\n")

    def git(*args):
        who = ("-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "commit.gpgsign=false")
        return subprocess.run(["git", "-C", str(root), *who, *args], check=True,
                              capture_output=True, text=True).stdout.strip()  # fmt: skip

    git("init", "-q")
    git("add", ".")
    git("commit", "-qm", "the plan")
    monkeypatch.setattr(unseen, "ROOT", root)
    return root, git


def decision(games, **more):
    return Decision(**{"by": "the owner", "given": "2026-12-21T12:00:00Z", "allows": "open",
                       "about": unseen.plan_id(games), "why": "to know"} | more)  # fmt: skip


NOW = datetime(2026, 12, 22, tzinfo=UTC)


def test_leave_takes_a_published_plan_that_stands_and_a_decision_that_names_it(file, repository):
    games, (root, git) = unseen.schedule(file(made())), repository
    commit = git("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="on no branch that was pushed"):
        unseen.allowed(games, decision(games), commit, now=NOW)
    git("update-ref", "refs/remotes/origin/history", commit)
    leave = unseen.allowed(games, decision(games), commit, now=NOW)
    assert leave["published"] == commit and leave["plan"] == unseen.plan_id(games)
    for bad, why in ((dict(about="another"), "not to open"), (dict(allows="admit"), "not to open"),
                     (dict(given="2026-12-23T00:00:00Z"), "the decision is dated")):  # fmt: skip
        with pytest.raises(ValueError, match=why):
            unseen.allowed(games, decision(games, **bad), commit, now=NOW)
    with pytest.raises(ValueError, match="in full"):
        unseen.allowed(games, decision(games), commit[:7], now=NOW)
    for path, text in ((unseen.PAGE, "another plan"), ("src/code.py", "2")):
        was = (root / path).read_text()
        (root / path).write_text(text)
        with pytest.raises(ValueError, match="not as it was published"):
            unseen.allowed(games, decision(games), commit, now=NOW)
        (root / path).write_text(was)
    (root / "src" / "more.py").write_text("3")
    with pytest.raises(ValueError, match="code that was not published"):
        unseen.allowed(games, decision(games), commit, now=NOW)


def test_a_decision_is_about_one_plan(file, monkeypatch):
    games = unseen.schedule(file(made()))
    was = unseen.plan_id(games)
    assert unseen.plan_id(games[:-1]) != was
    monkeypatch.setitem(unseen.PLAN, "draws", 5)
    assert unseen.plan_id(games) != was


def test_no_result_is_read_without_leave(file, repository, tmp_path, monkeypatch):
    path = file(made())
    games = unseen.schedule(path)
    monkeypatch.setattr(unseen, "_margins", lambda p: pytest.fail("the results were read"))
    commit = repository[1]("rev-parse", "HEAD")
    with pytest.raises(ValueError, match="on no branch that was pushed"):
        unseen.count(path, decision(games), commit, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_the_count_is_kept_whole_and_done_once(file, repository, tmp_path, monkeypatch):
    path, (_, git) = file(made()), repository
    games, commit = unseen.schedule(path), git("rev-parse", "HEAD")
    git("update-ref", "refs/remotes/origin/history", commit)
    monkeypatch.setattr(unseen, "DRAWS", 200)
    given, into, real = (
        decision(games, given="2026-12-21T00:00:00Z"),
        tmp_path / "out",
        unseen._margins,
    )

    def margins(p):
        assert json.loads((into / "opened.json").read_text())["published"] == commit
        return real(p)

    monkeypatch.setattr(unseen, "_margins", margins)
    body = unseen.count(path, given, commit, into)
    rows = json.loads((into / "rows.json").read_text())
    assert len(rows) == body["ranges"] == 10 * 17 * 17
    # The rows and the scores by seed are two ways to the same numbers.
    for season, x in body["seasons"].items():
        mine = [r["said"][SHARED]["score"] for r in rows if r["season"] == season]
        assert x[SHARED]["score"] == pytest.approx(sum(mine) / len(mine))
    for n, (one, two) in unseen.EFFECTS.items():
        assert body["effects"][n]["mean"] == pytest.approx(
            body["all"][one]["score"] - body["all"][two]["score"])  # fmt: skip
    assert body["verdict"] in (HELPED, HURT, UNTOLD) and set(body["seeds"]) == set(unseen.SEEDS)
    assert "Sharing the doubt" in (into / "report.md").read_text()
    with pytest.raises(ValueError, match="none is written over"):
        unseen.count(path, given, commit, into)


def test_a_result_that_its_scores_do_not_give_is_refused(file):
    rows = made()
    rows[3]["result"] += 1
    with pytest.raises(ValueError, match="do not give its result"):
        unseen._margins(file(rows))


def test_the_command_says_what_is_missing(file, capsys):
    path = str(file(made()))
    assert unseen.main(["--file", path]) == 2
    assert "give --plan, --worlds, or --decision" in capsys.readouterr().err
    assert unseen.main(["--file", path, "--plan"]) == 0
    assert json.loads(capsys.readouterr().out)["games"] == 11 * 17 * 8
