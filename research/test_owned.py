"""The count of what is told of somebody's own season: what it reads, and how it judges.

Every league here is invented. No season of the count is forecast."""

import json
import os
import random
import subprocess
import sys
import time
from datetime import date, timedelta

import pytest

np = pytest.importorskip("numpy")

from research.owned import data, evaluate  # noqa: E402
from statseye.engine.season import own, replays, trust  # noqa: E402
from statseye.engine.season.application import Application  # noqa: E402

SIDES = ("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Gorse", "Hazel")


def league(years=(2001, 2002, 2003), seed=5, level=True):
    """Everybody twice against everybody each year, all of it played."""
    r = random.Random(seed)
    good, rows = {s: r.gauss(0, 1) for s in SIDES}, []
    for year in years:
        pairs = [(a, b) for a in SIDES for b in SIDES if a != b]
        r.shuffle(pairs)
        for i, (a, b) in enumerate(pairs):
            gap = round(1.2 * (good[a] - good[b]) + 0.4 + r.gauss(0, 1.5))
            gap = gap if level else gap or 1
            rows.append({"date": str(date(year, 3, 1) + timedelta(days=2 * i)),
                         "season": str(year), "home": a, "away": b, "neutral": "",
                         "home_score": str(2 + max(0, gap)),
                         "away_score": str(2 + max(0, -gap))})  # fmt: skip
    return rows


@pytest.fixture(scope="module")
def whole():
    return league()


@pytest.fixture(scope="module")
def made(whole):
    return evaluate.season(whole, "2003", "3-1-0", draws=300, seed=7)


def test_no_later_score_has_a_part(whole):
    when = data.moments(whole, "2003")
    r = random.Random(1)
    for share, day in (when[0], when[3]):
        other = [x if x["date"] <= str(day) else
                 x | {"home_score": str(r.randrange(90)), "away_score": str(r.randrange(90))}
                 for x in whole]  # fmt: skip
        assert other != whole and data.moments(other, "2003") == when
        held, again = data.then(whole, day), data.then(other, day)
        assert held == again
        assert not any(x["home_score"] or x["away_score"] for x in held if x["date"] > str(day))
        if share == when[0][0]:
            for way in (evaluate.told, evaluate.plain):
                assert way(held, "2003", "3-1-0", draws=200) == way(again, "2003", "3-1-0", draws=200)


def test_it_is_what_the_page_opens_with(whole):
    held = data.then(whole, data.moments(whole, "2003")[2][1])
    said = evaluate.told(held, "2003", "3-1-0")
    place = own.place(held, points="3-1-0", season="2003")
    app = Application([place])
    s = app.select()
    assert (s.draws, s.seed) == (evaluate.DRAWS, evaluate.SEED) and s.cutoff == place.end
    future = app.world(s).before
    for t in SIDES:
        side = future.team(t)
        assert said["sides"][t]["place"].get(1, 0) == future.estimate(side.champion).probability
        assert said["sides"][t]["place"].get(8, 0) == (
            future.estimate(side.finishes("last")).probability)  # fmt: skip
        assert sum(p for _, p in said["sides"][t]["points"]) == pytest.approx(1)
    assert all(sum(x) == pytest.approx(1) for x in said["games"].values())


def test_a_season_is_asked_at_fixed_shares(whole, made):
    when = data.moments(whole, "2003")
    assert [s for s, _ in when] == list(data.SHARES)
    days = [r["date"] for r in whole if r["season"] == "2003"]
    for share, day in when:
        known = sum(d <= str(day) for d in days)
        assert known >= share * len(days) > sum(d < str(day) for d in days)
    assert [m["share"] for m in made["moments"]] == list(data.SHARES)
    # Every game to come from the first look on is told once, by the last look before it.
    first = sum(d > str(when[0][1]) for d in days)
    assert sum(len(m["games"]) for m in made["moments"]) == first
    alone = [r for r in whole if r["season"] == "2003"]
    known = [sum(r["date"] <= str(d) for r in alone) for _, d in data.moments(alone, "2003")]
    assert len(known) == 3 and min(known) >= data.FEWEST


def test_what_came_is_the_table_the_application_makes(whole):
    place = own.place(whole, points="3-1-0", season="2003")
    app = Application([place])
    future = app.world(app.select({"cutoff": place.end.isoformat(), "draws": 400})).before
    came = evaluate.came(whole, "2003", "3-1-0")
    for t, x in came.items():
        side = future.team(t)
        assert dict(evaluate._spread(side.points.distribution())) == {x["points"]: 1}
        for k in range(1, 9):
            share = side.seed.distribution().probability(k)
            assert share == pytest.approx(x["place"].get(k, 0), abs=0.13)
    for k in range(1, 9):
        assert sum(x["place"].get(k, 0) for x in came.values()) == pytest.approx(1)


def test_level_sides_share_their_places():
    rows = [{"season": "1", "home": a, "away": b, "home_score": x, "away_score": y}
            for a, b, x, y in (("A", "B", "1", "0"), ("C", "D", "1", "0"), ("A", "C", "2", "2"))]  # fmt: skip
    came = evaluate.came(rows, "1", "3-1-0")
    assert came["A"] == came["C"] == {"points": 4, "place": {1: 0.5, 2: 0.5}}
    assert came["B"]["place"] == {3: 0.5, 4: 0.5}


def test_the_plain_guesses_begin_at_the_table(whole):
    held = data.then(whole, data.moments(whole, "2003")[4][1])
    both = evaluate.plain(held, "2003", "3-1-0", draws=400)
    so_far = evaluate.came([r for r in held if r["home_score"]], "2003", "3-1-0")
    still = data.each(r for r in held if not r["home_score"])
    for x in both.values():
        for t in SIDES:
            low, high = x["sides"][t]["points"][0][0], x["sides"][t]["points"][-1][0]
            assert so_far[t]["points"] <= low <= high <= so_far[t]["points"] + 3 * still[t]
        for k in range(1, 9):
            assert sum(s["place"].get(k, 0) for s in x["sides"].values()) == pytest.approx(1)
        assert all(sum(p) == pytest.approx(1) for p in x["games"].values())
    # Of sides that are all alike every game has the same chances. Carried on they have their own.
    assert len({tuple(p) for p in both[evaluate.ALIKE]["games"].values()}) == 1
    assert len({tuple(p) for p in both[evaluate.CARRIED]["games"].values()}) > 1


def test_carried_on_has_the_points_for_each_game_so_far():
    day, rows = date(2001, 1, 1), []
    for i in range(20):
        a, b = ("A", "B") if i % 2 else ("C", "D")
        rows.append({"date": str(day + timedelta(days=i)), "season": "1", "home": a, "away": b,
                     "home_score": "2" if i < 10 else "", "away_score": "1" if i < 10 else ""})  # fmt: skip
    x = evaluate.plain(rows, "1", "3-1-0", draws=50)[evaluate.CARRIED]
    assert x["sides"]["A"]["points"] == [(30.0, 1.0)] and x["sides"]["B"]["points"] == [(0.0, 1.0)]
    assert {tuple(p) for p in x["games"].values()} == {(1.0, 0.0, 0.0)}


# The judging.


def _cell(score, alike, carried, **more):
    return {"answers": 40, "score": score, "beside": {"alike": alike, "carried": carried},
            "right": 0.2, "loss": dict.fromkeys(evaluate.WAYS, 0.5),
            "pairs": [(0.3, 0.0), (0.7, 1.0), (0.4, 1.0), (0.6, 0.0)], **more}  # fmt: skip


SPORT = {"a": "x", "b": "x", "c": "y"}.get


def test_no_league_and_no_sport_decides_by_its_size():
    ids = [("a", 1), ("a", 2), ("a", 3), ("b", 1), ("c", 1)]
    of = evaluate.weights(ids, SPORT)
    assert of == {("a", 1): 1 / 12, ("a", 2): 1 / 12, ("a", 3): 1 / 12, ("b", 1): 1 / 4,
                  ("c", 1): 1 / 2}  # fmt: skip
    cells = {id: _cell(k / 10, 1, 1) for k, id in enumerate(ids)}
    x = evaluate.line(cells, "games", 400, SPORT)
    assert x["score"] == pytest.approx((0.1 + 0.3) / 4 + 0.4 / 2)
    assert x["apart"]["alike"][0] == pytest.approx(x["score"] - 1)


def test_the_words_are_those_of_trust():
    def word(cells, what="games"):
        return evaluate.line({("a", k): c for k, c in enumerate(cells)}, what, 400, SPORT)["word"]

    good, bad = _cell(0.2, 0.3, 0.3), _cell(0.2, 0.3, 0.19)
    assert word([good] * 3) == "reliable"
    assert word([good] * 2) == "untold"
    assert word([good, good, bad]) == "untold"
    assert word([good, good, bad, bad]) == "plain"
    assert word([good | {"right": 0.19}] * 3) == "sure"
    assert word([good] * 9, "first") == "untold" and word([good] * 10, "first") == "reliable"
    assert word([good] * 9, "top") == "reliable"
    held = _cell(0.2, 0.3, 0.3, said=0.8, width=0.1)
    assert word([held | {"held": 31.0}] * 3, "points") == "reliable"
    assert word([held | {"held": 29.0}] * 3, "points") == "sure"
    assert (trust.LEAST, trust.ROWS, trust.ONCE, trust.SLACK) == (3, 30, 10, 0.05)


def test_a_question_that_is_settled_is_not_counted():
    body = {"draws": 100, "most": 9}
    assert evaluate.cell({"first": [[1.0, 1.0, 1.0, 1.0], [0.0, 0.0, 0.0, 0.0]]}, "first", body) is None
    x = evaluate.cell({"first": [[0.9, 1.0, 1.0, 1.0], [0.1, 0.0, 0.0, 0.0]]}, "first", body)
    assert x["score"] == pytest.approx(0.01) and x["beside"] == {"alike": 0, "carried": 0}
    # A place that a lot gives to one of two is scored as the lot would have it.
    x = evaluate.cell({"first": [[0.5, 0.5, 1.0, 0.5]]}, "first", body)
    assert x["score"] == pytest.approx(x["right"]) == 0.25


def test_the_sureness_slope_finds_what_was_put_in():
    rng = np.random.default_rng(3)
    true = rng.normal(0, 1.5, 40_000)
    came = (rng.random(len(true)) < 1 / (1 + np.exp(-true))).astype(float)
    for times in (1, 2):
        said = 1 / (1 + np.exp(-true * times))
        rows = [(1.0, float(p), float(y)) for p, y in zip(said, came, strict=True)]
        assert evaluate.slope(rows, 4000) == pytest.approx(1 / times, abs=0.04)
    assert evaluate.slope([(1.0, 0.2, 0.0), (1.0, 0.8, 1.0)], 4000) is None


def test_a_season_goes_through_to_a_sentence(made):
    body = evaluate.judged({("a", k): made for k in range(4)} | {("c", 1): made}, SPORT, ())
    said = json.loads(json.dumps(body))
    scopes = {x["scope"] for x in said["lines"]}
    assert scopes == {"all", "x", "y", "league a", "league c"}
    # A sport with fewer than four seasons has no part in what is told of all.
    assert {len(x["seasons"]) for x in said["lines"] if x["scope"] == "all"} == {4}
    for x in said["lines"]:
        text = evaluate.sentence(x, "invented games")
        assert text.endswith("never measured.") and "{" not in text
    text = evaluate.page(said)
    assert "Nearer in" in text and "too few seasons" in text and "in no line: none." in text
    assert "came" in text and "## league a" not in text
    assert "The same seasons as y." in evaluate.page(said, leagues=True)
    said["refused"] = {"a 0": [[0.1, "too small"]]}
    assert "a 0 at 10%: too small" in evaluate.page(said)
    one = made["moments"][0]["points"][0]
    assert set(one["score"]) == set(evaluate.WAYS) and one["said"][2] >= replays.SHARE - 1e-9


def test_the_plan_has_the_sentences_and_the_rules():
    plan = " ".join((evaluate.HERE / "plan.md").read_text("utf-8").split())
    for text in (*evaluate.SAYS.values(), evaluate.HEAD.strip(), evaluate.TAIL.strip(),
                 *evaluate.GUESS.values(), *(x.strip() for x in evaluate.MEAN.values()),
                 evaluate.RANGE.strip(), evaluate.BARE.strip()):  # fmt: skip
        assert text in plan
    for key, x in data.LEAGUES.items():
        assert x.name in plan, key
        assert all(why in plan for why in x.out.values())


def test_the_average_is_told_beside_every_word():
    def x(differences, others=0.3):
        cells = {("a", k): _cell(others + d, others, others) for k, d in enumerate(differences)}
        return evaluate.line(cells, "games", 400, SPORT) | {"what": "games", "share": 0.5}

    few = x([-0.10, -0.09])
    assert few["apart"]["alike"][0] == pytest.approx(-0.095) and few["apart"]["alike"][1:] == [None, None]
    assert "too few seasons for an interval" in evaluate.sentence(few, "x")
    # One season that is much nearer and many a little further off: plain by the rule.
    luck = x([-0.2] * 4 + [0.01] * 6)
    assert luck["word"] == "plain" and evaluate.average(luck)["alike"] == "nearer"
    assert "On average they were nearer than the guess that all sides" in evaluate.sentence(luck, "x")
    assert set(evaluate.average(x([0.1] * 6)).values()) == {"further"}
    assert set(evaluate.average(x([0.1, -0.1] * 3)).values()) == {"open"}


def test_an_interval_is_as_wide_as_its_seasons_ask():
    rng = np.random.default_rng(1)
    d = rng.normal(0, 0.05, 6)
    _, low, high = evaluate.line({("a", k): _cell(0.3 + x, 0.3, 0.3) for k, x in enumerate(d)},
                                 "games", 400, SPORT)["apart"]["alike"]  # fmt: skip
    assert high - low == pytest.approx(2 * 1.96 * d.std(ddof=1) / 6**0.5, rel=0.08)


# The run.


def test_nothing_runs_that_was_not_frozen(tmp_path, monkeypatch):
    assert evaluate.differs(tmp_path / "none.json") == ["nothing is frozen yet"]
    was = evaluate.made_of()
    (tmp_path / "f.json").write_text(json.dumps(was | {"plan.md": "other"}))
    assert evaluate.differs(tmp_path / "f.json") == ["plan.md"]
    monkeypatch.setattr(evaluate, "FROZEN", tmp_path / "f.json")
    monkeypatch.setattr(evaluate, "differs", lambda: ["plan.md"])
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path / "results.json")
    with pytest.raises(SystemExit, match="plan.md"):
        evaluate.run(1, tmp_path)
    (tmp_path / "results.json").write_text("{}")
    with pytest.raises(SystemExit, match="counted twice"):
        evaluate.run(1, tmp_path)


class _Here:
    """Work done where it is asked for, so that what was put in for the test is seen."""

    def __init__(self, *_, **__):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def submit(self, do, *given):
        from concurrent.futures import Future

        job = Future()
        try:
            job.set_result(do(*given))
        except Exception as why:  # noqa: BLE001 - as a pool keeps it
            job.set_exception(why)
        return job


def test_a_run_goes_on_where_it_was_and_tells_nothing_before_the_end(
    tmp_path, monkeypatch, capsys, made
):
    asked = []

    def season(rows, name, points):
        asked.append(name)
        if name == "2002" and asked.count(name) == 1:
            raise ValueError("stopped")
        return made

    lay = data.League("Invented", "invented", "3-1-0", (2001, 2002), None, None)
    monkeypatch.setattr(data, "LEAGUES", {"a": lay})
    monkeypatch.setattr(data, "every", lambda: [("a", 2001), ("a", 2002)])
    monkeypatch.setattr(data, "file", lambda key, year: [{}] * 10)
    monkeypatch.setattr(data, "changed", lambda names=None: [])
    monkeypatch.setattr(data, "behind", lambda key, year: [])
    monkeypatch.setattr(evaluate._fast, "kernel", None)
    monkeypatch.setattr(evaluate._fast, "parts", None)
    monkeypatch.setattr(evaluate, "season", season)
    monkeypatch.setattr(evaluate, "differs", lambda: [])
    monkeypatch.setattr(evaluate, "ProcessPoolExecutor", _Here)
    monkeypatch.setattr(evaluate, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path / "results.json")
    (tmp_path / "frozen.json").write_text("{}")
    with pytest.raises(SystemExit, match="1 seasons failed"):
        evaluate.run(1, tmp_path / "kept")
    assert "Nearer" not in capsys.readouterr().out and not (tmp_path / "results.json").exists()
    evaluate.run(1, tmp_path / "kept")
    assert asked == ["2001", "2002", "2002"]
    assert "1 of 2 seasons were there" in (out := capsys.readouterr().out) and "Nearer" in out
    assert json.loads((tmp_path / "results.json").read_text())["seasons"] == 2
    evaluate.show()
    assert "Nearer" in capsys.readouterr().out


def test_a_season_is_not_kept_if_its_data_changed_or_the_loop_is_on(tmp_path, monkeypatch, made):
    lay = data.League("Invented", "invented", "3-1-0", (2001,), lambda y: {f"{y}.csv": ""}, None)
    monkeypatch.setattr(data, "LEAGUES", {"a": lay})
    monkeypatch.setattr(data, "file", lambda key, year: [])
    monkeypatch.setattr(data, "root", lambda: tmp_path)
    monkeypatch.setattr(evaluate, "season", lambda *_: made)
    monkeypatch.setattr(evaluate, "differs", lambda: [])
    monkeypatch.setattr(evaluate._fast, "kernel", None)
    monkeypatch.setattr(evaluate._fast, "parts", None)
    for y in (1999, 2000, 2001):
        (tmp_path / f"{y}.csv").write_text("same")
    known = dict.fromkeys(("1999.csv", "2000.csv", "2001.csv"), data._sha(tmp_path / "2001.csv"))
    monkeypatch.setattr(data, "recorded", lambda: known)
    path = tmp_path / "kept" / "a.json"
    evaluate._one("a", 2001, path, "f")
    assert path.exists()
    path.unlink()
    (tmp_path / "2000.csv").write_text("other")
    with pytest.raises(RuntimeError, match="2000.csv"):
        evaluate._one("a", 2001, path, "f")
    monkeypatch.setattr(evaluate._fast, "kernel", len)
    with pytest.raises(RuntimeError, match="compiled"):
        evaluate._one("a", 2001, path, "f")
    assert not path.exists()


def test_after_a_mistake_what_was_counted_is_put_aside(tmp_path, monkeypatch):
    monkeypatch.setattr(data, "root", lambda: tmp_path)
    monkeypatch.setattr(data, "changed", lambda names=None: [])
    monkeypatch.setattr(evaluate, "FROZEN", tmp_path / "frozen.json")
    monkeypatch.setattr(evaluate, "RESULTS", tmp_path / "all.json")
    evaluate.freeze()
    with pytest.raises(SystemExit, match="nothing to put aside"):
        evaluate.freeze("x")
    for n in (1, 2):
        (tmp_path / "results").mkdir()
        (tmp_path / "results" / "a-1.json").write_text(str(n))
        (tmp_path / "all.json").write_text("{}")
        with pytest.raises(SystemExit, match="after-mistake"):
            evaluate.freeze()
        evaluate.freeze(f"wrong {n}")
        assert (tmp_path / f"results-before-{n}" / "a-1.json").read_text() == str(n)
        assert not (tmp_path / "results").exists() and not (tmp_path / "all.json").exists()
    evaluate.freeze()
    told = json.loads((tmp_path / "frozen.json").read_text())["mistakes"]
    assert [(x["why"], x["seasons"]) for x in told] == [("wrong 1", 1), ("wrong 2", 1)]
    assert evaluate.differs(tmp_path / "frozen.json") == []


def test_importing_it_changes_nothing_for_others():
    code = "import os; was = dict(os.environ); import research.owned.evaluate; assert was == dict(os.environ)"
    subprocess.run([sys.executable, "-c", code], check=True, cwd=evaluate.HERE.parents[1],
                   env=os.environ | {"PYTHONPATH": os.pathsep.join(filter(None, sys.path))})  # fmt: skip


@pytest.mark.skipif(sys.platform == "win32", reason="a parent is told otherwise there")
def test_a_worker_ends_with_the_run_that_began_it(tmp_path):
    child = ("import os, sys, time; from research.owned import evaluate; "
             "evaluate._with(int(sys.argv[1])); open(sys.argv[2], 'w').write(str(os.getpid())); "
             "time.sleep(60)")  # fmt: skip
    parent = ("import os, subprocess, sys, time; "
              "subprocess.Popen([sys.executable, '-c', sys.argv[1], str(os.getpid()), sys.argv[2]]); "
              "time.sleep(60)")  # fmt: skip
    note = tmp_path / "pid"
    run = subprocess.Popen([sys.executable, "-c", parent, child, str(note)],
                           cwd=evaluate.HERE.parents[1],
                           env=os.environ | {"PYTHONPATH": os.pathsep.join(filter(None, sys.path))})  # fmt: skip
    until = time.monotonic() + 30
    while not (note.exists() and note.read_text()) and time.monotonic() < until:
        time.sleep(0.1)
    pid = int(note.read_text())
    os.kill(pid, 0)
    run.kill()
    run.wait()
    until = time.monotonic() + 15
    while _lives(pid) and time.monotonic() < until:
        time.sleep(0.1)
    assert not _lives(pid)


def _lives(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # One that ended and that nobody asked after is still listed.
    told = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return not told.stdout.strip().startswith("Z") and bool(told.stdout.strip())


# The data.


def test_seasons_that_are_not_whole_are_left_out(monkeypatch):
    rows = {y: tuple(league((y,), seed=y)) for y in range(2001, 2008)}
    rows[2004] = rows[2004][:-1]
    rows[2005] = tuple(r for r in rows[2005] if (r["home"] in SIDES[:4]) == (r["away"] in SIDES[:4]))
    lay = data.League("Invented", "invented", "3-1-0", tuple(rows), None, lambda y: rows[y],
                      {2006: "points were taken away"})  # fmt: skip
    monkeypatch.setattr(data, "LEAGUES", {"invented": lay})
    data.games.cache_clear(), data.counted.cache_clear()
    assert [bool(data.why_not("invented", y)) for y in rows] == [
        True, True, False, True, True, True, False]  # fmt: skip
    assert "groups" in data.why_not("invented", 2005)
    assert data.counted("invented") == (2003, 2007)
    assert {r["season"] for r in data.file("invented", 2003)} == {"2001", "2002", "2003"}
    data.games.cache_clear(), data.counted.cache_clear()


def test_the_nba_season_that_is_on_is_not_read():
    assert max(data.LEAGUES["nba"].seasons) == 2015
    assert set(data.recorded()) == set(data.files())


def _line(day, n, away="AAA", home="BBB", ended="", given=""):
    return ",".join([day, n, "Tue", away, "NL", "1", home, "NL", "1", "3", "4", "54", "D",
                     f'"{ended}"', given])  # fmt: skip


def test_a_second_game_of_a_day_gets_the_next_free_day(monkeypatch):
    told = [_line("20230501", "1"), _line("20230501", "2"), _line("20230502", "0"),
            _line("20230501", "0", "CCC")]  # fmt: skip
    monkeypatch.setattr(data, "_unzipped", lambda name: "\n".join(told))
    assert sorted((r["date"], r["away"]) for r in data._mlb(2023)) == [
        ("2023-05-01", "AAA"), ("2023-05-01", "CCC"), ("2023-05-02", "AAA"), ("2023-05-03", "AAA")]  # fmt: skip


def test_a_game_that_was_broken_off_is_not_known_before_it_ended(monkeypatch):
    told = [_line("20230501", "0", ended="20230901,,2,2,35"), _line("20230901", "0"),
            _line("20230502", "0"), _line("20230501", "0", "CCC", ended="20230610,X,1,1,30")]  # fmt: skip
    monkeypatch.setattr(data, "_unzipped", lambda name: "\n".join(told))
    rows = data._mlb(2023)
    assert sorted((r["date"], r["away"]) for r in rows) == [
        ("2023-05-02", "AAA"), ("2023-06-10", "CCC"), ("2023-09-01", "AAA"), ("2023-09-02", "AAA")]  # fmt: skip
    held = data.then(rows, date(2023, 6, 1))
    assert [r["date"] for r in held if r["home_score"]] == ["2023-05-02"]


def test_a_franchise_has_one_name(monkeypatch):
    told = [_line("20230501", "0", "OAK", "MIA"), _line("20230502", "0", "ATH", "FLO"),
            _line("20230503", "0", "MON", "WAS")]  # fmt: skip
    monkeypatch.setattr(data, "_unzipped", lambda name: "\n".join(told))
    assert set(data.each(data._mlb(2023))) == {"OAK", "MIA", "WAS"}
    assert data._wnba_name("3", "Tulsa Shock") == data._wnba_name("3", "Dallas Wings")
    assert data._wnba_name("17", "San Antonio Silver Stars") == data._wnba_name("17.0", "Las Vegas Aces")
    assert data._wnba_name("5", "Indiana Fever") == "Indiana Fever"


@pytest.mark.skipif(not (data.root() / "mlb-2025.zip").exists(), reason="the data are not here")
def test_the_same_sides_play_in_baseball_every_year():
    assert len({frozenset(data.each(data.games("mlb", y))) for y in data.LEAGUES["mlb"].seasons}) == 1
    assert all(r["neutral"] for r in data.games("wnba", 2020))


def test_a_season_with_a_game_given_to_one_side_is_left_out(monkeypatch):
    game = {"team1": "A", "team2": "B", "date": "2020-01-01", "score": {"ft": [0, 2]}}
    monkeypatch.setattr(data, "_text", lambda name: json.dumps(
        {"matches": [game, game | {"date": "2020-01-02", "status": "awarded"}]}))  # fmt: skip
    assert data.LEAGUES["en.1"].given(2020) == ["A v B, 2020-01-02"]
    assert data.why_not("en.1", 2020) == "given to one side and not decided by play: A v B, 2020-01-02"
    monkeypatch.setattr(data, "_unzipped", lambda name: _line("20230501", "0", given="V"))
    assert data.LEAGUES["mlb"].given(2023) == ["AAA at BBB, 20230501"]


def test_a_table_that_r_saved_is_read():
    import gzip
    import struct

    i = lambda *x: struct.pack(f">{len(x)}i", *x)  # noqa: E731
    text = lambda s: i(9, len(s)) + s  # noqa: E731
    # A list of one table with a column of numbers and one of words, as R writes it.
    names = i(1) + text(b"names") + i(16, 2) + text(b"GF") + text(b"Home")
    table = (i(19 | 512, 2) + i(14, 2) + struct.pack(">2d", 3.0, 1.0) + i(16, 2) + text(b"A")
             + text(b"B") + i(2 | 1024) + names + i(254))  # fmt: skip
    raw = b"RDX2\nX\n" + bytes(12) + i(2 | 1024) + i(1) + text(b"Sch") + table + i(254)
    assert data.rda(gzip.compress(raw)) == {"Sch": {"GF": [3.0, 1.0], "Home": ["A", "B"]}}
