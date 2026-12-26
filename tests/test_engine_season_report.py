"""The made-up seasons, the document of a simulated season, its files and the command line."""

import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye.engine.season import Competition, Matrix, Team
from statseye.engine.season.__main__ import main
from statseye.engine.season.explore import explain, save, tables
from statseye.engine.season.page import render
from statseye.engine.season.synthetic import fixtures, four, nba_format, teams


@pytest.fixture(scope="module")
def thirty():
    """The same season seen twice, and one result put in."""
    early, late = (nba_format(days) for days in (45, 85))
    how = dict(draws=600, seed=3)
    forced = late.remaining[0]
    other = late.scenario(force={forced.id: forced.away}).simulate(**how)
    futures = [late.simulate(**how), early.simulate(**how)]
    return futures[::-1], other, explain(futures, scenario=other, focus="yarrow")


def test_the_made_up_calendar_is_shared_out_as_the_league_shares_it():
    games = fixtures()
    assert len(games) == 1230
    home, away = Counter(h for h, _ in games), Counter(a for _, a in games)
    assert set(home.values()) == set(away.values()) == {41}
    by = {t.id: t for t in teams()}
    meets = Counter(frozenset(g) for g in games)
    for one in by.values():
        rest = [(two, meets[frozenset((one.id, two.id))]) for two in by.values() if two != one]
        same = [n for t, n in rest if t.groups["division"] == one.groups["division"]]
        side = [
            n
            for t, n in rest
            if t.groups["conference"] == one.groups["conference"]
            and t.groups["division"] != one.groups["division"]
        ]
        other = [n for t, n in rest if t.groups["conference"] != one.groups["conference"]]
        assert same == [4] * 4 and sorted(side) == [3] * 4 + [4] * 6 and other == [2] * 15


def test_the_made_up_season_is_complete_and_plays_every_round(thirty):
    (early, late), _, _ = thirty
    assert early.season.audit().ready and late.season.audit().ready
    assert "synthetic" in str(late.season.audit())
    # What was settled in the earlier view is settled the same way in the later one.
    for f in early.season.fixtures:
        if f.status == "settled":
            assert late.season.fixture(f.id).result == f.result
    days = Counter((f.starts, t) for f in late.season.fixtures for t in f.sides)
    assert set(days.values()) == {1}
    rounds = ("play_in", "first_round", "conference_semifinals", "conference_finals", "finals")
    for name, count in zip(rounds, (8, 16, 8, 4, 2), strict=True):
        reached = sum(late.probability(late.team(t).reaches(name)) for t in late.competition.ids)
        assert reached == pytest.approx(count)
    assert nba_format(85).id == late.season.id != early.season.id


def test_the_document_says_what_the_simulation_says(thirty):
    (_, late), other, body = thirty
    look = body["looks"][-1]
    assert [x["cutoff"] for x in body["looks"]] == sorted(x["cutoff"] for x in body["looks"])
    assert look["provenance"]["simulation_id"] == late.id and body["focus"] == "yarrow"
    for id in late.competition.ids:
        team = late.team(id)
        assert look["chances"][id]["champion"]["p"] == pytest.approx(
            late.probability(team.champion), abs=1e-6
        )
        assert sum(look["wins"][id].values()) == pytest.approx(1, abs=1e-4)
        assert sum(look["seeds"][id].values()) == pytest.approx(1, abs=1e-4)
        draw = look["examples"][id].get("champion")
        if draw is not None:
            assert look["paths"][str(draw)]["champion"] == id
    held = late.leverage(late.team("yarrow").makes_playoffs, top=1)[0]
    assert look["leverage"]["yarrow"]["makes_playoffs"][0]["fixture"] == held.fixture
    change = late.compare(other).probability(late.team("yarrow").makes_playoffs)
    assert body["scenario"]["makes_playoffs"]["yarrow"]["delta"] == pytest.approx(
        change.delta, abs=1e-6
    )
    assert body["scenario"]["changes"][0]["away"] == late.season.remaining[0].away
    # Nothing about how or when it was made is in it, so it is the same again.
    again = explain(late, focus="Yarrow")
    assert again["id"] == explain(late, focus="yarrow")["id"] != body["id"]
    with pytest.raises(ValueError, match="at least one"):
        explain([])
    with pytest.raises(ValueError, match="not one season"):
        explain([late, four().simulate(5)])


def test_the_tables_hold_the_documents_numbers(thirty, tmp_path):
    (_, late), _, body = thirty
    made = save(body, tmp_path / "deep" / "er")
    assert json.loads(made["season.json"].read_text()) == body
    for name, rows in tables(body).items():
        with made[f"{name}.csv"].open(newline="") as file:
            read = list(csv.DictReader(file))
        assert len(read) == len(rows) > 0
        for one, two in zip(read, rows, strict=True):
            assert {k: v for k, v in one.items() if v} == {
                k: str(v) for k, v in two.items() if v is not None
            }
    found = tables(body)
    pairs = [x for x in found["matchups"] if x["cutoff"] == body["looks"][-1]["cutoff"]]
    meets = late.matchup_matrix("finals")
    called = {t.id: t.name for t in late.competition.teams}
    want = {
        frozenset((called[a], called[b])): p for a, r in meets.items() for b, p in r.items() if p
    }
    rows = [x for x in pairs if x["round"] == "finals"]
    assert len(rows) == len(want) and min(want.values()) < 0.01
    for x in rows:
        assert x["chance"] == pytest.approx(want[frozenset((x["team"], x["other"]))], abs=1e-6)
    lever = late.leverage(late.team("yarrow").makes_playoffs, top=1)[0]
    (line,) = [
        x
        for x in found["leverage"]
        if (x["team"], x["target"], x["fixture"]) == ("Yarrow", "makes_playoffs", lever.fixture)
        and x["cutoff"] == body["looks"][-1]["cutoff"]
    ]
    for branch in lever.branches:
        side = "if_home_wins" if branch.winner == lever.home else "if_away_wins"
        assert line[side] == pytest.approx(branch.then, abs=1e-6)
    standings = found["standings"]
    assert len(standings) == 60 and len({r["cutoff"] for r in standings}) == 2
    first = {p: made[p].read_bytes() for p in made}
    assert {p: q.read_bytes() for p, q in save(body, tmp_path / "again").items()} == first


def test_the_page_asks_the_network_for_nothing_and_shows_names_as_text(thirty):
    _, _, body = thirty
    page = render(body)
    held = re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)
    assert json.loads(held.group(1)) == body and not set("<>&") & set(held.group(1))
    rest = page.replace(held.group(1), "")
    assert re.findall(r"https?://[^\s\"']+", rest) == ["http://www.w3.org/2000/svg"]
    assert "default-src 'none'" in rest and "innerHTML" not in rest and "__" not in rest
    # A name that tries to be more than a name.
    bad = "</script><script>alert(1)</script>&<!--"
    nasty = json.loads(json.dumps(body))
    nasty["title"] = bad
    nasty["competition"]["teams"]["yarrow"]["name"] = bad
    page = render(nasty)
    assert "<script>alert" not in page and page.count("</script>") == 2
    data = page.split('id="data">')[1].split("</script>")[0]
    assert json.loads(data) == nasty and not set("<>&") & set(data)


def test_a_season_without_places_or_rounds_has_a_document_too(tmp_path):
    from statseye.engine.season import Listing, freeze

    opening = datetime(2026, 1, 1, tzinfo=UTC)
    rules = Competition("chess", "pair", "1", "1", (Team("a"), Team("b")))
    games = [
        Listing(source="m", id=f"g{i}", home="a", away="b", starts=opening + timedelta(days=i + 1))
        for i in range(3)
    ]
    future = freeze(rules, games, opening).simulate(exact=True, provider=Matrix({("a", "b"): 0.6}))
    body = explain(future)
    assert body["looks"][0]["seeds"] == {} == body["looks"][0]["matchups"]
    assert body["scenario"] is None and "scenario.csv" not in save(body, tmp_path)


def test_one_command_makes_the_same_report_twice(tmp_path, capsys):
    for folder in ("one", "two"):
        assert (
            main(["demo", "--size", "four", "--draws", "400", "--out", str(tmp_path / folder)]) == 0
        )
    text = capsys.readouterr().out
    assert len(set(re.findall(r"report\s+(\w{64})", text))) == 1
    names = {p.name for p in (tmp_path / "one").iterdir()}
    assert {"index.html", "season.json", "standings.csv", "scenario.csv"} <= names
    for name in names:
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()
    body = json.loads((tmp_path / "one" / "season.json").read_text())
    assert body["target"] == "champion" and len(body["looks"]) == 2
    main(
        [
            "demo",
            "--size",
            "four",
            "--draws",
            "400",
            "--force",
            "game-06=Brinmouth",
            "--focus",
            "Corran",
        ]
    )
    assert "Brinmouth" in capsys.readouterr().out
    main(["bench", "--draws", "50", "200"])
    assert capsys.readouterr().out.count("the same") == 2


def test_the_command_runs_away_from_the_checkout(tmp_path):
    """A process of its own in an empty folder, with every connection refused."""
    guard = (
        "import runpy, socket, sys\n"
        "def no(*a, **k): raise OSError('the network was asked for something')\n"
        "socket.socket.connect = no; socket.getaddrinfo = no\n"
        "sys.argv = ['season', 'demo', '--size', 'four', '--draws', '100', '--out', 'r']\n"
        "runpy.run_module('statseye.engine.season', run_name='__main__')\n"
    )
    where = str(Path(__file__).parent.parent / "src")
    done = subprocess.run(
        [sys.executable, "-c", guard],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": where}, capture_output=True, text=True,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "r" / "index.html").exists()


def test_the_season_app_and_benchmark_run_without_resource():
    """Start in a fresh process without the Unix memory counter, as on Windows."""
    script = """
import sys
sys.modules["resource"] = None
from statseye.engine.season.__main__ import main

if main(["app", "--sport", "basketball", "--view", "shell", "--select", '{"draws": 100}']):
    sys.exit(1)
sys.exit(main(["bench", "--draws", "10"]))
"""
    done = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    page, bench = done.stdout.split("\n", 1)
    assert json.loads(page)["view"] == "shell"
    assert "peak unavailable" in bench and "first draws the same" in bench


def test_the_command_says_what_is_missing_on_one_line(tmp_path, capsys):
    assert main(["demo", "--size", "four", "--draws", "50", "--focus", "Nobody"]) == 2
    err = capsys.readouterr().err
    assert err.startswith("refused: ") and err.count("\n") == 1
    assert main(["nba", "2026", "--as-of", "2026-01-15T17:00:00Z", "--data", str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith("refused: ")
