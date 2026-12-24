"""The page on this computer: what it reads, what it answers, and who may ask."""

import csv
import http.client
import io
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
import threading
from datetime import date, timedelta
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlencode

import pytest

pytest.importorskip("numpy")

from statseye import any_race, any_season, any_sport, cli
from statseye.gui.desk import Desk, Needed, Opened, key_of
from statseye.gui.read import LARGEST, Refused, read
from statseye.gui.samples import SAMPLES, csv_of
from statseye.gui.server import Server, page_files
from statseye.gui.work import WORK, Job
from tools import record_demo

HOSTILE = "<img src=x onerror=alert(1)>", '"><script>alert(2)</script>', "=1+1"


class Now:
    """Work done at once, in place of a process of its own."""

    def __init__(self, what, *given):
        self.state, self.said, self.value = "done", None, WORK[what](*given)

    def stop(self):
        pass

    def told(self):
        return dict(state=self.state, stage="", seconds=0.0, said=None)


def written(rows):
    out = io.StringIO()
    put = csv.DictWriter(out, list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n")
    put.writeheader()
    put.writerows(rows)
    return out.getvalue()


def soccer(sides=("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir"), years=3, cup=True):
    """Few goals and level games, in a league and a cup, with the end of the last year to come."""
    rng = random.Random(4)
    good = {s: rng.gauss(0, 0.5) for s in sides}
    rows = []
    for year in range(years):
        pairs = [(a, b) for a in sides for b in sides if a != b]
        rng.shuffle(pairs)
        for i, (a, b) in enumerate(pairs):
            ours = sum(rng.random() < 0.15 + 0.05 * (good[a] - good[b]) for _ in range(10))
            theirs = sum(rng.random() < 0.12 + 0.05 * (good[b] - good[a]) for _ in range(10))
            over = year < years - 1 or i < 22
            rows.append(dict(date=str(date(2022 + year, 8, 1) + timedelta(days=4 * i)),
                             season=str(2022 + year),
                             competition="Cup" if cup and i % 5 == 0 else "League",
                             home=a, away=b, home_score=ours if over else "",
                             away_score=theirs if over else ""))  # fmt: skip
    return rows


def races(many=14):
    rng, names = random.Random(6), [f"Rider {c}" for c in "ABCDEFG"]
    for n in range(many + 1):
        order = sorted(names, key=lambda x: names.index(x) + rng.gauss(0, 3))
        for place, name in enumerate(order, 1):
            told = "" if n == many else "DNF" if rng.random() < 0.1 else place
            yield dict(date=str(date(2024, 3, 1) + timedelta(days=7 * n)), race=f"Round {n + 1}",
                       name=name, place=told,
                       team="Red" if name < "Rider D" else "Blue")  # fmt: skip


def opened(rows, name="games.csv"):
    return Opened(read(written(rows).encode(), name), run=Now)


@pytest.fixture(scope="module")
def games(tmp_path_factory):
    rows, path = soccer(), tmp_path_factory.mktemp("gui") / "games.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    file.learn("who")
    return file, str(path)


@pytest.fixture(scope="module")
def league(tmp_path_factory):
    """The same with one competition, and nothing said of it."""
    rows = [{k: v for k, v in r.items() if k != "competition"} for r in soccer(cup=False)]
    path = tmp_path_factory.mktemp("gui") / "league.csv"
    path.write_text(written(rows), "utf-8")
    return opened(rows), str(path)


# The same numbers as the commands


def said(capsys, command, *given):
    capsys.readouterr()
    command(*given)
    return capsys.readouterr().out


def test_two_sides_are_told_as_the_command_tells_them(games, capsys):
    file, path = games
    out = said(capsys, any_sport.main, path, "Ash", "Elm")
    told = file.ask("game", {"home": "Ash", "away": "Elm"})
    assert out.endswith(told["text"] + "\n")
    # And the numbers that the page shows are those of that text.
    line, below = told["text"].split("\n")
    assert line == (f"Ash beat Elm: {told['win']:.0%}, level {told['level']:.0%}, "
                    f"by {told['mean']:+.1f} (80%: {told['low']:+.0f} to {told['high']:+.0f})")
    total = told["total"]
    assert below == (f"   together {total['mean']:.1f} "
                     f"(80%: {total['low']:.0f} to {total['high']:.0f}), "
                     f"Ash {total['home']:.1f} and Elm {total['away']:.1f}")  # fmt: skip
    assert told["win"] + told["level"] + told["lose"] == pytest.approx(1)
    assert sum(p["points"] for p in told["parts"]) == pytest.approx(told["mean"], abs=0.35)


def test_one_competition_is_told_as_the_command_tells_it(games, capsys):
    file, path = games
    file.learn("who", "League")
    out = said(capsys, any_sport.main, path, "Ash", "Elm", "League")
    asked = {"home": "Ash", "away": "Elm", "about": "League"}
    assert out.endswith(file.ask("game", asked)["text"] + "\n")


def test_where_nobody_is_at_home_the_page_says_so_and_the_command_cannot(tmp_path, capsys):
    rows, path = [r | {"neutral": "1"} for r in soccer(cup=False)], tmp_path / "n.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    file.learn("who")
    assert file.found["neutral"]
    out = said(capsys, any_sport.main, str(path), "Ash", "Elm")
    asked = {"home": "Ash", "away": "Elm"}
    home, neutral = file.ask("game", asked), file.ask("game", asked | {"neutral": "1"})
    assert out.endswith(home["text"] + "\n")
    assert neutral["neutral"] and neutral["win"] < home["win"]


def test_games_to_come_are_told_as_the_command_tells_them_whatever_was_asked_before(games, capsys):
    file, path = games
    file.ask("game", {"home": "Birch", "away": "Ash"})
    out, told = said(capsys, any_sport.main, path), file.ask("coming", {})
    assert len(told["games"]) == file.found["ahead"] == 8
    assert out.endswith(told["text"] + "\n")
    # One of them, asked for alone, is the same.
    for n, game in enumerate(told["games"]):
        one = file.ask("one", {"n": str(n)})
        assert one["text"] in out
        assert (one["win"], one["home"]) == (game["win"], game["home"])


@pytest.mark.parametrize("which, about", [("league", ""), ("games", "League")])
def test_the_rest_of_a_season_is_told_as_the_command_tells_it(request, capsys, which, about):
    file, path = request.getfixturevalue(which)
    file.learn("rest", about)
    out = said(capsys, any_season.main, path, "3-1-0", about)
    told = file.ask("season", {"about": about, "points": "3-1-0"})
    assert out.endswith(told["text"] + "\n")
    lines = {ln.rsplit(maxsplit=8)[0].strip(): ln.split()[-8:] for ln in out.splitlines()[-6:]}
    assert len(told["teams"]) == len(lines) == 6
    for s in told["teams"]:
        assert lines[s["name"]] == [
            f"{s['now']:g}", str(s["left"]), f"{s['mean']:.1f}", f"{s['low']:g}", "to",
            f"{s['high']:g}", f"{s['places'][0]:.1%}", f"{s['places'][-1]:.1%}"]  # fmt: skip
        assert sum(s["places"]) == pytest.approx(1)


def test_a_season_of_two_competitions_asks_which_as_the_command_does(games):
    file, path = games
    file = Opened(file.file, run=Job)
    file.learn("rest")
    job = file.jobs["rest"].wait(60)
    with pytest.raises(SystemExit) as why:
        any_season.main(path, "3-1-0")
    assert job.state == "refused" and job.said.lower().startswith(str(why.value).lower())
    file.close()


def test_other_points_need_no_new_fit(league):
    file, _ = league
    file.learn("rest")
    before = file.jobs["rest"]
    two, three = (file.ask("season", {"points": p}) for p in ("2-1-0", "3-1-0"))
    file.learn("rest")
    assert file.jobs["rest"] is before
    assert two["teams"] != three["teams"]
    with pytest.raises(Refused, match="[Pp]oints|win"):
        file.ask("season", {"points": "three"})


def test_races_are_told_as_the_command_tells_them(tmp_path, capsys):
    rows, path = list(races()), tmp_path / "r.csv"
    path.write_text(written(rows), "utf-8")
    file = opened(rows)
    assert (file.found["kind"], file.found["over"], file.found["ahead"]) == ("races", 14, 1)
    file.learn("race")
    out, (race,) = said(capsys, any_race.main, str(path)), file.ask("races", {})["races"]
    assert out.rstrip().endswith(race["text"].rstrip())
    for who in race["field"]:
        line = next(ln for ln in out.splitlines() if ln.strip().startswith(who["name"]))
        assert line.split()[2:] == [f"{who['win']:.0%}", f"{who['three']:.0%}", f"{who['out']:.0%}",
                                    f"{who['place']:.1f}"]  # fmt: skip
    assert sum(who["dots"] for who in race["field"]) <= 100


def test_the_hundred_ways_are_the_chances(games):
    file, _ = games
    told = file.ask("game", {"home": "Elm", "away": "Ash"})
    dots, edge = told["dots"], told["edge"]
    assert len(dots) == 100 and dots == sorted(dots)
    assert abs(sum(d > edge for d in dots) - 100 * told["win"]) <= 1
    assert abs(sum(d < -edge for d in dots) - 100 * told["lose"]) <= 1


# Reading


def test_a_whole_file_is_read_to_the_letter():
    rows = soccer(years=1)
    file = read(written(rows).encode(), "games.csv")
    assert file.rows == list(csv.DictReader(io.StringIO(written(rows))))
    assert file.told == []


def test_a_row_that_cannot_be_read_is_told_with_its_line_and_left_out():
    rows = soccer(years=1)
    rows[3]["date"], rows[5]["home"], rows[7]["home_score"] = "2022-13-41", "", "two"
    file = read(written(rows).encode(), "games.csv")
    assert [t["lines"] for t in file.told] == [[5], [7], [9]]
    assert len(file.rows) == len(rows) - 2
    assert all(t["said"].endswith(".") for t in file.told)


@pytest.mark.parametrize("raw, needs", [
    (b"", "empty"),
    (b"date,home,away,home_score,away_score\n", "nothing below"),
    (b"a,b\n1,2\n", "column"),
    (b"\x00\x01\x02PK\x03\x04", ""),
    (b"date,home,away,home_score,away_score\nx,A,B,1,2\n", "2026-12-22"),
])  # fmt: skip
def test_a_refusal_is_a_sentence(raw, needs):
    with pytest.raises(Refused) as why:
        read(raw, "x.csv")
    said = str(why.value)
    assert needs in said and said[0].isupper() and said.endswith(".")


def test_other_headings_and_dates_are_read_once_they_are_told():
    rows = [dict(Datum=f"{r['date'][8:]}/{r['date'][5:7]}/{r['date'][:4]}", HomeTeam=r["home"],
                 AwayTeam=r["away"], FTHG=r["home_score"], FTAG=r["away_score"])
            for r in soccer(years=1)]  # fmt: skip
    desk, raw = Desk(), written(rows).replace(",", ";").encode()
    with pytest.raises(Refused) as why:
        desk.open(raw, "other.csv")
    asked = why.value.more
    assert asked["near"] == {"date": "Datum", "home": "HomeTeam", "away": "AwayTeam",
                             "home_score": "FTHG", "away_score": "FTAG"}  # fmt: skip
    with pytest.raises(Refused, match="dates cannot be read") as why:
        desk.again(asked["held"], asked["near"], "")
    way = why.value.more["way"]
    file = desk.again(asked["held"], asked["near"], way)
    assert file.file.rows[0]["date"] == "2022-08-01"
    desk.close()


def test_a_file_with_nothing_to_learn_from_is_refused_with_what_to_do():
    rows = [r | dict(home_score="", away_score="") for r in soccer(years=1)]
    file = Opened(read(written(rows).encode(), "ahead.csv"), run=Job)
    file.learn("who")
    job = file.jobs["who"].wait(60)
    assert job.state == "refused" and job.said.endswith(".")
    with pytest.raises(Needed):
        file.ask("game", {"home": "Ash", "away": "Elm"})
    file.close()


def test_work_can_be_stopped_and_begun_again():
    file = Opened(read(csv_of("league").encode(), "league.csv"), run=Job)
    file.learn("who")
    file.stop("who")
    job = file.jobs["who"].wait(30)
    assert job.state == "stopped" and not job._process or not job._process.is_alive()
    file.learn("who")
    assert file.jobs["who"] is not job
    file.close()


# Over a real socket


@pytest.fixture(scope="module")
def server():
    with Server(Desk(), 0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        yield server
        server.shutdown()


def send(server, method, path, body=None, **headers):
    port = server.server_address[1]
    line = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
    headers = {k.replace("_", "-"): v for k, v in headers.items() if v is not None}
    if method == "POST":
        headers = {"X-StatsEye": "1", **headers}
    line.request(method, path, body, headers)
    got = line.getresponse()
    raw = got.read()
    line.close()
    return got, raw


def ask(server, method, path, body=None, **headers):
    got, raw = send(server, method, path, body, **headers)
    return got.status, json.loads(raw)


def learned(server, file, what="who"):
    assert ask(server, "POST", f"/api/learn?file={file}&what={what}")[0] == 200
    server.desk.of(file).jobs[what].wait(90)


def test_it_listens_on_this_computer_alone(server):
    assert server.server_address[0] == "127.0.0.1"


@pytest.mark.parametrize("path", ["/", "/app.js", "/api/start", "/league.csv"])
def test_only_who_names_this_computer_is_answered(server, path):
    port = server.server_address[1]
    assert send(server, "GET", path)[0].status == 200
    for headers in (
        {"Host": "evil.example"},
        {"Host": f"evil.example:{port}"},
        {"Host": "127.0.0.1"},
        {"Origin": "http://evil.example"},
        {"Origin": "null"},
        {"Origin": f"http://127.0.0.1:{port + 1}"},
    ):
        assert send(server, "GET", path, **headers)[0].status == 403, headers
    if path != "/":
        assert send(server, "GET", path, Sec_Fetch_Site="cross-site")[0].status == 403


def test_nothing_is_begun_by_a_page_from_elsewhere(server):
    before = len(server.desk.files)
    path = "/api/sample?name=league"
    for headers in ({"X-StatsEye": "0"}, {"Origin": "http://evil.example"},
                    {"Sec-Fetch-Site": "cross-site"}, {"Host": "evil.example"}):  # fmt: skip
        assert ask(server, "POST", path, **headers)[0] == 403
    for path in ("/api/explore", "/api/learn", "/api/open"):
        assert ask(server, "POST", path, **{"X-StatsEye": "no"})[0] == 403
    assert len(server.desk.files) == before
    assert server.beside.state == "off"
    # A form of another page can only be read, never sent.
    assert ask(server, "GET", "/api/sample?name=league")[0] == 404


def test_what_is_too_large_is_not_read(server):
    status, told = ask(server, "POST", "/api/open?name=x.csv", b"", Content_Length=str(LARGEST + 1))
    assert status == 413 and "16 MB" in told["refused"]


def test_no_path_from_a_request_is_opened(server):
    for path in ("/../../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/read.py", "/page/app.js",
                 "/etc/passwd.csv", "/../samples.py", "//etc/passwd"):  # fmt: skip
        status, told = ask(server, "GET", path)
        assert (status, told) == (404, {"refused": "There is nothing here."}), path


def test_the_page_may_load_nothing_from_elsewhere(server):
    got, raw = send(server, "GET", "/")
    policy = got.headers["Content-Security-Policy"]
    assert "default-src 'none'" in policy and "unsafe" not in policy and "http" not in policy
    text = raw.decode()
    assert not re.search(r"<script(?![^>]*\bsrc=)|<style|\son\w+=|\sstyle=", text)
    for name, text in page_files().items():
        links = [x for x in re.findall(r"https?://[^\s\"'`)]+", text) if "www.w3.org" not in x]
        assert not links, name
        assert "innerHTML" not in text and "eval(" not in text, name
        assert not re.search(r"""(src|href)=["']/""", text), name


def test_a_file_is_opened_learned_from_and_asked_of(server, capsys, tmp_path):
    rows = [r | {k: HOSTILE["Ash Elm Fir".split().index(r[k])] for k in ("home", "away")
                 if r[k] in ("Ash", "Elm", "Fir")} for r in soccer(cup=False)]  # fmt: skip
    raw = written(rows).encode()
    status, told = ask(server, "POST", "/api/open?" + urlencode({"name": HOSTILE[0]}), raw)
    assert status == 200 and told["found"]["name"] == HOSTILE[0]
    # Names go to the page as they are, in JSON, and the page puts them in as text alone.
    assert set(HOSTILE) < set(told["names"])
    file = told["file"]
    asked = urlencode(dict(file=file, home=HOSTILE[0], away=HOSTILE[1]))
    status, needs = ask(server, "GET", f"/api/ask/game?{asked}")
    assert status == 202 and needs["needs"] == "who"
    learned(server, file)
    got, answered = send(server, "GET", f"/api/ask/game?{asked}")
    assert got.status == 200 and got.headers["Content-Type"].startswith("application/json")
    assert got.headers["X-Content-Type-Options"] == "nosniff"
    path = tmp_path / "h.csv"
    path.write_bytes(raw)
    out = said(capsys, any_sport.main, str(path), HOSTILE[0], HOSTILE[1])
    assert out.endswith(json.loads(answered)["text"] + "\n")

    for more, needs in (({"home": "Nobody"}, "Nobody"), ({"odd": "1"}, "odd")):
        asked = urlencode(dict(file=file, home=HOSTILE[0], away=HOSTILE[1]) | more)
        status, told = ask(server, "GET", f"/api/ask/game?{asked}")
        assert status == 422 and needs in told["refused"]
    status, told = ask(server, "GET", "/api/file?file=0")
    assert status == 422 and "no longer open" in told["refused"]


# A recording, and the command


@pytest.fixture(scope="module")
def recorded(tmp_path_factory):
    folder = tmp_path_factory.mktemp("demo") / "in" / "it"
    return folder, record_demo.write(folder), record_demo.load(folder)


def test_a_recording_holds_an_answer_to_all_that_the_page_can_ask(recorded):
    folder, sizes, told = recorded
    assert sum(sizes.values()) < 1_500_000
    assert {p.name for p in folder.iterdir()} == set(sizes)
    assert set(told["files"]) == set(SAMPLES) == {s["id"] for s in told["start"]["samples"]}
    for name, held in told["files"].items():
        assert held["file"]["file"] == held["file"]["sample"] == name
        found, names, answers = held["file"]["found"], held["file"]["names"], held["answers"]
        assert all(job["state"] == "done" for job in held["work"]["jobs"].values())
        if found["kind"] == "races":
            assert set(answers) == {"races"}
            continue
        wanted = {"sides"} | {
            key_of("game", dict(home=a, away=b, neutral=n))
            for a in names for b in names if a != b for n in ("", "1")}  # fmt: skip
        if found["ahead"]:
            wanted |= {"coming"} | {f"one?n={n}" for n in range(found["ahead"])}
            wanted |= {f"season?points={p}" for p in record_demo.POINTS}
        assert set(answers) == wanted
        # A sample asks for nothing that a recording does not offer.
        assert not found["competitions"] and not found["on"] and not found["long"]


def test_a_recording_says_what_the_command_says(recorded, capsys):
    folder, _, told = recorded
    held = told["files"]["season"]
    out = said(capsys, any_season.main, str(folder / "season.csv"), "3-1-0")
    assert out.endswith(held["answers"]["season?points=3-1-0"]["text"] + "\n")
    a, b = held["file"]["names"][:2]
    out = said(capsys, any_sport.main, str(folder / "season.csv"), a, b)
    assert out.endswith(held["answers"][key_of("game", dict(home=a, away=b))]["text"] + "\n")


def test_a_recording_tells_nothing_of_the_computer_it_was_made_on(recorded):
    folder, sizes, _ = recorded
    for name in sizes:
        text = (folder / name).read_text("utf-8")
        assert not re.search(r"/home/|/root|/tmp|/Users/|\\\\Users|Traceback", text), name


def test_the_command_says_what_to_install(monkeypatch, capsys):
    monkeypatch.setattr(cli, "find_spec", lambda name: None)
    assert cli.main(["gui"]) == 1
    err = capsys.readouterr().err
    assert err == "statseye: gui needs NumPy. Install statseye[fit]\n"


def test_the_command_tells_of_itself_and_of_a_file_that_is_not_there(capsys):
    with pytest.raises(SystemExit) as end:
        cli.main(["gui", "--help"])
    assert end.value.code == 0 and "--no-browser" in capsys.readouterr().out
    assert cli.main(["gui", "--no-browser", "no such file.csv"]) == 1
    assert "no such file.csv" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="signals of a terminal")
def test_it_ends_when_told_to_and_takes_the_season_application_with_it():
    quiet = signal.signal(signal.SIGINT, signal.SIG_IGN)  # As in the background of a script.
    try:
        page = subprocess.Popen(
            [sys.executable, "-u", "-m", "statseye", "gui", "--no-browser", "--port", "0"],
            env={**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1])},
            stdout=subprocess.PIPE, text=True)  # fmt: skip
    finally:
        signal.signal(signal.SIGINT, quiet)
    try:
        port = int(re.search(r"127\.0\.0\.1:(\d+)/", page.stdout.readline())[1])

        def explore(method):
            line = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            line.request(method, "/api/explore", headers={"X-StatsEye": "1"})
            told = json.loads(line.getresponse().read())
            line.close()
            return told

        told = explore("POST")
        until = monotonic() + 60
        while told["state"] == "starting" and monotonic() < until:
            sleep(0.2)
            told = explore("GET")
        assert told["state"] == "open"
        beside = int(told["address"].rsplit(":", 1)[1].strip("/"))
        socket.create_connection(("127.0.0.1", beside), 10).close()
        page.terminate()
        assert page.wait(7) == 0  # Eight seconds is when it would be ended by force.
        assert page.stdout.read() == "stopped\n"
        with pytest.raises(OSError):
            socket.create_connection(("127.0.0.1", beside), 5)
    finally:
        page.kill()
        page.wait()


def test_all_answers_are_plain_json(league):
    file, _ = league
    file.learn("who")
    file.learn("rest")
    for what, asked in (("sides", {}), ("coming", {}), ("game", {"home": "Ash", "away": "Elm"}),
                        ("season", {"points": "1-0-0"})):  # fmt: skip
        json.dumps(file.ask(what, asked), allow_nan=False)
