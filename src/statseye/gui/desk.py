"""The files that are open, the work on them, and what is asked of each.

    desk = Desk()
    file = desk.open(raw, "games.csv")
    file.learn("who")
    file.ask("game", {"home": "Reds", "away": "Blues"})

All of it is in memory and gone when the program ends, also what ``beside`` is handed of
it. The long work on a file is done once for each question it takes, and kept as long as the file is
open.
"""

import secrets
from collections import OrderedDict
from collections.abc import Callable, Mapping
from threading import Lock
from typing import NamedTuple

from .. import finishes
from ..league_blend import DRAW_MODES, SPORTS
from . import answer
from .read import File, Refused, everybody, read, summary
from .samples import SAMPLES, csv_of
from .work import Job, sentence

OPEN = 4
"""How many files are held at once. The one opened first is let go."""
_LEAGUE = (
    "adaptive", "adaptive_history", "adaptive_bands",
    "adaptive_promotion", "adaptive_promotion_history", "adaptive_promotion_bands",
)
_DIRECT = ("history", "fixture_history", *_LEAGUE)
"""Jobs that return their answer directly, keyed by method and competition."""
ASKS = {
    "game": ("who", ("about", "home", "away", "on", "neutral", "long", "home_players", "away_players")),
    "coming": ("who", ("about",)),
    "one": ("who", ("about", "n")),
    "sides": ("who", ("about",)),
    "live": ("who", ("about", "home", "away", "neutral", "lead")),
    "cup": ("cup", ("about", "sides", "real", "extra")),
    "season": ("rest", ("about", "points", "chosen")),
    **{m: (m, ("about", "sport", "draws") if m in _LEAGUE else ("about",)) for m in _DIRECT},
    "races": ("race", ("about",)),
    "rivals": ("race", ("about", "n", "first")),
}
"""What can be asked, the work it needs first, and what may be told with it."""


class Needed(Exception):
    """An answer needs work that is not done yet."""

    def __init__(self, key: str, job: dict | None):
        super().__init__(key)
        self.key, self.job = key, job


def key_of(what: str, asked: Mapping[str, str]) -> str:
    """How a question is written, and where a recording has its answer. The page does it so too."""
    told = "&".join(f"{k}={v}" for k, v in sorted(asked.items()) if v)
    return f"{what}?{told}" if told else what


class Opened:
    """One file. ``run`` starts a piece of work and gives something like a :class:`Job`."""

    def __init__(self, file: File, sample: str = "", run: Callable = Job):
        self.id, self.file, self.sample, self._run = secrets.token_hex(8), file, sample, run
        self.found = summary(file)
        self.jobs: dict[str, Job] = {}
        self._kept: dict[tuple[str, tuple[tuple[str, str], ...]], dict] = {}
        self._one = Lock()
        self.look()

    def look(self) -> None:
        with self._one:
            self.jobs["look"] = self._run("look", self.file.kind, self.file.rows, self.file.lines)

    def _job_key(self, what: str, about: str, sport: str | None, draws: str) -> str:
        kinds = ("race", "history") if self.file.kind == "races" else ("who", "rest", "cup", *_DIRECT)
        if what not in kinds:
            raise Refused("There is nothing of that kind to learn from this file.")
        choices = self.found.get("competitions", ())
        if self.file.kind == "races" and choices and not about:
            if len(choices) > 1:
                raise Refused("Choose one competition for these events.")
            about = choices[0]
        if about and about not in choices:
            raise Refused(f"The file has no competition called {about}.")
        if sport is not None:
            if what not in _LEAGUE or sport not in SPORTS or draws not in DRAW_MODES:
                raise Refused("Choose a valid sport and draw rule for Blend in Adaptive league.")
            # A completed Blend fit can also answer its own paired replay.
            # Look up the exact competition, draw rule, sport and promotion option.
            if what.endswith("_bands"):
                fit = self._job_key(what.removesuffix("_bands"), about, sport, draws)
                job = self.jobs.get(fit)
                if job is not None and job.state == "done" and "_bands" in job.value:
                    return fit
            # Both options have a fixed vocabulary. Keep arbitrary competition text last.
            what = f"{what}:{sport}:{draws}"
        elif draws != "auto":
            raise Refused("Choose a sport for Blend before setting the draw rule.")
        return f"{what}|{about}" if about else what

    def learn(
        self, what: str, about: str = "", *, sport: str | None = None, draws: str = "auto"
    ) -> str:
        """Begin the work that a question needs, unless it is under way or done."""
        key = self._job_key(what, about, sport, draws)
        races = self.file.kind == "races"
        worker = "race_history" if races and what == "history" else what
        with self._one:
            if key not in self.jobs or self.jobs[key].state in ("stopped", "refused"):
                # Keep other fields out of both the forecast and the history worker.
                rows = self.file.rows
                given = (finishes.select(rows, about),) if races else (rows, about)
                if sport is not None:
                    given += (sport, draws)
                self.jobs[key] = self._run(worker, *given)
        return key

    def stop(self, key: str) -> None:
        if key in self.jobs:
            self.jobs[key].stop()

    def close(self) -> None:
        for job in list(self.jobs.values()):
            job.stop()

    def ask(self, what: str, asked: Mapping[str, str]) -> dict:
        """An answer as numbers and names from the forecast or history check."""
        if what not in ASKS:
            raise Refused("There is no such question.")
        work, takes = ASKS[what]
        if strange := sorted(set(asked) - set(takes)):
            raise Refused(f"This question takes no {strange[0]}.")
        key = self._job_key(
            work, asked.get("about", ""), asked.get("sport"), asked.get("draws", "auto")
        )
        job = self.jobs.get(key)
        if job is None or job.state != "done":
            raise Needed(key, job and job.told())
        # File labels can themselves contain query separators such as "&n=".
        name = what, tuple(sorted(asked.items()))
        with self._one:
            kept = self._kept.get(name)
        if kept is None:
            try:
                kept = self._answer(job.value, what, asked)
            except (SystemExit, ValueError) as why:
                raise Refused(sentence(why)) from None
            with self._one:
                self._kept[name] = kept
                while len(self._kept) > 200:
                    del self._kept[next(iter(self._kept))]
        return kept

    def _answer(self, held, what: str, asked: Mapping[str, str]) -> dict:
        def index(key: str) -> int:
            n = asked.get(key, "")
            return int(n) if n.isdecimal() and len(n) < 9 else -1

        if what in _DIRECT:
            # Send daily errors only when the comparison is opened.
            if "_bands" in held:
                if what.endswith("_bands"):
                    return held["_bands"]
                fixtures = {k: v for k, v in held.items() if k != "_bands"}
                # Match details only need the small aggregate table, never all dates.
                fixtures["pick_bands"] = held["_bands"]["all"]["picks"]["selected"]["bands"]
                return fixtures
            return held
        match what:
            case "game":
                return held.game(asked.get("home", ""), asked.get("away", ""), asked.get("on", ""),
                                 asked.get("neutral") == "1", asked.get("long") == "1",
                                 (asked.get("home_players", ""), asked.get("away_players", "")))  # fmt: skip
            case "coming":
                return held.coming()
            case "one":
                return held.one(index("n"))
            case "rivals":
                return held.rivals(index("n"), index("first"))
            case "sides":
                return held.ranked()
            case "season":
                return held.end(asked.get("points") or "1-0-0", asked.get("chosen", ""))
            case "live":
                lead = asked.get("lead", "0")
                if not lead.removeprefix("-").isdecimal() or len(lead) > 4:
                    raise Refused("The lead is a whole number below 1,000.")
                return held.live(asked.get("home", ""), asked.get("away", ""), asked.get("neutral") == "1", int(lead))
            case "cup":
                return held.played(asked.get("sides", ""), asked.get("real") == "1", asked.get("extra") == "1")
            case _:
                return held.told()

    def told(self) -> dict:
        """What the file is, once and for all."""
        races = self.file.kind == "races"
        return dict(file=self.id, sample=self.sample, found=self.found,
                    names=[] if races else everybody(self.file))  # fmt: skip

    def working(self) -> dict:
        """How far the work is, with what was found so far."""
        look = self.jobs["look"]
        return dict(
            jobs={k: j.told() for k, j in list(self.jobs.items())},
            doubts=look.value if look.state == "done" else None,
            notes={k: [sentence(n) for n in j.value.notes] for k, j in list(self.jobs.items())
                   if j.state == "done" and hasattr(j.value, "notes")},
        )  # fmt: skip


class _Held(NamedTuple):
    """A DNF confirmation applies only to the columns and dates already checked."""

    raw: bytes
    name: str
    names: dict[str, str] | None  # None until the columns are known.
    way: str


class Desk:
    """``run`` does the long work on every file, as for :class:`Opened`."""

    def __init__(self, run: Callable = Job):
        self._run = run
        self.files: OrderedDict[str, Opened] = OrderedDict()
        self.first: dict | None = None
        """What the program was started with: a file, or why it was refused."""
        self._held: OrderedDict[str, _Held] = OrderedDict()
        self._one = Lock()

    def open(self, raw: bytes, name: str, names: Mapping[str, str] | None = None,
             way: str = "") -> Opened:  # fmt: skip
        """Hold a file while its columns, dates or blank results need a decision."""
        try:
            return self._keep(Opened(read(raw, name, names, way), run=self._run))
        except Refused as why:
            if "needed" in why.more or "blank_results" in why.more:
                chosen = dict(names or {}) if "blank_results" in why.more else None
                with self._one:
                    self._held[held := secrets.token_hex(8)] = _Held(raw, name, chosen, way)
                    while len(self._held) > 2:
                        self._held.popitem(last=False)
                why.more["held"] = held
            why.more["name"] = name
            raise

    def again(self, held: str, names: Mapping[str, str] | None = None, way: str = "",
              *, blank_as_dnf: bool = False) -> Opened:  # fmt: skip
        """Retry the mapping or confirm the blank results in that exact file."""
        with self._one:
            item = self._held.get(held)
            if item is None:
                raise Refused("That file is no longer held. Open it once more.")
            if blank_as_dnf:
                if item.names is None:
                    raise Refused("Choose the columns and dates before confirming blank results.")
                if (names and names != item.names) or (way and way != item.way):
                    raise Refused("The columns or dates changed. Open the file once more.")
                del self._held[held]
        if blank_as_dnf:
            file = read(item.raw, item.name, item.names, item.way, blank_as_dnf=True)
            opened = self._keep(Opened(file, run=self._run))
        else:
            opened = self.open(item.raw, item.name, names, way)
        with self._one:
            self._held.pop(held, None)
            if self.first and self.first.get("held") == held:
                self.first = {"file": opened.id}
        return opened

    def sample(self, name: str) -> Opened:
        if name not in SAMPLES:
            raise Refused("There is no such sample.")
        return self._keep(Opened(read(csv_of(name).encode(), f"{name}.csv"), name, self._run))

    def _keep(self, opened: Opened) -> Opened:
        gone = []
        with self._one:
            self.files[opened.id] = opened
            while len(self.files) > OPEN:
                gone.append(self.files.popitem(last=False)[1])
        for old in gone:
            old.close()
        return opened

    def of(self, id: str) -> Opened:
        if id not in self.files:
            raise Refused("That file is no longer open. Open it once more.")
        return self.files[id]

    def close(self) -> None:
        for opened in list(self.files.values()):
            opened.close()


__all__ = ["ASKS", "Desk", "Needed", "Opened", "answer", "key_of"]
