"""Put the project site together in a folder that any web server can show.

    python -m tools.build_site --into FOLDER
    python -m tools.build_site --into FOLDER --address https://example.org/statseye/

It copies ``site/``, records the demo into ``FOLDER/demo`` (see :mod:`tools.record_demo`) and writes
``FOLDER/invented.js``, the answers that the first page draws. No number is written by hand there:
the recording supplies the original games and season, and :mod:`tools.season_story` replays
one result three ways. Building needs NumPy.

Then it looks the whole folder over, and ends with an error where a link leads nowhere, where a page
would load something from another address, where the demo lacks an answer, or where something is in
it that the public should not see: see :func:`faults`. The same version of StatsEye and numpy always
write the same bytes.

``--app`` adds ``FOLDER/app``, the program itself as a page that reads anybody's own file in their
browser, and has the first page lead to it: see :mod:`tools.build_app`. It holds the source of
StatsEye, so it belongs on the site only where that is public.

``--source`` is where the public source is. Without it the page says that a copy is needed.
``--address`` is where the site will stand. Services that show a preview of a link only take a
picture with its whole address, so it is put before the picture's name. Without it the name stays as
it is, and nothing else changes. ``FOLDER`` has to be new or empty.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from statseye.gui.desk import key_of
from statseye.gui.samples import SAMPLES
from statseye.gui.server import page_files
from tools import build_app, leagues, record_demo, round_story, season_story, track

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
SERVED = "/statseye/"
FIRST = "Cindervale", "Fennick"
"""The two sides of the game that the first page opens with."""
BACK = """<footer class="mast" style="border:0;padding-bottom:40px">
<a href="../index.html">About StatsEye</a>
<a href="../index.html#what-if">Change a result</a>
</footer>"""
"""The way back from the demo, which the program's own page does not need."""
HEAD = """<title>StatsEye · Who wins next?</title>
<meta name="description" content="Free forecasts for every game to come and every title race in soccer, American football and ice hockey. Nothing to install.">
<meta property="og:type" content="website">
<meta property="og:site_name" content="StatsEye">
<meta property="og:title" content="Who wins next?">
<meta property="og:description" content="Every game to come and every title race in many leagues, forecast on one page. Free, with nothing to install.">
<meta property="og:image" content="preview.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Who wins next? Forecasts for every game to come and every title race.">
<meta name="twitter:card" content="summary_large_image">"""
"""What a shared link and a search tell of the site with the app. A link to one game tells the same: what stands after its # is not sent."""
APP = """<section class="hero" aria-labelledby="hero-title">
<div>
<h1 id="hero-title">Who wins next?</h1>
<p>Every league, every game to come and every title race, forecast on one page.</p>
<p class="ways"><a class="button" href="app/index.html">Open StatsEye</a> <a href="app/index.html#picks">Play against it</a> <a href="app/index.html#record">See its track record</a></p>
</div>
<section id="soon" aria-labelledby="soon-title" hidden></section>
</section>
<section id="played" aria-labelledby="played-title" hidden>
<h2 id="played-title">Latest results</h2>
<p id="played-said"></p>
<ol></ol>
<a href="app/index.html#record">All results</a>
</section>
<section id="mine" aria-label="Your team" hidden></section>
<section id="forecasts" aria-labelledby="forecasts-title" hidden>
<h2 id="forecasts-title">All forecasts</h2>
<p id="board-made"></p>
<div class="controls">
<div class="chips" id="board-sports" role="group" aria-label="Sport"></div>
<div class="chips" id="board-ways" role="group" aria-label="Order"></div>
<input type="search" id="board-seek" placeholder="Find a team" aria-label="Find a team" autocomplete="off">
</div>
<nav id="board-jump" aria-label="Leagues"></nav>
<p id="board-said" role="status"></p>
<div id="board-teams"></div>
<div id="board-list"></div>
<p class="fine">Each percentage is the chance of that result. In soccer and ice hockey it is for regular time. Title races are played out 10,000 times from the latest results. In 50 past soccer seasons, <a href="evidence.html#seasons-held">title chances came true about as often as told</a>.</p>
</section>
"""
"""The way from the first page to the program in the browser, and the place of all forecasts."""
EXPLORER = """<h1>Forecast explorer</h1>
<p>See how past results shape the chances of winning.</p>"""
BELOW = """<h2>See how it works</h2>
<p>Five small examples with invented teams.</p>"""
"""What heads the examples, alone and under the real games."""
OPEN = (
    ('<a href="demo/index.html" class="action"><span>Open </span>demo', '<a href="app/index.html" class="action">Open<span> StatsEye</span>'),
    ("<span>StatsEye · Runs locally</span>", "<span>StatsEye · Runs in your browser</span>"),
    ("<span>Fictional examples · No tracking</span>", "<span>No account · No tracking</span>"),
)  # fmt: skip
LAST = '<script src="site.js"></script>'
NO_INSTALL = (
    '<p>You can <a href="app/index.html">use StatsEye in your browser</a> with nothing to install. '
    "The installed version also has the season explorer and works offline.</p>"
)
KINDS = {".html", ".css", ".js", ".svg", ".png", ".csv", ".json"}
NAMESPACES = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"

# Words of real basketball that no invented league has.
REAL = (
    "Celtics Lakers Knicks Mavericks Grizzlies Timberwolves Pelicans Cavaliers Pistons Pacers "
    "Raptors 76ers Clippers Hornets Bucks Hawks Blazers Nuggets Spurs Warriors Wizards LeBron "
    "Curry Doncic Jokic Antetokounmpo Durant Tatum"
).split()


def told(recording: dict) -> dict:
    """What the first page draws: every game of the league, the season and one race."""
    files = recording["files"]
    league, season, races = (files[name]["answers"] for name in ("league", "season", "races"))
    wanted = (
        "home",
        "away",
        "win",
        "lose",
        "low",
        "high",
        "edge",
        "whole",
        "margin",
        "dots",
        "text",
    )
    games = {
        f"{a['home']} {a['away']}": {k: a[k] for k in wanted}
        for key, a in league.items()
        if key.startswith("game?") and not a["neutral"]
    }
    return dict(
        first=FIRST,
        sides=files["league"]["file"]["names"],
        notes=[n.removesuffix(".") for n in files["league"]["work"]["notes"]["who"]],
        games=games,
        season=[
            {k: s[k] for k in ("name", "mean", "places")}
            for s in season["season?points=3-1-0"]["teams"]
        ],
        race=[
            {k: r[k] for k in ("name", "dots", "win", "three", "out")}
            for r in races["races"]["races"][0]["field"][:6]
        ],
    )


class _Page(HTMLParser):
    """The addresses that a page names, and the places in it that can be named."""

    def __init__(self, text: str):
        super().__init__()
        self.links, self.places = [], set()
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.places.add(attrs.get("id"))
        self.links += [attrs[k] for k in ("href", "src", "poster", "action") if attrs.get(k)]
        self.links += [part.split()[0] for part in (attrs.get("srcset") or "").split(",") if part]
        if attrs.get("property") == "og:image":
            self.links.append(attrs["content"])


# What the first page says of the source where nobody told where it is, and the first command.
COPY = "Start from a copy of the source."
STEP = '<code>python -m pip install ".[fit]"'
STABLE = "0.2.0"  # Update only after the stable bundle is published.


def _download(source: str) -> str:
    return f"{source}/releases/download/v{STABLE}/StatsEye-{STABLE}.zip"


def _private() -> list[str]:
    """What tells of the owner or of this computer, as far as git and the system know it."""
    found = [str(ROOT), str(Path.home())]
    for ask in (["config", "user.email"], ["config", "user.name"], ["remote", "get-url", "origin"]):
        try:
            said = subprocess.run(["git", *ask], cwd=ROOT, capture_output=True, text=True).stdout
        except OSError:
            continue
        found.append(said.strip())
    owner = re.search(r"[/:]([^/:]+)/[^/]+$", found[-1])
    return [x for x in (*found, owner and owner[1]) if x and len(x) > 4]


def _missing_rivals(answers: dict, name: str, label: str) -> list[str]:
    """Every choice of first entrant needs a row in the original field order."""
    missing = []
    forecast = answers.get(key_of("races", {"about": label}), {})
    for n, event in enumerate(forecast.get("races", [])):
        count = len(event["field"])
        for first in range(count):
            key = key_of("rivals", dict(about=label, n=str(n), first=str(first)))
            answer = answers.get(key, {})
            row = answer.get("rivals", [])
            if (answer.get("first") != first or len(row) != count or
                    any((p is None) != (first == j) for j, p in enumerate(row))):
                missing.append(f"the demo has no complete comparison for {name} {key}")
    return missing


def _app_faults(app: Path, words: list[str]) -> list[str]:
    """What is wrong with the program in the browser, beyond what every page is looked over for."""
    out = [
        f"app/runtime/{name} is not the file that was pinned"
        for name, pinned in build_app.RUNTIME.items()
        if not (kept := app / "runtime" / name).is_file()
        or hashlib.sha256(kept.read_bytes()).hexdigest() != pinned
    ]
    if build_app.POLICY not in (app / "index.html").read_text("utf-8"):
        out.append("app/index.html lacks the policy that keeps files in the browser")
    for packed in app.glob(build_app.PROGRAM.format("*")):
        with zipfile.ZipFile(packed) as some:
            for name in some.namelist():
                text = some.read(name).decode("utf-8", "replace").lower()
                out += [f"app/{packed.name}: {name} has {w!r} in it" for w in words if w.lower() in text]
    return out


def _bundled(name: str) -> bool:
    """Whether this is a file that :func:`_app_faults` looks over, and not a page of ours."""
    path = Path(name)
    learned = {f"{name}-{what}.bin" for name in leagues.LEAGUES for what in leagues.LEARNED}
    return (
        path.parent.as_posix() == "app/runtime" and path.name in build_app.RUNTIME
        or path.parent.as_posix() == "app/leagues" and path.name in learned
        or path.parent.as_posix() == "app" and path.match(build_app.PROGRAM.format("*"))
    )


def faults(
    folder: Path, address: str = "", private: list[str] | None = None, source: str = ""
) -> list[str]:
    """What is wrong with a site that was built, in sentences. None if nothing is.

    ``private`` are words that must not be in it, by default those that git and the system know.
    ``source`` permits links to the repository and its published bundle on the first page."""
    folder, out = Path(folder).resolve(), []
    files = {p.relative_to(folder).as_posix(): p for p in sorted(folder.rglob("*")) if p.is_file()}
    pages = {name: _Page(p.read_text("utf-8")) for name, p in files.items() if p.suffix == ".html"}

    for name, page in pages.items():
        for link in page.links:
            if link.startswith("data:") or (
                source and name == "index.html" and link in {source, _download(source)}
            ):
                continue
            here = link.removeprefix(address) if address else link
            if name == "404.html" and here.startswith(SERVED):
                here = here.removeprefix(SERVED) or "index.html"
            elif name == "404.html" or here.startswith("/"):
                out.append(f"{name}: {link} would lead nowhere below another address")
                continue
            parts = urlsplit(here)
            if parts.scheme or parts.netloc:
                out.append(f"{name}: {link} leads to another address")
                continue
            start = folder if here != link else (folder / name).parent  # A whole address begins at the top.
            to = start / unquote(parts.path) if parts.path else folder / name
            to = to / "index.html" if to.is_dir() else to
            goal = to.resolve().relative_to(folder).as_posix() if to.is_file() else None
            if goal not in files:
                out.append(f"{name}: {link} is not there")
            elif parts.fragment and parts.fragment not in pages[goal].places:
                if not (goal == "demo/index.html" and parts.fragment in SAMPLES) and not (
                    goal == "app/index.html" and parts.fragment in ("picks", "record")
                ):
                    out.append(f"{name}: {link} names no place in that page")

    words = _private() if private is None else private
    if any(name.startswith("app/") for name in files):
        out += _app_faults(folder / "app", words)
    for name, path in files.items():
        if _bundled(name):
            continue
        if path.suffix not in KINDS:
            out.append(f"{name}: a file of this kind does not belong on the site")
        text = path.read_bytes().decode("utf-8", "replace")
        text = text.replace(address, "") if address else text
        if source and name == "index.html":
            for link in (source, _download(source)):
                text = text.replace(f'<a href="{link}">', "")
            text = text.replace(f"git clone {source}\n", "")
        out += [f"{name}: has {word!r} in it" for word in words if word.lower() in text.lower()]
        if path.suffix == ".png":
            continue
        for space in NAMESPACES:
            text = text.replace(space, "")
        for what, pattern in {
            "an address elsewhere": r"(?:https?:|(?<=[\"'(=]))//[\w-]+\.[\w.-]+",
            "an e-mail address": r"[\w.+-]+@[\w-]+\.\w{2,}",
            "a local path": r"(?:/home/|/Users/|/root/|/tmp/|\b[A-Z]:\\\\?Users)[^\s\"']*",
            "a folder of data": r"\.(?:data|archives)/",
            "source code": r"(?m)^\s*(?:from statseye|import statseye|import numpy)\b.*",
            "a real name": rf"\b(?:{'|'.join(REAL)})\b",
        }.items():
            if what == "source code" and name == "app/worker.js":
                continue  # It begins the program, and has to name it.
            if found := re.search(pattern, text):
                out.append(f"{name}: has {what} in it, {found[0][:80]!r}")
        if path.suffix in (".css", ".html"):
            for link in re.findall(r"(?:url\(|@import)\s*[\"']?([^\"')\s;]+)", text):
                if not link.startswith("data:") and not (path.parent / link).is_file():
                    out.append(f"{name}: {link} is not there")

    out += [
        f"demo/{name} is not there"
        for name in (*page_files(), "recorded.js", *(f"{s}.csv" for s in SAMPLES))
        if f"demo/{name}" not in files
    ]
    if "demo/recorded.js" in files:
        kept = record_demo.load(folder / "demo")["files"]
        for name in SAMPLES:
            if name not in kept:
                out.append(f"the demo has no recording for {name}")
                continue
            answers = kept[name]["answers"]
            found = kept[name]["file"]["found"]
            for label in found.get("by_competition") or [""]:
                suffix = f"?about={label}" if label else ""
                report = answers.get("history" + suffix)
                if report is None:
                    out.append(f"the demo has no history check for {name}{suffix}")
                elif not report.get("events") or len(report["events"]) != report.get("scored"):
                    out.append(f"the demo has incomplete forecast details for {name}{suffix}")
                if found["kind"] == "races" and "races" + suffix not in answers:
                    out.append(f"the demo has no answer for races{suffix}")
                elif found["kind"] == "races":
                    out.extend(_missing_rivals(answers, name, label))
            if found["kind"] == "races":
                continue
            if "sides" not in answers:
                out.append(f"the demo has no strengths for {name}")
            sides = kept[name]["file"]["names"]
            out += [
                f"the demo has no answer for {a} {where} {b} in {name}"
                for a in sides
                for b in sides
                for where, suffix in (
                    ("at home to", ""),
                    ("on neutral ground against", "&neutral=1"),
                )
                if a != b and f"game?away={b}&home={a}{suffix}" not in answers
            ]
            if kept[name]["file"]["found"]["ahead"]:
                for what in ("coming", "season?points=3-1-0"):
                    if what not in answers:
                        out.append(f"the demo has no answer for {what}")
    return out


def build(
    folder: Path, address: str = "", source: str = "", app: bool = False,
    real: Path | None = None, record: Path = track.FOLDER,
) -> dict[str, int]:
    """Write the site. Gives each file with its size."""
    folder = Path(folder)
    if folder.exists() and any(folder.iterdir()):
        raise SystemExit(f"{folder} is not empty")
    shutil.copytree(SITE, folder, dirs_exist_ok=True)
    record_demo.write(folder / "demo")
    drawn = told(record_demo.load(folder / "demo"))
    drawn["story"] = season_story.record()
    drawn["round"] = round_story.record()
    (folder / "invented.js").write_text(
        f"window.STATSEYE_INVENTED = {json.dumps(drawn, separators=(',', ':'), allow_nan=False)};\n",
        "utf-8",
    )
    demo = folder / "demo/index.html"
    demo.write_text(demo.read_text("utf-8").replace("</main>", "</main>\n" + BACK, 1), "utf-8")
    if app:
        build_app.write(folder / "app", leagues=real, record=record)
        page = folder / "app/index.html"
        inner = page.read_text("utf-8").replace("</main>", "</main>\n" + BACK, 1)
        page.write_text(inner.replace("<title>StatsEye</title>", HEAD.replace('"preview.png"', '"../preview.png"'), 1), "utf-8")
        page = folder / "index.html"
        text, count = re.subn(r"<title>.*<meta name=\"twitter:card\"[^>]*>", lambda _: HEAD, page.read_text("utf-8"), flags=re.S)
        if count != 1:
            raise SystemExit("Check the head of index.html")
        if any(text.count(marker) != 1 for marker in ("<!-- app -->", "<!-- no install -->", EXPLORER, LAST)):
            raise SystemExit("Check the links to the app in index.html")
        text = text.replace("<!-- app -->", APP).replace("<!-- no install -->", NO_INSTALL)
        for was, now in OPEN:
            if text.count(was) != 1:
                raise SystemExit("Check the head and the foot of index.html")
            text = text.replace(was, now)
        text = text.replace(EXPLORER, BELOW).replace(LAST, LAST + '\n<script src="real.js"></script>')
        page.write_text(text, "utf-8")
    if source:
        page = folder / "index.html"
        text = page.read_text("utf-8")
        if any(text.count(marker) != 1 for marker in (COPY, STEP, "<!-- source -->")):
            raise SystemExit("Check the installation instructions in index.html")
        text = text.replace(
            COPY,
            f'<a href="{_download(source)}">Download StatsEye {STABLE} (ZIP)</a> '
            'and extract it. Run these commands in the extracted folder.',
        )
        text = text.replace(
            STEP, f'<code>python -m pip install "./statseye-{STABLE}-py3-none-any.whl[fit]"'
        )
        development = (
            '<details class="source"><summary>Install from source</summary>'
            f'<p>Get the <a href="{source}">development version</a> for the new '
            'round controls and early comparisons.</p>'
            f'<pre tabindex="0"><code>git clone {source}\ncd {source.rsplit("/", 1)[1]}\n'
            'python -m pip install ".[fit]"\nstatseye gui</code></pre></details>'
        )
        page.write_text(text.replace("<!-- source -->", development), "utf-8")
    if address:
        for page in (folder / "index.html", folder / "app/index.html"):
            if page.is_file():
                text = re.sub(r'content="(?:\.\./)?preview\.png"', f'content="{address}preview.png"', page.read_text("utf-8"))
                page.write_text(text, "utf-8")
    files = sorted(p for p in folder.rglob("*") if p.is_file())
    return {p.relative_to(folder).as_posix(): p.stat().st_size for p in files}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--into", type=Path, required=True, metavar="FOLDER")
    parser.add_argument("--address", default="", help="where it will stand, for link previews")
    parser.add_argument("--source", default="", help="where the public source is, to link to it")
    parser.add_argument("--app", action="store_true", help="add the program itself as a page")
    parser.add_argument("--leagues", type=Path, help="real leagues for the app, from tools.leagues")
    asked = parser.parse_args(argv)
    if asked.leagues and not asked.app:
        parser.error("--leagues needs --app")
    source = asked.source.rstrip("/")
    if source and not re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+", source):
        parser.error("--source is the address of a repository on GitHub")
    address = asked.address.rstrip("/") + "/" if asked.address else ""
    sizes = build(asked.into, address, source, asked.app, asked.leagues)
    for name, size in sizes.items():
        print(f"{size:>9,}  {name}")
    print(f"{sum(sizes.values()):>9,}  in all")
    wrong = faults(asked.into, address, source=source)
    for fault in wrong:
        print(fault, file=sys.stderr)
    return 1 if wrong else 0


if __name__ == "__main__":
    raise SystemExit(main())
