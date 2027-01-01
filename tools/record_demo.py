"""Record what "statseye gui" answers of its invented files, for a page that needs no program.

    python -m tools.record_demo --into FOLDER

The folder then holds the same page as the program shows, and opens from any web server, below any
path, or by a double click on its ``index.html``. All links in it are relative and nothing is loaded
from elsewhere. The same version of StatsEye and numpy always write the same bytes. ``FOLDER`` is
made if it is not there; files of these names in it are written over, and no other is touched. It
takes less than 1.55 MB.

    index.html style.css spread.css spread.js picture.js app.js    the page, from src/statseye/gui/page
    kit.css                                             the colours, from src/statseye/engine/season
    league.csv season.csv races.csv singles.csv archery.csv swimming.csv climbing.csv golf.csv running.csv futsal.csv   the invented files
    recorded.js                                         window.STATSEYE_RECORDED = {...};

``index.html#league``, ``#season``, ``#races``, ``#singles``, ``#archery``, ``#swimming``, ``#climbing``, ``#golf`` ``#running`` and ``#futsal`` open with that file. In the program
``recorded.js`` is served empty; here it is one line of JSON between ``window.STATSEYE_RECORDED = ``
and ``;``. :func:`load` reads it back and :func:`record` makes it, in this layout:

    {"start": {"columns": {...}, "samples": [{"id", "title", "what"}], "largest": n},
     "files": {"league" | "season" | "races" | "singles" | "archery" | "swimming" | "climbing" | "golf" | "running" | "futsal": {
         "file": {"file", "sample", "found": {what the file holds}, "names": [every side]},
         "work": {"jobs": {...}, "doubts": [...], "notes": {"who": [how the settings were found]}},
         "answers": {KEY: answer}}}}

A KEY is the question and what is told with it, sorted by name, with nothing for what is empty, not
escaped:

    game?away=Fennick&home=Cindervale              two sides of league, season, singles or climbing, both orders
    game?away=Fennick&home=Cindervale&neutral=1    the same on neutral ground
    sides                                          strengths
    history                                        forecasts checked against past games or races
    coming, one?n=0                                the games to come of season, and each of them
    season?points=3-1-0                            its table at the end, for 1-0-0, 2-1-0 and 3-1-0
    races                                          the upcoming races or ranked events
    rivals?first=0&n=0                             the first entrant against the rest of the first field
    races?about=100 m freestyle                    the next meet in one swimming discipline
    history?about=100 m freestyle                  past forecasts for that discipline

On disk each history stores the keys of its event rows once as ``event_keys``.
Game answers start with an index into ``game_keys``, followed by their values in that order.
Scalar fields common to all games in a file are stored once in its ``game_defaults``.
Both the page and :func:`load` restore the dictionaries without rounding the data.

A ``game`` or ``one`` has the chances ``win``, ``level`` (null where nothing ends level) and
``lose`` of the home side, ``dots`` (100 margins, home less away, from the lowest, each as likely),
``mean``, ``low`` and ``high`` (the middle 80%), ``edge`` (margins up to this end level), ``whole``,
``margin``, ``total`` (``mean``, ``low``, ``high``, ``home``, ``away``), ``parts``, ``steps`` and
``text``, the lines that ``statseye sport`` prints. All of them are described in
:mod:`statseye.gui.answer`. To draw the dots elsewhere, load ``kit.css``, ``spread.css`` and
``spread.js`` and call ``StatsEye.spread(element, answer)`` below an element of the class
``viz-root``.
"""

import argparse
import json
from pathlib import Path

from statseye.gui.desk import Opened, key_of
from statseye.gui.read import read
from statseye.gui.samples import SAMPLES, csv_of
from statseye.gui.server import page_files, start
from statseye.gui.work import WORK

BEFORE, AFTER = "window.STATSEYE_RECORDED = ", ";\n"
POINTS = "1-0-0", "2-1-0", "3-1-0"


class _Done:
    """Work done here and now, in place of a process of its own. Its time is not recorded."""

    state, stage, said = "done", "", None

    def __init__(self, what: str, *given):
        self.value = WORK[what](*given)

    def stop(self) -> None:
        pass

    def told(self) -> dict:
        return dict(state="done", stage="", seconds=0.0, said=None)


def _questions(file: Opened):
    """Everything that the page can ask of a file."""
    if file.file.kind == "races":
        for about in file.found.get("competitions") or [""]:
            file.learn("race", about)
            file.learn("history", about)
            yield "races", {"about": about}
            for n, race in enumerate(file.ask("races", {"about": about})["races"]):
                for first in range(len(race["field"])):
                    yield "rivals", dict(about=about, n=str(n), first=str(first))
            yield "history", {"about": about}
        return
    file.learn("history")
    yield "history", {}
    file.learn("who")
    yield "sides", {}
    names = file.told()["names"]
    for home in names:
        for away in names:
            if home != away:
                for neutral in ("", "1"):
                    yield "game", {"home": home, "away": away, "neutral": neutral}
    if file.found["ahead"]:
        yield "coming", {}
        for game in file.ask("coming", {})["games"]:
            yield "one", {"n": str(game["n"])}
        file.learn("rest")
        yield from (("season", {"points": points}) for points in POINTS)


def _short(x):
    """Preserve full precision in field and replay CSV exports."""
    if isinstance(x, float):
        return round(x, 6)
    if isinstance(x, dict):
        if x.get("kind") in ("races", "rivals", "history", "race_history"):
            return x
        return {k: _short(v) for k, v in x.items()}
    return [_short(v) for v in x] if isinstance(x, list | tuple) else x


def record() -> dict:
    """The recording as an object, without writing anything."""
    out = {}
    for name in SAMPLES:
        file = Opened(read(csv_of(name).encode(), f"{name}.csv"), name, run=_Done)
        file.id = name
        answers = {key_of(what, asked): file.ask(what, asked) for what, asked in _questions(file)}
        out[name] = dict(file=file.told(), work=file.working(), answers=answers)
    return _short(dict(start=start(), files=out))


def _histories(data: dict):
    for file in data["files"].values():
        for answer in file["answers"].values():
            if answer.get("events"):
                yield answer


def load(folder: Path) -> dict:
    """Read a recording back."""
    text = (Path(folder) / "recorded.js").read_text("utf-8")
    data = json.loads(text.removeprefix(BEFORE).removesuffix(AFTER))
    if layouts := data.pop("game_keys", None):
        for file in data["files"].values():
            defaults = file.pop("game_defaults", {})
            for key, row in file["answers"].items():
                if isinstance(row, list):
                    values = dict(zip(layouts[row[0]], row[1:], strict=True))
                    file["answers"][key] = defaults | values
    for file in data["files"].values():
        for answer in file["answers"].values():
            if keys := answer.pop("rival_keys", None):
                answer["rivals"] = [
                    None if row is None else dict(zip(keys, row, strict=True))
                    for row in answer["rivals"]
                ]
    for report in _histories(data):
        if keys := report.pop("event_keys", None):
            report["events"] = [dict(zip(keys, row, strict=True)) for row in report["events"]]
    return data


def _game_defaults(answers: dict) -> dict:
    """Share only immutable fields. In particular, false and zero must remain distinct."""
    games = [answer for answer in answers.values() if answer.get("kind") == "game"]
    if len(games) < 2:
        return {}
    return {
        key: value
        for key, value in games[0].items()
        if not isinstance(value, list | dict)
        and all(key in game and type(game[key]) is type(value) and game[key] == value for game in games)
    }


def write(folder: Path) -> dict[str, int]:
    """Write the page and its recording. Gives each file with its size."""
    folder = Path(folder)
    data = record()
    for report in _histories(data):
        events = report["events"]
        keys = events[0].keys()
        if all(event.keys() == keys for event in events):
            report["event_keys"] = list(keys)
            report["events"] = [[event[k] for k in keys] for event in events]
    # A scheduled game has extra fields compared with a hypothetical pairing.
    layouts = []
    for file in data["files"].values():
        defaults = _game_defaults(file["answers"])
        if defaults:
            file["game_defaults"] = defaults
        for key, answer in file["answers"].items():
            if answer.get("kind") == "rivals":
                # Keep every probability at full precision. The self-comparison is null.
                rows = answer["rivals"]
                keys = next((list(row) for row in rows if row), [])
                if keys and all(row is None or row.keys() == set(keys) for row in rows):
                    answer["rival_keys"] = keys
                    answer["rivals"] = [
                        None if row is None else [row[k] for k in keys] for row in rows
                    ]
            if answer.get("kind") == "game":
                columns = [k for k in answer if k not in defaults]
                if columns not in layouts:
                    layouts.append(columns)
                file["answers"][key] = [layouts.index(columns), *(answer[k] for k in columns)]
    if layouts:
        data["game_keys"] = layouts
    told = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    files = {**page_files(), **{f"{name}.csv": csv_of(name) for name in SAMPLES},
             "recorded.js": f"{BEFORE}{told}{AFTER}"}  # fmt: skip
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_bytes(text.encode())
    return {name: len(text.encode()) for name, text in files.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--into", type=Path, required=True, metavar="FOLDER")
    sizes = write(parser.parse_args(argv).into)
    for name, size in sizes.items():
        print(f"{size:>9,}  {name}")
    print(f"{sum(sizes.values()):>9,}  in all")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
