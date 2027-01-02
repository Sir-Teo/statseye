"""StatsEye inside a browser page: the same answers, and nothing leaves the browser."""

import base64
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
import zlib
from datetime import date, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

pytest.importorskip("numpy")

from statseye.gui import answer, samples, within
from statseye.gui.desk import Opened
from statseye.gui.read import read
from statseye.gui.work import WORK
from tools import build_app, build_site, leagues

BROWSER = pytest.mark.skipif(
    not os.getenv("STATSEYE_BROWSER"), reason="set STATSEYE_BROWSER to run Chrome"
)


class Page:
    """Both workers in one process. What is begun waits until :meth:`work` is called."""

    def __init__(self):
        self.waiting, self.ended = {}, []
        self.front = within.Front(self.waiting.__setitem__, self.ended.append)

    def work(self):
        while self.waiting:
            id = next(iter(self.waiting))
            within.labour(self.waiting.pop(id), partial(self.front.heard, id))

    def ask(self, method, path, raw=b"", **asked):
        status, text = self.front.answer(method, f"api/{path}", json.dumps(asked), raw)
        return status, json.loads(text)


class Now:
    """The work on a file, done at once in this process."""

    state = "done"

    def __init__(self, what, *given):
        self.value = WORK[what](*given, tell=lambda said: None)


def native(name, what, **asked):
    opened = Opened(read(samples.csv_of(name).encode(), f"{name}.csv"), run=Now)
    opened.learn({"game": "who", "season": "rest", "races": "race", "coming": "who"}.get(what, what))
    return json.loads(json.dumps(opened.ask(what, asked)))


def test_the_front_answers_as_the_server_does():
    page, raw = Page(), samples.csv_of("season").encode()
    status, told = page.ask("POST", "open", raw, name="my%20league.csv")
    assert status == 200 and told["found"]["name"] == "my league.csv"
    file, (home, away) = told["file"], told["names"][:2]
    page.work()
    assert page.ask("GET", "work", file=file)[1]["jobs"]["look"]["state"] == "done"

    asked = dict(file=file, home=home, away=away)
    assert page.ask("GET", "ask/game", **asked) == (202, {"needs": "who", "job": None})
    assert page.ask("POST", "learn", file=file, what="who", about=None) == (200, {"key": "who"})
    status, told = page.ask("GET", "ask/game", **asked)
    assert status == 202 and told["job"]["state"] == "running"
    page.work()
    assert page.ask("GET", "ask/game", **asked) == (200, native("season", "game", home=home, away=away))


def test_what_is_refused_is_told_in_the_same_words():
    page = Page()
    status, told = page.ask("POST", "open", b"when,red,blue,r,b\n2025-01-01,A,B,1,2\n", name="x.csv")
    assert status == 422 and told["held"]
    assert page.ask("GET", "file", file="gone")[0] == 422
    assert page.ask("GET", "nothing")[0] == 404
    # A league with nothing to come has no rest of the season. The worker says so, not the desk.
    file = page.ask("POST", "sample", name="league")[1]["file"]
    page.ask("POST", "learn", file=file, what="rest")
    page.work()
    job = page.ask("GET", "work", file=file)[1]["jobs"]["rest"]
    assert job["state"] == "refused" and job["said"].startswith("No game to come")


def test_work_that_was_stopped_is_called_off_and_can_begin_again():
    page = Page()
    file = page.ask("POST", "sample", name="season")[1]["file"]
    page.work()
    page.ask("POST", "learn", file=file, what="who")
    ((id, work),) = page.waiting.items()
    page.waiting.clear()
    assert page.ask("POST", "stop", file=file, job="who")[1]["jobs"]["who"]["state"] == "stopped"
    assert page.ended == [id]
    within.labour(work, partial(page.front.heard, id))  # Its last words came too late.
    assert page.ask("GET", "work", file=file)[1]["jobs"]["who"]["state"] == "stopped"
    page.ask("POST", "learn", file=file, what="who")
    page.work()
    assert page.ask("GET", "work", file=file)[1]["jobs"]["who"]["state"] == "done"


def test_the_program_is_whole_without_the_rest_of_the_package(tmp_path):
    packed = build_app.program()
    assert packed == build_app.program()
    with zipfile.ZipFile(io.BytesIO(packed)) as some:
        assert not [n for n in some.namelist() if "/engine/" in n or n.endswith((".pyc", ".so"))]
        some.extractall(tmp_path)
    code = (
        "import sys; sys.path[:0] = sys.argv[1:]\n"
        "import statseye; from statseye.gui import samples, within\n"
        "from statseye.gui.routes import start\n"
        "assert statseye.__file__.startswith(sys.argv[1])\n"
        "assert samples.practice()['fixtures']\n"
        "print(start()['version'])"
    )
    import numpy as np

    numpy = os.path.dirname(os.path.dirname(np.__file__))
    done = subprocess.run([sys.executable, "-I", "-S", "-c", code, str(tmp_path), numpy],
                          capture_output=True, text=True)  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == build_app.start()["version"]


def test_a_runtime_that_was_changed_is_refused(tmp_path):
    (tmp_path / next(iter(build_app.RUNTIME))).write_text("something else")
    with pytest.raises(SystemExit, match="not the file that was pinned"):
        build_app.runtime(tmp_path)


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class _Elsewhere(_Quiet):
    """Somebody else's server, which would take anything from anybody."""

    def do_GET(self):
        self.server.heard.append(self.path)
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()


def invented():
    rows = csv.DictReader(io.StringIO(samples.csv_of("season")))
    return [leagues.Game(f"g{n}", "", r["date"], int(r["season"][:4]), r["home"], r["away"], r["home_score"], r["away_score"])
            for n, r in enumerate(rows)]  # fmt: skip


def kept(folder):
    """A track record in which one game is over and the rest wait, with the year 2099 for its dates."""
    chances = [0.5, 0.3, 0.2]
    games = [dict(id=f"g{n}", start=f"2099-01-0{n + 1}T15:00:00Z", date=f"2099-01-0{n + 1}", home=f"Home {n}", away=f"Away {n}",
                  chances=chances, mean=0.3, spread=1.7, close=1.6, doubt=0.4, level=0.5) for n in range(4)]  # fmt: skip
    (folder / "locks").mkdir(parents=True)
    plain = dict(through="2026-12-14", sport="Soccer", plain=[0.4, 0.3, 0.3])
    held = {"locked": "2026-12-14T04:00:00Z", "leagues": {"pl": plain | {"games": games[:3]}, "nfl": plain | {"games": [
        games[3] | {"id": "n", "home": "Lions", "away": "Bears", "chances": [0.6, 0.001, 0.399]}]}}}  # fmt: skip
    (folder / "locks/one.json").write_text(json.dumps(held))
    (folder / "results.json").write_text(json.dumps({"pl": {"g0": dict(start=games[0]["start"], date=games[0]["date"], score=[2, 1], stages=[[1, 0]])}}))
    return folder


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """With invented scores in the place of the real leagues, so that nothing is fetched."""
    real = tmp_path_factory.mktemp("leagues")
    leagues.save(real, {name: (invented(), 0) for name in ("bl1", "pl", "nfl")}, date(2026, 12, 14))
    folder = tmp_path_factory.mktemp("site") / "site"
    build_site.build(folder, app=True, real=real, record=kept(tmp_path_factory.mktemp("track") / "track"))
    return folder


@pytest.fixture
def served(site):
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), h)
               for h in (partial(_Quiet, directory=str(site)), _Elsewhere)]  # fmt: skip
    servers[1].heard = []
    for server in servers:
        Thread(target=server.serve_forever, daemon=True).start()
    yield [f"http://127.0.0.1:{s.server_address[1]}/" for s in servers], servers[1].heard
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.fixture
def browser():
    from playwright.sync_api import sync_playwright

    chrome = shutil.which(os.environ["STATSEYE_BROWSER"])
    assert chrome, "STATSEYE_BROWSER must name a Chrome or Chromium executable"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome)
        yield browser
        browser.close()


ASK = """async ([path, asked]) => {
  const call = async (method, path, asked) => {
    const told = await window.STATSEYE_INSIDE(method, path, asked);
    if (told.status >= 400) throw new Error(told.text);
    return JSON.parse(told.text);
  };
  for (;;) {
    const told = await call("GET", `ask/${path}`, asked);
    if (!told.needs) return told;
    if (!told.job) await call("POST", "learn", { file: asked.file, what: told.needs });
    else if (told.job.state !== "running") throw new Error(JSON.stringify(told.job));
    await new Promise((go) => setTimeout(go, 100));
  }
}"""


def near(a, b, at=""):
    """The same but for the last digits, which the mathematics of another platform may round apart."""
    if isinstance(a, dict):
        assert a.keys() == b.keys(), at
        for k in a:
            near(a[k], b[k], f"{at}.{k}")
    elif isinstance(a, list):
        assert len(a) == len(b), at
        for n, (x, y) in enumerate(zip(a, b, strict=True)):
            near(x, y, f"{at}[{n}]")
    elif isinstance(a, float):
        assert a == pytest.approx(b, rel=1e-6, abs=1e-9), at
    else:
        assert a == b, at


@BROWSER
def test_the_browser_gives_the_numbers_of_the_installed_program(served, browser):
    (here, _), _ = served
    page = browser.new_page()
    page.goto(here + "app/index.html")
    for name, what, asked in (
        ("season", "game", dict(home="Amberley Vale", away="Juniper Hill")),
        ("season", "season", dict(points="3-1-0")),
        ("season", "history", {}),
        ("races", "races", {}),
    ):
        text = page.evaluate(
            "async (name) => (await window.STATSEYE_INSIDE('POST', 'sample', { name })).text", name
        )
        told = page.evaluate(ASK, [what, asked | {"file": json.loads(text)["file"]}])
        near(told, native(name, what, **asked), f"{name} {what}")


@BROWSER
def test_nothing_can_be_sent_elsewhere_from_the_page_or_its_workers(served, browser):
    (here, elsewhere), heard = served
    page, asked = browser.new_page(), []
    page.on("request", lambda request: asked.append(request.url))
    page.goto(here + "app/index.html#season")
    page.get_by_text("played out 10,000 times").wait_for()
    assert asked and all(url.startswith((here, "blob:", "data:")) for url in asked)
    send = f"fetch('{elsewhere}x').then(() => 'sent', () => 'blocked')"
    workers = page.workers
    assert len(workers) >= 2
    assert [w.evaluate(send) for w in workers] == ["blocked"] * len(workers)
    assert page.evaluate(send) == "blocked"
    assert heard == []


@BROWSER
@pytest.mark.parametrize("width", [320, 390])
def test_strengths_and_the_list_fit_a_phone(served, browser, width):
    (here, _), _ = served
    page = browser.new_page(viewport=dict(width=width, height=800))
    page.goto(here + "app/index.html?pl#pl")
    page.get_by_text("Home wins").first.wait_for()
    first = page.locator(".meet tbody button").first
    told = first.inner_text()
    assert first.bounding_box()["y"] < 800
    if page.get_by_role("button", name="Next").count() and page.get_by_role("button", name="Next").is_visible():
        page.get_by_role("button", name="Next").click()
        assert page.locator(".meet tbody button").first.inner_text() != told
        assert page.locator(".fixture-count").bounding_box()["y"] >= 0
    page.get_by_role("tab", name="Strengths").click()
    page.locator(".sides tbody tr").first.wait_for()
    assert page.evaluate("[...document.querySelectorAll('.sides')].every(t => t.parentElement.scrollWidth <= t.parentElement.clientWidth)")
    assert page.locator(".record").first.is_visible()
    page.get_by_role("tab", name="Rest of the season").click()
    page.locator(".heat.brief tbody tr").first.wait_for(timeout=20_000)
    assert page.evaluate("(t => t.scrollWidth <= t.clientWidth)(document.querySelector('.heat.brief').parentElement)")
    rows = page.locator(".heat.brief tbody tr").count()
    page.get_by_role("button", name="Every place").click()
    assert page.locator(".heat thead th.cell").count() == rows


@BROWSER
@pytest.mark.parametrize("width", [320, 1024])
def test_somebody_pastes_a_league_and_gets_a_forecast(served, browser, width):
    (here, _), _ = served
    page, errors = browser.new_page(viewport=dict(width=width, height=850)), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(here + "index.html")
    page.locator(".hero .button").click()
    page.get_by_text("Use a spreadsheet or CSV file").click()
    page.get_by_text("Or paste from a spreadsheet").click()
    cells = samples.practice()["fixtures"].replace(",", "\t")
    page.get_by_label("Copy the cells").fill(cells)
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.get_by_role("button", name="Use these results").click()
    page.get_by_role("heading", name="Pasted results").wait_for()
    page.get_by_text("middle 80 of 100").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    assert not errors


def test_what_was_learned_before_gives_the_answers_of_learning_it_now():
    page, raw = Page(), samples.csv_of("season").encode()
    file = page.ask("POST", "open", raw, name="x.csv")[1]["file"]
    page.work()
    assert page.ask("GET", "ask/coming", file=file)[0] == 202
    for name, learned in leagues.known({"bl1": raw.decode()}).items():
        what = name.removeprefix("bl1-").removesuffix(".bin")
        assert page.ask("POST", "known", learned, file=file, what=what) == (200, {})
    assert not page.waiting
    assert page.ask("GET", "ask/coming", file=file) == (200, native("season", "coming"))
    asked = page.ask("GET", "ask/season", file=file, points="3-1-0")
    assert asked == (200, native("season", "season", points="3-1-0"))


def test_real_leagues_are_read_in_the_form_of_the_page():
    head = "game_id,gameday,season,home_team,away_team,home_score,away_score,location\n"
    text = head + "a,2026-09-14,2026,KC,LA,20,17,Home\nb,2027-01-10,2026,GB,SF,,,Neutral\nc,2020-09-14,2020,KC,LA,1,2,Home\n"
    rows = leagues.nfl_games(text, 2024)
    assert rows[0][2:9] == ("2026-09-14", 2026, "Kansas City Chiefs", "Los Angeles Rams", "20", "17", 0)
    assert rows[1][6:9] == ("", "", 1) and len(rows) == 2 and len(set(leagues.TEAMS.values())) == 32
    was = leagues.nfl_games(head + "d,2012-09-14,2012,OAK,SD,1,2,Home\ne,2012-09-15,2012,STL,KC,1,2,Home\n", 2012)
    assert [g.home for g in was] == ["Las Vegas Raiders", "Los Angeles Rams"] and was[0].away == "Los Angeles Chargers"
    (told,) = leagues.told({"nfl": leagues.written(rows)})
    assert told["through"] == "2026-09-14" and told["learned"] == ["who", "rest", "cup"]


@BROWSER
def test_a_real_league_is_one_tap_away_and_needs_no_learning(served, browser):
    (here, _), _ = served
    page = browser.new_page()
    page.goto(here + "app/index.html")
    page.get_by_role("list", name="Soccer leagues").get_by_role("button", name="Premier League").click()
    page.get_by_role("tab", name="Games to come", selected=True).wait_for()
    page.get_by_text("Home wins").first.wait_for()
    jobs = page.evaluate("""async () => {
      const file = JSON.parse((await window.STATSEYE_INSIDE("POST", "sample", { name: "season" })).text).file;
      return JSON.parse((await window.STATSEYE_INSIDE("GET", "work", { file })).text).jobs;
    }""")
    assert "who" not in jobs  # A file that was not learned before is learned only when asked.
    page.get_by_role("tab", name="Rest of the season").click()
    page.get_by_text("played out 10,000 times").wait_for(timeout=10_000)
    assert page.evaluate("location.hash") == "#pl"
    page.reload()
    page.get_by_text("Home wins").first.wait_for()

    page.get_by_role("tab", name="Cup").click()
    page.get_by_text("After a level game comes half an hour more").wait_for(timeout=10_000)

    # These sides play more than 17 games, as the NFL's do once the play-offs are in, and there is no table then.
    page.goto(here + "app/index.html?nfl#nfl")
    page.get_by_text("Home wins").first.wait_for()
    assert page.get_by_role("tab", name="Two sides").count() == 1
    assert page.get_by_role("tab", name="Rest of the season").count() == 0


@BROWSER
@pytest.mark.parametrize("width", [320, 1024])
def test_a_league_is_typed_in_and_still_there_later(served, browser, width):
    (here, _), _ = served
    page, errors = browser.new_page(viewport=dict(width=width, height=850)), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(here + "app/index.html")
    page.get_by_role("button", name="Add scores").click()
    go, games = page.get_by_role("button", name="See forecasts"), page.locator(".typed li")

    def add(home, away, one="", two=""):
        for label, text in (("Home side", home), ("Away side", away), ("Home score", one), ("Away score", two)):
            page.get_by_label(label).fill(text)
        page.keyboard.press("Enter")

    add("Sam", "sam ", "1", "0")
    page.get_by_text("cannot play itself").first.wait_for()
    add("Sam", "Alex", "1")
    page.get_by_text("Enter both scores").first.wait_for()
    add("Sam", 'Alex "Al", Jr', "3", "1")
    assert go.is_disabled()
    add("Sam", "ALEX \"al\", jr", "2", "2")  # The same two on the same day, typed differently.
    assert go.is_enabled()
    add("sam", "Jo")
    assert games.count() == 3
    assert games.first.locator("b").all_inner_texts() == ["Sam", "Jo"]
    assert "to come" in games.first.inner_text()
    assert page.evaluate("document.documentElement.scrollWidth") <= width

    page.reload()
    assert games.count() == 3
    page.get_by_label("Name", exact=True).fill("Friday chess")
    go.click()
    page.get_by_role("heading", name="Friday chess").wait_for()
    page.get_by_text("Home wins").first.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    # It is one season, whatever the year, and a draw counts where there was one.
    page.evaluate("""() => { const l = JSON.parse(localStorage.getItem("statseye-league"));
      l.games.slice(0, 2).forEach((g) => { g.date = "2020-12-31"; }); localStorage.setItem("statseye-league", JSON.stringify(l)); }""")
    page.reload()
    go.click()
    page.get_by_role("tab", name="Rest of the season").click()
    page.get_by_text("This season: 1 game to come").wait_for()
    assert page.get_by_label("Points").input_value() == "3-1-0"
    assert sorted(page.locator("tbody th, tbody td:first-child").all_inner_texts()[:3]) == ['Alex "Al", Jr', "Jo", "Sam"]
    page.get_by_role("button", name="Add or change scores").click()
    for score in games.first.locator("input").all():
        score.fill("1")
    assert "to come" not in games.first.inner_text()
    page.goto(here + "app/index.html")
    page.get_by_role("button", name="Open Friday chess").click()
    page.get_by_role("button", name="Start over").click()
    page.get_by_role("button", name="Press again").click()
    assert games.count() == 0 and go.is_disabled()
    assert not errors


@BROWSER
@pytest.mark.parametrize("width", [320, 1024])
def test_a_league_is_shared_by_a_link(served, browser, width):
    (here, _), _ = served
    size, home = dict(width=width, height=850), here + "app/index.html"
    context = browser.new_context(viewport=size, permissions=["clipboard-read", "clipboard-write"])
    page = context.new_page()
    games = [dict(date=f"2026-01-0{i + 1}", home=a, away=b, one=x, two=y) for i, (a, b, x, y) in
             enumerate([("Zo\u00eb <b>", "Jo, Jr", "3", "1"), ("Jo, Jr", "Al", "0", "2"), ("Al", "Zo\u00eb <b>", "", "")])]  # fmt: skip
    games[2]["date"] = "2099-01-01"
    page.goto(home)
    page.evaluate("(l) => localStorage.setItem('statseye-league', JSON.stringify(l))", dict(name="Friday", games=games))
    page.goto(home + "?a#mine")
    page.get_by_label("Every game has a winner").check()
    page.get_by_role("button", name="Share a link").click()
    page.get_by_text("Link copied").wait_for()
    link = page.evaluate("navigator.clipboard.readText()").replace("?a", "")
    assert link.startswith(home + "#league=") and len(link) < len(home) + 250

    # Somebody else has a league already, which stays theirs until they say otherwise.
    other, errors = browser.new_page(viewport=size), []
    other.on("pageerror", lambda error: errors.append(str(error)))
    other.goto(home)
    own = dict(name="Mine", games=games[:1])
    other.evaluate("(l) => localStorage.setItem('statseye-league', JSON.stringify(l))", own)
    other.goto(link)
    other.get_by_role("heading", name="Friday").wait_for()
    other.get_by_text("Home wins").first.wait_for()
    assert other.evaluate("document.documentElement.scrollWidth") <= width
    assert other.evaluate("JSON.parse(localStorage.getItem('statseye-league'))") == own
    other.get_by_role("button", name="Keep a copy").click()
    other.get_by_role("button", name="This replaces Mine").click()
    other.get_by_role("button", name="See forecasts").wait_for()
    kept = other.evaluate("JSON.parse(localStorage.getItem('statseye-league'))")
    assert kept == dict(name="Friday", decided=True, games=games)
    assert other.get_by_label("Every game has a winner").is_checked()

    for bad in (link[:-9], home + "#league=!", home + "#league="):
        other.goto("about:blank")
        other.goto(bad)
        other.get_by_text("This link is broken").first.wait_for()
    assert not errors


@BROWSER
@pytest.mark.parametrize("width", [320, 1280])
def test_the_record_is_shown_and_somebody_plays_against_it(served, browser, width):
    (here, _), _ = served
    context = browser.new_context(viewport=dict(width=width, height=900))
    page, errors = context.new_page(), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    fits = lambda: page.evaluate("document.documentElement.scrollWidth") <= width  # noqa: E731
    page.goto(here + "app/index.html")
    page.get_by_role("button", name="Track record").click()
    page.get_by_text("1 of 1").wait_for()
    page.get_by_text("Home 0 2 : 1 Away 0").wait_for()
    page.get_by_text("This is too few games").wait_for()
    page.get_by_text("3 games to come").wait_for()
    assert page.evaluate("location.hash") == "#record" and fits()

    page.get_by_role("button", name="All leagues").click()
    page.get_by_role("button", name="You against StatsEye").click()
    game = page.get_by_role("group", name="Home 1 against Away 1")
    game.wait_for()
    assert page.get_by_text("StatsEye: Home 1").count() == 0  # Not before somebody has chosen.
    assert page.get_by_role("group", name="Lions against Bears").get_by_role("button").count() == 2
    game.get_by_role("button", name="Draw").click()
    page.get_by_text("StatsEye: Home 1 50%, draw 30%, Away 1 20%").wait_for()
    page.get_by_text("1 pick waits for a result").wait_for()
    page.reload()
    page.get_by_role("group", name="Home 1 against Away 1").get_by_role("button", name="Draw", pressed=True).wait_for()
    page.get_by_role("group", name="Home 1 against Away 1").get_by_role("button", name="Draw").click()
    page.get_by_text("Nothing is picked yet").wait_for()
    assert fits()

    # Picks of a friend and of one's own, on the game that is over.
    page.evaluate("""localStorage.setItem("statseye-picks", JSON.stringify({ name: "Ann", picks: { "pl|g0": 2, "pl|g1": 0, "x": 7 } }))""")
    told = json.dumps([1, "<b>Bo</b>", [["pl|g0", 0], ["pl|g2", 1]]]).encode()
    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    link = base64.urlsafe_b64encode(packer.compress(told) + packer.flush()).decode().rstrip("=")
    page.goto("about:blank")
    page.goto(here + "app/index.html#picks=" + link)
    page.locator(".versus").wait_for()
    assert page.locator(".versus > div").all_inner_texts() == ["You\n0\nof 1 right", "<b>Bo</b>\n1\nof 1 right", "StatsEye\n1\nof 1 right"]
    assert page.locator(".pickable li").count() == 1  # What the friend picked comes first.
    for broken in ("abc", link[:-6]):
        page.goto("about:blank")
        page.goto(here + "app/index.html#picks=" + broken)
        page.get_by_text("This link is broken").wait_for()
    assert not errors


@pytest.mark.parametrize("width", [320, 390, 1280])
def test_the_first_page_tells_all_leagues_and_all_forecasts(served, site, browser, width):
    (here, _), _ = served
    told = json.loads((site / "app/leagues/forecasts.json").read_text("utf-8"))["leagues"]
    assert [x["id"] for x in told] == ["bl1", "pl", "nfl"]
    for league in told:
        rows = list(csv.DictReader(io.StringIO((site / f"app/leagues/{league['id']}.csv").read_text("utf-8"))))
        held = answer.who(rows).coming()["games"]
        assert sorted((g["date"], g["home"], g["away"]) for g in held) == sorted((g[0][:10], g[1], g[2]) for g in league["games"])
        assert sorted(g["win"] for g in held) == pytest.approx(sorted(g[3] for g in league["games"]), abs=1e-4)
    games, season = told[0]["games"], told[0]["season"]
    assert sum(t[3] for t in season) == pytest.approx(1, abs=0.01)
    page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.set_fixed_time(f"{games[0][0][:10]}T00:00:00Z")
    page.goto(here)
    cards = page.locator("#board-list section.league")
    cards.first.wait_for()
    assert cards.count() == 3 and "Bundesliga" in cards.first.inner_text() and "Finishes first" in cards.first.inner_text()
    rows = cards.first.locator(".coming tbody tr:not(.day)")
    stake = told[0]["stakes"][0]
    assert all(x in cards.first.locator(".stake").inner_text() for x in (stake[1], stake[2], f"Chance of {stake[3]} to finish first", "with a defeat"))
    assert rows.count() == 5 and games[0][1] in rows.first.inner_text()
    fits = "document.documentElement.scrollWidth <= innerWidth"
    assert page.evaluate(fits)
    ended = page.locator("#played").inner_text()
    assert page.locator("#played li").count() == 1 and "Home 0" in ended and "Home 0 win was given 50%" in ended
    assert "came in 1 of 1 game." in ended
    soon = page.locator("#soon li")
    assert soon.count() == 3 and games[0][1] in page.locator("#soon").inner_text()
    cards.first.get_by_role("button", name=f"All {len(games)} games").click()
    assert rows.count() == len(games)
    cards.first.get_by_role("button", name="Whole table").click()
    assert cards.first.locator(".standings tbody tr").count() == len(season)
    assert page.evaluate(fits)
    assert page.evaluate("(t => t.offsetWidth <= t.parentElement.clientWidth)(document.querySelector('.standings'))")

    page.get_by_role("button", name="American football").click()
    assert cards.count() == 1 and "NFL" in cards.first.inner_text()
    page.get_by_role("button", name="By day").click()
    assert page.locator(".date").count() and page.evaluate(fits)
    page.get_by_role("button", name="By league").click()
    page.get_by_label("Find a team").fill("no such team")
    page.get_by_text("No game to come has such a name.").wait_for()
    page.get_by_label("Find a team").fill(games[0][1])
    assert rows.count() and all(games[0][1] in x for x in rows.all_inner_texts())
    page.get_by_role("link", name="Explore NFL").click()
    page.get_by_role("tab", name="Games to come").wait_for()
    assert page.locator("h1").inner_text() == "NFL" and not errors

    page.get_by_role("button", name="All leagues").click()
    page.locator(".soon li").first.wait_for()
    assert page.locator(".soon li").count() == 3
    page.locator(".soon").get_by_role("button", name="Lions").click()
    page.get_by_role("tab", name="Games to come").wait_for()
    assert page.locator("h1").inner_text() == "NFL"


def test_a_shared_link_shows_what_the_site_is(tmp_path):
    site = tmp_path / "site"
    build_site.build(site, "https://example.com/statseye/", app=True)
    for name in ("index.html", "app/index.html"):
        text = (site / name).read_text("utf-8")
        assert text.count("<title>") == text.count('property="og:title"') == text.count('name="description"') == 1
        assert "Who wins next?</title>" in text and "CSV" not in text.split("</head>")[0]
        assert 'property="og:image" content="https://example.com/statseye/preview.png"' in text
    assert build_site.faults(site, "https://example.com/statseye/", private=[]) == []
    (site / "preview.png").unlink()
    wrong = build_site.faults(site, "https://example.com/statseye/", private=[])
    assert [x.split(":")[0] for x in wrong if "preview.png" in x] == ["app/index.html", "index.html"]


@BROWSER
@pytest.mark.parametrize("width", [320, 1280])
def test_a_title_race_is_read_off_by_mouse_and_by_keys(served, site, browser, width):
    (here, _), _ = served
    league = json.loads((site / "app/leagues/forecasts.json").read_text("utf-8"))["leagues"][0]
    days, sides = league["way"]["days"], league["way"]["sides"]
    page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(here)
    card = page.locator("#league-bl1")
    slide, said = card.get_by_role("slider", name="Day of the title race, Bundesliga"), card.locator(".went output")
    slide.wait_for()
    assert said.inner_text().startswith("Now") and card.locator(".went path.side").count() == len(sides) == 3
    slide.focus()
    page.keyboard.press("Home")
    told = slide.get_attribute("aria-valuetext")
    assert told.startswith(f"{date.fromisoformat(days[0]):%-d %b}: ") and all(name in told for name, *_ in sides)
    box = card.locator(".went svg").bounding_box()
    page.mouse.move(box["x"] + box["width"] - 2, box["y"] + 20)
    assert said.inner_text().startswith("Now")
    page.mouse.move(box["x"] + 2, box["y"] + 20)
    assert not said.inner_text().startswith("Now")
    page.mouse.move(1, 1)
    assert said.inner_text().startswith("Now")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not errors
    page.get_by_role("link", name="title chances came true about as often as told").click()
    page.get_by_role("region", name="Title chances told and how often they happened").wait_for()  # Folded up, but not for this link.
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@BROWSER
@pytest.mark.parametrize("width", [320, 1280])
def test_who_makes_the_play_offs_is_told(served, site, browser, width):
    (here, _), _ = served
    told = json.loads((site / "app/leagues/forecasts.json").read_text("utf-8"))
    league = told["leagues"][0]
    names = [t[0] for t in league["season"]]
    some = [[names[0], "AFC", "12-3", 1, 1, 0.9, 0.4], [names[1], "NFC", "9-5-1", 0.42, 0.1, 0, 0.05]]
    told["leagues"] = [league | {"playoffs": some, "goal": {"race": "Wins the Super Bowl", "stake": "to make the play-offs", "went": "win the Super Bowl"}}]
    page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/forecasts.json*", lambda route: route.fulfill(json=told))
    page.goto(here)
    card = page.locator("#league-bl1")
    card.get_by_role("heading", name="Makes the play-offs").wait_for()
    assert "Finishes first" not in card.inner_text() and f"In, or as good as: {names[0]}." in card.inner_text()
    (row,) = card.locator(".open li").all_inner_texts()
    assert names[1] in row and "42%" in row
    card.get_by_role("button", name="Whole table").click()
    assert "100%" in card.get_by_role("table", name="Bundesliga, AFC").inner_text() and "42%" in card.get_by_role("table", name="Bundesliga, NFC").inner_text()
    page.get_by_label("Find a team").fill(names[1].lower())
    said = page.locator(f'.club[aria-label="{names[1]}"]').inner_text()
    assert all(x in said for x in ("Record", "9-5-1", "Play-offs", "42%", "Super Bowl", "5%"))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth") and not errors


@BROWSER
@pytest.mark.parametrize("width", [320, 1280])
def test_a_team_is_told_in_one_card_and_followed(served, site, browser, width):
    (here, _), _ = served
    league = json.loads((site / "app/leagues/forecasts.json").read_text("utf-8"))["leagues"][0]
    name, now, end, *_ = league["season"][0]
    page, errors = browser.new_page(viewport={"width": width, "height": 900}), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.set_fixed_time(f"{league['games'][0][0][:10]}T00:00:00Z")
    page.goto(here)
    page.locator("#board-list section.league").first.wait_for()
    assert page.locator("#mine").is_hidden() and not page.locator(".club").count()
    page.get_by_label("Find a team").fill(name.lower())
    card = page.locator(f'#board-teams .club[aria-label="{name}"]')
    card.wait_for()
    said = card.inner_text()
    assert "Bundesliga" in said and f"{end:.1f}" in said and "to win" in said
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    card.get_by_role("button", name="Follow").click()
    assert not card.count() and page.locator("#mine h3").inner_text() == name
    page.reload()
    page.locator("#mine .club").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("#mine").get_by_role("button", name="Following").click()
    assert page.locator("#mine").is_hidden() and page.evaluate("localStorage.length") == 0
    page.locator("#board-seek").fill("no such")
    assert not page.locator(".club").count() and not errors


@BROWSER
def test_a_game_on_the_first_page_opens_in_the_program(served, site, browser):
    (here, _), _ = served
    game = json.loads((site / "app/leagues/forecasts.json").read_text("utf-8"))["leagues"][0]["games"][2]
    page, errors = browser.new_page(), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.clock.set_fixed_time(f"{game[0][:10]}T00:00:00Z")
    page.goto(here)
    page.locator(".coming a").filter(has_text=game[1]).filter(has_text=game[2]).first.click()
    page.locator("#tab-game[aria-selected=true]").wait_for()
    page.locator(".view").get_by_text(game[1]).first.wait_for()
    assert game[2] in page.locator(".view").inner_text() and "#bl1/" in page.url
    page.reload()
    page.locator("#tab-game[aria-selected=true]").wait_for()
    late = date.fromisoformat(game[0][:10]) + timedelta(days=1)  # As where it begins after midnight.
    page.goto(here + f"app/index.html?late#bl1/{late}/{game[1]}/{game[2]}")
    page.locator("#tab-game[aria-selected=true]").wait_for()
    page.goto(here + "app/index.html#bl1/2001-01-01/No/Such")  # It opens the league alone.
    page.locator("#tab-coming[aria-selected=true]").wait_for()
    page.locator(".matchup").first.wait_for()
    assert not errors


@BROWSER
def test_a_side_that_left_a_real_league_is_found_by_name_only(served, site, browser):
    (here, _), _ = served
    head, rows = (site / "app/leagues/bl1.csv").read_text("utf-8").split("\n", 1)
    some = list(csv.DictReader(io.StringIO(head + "\n" + rows)))
    old = "".join(f"2022-10-0{n + 1},2022,Oldtown,{some[n]['home']},2,1,0\n" for n in range(6))
    page, errors = browser.new_page(), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/leagues/bl1.csv", lambda route: route.fulfill(body=f"{head}\n{old}{rows}"))
    page.route("**/leagues/bl1-*.bin", lambda route: route.fulfill(status=404))
    page.goto(here + "app/index.html#bl1")
    page.get_by_role("tab", name="Strengths").click()
    page.get_by_text("1 side that left the league is not listed").wait_for()
    sides = page.locator(".sides tbody tr")
    assert sides.count() and "Oldtown" not in page.locator(".sides").inner_text()
    page.get_by_label("Find a name").fill("oldt")
    page.locator(".sides").get_by_text("Oldtown").first.wait_for()
    assert sides.count() == 1 and sides.first.inner_text().startswith("\u2013") and not errors


@BROWSER
@pytest.mark.parametrize("width", [320, 1280])
def test_live_what_if_and_cup(served, browser, width):
    (here, _), _ = served
    page, errors = browser.new_page(viewport=dict(width=width, height=900)), []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(here + "app/index.html#bl1")

    def until(held):
        """The page lets nobody evaluate a text, so it is asked from here."""
        for _ in range(200):
            if held():
                return
            page.wait_for_timeout(50)
        raise AssertionError("It did not come so")

    fits = lambda: page.evaluate("document.documentElement.scrollWidth") <= width  # noqa: E731
    page.get_by_role("tab", name="Two sides").click()
    live = page.locator(".live")
    first = live.locator(".three b").first
    first.wait_for()
    chance = lambda: int("".join(c for c in first.inner_text() if c.isdigit()))  # noqa: E731
    level = chance()
    live.get_by_role("button", name="one more").first.click()
    until(lambda: chance() > level)
    live.get_by_role("slider").fill("100")
    assert first.inner_text() == "100%" and fits()
    live.get_by_label("score now").first.fill("")
    live.get_by_role("slider").fill("0")
    until(lambda: chance() < 100)

    page.get_by_role("tab", name="Rest of the season").click()
    page.get_by_text("What if?").click()
    page.locator(".picks-of button").first.click()
    page.get_by_text("If 1 result goes your way").wait_for()
    assert page.locator(".movers li").count() >= 2 and fits()
    page.get_by_role("tab", name="Strengths").click()
    page.get_by_role("tab", name="Rest of the season").click()
    page.get_by_text("If 1 result goes your way").wait_for()  # It is kept.
    page.get_by_role("button", name="Clear all").click()
    page.get_by_text("Nothing chosen yet").wait_for()
    page.locator(".movers").wait_for(state="detached")

    page.get_by_role("tab", name="Cup").click()
    page.locator(".ties").wait_for()
    page.get_by_label("How many sides").select_option("4")
    until(lambda: page.locator(".ties select").count() == 4)
    place = page.locator(".ties select").first
    was, other = place.input_value(), page.locator(".ties select").nth(1).input_value()
    place.select_option(other)
    until(lambda: page.locator(".ties select").nth(1).input_value() == was)
    assert fits()

    page.get_by_role("button", name="light colours").click()
    page.reload()
    page.get_by_role("button", name="dark colours").wait_for()
    assert page.evaluate("document.documentElement.dataset.theme") == "light"
    assert not errors


@BROWSER
def test_work_in_the_browser_can_be_stopped_and_begun_again(served, browser):
    (here, _), _ = served
    page = browser.new_page()
    page.goto(here + "app/index.html#league")
    page.get_by_text("middle 80 of 100").first.wait_for()
    page.get_by_role("tab", name="Check forecasts").or_(
        page.get_by_role("button", name="Check forecasts")).first.click()  # fmt: skip
    page.get_by_role("button", name="Run check").click()
    page.get_by_role("button", name="Stop", exact=True).click()
    page.get_by_role("button", name="Start again").click()
    page.get_by_role("button", name="Stop", exact=True).wait_for()
    page.get_by_role("button", name="Stop", exact=True).wait_for(state="detached")
    assert not page.get_by_role("button", name="Start again").count()
    assert "%" in page.locator("main").inner_text()


@BROWSER
def test_a_practice_round_is_scored_in_the_browser(served, browser):
    (here, _), _ = served
    page = browser.new_page()
    page.goto(here + "app/index.html#practice")
    page.get_by_role("button", name="Reveal practice results").click()
    page.get_by_role("heading", name="Practice results").wait_for()
    assert page.locator(".round-report dd").all_inner_texts() == ["3", "0", "0"]


@BROWSER
def test_the_site_with_the_app_has_no_faults(site):
    assert build_site.faults(site) == []
    worker = site / "app/runtime/pyodide.mjs"
    before = worker.read_bytes()
    worker.write_bytes(before + b"\n")
    try:
        assert build_site.faults(site) == [
            "app/runtime/pyodide.mjs is not the file that was pinned"
        ]
    finally:
        worker.write_bytes(before)
