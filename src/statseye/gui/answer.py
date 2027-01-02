"""What the page asks, answered as numbers. Every one of them is what the commands print of the same
file.

The long work is in ``look``, ``who``, ``rest`` and ``race``, which take the rows of a file and give
back an object that answers from then on. They are plain functions of plain things, so that
:mod:`statseye.gui.work` can run each in a process of its own. They go by the same functions as
``statseye sport``, ``season`` and ``race``.
"""

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, datetime
from math import floor, isfinite, log10
from threading import Lock

from .. import _fast, any_race, any_season, any_sport, duels, finishes, who_played
from ..adapt import Fitted, Played, fit
from ..check import doubts
from ..doubt import Wider
from ..doubt import learn as widen
from ..midgame import chances
from ..race import Field, Race
from ..race import doubts as race_doubts
from ..skill import HOME, Contest, Forecast
from ..starter import PART, early, settler
from ..table import europe_out, knock_out, phase_left, play_out, seeded, still_in

DOTS = 100
"""How many ways a game may end are shown. Each is as likely as the next."""
MOST = 60
"""How many doubts about a file are told. The commands tell twenty."""
STEPS = 60
"""At how many shares of a game its chances are told while it is played."""
CUP = 32
"""How many sides a cup may have."""
FEWEST = 20
"""Under this many games nothing is looked for."""

Tell = Callable[[str], None]


def _quiet(said: str) -> None:
    pass


def _day(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).date().isoformat()


def _rough(past: Sequence) -> int | None:
    """How many games there are, where they are too few to find any settings by."""
    return len(past) if len(past) < FEWEST else None


def _leagues(rows: list[dict], about: str) -> list[dict]:
    """The rows, without the leagues of the sides where no competition is asked about: how far
    leagues are apart is learned only for one of several."""
    if about:
        return rows
    return [{k: v for k, v in r.items() if k not in ("home_league", "away_league")} for r in rows]


# What is wrong with a file.


def _spelled(kind: str, rows: list[dict], lines: list[int]) -> tuple[list[dict], set[frozenset]]:
    """Names that differ in nothing but spaces or capitals, and which pairs were told."""
    own, on = ("name",) if kind == "races" else ("home", "away"), {}
    for r, line in zip(rows, lines, strict=True):
        for c in own:
            on.setdefault(r[c], []).append(line)
    near: dict[str, list[str]] = {}
    for name in sorted(on, key=lambda n: (-len(on[n]), n)):
        near.setdefault(" ".join(name.split()).casefold(), []).append(name)
    out, pairs = [], set()
    for usual, *others in near.values():
        for other in others:
            by = "capitals" if usual.split() != other.split() else "spaces"
            out.append(dict(
                said=f"\u2018{usual}\u2019 and \u2018{other}\u2019 differ only in {by}. They are read "
                     f"as two {'names' if kind == 'races' else 'sides'}. The second is there "
                     f"{'once' if len(on[other]) == 1 else f'{len(on[other]):,} times'}.",
                lines=on[other][:12], more=max(0, len(on[other]) - 12)))  # fmt: skip
            pairs.add(frozenset((usual, other)))
    return out, pairs


def _crowded(rows: list[dict], lines: list[int]) -> dict:
    """That sides have many games on one day, in words for who made the file."""
    many = Counter((r[c], r["date"]) for r in rows for c in ("home", "away"))
    on = [line for r, line in zip(rows, lines, strict=True)
          if max(many[r["home"], r["date"]], many[r["away"], r["date"]]) > 2]  # fmt: skip
    return dict(said="Some sides have three games or more on one day, so nobody can tell which of "
                "them came first. If the file gives only the first day of a tournament, put in the "
                "day of each game.", lines=on[:12], more=max(0, len(on) - 12))  # fmt: skip


def _field_warnings(rows: list[dict], lines: list[int]) -> list[dict]:
    """A short history or an unusual spelling in one discipline affects only that one."""
    groups: dict[str, tuple[list[dict], list[int]]] = {}
    for row, line in zip(rows, lines, strict=True):
        entries, source = groups.setdefault(finishes.competition(row), ([], []))
        entries.append(row)
        source.append(line)
    out = []
    for label, (entries, source) in groups.items():
        issues, _ = _spelled("races", entries, source)
        past = any_race.completed(any_race.read(entries))
        issues.extend(
            dict(said=any_race.look(d) + ".", lines=[], more=0) for d in race_doubts(past)
        )
        out.extend(issue | {"competition": label} if label else issue for issue in issues)
    return out


def look(kind: str, rows: list[dict], lines: list[int], tell: Tell = _quiet) -> list[dict]:
    """What looks wrong among what could be read, each with the lines it is about."""
    tell("Looking for what may be wrong in the file")
    if kind == "races":
        return _field_warnings(rows, lines)
    out, told = _spelled(kind, rows, lines)
    past = any_sport.split(rows).past
    found = [d for d in doubts(past) if d.what != "name"
             or frozenset(p.removeprefix("team:") for p in d.about) not in told]  # fmt: skip
    for d in found[:MOST]:
        if d.what == "time":
            out.append(_crowded(rows, lines))
            continue
        if d.what in ("margin", "fact"):
            on = [any_sport.row_index(e) for e in d.about]
            if d.what == "margin":
                r = rows[on[0]]
                said = f"Look at {r['home']} against {r['away']} on {r['date']}: {d.why}."
            else:
                said = f"Look at what was known beforehand: {d.why}."
        elif d.what == "name":
            other = d.about[1].removeprefix("team:")
            on = [i for i, r in enumerate(rows) if other in (r["home"], r["away"])]
            said = any_sport.look(d) + "."
        else:
            on, said = [], any_sport.look(d) + "."
        out.append(dict(said=said, lines=[lines[i] for i in on[:12]], more=max(0, len(on) - 12)))
    if len(found) > MOST:
        out.append(dict(said=f"And {len(found) - MOST} more like these.", lines=[], more=0))
    return out


# Two sides.


@dataclass
class Who:
    """Who wins, by how much and how much is scored, for one question of which competition."""

    past: list[Played]
    about: str
    both: bool
    """Whether how much is scored is known too."""
    found: Fitted
    model: object
    notes: list[str]
    sides: list[dict]
    ahead: list[tuple[Contest, object]]
    """Each game to come of the file in order of time, with what is told of it."""
    later: set[str] = field(default_factory=set)
    """Who has games to come and none with a score, so that nothing is known of them."""
    names: who_played.Names | None = None
    """Whether who played helps, where the file tells of it."""
    hands: list = field(default_factory=list)
    """The two line-ups of each game ``ahead``."""
    earlier: list[dict] = field(default_factory=list)
    """Finished answers for backdated fixtures, without retaining their fitted models."""
    skipped: list[dict] = field(default_factory=list)
    """Dated matches that did not yet have enough training results."""

    def __post_init__(self):
        # The file sets the forecast date, but the selected results set the display scale.
        own = any_sport.games_of(self.past, self.about)
        self.whole = all(float(g.margin).is_integer() for g in own)
        self.apart = len({abs(g.margin) for g in own if g.margin}) > 1
        self.after = max(g.contest.at for g in self.past)
        self.prior = len(own)
        # A new doubles partnership can include two familiar players. Count the
        # side as written, independently of how the model estimates strength.
        self.appearances = Counter(name for g in own for name in set(any_sport.names(g.contest)))
        self.ground = "on" in self.found.settings.kinds
        self.rough = _rough(own)
        self._one = Lock()

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_one"}

    def __setstate__(self, held):
        self.__dict__.update(held)
        self._one = Lock()

    def game(self, home: str, away: str, on: str = "", neutral: bool = False,
             long: bool = False, players: tuple[str, str] = ("", "")) -> dict:  # fmt: skip
        """Two sides on the day after the last game, as ``statseye sport`` asks it, with their ``players`` if told."""
        if not home or not away:
            raise SystemExit("name two sides")
        if home == away:
            raise SystemExit("a side cannot meet itself. Name two")
        if self.found.settings.each and (one := [x for x in (home, away) if " / " not in x]):
            raise SystemExit(f"{one[0]} is one name, and sides are pairs in this file. "
                             "Write both, as Ann Lee / Bo Diaz")  # fmt: skip
        each = self.found.settings.each
        for name in (p.strip() for x in (home, away) for p in (x.split(" / ") if each else [x])):
            if name in self.later:
                tab = "Unscored matches" if self.earlier or self.skipped else "Games to come"
                raise SystemExit(f"{name} has no game with a score yet. See {tab} for listed matches")
        contest = any_sport.ask(self.past, self.found, home, away, self.about, on,
                                neutral=neutral, long=long)  # fmt: skip
        two, said = any_sport.line_ups(home, away, players, self.names)
        two = self._taken(two)
        # All of these are asked of one day, so the clock of the model moves once and stays.
        with self._one:
            told = self.names.forecast(contest, two, self.model) if self.names else self.model.forecast(contest)
        return self._told(contest, told, home, away, two) | {"new": said}

    def live(self, home: str, away: str, neutral: bool, lead: int) -> dict:
        """The chances from here while two sides play, at every share of the game that is over and with this
        lead of the home side, and as they would be if either scored next."""
        if abs(lead) > 999:
            raise SystemExit("The lead is a whole number below 1,000")
        self.game(home, away, neutral=neutral)  # It says what is wrong with the names.
        contest = any_sport.ask(self.past, self.found, home, away, self.about, neutral=neutral)
        with self._one:
            told = self.model.forecast(contest)
        w = told.winner if self.both else told

        def along(by: int) -> list[list[float]]:
            return [list(chances(w, by, i / STEPS)) for i in range(STEPS + 1)]

        return dict(kind="live", home=home, away=away, lead=lead, level=bool(w.level), steps=STEPS,
                    lines=[along(lead + by) for by in (-1, 0, 1)])  # fmt: skip

    def coming(self) -> dict:
        games = [
            {k: g[k] for k in ("n", "date", "home", "away", "about", "on", "win", "level", "lose",
                               "mean", "neutral", "warning", "margin", "rough", "through", "prior", "appearances")}
            | {"late": True} for g in self.earlier
        ]
        lines = [g["text"] for g in self.earlier]
        for n, (c, told) in enumerate(self.ahead, len(games)):
            w, (home, away) = told.winner if self.both else told, any_sport.names(c)
            on = chances(w, 0, 2 / 3) if w.level and self.apart else None  # Half an hour more, as in cups.
            games.append(dict(
                n=n, date=_day(c.at), home=home, away=away, about=c.where, on=", ".join(c.on),
                win=w.home, level=w.draw if w.level else None, lose=w.away, mean=w.mean,
                late=False, neutral=c.neutral, through=_day(self.after), prior=self.prior,
                appearances=[self.appearances[home], self.appearances[away]],
                margin=self.apart, rough=self.rough,
                through_home=w.home + w.draw * (on[0] + on[1] / 2) if on else None,
                warning=any_sport.pair_warning(self.found, c),
            ))  # fmt: skip
            lines.append(self._line(told, home, away))
        if self.earlier or self.skipped:
            lines = [
                f"{game['date']} (results through {game['through']}) {line}"
                for game, line in zip(games, lines, strict=True)
            ]
            lines.extend(f"{s['date']} {s['home']} v {s['away']} — {s['reason']}" for s in self.skipped)
        return dict(kind="coming", games=games, margin=self.apart, rough=self.rough,
                    skipped=self.skipped, text="\n".join(lines))

    def one(self, n: int) -> dict:
        """One of the games to come, with whatever the file tells of it."""
        if not 0 <= n < len(self.earlier) + len(self.ahead):
            raise SystemExit("there is no such game to come in this file")
        if n < len(self.earlier):
            return self.earlier[n]
        i = n - len(self.earlier)
        c, told = self.ahead[i]
        two = self.hands[i] if self.hands else who_played.NOBODY
        said = self.names.doubts([two]) if self.names else []
        if warning := any_sport.pair_warning(self.found, c):
            said.append(warning)
        return self._told(c, told, *any_sport.names(c), self._taken(two)) | {
            "n": n, "new": said, "through": _day(self.after), "prior": self.prior, "warning": warning,
        }

    def _taken(self, two):
        """These line-ups where a game is told by them."""
        return two if self.names and self.names.takes(two) else who_played.NOBODY

    def ranked(self) -> dict:
        people = self.found.settings.each
        own = any_sport.games_of(self.past, self.about)
        last = any_sport.names(max(own, key=lambda g: g.contest.at).contest)
        wide = (sum(g.margin**2 for g in own) / len(own)) ** 0.5
        return dict(kind="sides", sides=self.sides, margin=self.apart, date=_day(self.after),
                    ground=self.ground, rough=self.rough, digits=1 if self.whole else _digits(wide),
                    people=people, pair=last if people else [s["name"] for s in self.sides[:2]])

    def _line(self, told, home: str, away: str) -> str:
        if not self.apart and not self.both:
            return any_sport.outcome_line(told, home, away)
        return (any_sport.line_both if self.both else any_sport.line)(told, home, away)

    def _told(self, c: Contest, told, home: str, away: str, two=who_played.NOBODY) -> dict:
        w: Forecast = told.winner if self.both else told
        low, high = w.range(0.8)
        wide = high - low
        out = dict(
            kind="game", home=home, away=away, date=_day(c.at), about=c.where, on=", ".join(c.on),
            appearances=[self.appearances[home], self.appearances[away]],
            neutral=c.neutral, long=c.long, win=w.home, level=w.draw if w.level else None,
            lose=w.away, mean=w.mean, low=low, high=high, edge=w.level,
            margin=self.apart, whole=self.whole, ground=self.ground, rough=self.rough,
            digits=1 if self.whole else _digits(wide / 2.6),
            dots=[_short(w.quantile((i + 0.5) / DOTS), wide, w.level) for i in range(DOTS)],
            steps=self._steps(w) if self.apart else [], parts=_parts(w, c, home, away),
            total=None, text=self._line(told, home, away),
            # What became of who plays: the names used, "none" given, "left" out, or nothing where the file has none.
            players=self.names and ("left" if not self.names.used else [*map(list, two)] if all(two) else "none"),
        )  # fmt: skip
        if self.both:
            least, most = told.total.range(0.8)
            ours, theirs = told.score
            out["total"] = dict(mean=told.total.mean, low=max(0.0, least), high=most,
                                home=max(0.0, ours), away=max(0.0, theirs))  # fmt: skip
        return out

    def _steps(self, w: Forecast) -> list[dict]:
        """The chance of each side to win by so many and more, for a few round margins."""
        far = max(abs(w.quantile(0.02)), abs(w.quantile(0.98)))
        step = next(x * 10**k for k in range(-3, 9) for x in (1, 2, 5) if far / (x * 10**k) <= 7)
        if self.whole:
            step = max(1, round(step))
        out, half = [], 0.5 if self.whole else 0.0
        for k in range(1, 8):
            by = float(f"{k * step:.6g}")
            if by > far and out:
                break
            # The least a side can win by is a win. Less than what still ends level is none.
            win = self.whole and by == 1
            if not win and by - half <= w.level:
                continue
            out.append(dict(by=int(by) if by.is_integer() else by,
                            home=w.home if win else w.above(by - half),
                            away=w.away if win else 1 - w.above(half - by)))  # fmt: skip
        return out


def _digits(wide: float) -> int:
    """How many digits after the point a margin needs, where margins spread by so much."""
    return min(9, max(1, 1 - floor(log10(wide)))) if wide > 0 else 1


def _short(x: float, wide: float, level: float) -> float:
    """A margin with as much of it as a drawing needs, still on its own side of the level line."""
    fine = 2 - floor(log10(wide)) if wide > 0 else 0
    near = round(x, max(1 if abs(x) >= 20 else 2, fine))
    side = [(v > level, v < -level) if level else v >= 0 for v in (x, near)]
    return near if side[0] == side[1] and (near or x >= 0) else x


SEEN = {
    PART: "Few results so far, so nearer to what is usual in a new league",
    HOME: "Playing at home",
    "factor:people seen before": "How often their people were seen before",
    "factor:side seen before": "How often each side was seen before",
    "factor:people seen elsewhere": "How often their people were seen in other competitions",
}


def _parts(w: Forecast, c: Contest, home: str, away: str) -> list[dict]:
    """What each part adds, in plain words. Above zero it speaks for the home side."""
    of = {p: name for side, name in ((c.home, home), (c.away, away)) for p in side}
    out = []
    for name, points in w.why():
        kind, _, rest = name.partition(":")
        if name in SEEN:
            said = SEEN[name]
        elif kind == "team":
            said = f"Strength of {rest}"
        elif kind == "on":
            side, _, what = rest.rpartition("|")
            said = f"{side} on {what}"
        elif kind == "league":
            said = f"League of {of.get(name, rest)}, {rest}"
        elif rest.startswith("home in "):
            said = f"Playing at home in {rest.removeprefix('home in ')}"
        else:
            said = f"Known before the game: {rest}"
        out.append(dict(said=said, points=points))
    return out


def _sides(past: list[Played], found: Fitted, model) -> list[dict]:
    """Everybody by strength, with the doubt about each and what they did."""
    each, done = found.settings.each, {}
    # Match records belong to the competition. The model can know a side from elsewhere too.
    for g in sorted(any_sport.games_of(past, found.settings.about), key=lambda g: g.contest.at):
        c = g.contest
        sides = c.people if each else [[n] for n in any_sport.names(c)]
        for some, way in zip(sides, (1, -1), strict=True):
            for name in some:
                r = done.setdefault(name, dict(name=name, games=0, won=0, level=0, lost=0))
                r["games"] += 1
                r["won" if g.margin * way > 0 else "lost" if g.margin else "level"] += 1
                r["last"] = _day(c.at)
    if each:
        held = {k.removeprefix("team:"): v for k, v in model.strengths("team").items()}
    else:
        held = {}
        for name, side in any_sport.last_seen(past).items():
            mean, cov = model.joint([side])
            held[name.removeprefix("team:")] = float(mean[0]), float(max(0.0, cov[0, 0])) ** 0.5
    for name, r in done.items():
        r["strength"], r["doubt"] = held[name]
    return sorted(done.values(), key=lambda r: (-r["strength"], r["name"]))


def who(rows: list[dict], about: str = "", tell: Tell = _quiet) -> Who:
    """Forecast dated fixtures from earlier days and keep the latest fit for new questions."""
    earlier, skipped = [], []
    for batch in any_sport.windows(rows, about):
        if not batch.day:
            current = _fit_matches(batch.rows, about, tell)
            current.earlier, current.skipped = earlier, skipped
            if earlier or skipped:
                # The picker includes names seen only in backdated fixtures.
                names = {g[key] for group in (earlier, skipped) for g in group for key in ("home", "away")}
                if current.found.settings.each:
                    names = {p.strip() for side in names for p in side.split(" / ")}
                known = _who([g.contest for g in current.past], current.found)
                current.later.update(names - known)
            return current
        if batch.problem:
            skipped.extend(
                dict(date=batch.day, home=r["home"], away=r["away"],
                     about=r.get("competition") or "", reason=batch.problem)
                for r in batch.rows if any_sport.score(r) is None
            )
            continue
        tell(f"Forecasting matches on {batch.day} with results through {batch.through}")
        prior = _fit_matches(batch.rows, about, _quiet)
        for i in range(len(prior.ahead)):
            earlier.append(prior.one(i) | {"n": len(earlier), "notes": prior.notes})
    raise AssertionError("The latest fit is always last")


def _fit_matches(rows: list[dict], about: str, tell: Tell) -> Who:
    """Fit one history and forecast only the fixtures that use it."""
    leagues = any(r.get("home_league") or r.get("away_league") for r in rows)
    file = any_sport.split(_leagues(rows, about))
    _enough(file.past, about)
    tell("Trying settings on the past games, one after another")
    both, found = any_sport.learned(file, about)
    tell("Learning from every game with the settings found")
    model = (both or found).model()
    # A question moves the clock of a model on, so the games to come have one of their own.
    sides, ahead, hands = _sides(file.past, found, model.winner if both else model), [], []
    if file.hands:
        tell("Looking at whether it helps to know who played")
    by = any_sport.by_names(file, both, found)
    if not (by and by.used):
        model = early(file.past, found, model, any_sport.decided(duels.as_scores(rows)))
    if some := [c for c in file.ahead if c.where == about or not about]:
        tell(f"Forecasting {len(some):,} games to come")
        other = deepcopy(model)
        held = file.hands[1] if file.hands else [who_played.NOBODY] * len(file.ahead)
        pairs = sorted(((c, two) for c, two in zip(file.ahead, held, strict=True) if c.where == about or not about), key=lambda x: x[0].at)
        apart = deepcopy(by)
        ahead = [(c, apart.forecast(c, two, other) if apart else other.forecast(c)) for c, two in pairs]
        hands = [two for _, two in pairs]
    ground = next((on for g in file.past for on in g.contest.on), "")
    notes = list(any_sport.notes(file.past, both, found, about, ground))
    if leagues and not about:
        notes.append("Which league a side comes from is used only where one competition of several "
                     "is chosen")  # fmt: skip
    if by:
        notes.append(any_sport.note_names(by, found, about))
        notes += by.doubts(hands)
        if by.used and ahead and (none := sum(not by.takes(two) for two in hands)):
            notes.append(f"{none:,} of the games to come {'has' if none == 1 else 'have'} no two line-ups that can be used, and so {'is' if none == 1 else 'are'} told from the sides alone")
    if quicker := _fast.missing(len(file.past)):
        notes.append(f"{quicker}, and start this program again")
    later = _who(file.ahead, found) - _who([g.contest for g in file.past], found)
    return Who(file.past, about, bool(both), found, model, notes, sides, ahead, later, by, hands)


def _who(contests: Sequence[Contest], found: Fitted) -> set[str]:
    """Everybody in these: the sides, or the people where each has a strength of their own."""
    if found.settings.each:
        return {p for c in contests for some in c.people for p in some}
    return {n for c in contests for n in any_sport.names(c)}


def _enough(past: Sequence[Played], about: str = "") -> None:
    some = any_sport.games_of(past, about)
    if len(some) < 2:
        raise SystemExit(f"{f'{about} has' if about else 'the file has'} "
                         f"{len(some) or 'no'} game{'s'[len(some) == 1:]} with a score. "
                         f"Give at least two, and better {FEWEST}")  # fmt: skip
    if not any(g.margin for g in some):
        raise SystemExit("every game with a score ended level, so nobody can be told apart. "
                         "Look at the columns of the scores")  # fmt: skip


# The rest of a season.


@dataclass
class Rest:
    past: list[Played]
    coming: list[Contest]
    about: str
    found: Fitted
    wider: Wider
    groups: list[list[str]]
    decided: bool = False
    """Whether somebody always wins."""
    after: dict[str, int] | None = None
    """Who won after a level game, by its event: 1 for the home side and -1 for the other. None where the file does not say."""

    def fixtures(self) -> list[Contest]:
        """The games to come in the order in which they are numbered."""
        return sorted(self.coming, key=lambda c: (c.at, c.event))

    def end(self, points: str, chosen: str = "") -> dict:
        """The table at the end, as ``statseye season`` tells it. ``chosen`` may say how games to come end,
        as ``3:1,7:0,8:-1``: the home side wins game 3, 7 is level and the away side wins 8."""
        worth, extra = any_season.worth_after(points)
        if not all(map(isfinite, (*worth, extra))):
            raise SystemExit("points are ordinary numbers, such as 3-1-0")
        if extra and self.after is None:
            raise SystemExit("for four numbers the file has to say in a column after_level who won after a level game: home or away")
        games = self.fixtures()
        try:
            picks = {int(n): int(r) for n, r in (x.split(":") for x in chosen.split(",") if x)}
            by = {games[n].event: r for n, r in picks.items() if n >= 0}
            if len(by) != len(picks) or not set(picks.values()) <= {-1, 0, 1}:
                raise ValueError
        except (ValueError, IndexError):
            raise SystemExit("There is no such result to choose") from None
        end = play_out(self.past, self.coming, self.found, points=worth, wider=self.wider,
                       settle=settler(self.past, self.found, self.decided), chosen=by, bonus=extra, after=self.after)
        chance = {t: [float((end.places[:, i] == k + 1).mean()) for k in range(len(end.teams))]
                  for i, t in enumerate(end.teams)}  # fmt: skip
        teams = []
        for t in sorted(end.teams, key=lambda t: -end.points(t)[0]):
            mean, low, high = end.points(t)
            teams.append(dict(name=t, now=end.now[t], left=end.left[t], mean=mean, low=low,
                              high=high, places=chance[t]))  # fmt: skip
        own = any_sport.games_of(self.past, self.about)
        return dict(
            kind="season", chosen=len(by), worth=end.worth,
            games=[dict(date=_day(c.at), home=h, away=a) for c in games for h, a in [any_sport.names(c)]],
            season=self.coming[0].season, about=self.coming[0].where, points=points,
            postponed=any_season.postponed(self.past, self.coming),
            through=_day(max(g.contest.at for g in self.past)),
            past=len(own), coming=len(self.coming), wider=self.wider.times, teams=teams,
            played=len(end.places), groups=len(self.groups), rough=_rough(own),
            apart=any_season.apart(self.groups) if len(self.groups) > 1 else None,
            text="\n".join(any_season.table(own, self.coming, end)),
        )  # fmt: skip


def rest(rows: list[dict], about: str = "", tell: Tell = _quiet) -> Rest:
    """Get the rest of a season ready to be played out, whatever the points are."""
    rows = any_season.season_rows(rows, about)
    *_, about = any_season.split(list(any_sport.read(rows)), about)
    past, coming, about = any_season.split(list(any_sport.read(_leagues(rows, about))), about)
    _enough(past, about)
    tell("Trying settings on the past games, one after another")
    found = fit(past, about=about)
    if found.settings.each:
        raise SystemExit("where a side is a pair of people there is no table of sides. "
                         "Ask for the games to come instead")  # fmt: skip
    tell("Looking at how unsure strengths were in the past")
    return Rest(past, coming, about, found, widen(past, found.settings),
                any_season.meet(past, coming), any_sport.decided(duels.as_scores(rows)), _after(rows, past))  # fmt: skip


def _after(rows: list[dict], past: list[Played]) -> dict[str, int] | None:
    """Who won after a level game, as the column ``after_level`` says. None without one."""
    if not any("after_level" in r for r in rows):
        return None
    ways = {"home": 1, "away": -1}
    said = {(r["date"], r["home"], r["away"]): ways.get((r.get("after_level") or "").strip().lower()) for r in rows}
    return {g.contest.event: won for g in past if g.margin == 0 and (won := said.get((_day(g.contest.at), *any_sport.names(g.contest))))}


# A cup.


@dataclass
class Cup:
    past: list[Played]
    about: str
    found: Fitted
    wider: Wider
    decided: bool
    now: list[str | None] | None = None
    """The round that is being played, where the file is of a cup."""
    phase: list[Contest] | None = None
    """What is left of its league phase, where it is a European cup."""
    order: list[str] | None = None
    """The table of that phase once it is over."""
    since: float = 0.0
    """When its ties begin."""

    def played(self, sides: str, real: bool = False, extra: bool = False) -> dict:
        """Everybody's chance in each round. ``sides`` are named in order of seeding, one to a line.
        Without any it is between the strongest, as many as a power of two and at most eight.

        With ``real`` the file is of a cup, and it is played on from the round that is known, if one is.
        ``extra`` is for soccer, where half an hour is played on after a level game."""
        seen, model = any_sport.last_seen(self.past), self.found.model()
        own = {n for g in any_sport.games_of(self.past, self.about) for n in any_sport.names(g.contest)}
        parts = {n: seen["team:" + n] for n in own}
        names = sorted(own)
        mean, _ = model.joint([parts[n] for n in names])
        best = [n for _, n in sorted(zip(-mean, names, strict=True))]
        named = [n for n in sides.split("\n") if n]
        if missing := [n for n in named if n not in own]:
            raise SystemExit(f"{missing[0]} has no game with a score yet")
        if len(named) > CUP or len(set(named)) != len(named) or len(named) == 1:
            raise SystemExit(f"Name from 2 to {CUP} sides, each once")
        named = named or best[: 8 if len(best) >= 8 else 4 if len(best) >= 4 else 2]
        if real and not sides and self.phase is not None:
            told = europe_out(self.past, self.phase, self.found, wider=self.wider, order=self.order, since=self.since,
                              settle=settler(self.past, self.found, self.decided))  # fmt: skip
            return dict(kind="cup", real=True, phase=True, tied=bool(self.order), draw=[], chances=told, best=best, most=CUP,
                        missing=any(c.event == "missing" for c in self.phase),
                        through=_day(max(g.contest.at for g in self.past)), rough=_rough(any_sport.games_of(self.past, self.about)))  # fmt: skip
        real = real and not sides and bool(self.now) and all(n is None or n in own for n in self.now)
        draw = self.now if real else seeded(named)
        told = knock_out(self.past, self.found, draw, parts, wider=self.wider, about=self.about,
                         settle=settler(self.past, self.found, self.decided), drawn=real,
                         extra=1 / 3 if extra else 0.0)  # fmt: skip
        own_games = any_sport.games_of(self.past, self.about)
        return dict(kind="cup", real=real, draw=draw, chances=told, best=best, most=CUP,
                    through=_day(max(g.contest.at for g in self.past)), rough=_rough(own_games))  # fmt: skip


def cup(rows: list[dict], about: str = "", tell: Tell = _quiet) -> Cup:
    """Get a cup between any sides of the file ready to be played."""
    file = any_sport.split(_leagues(rows, about))
    past = file.past
    _enough(past, about)
    tell("Trying settings on the past games, one after another")
    found = fit(past, about=about)
    if found.settings.each:
        raise SystemExit("Where a side is a pair of people there is no cup of sides")
    if len({n for g in any_sport.games_of(past, about) for n in any_sport.names(g.contest)}) < 2:
        raise SystemExit("A cup needs two sides")
    tell("Looking at how unsure strengths were in the past")
    own, coming = any_sport.games_of(past, about), [c for c in file.ahead if not about or c.where == about]
    held = Cup(past, about, found, widen(past, found.settings), any_sport.decided(duels.as_scores(rows)),
               still_in(own, coming), phase_left(own, coming))  # fmt: skip
    if held.phase is None and (table := _phase_table(rows, about)):
        held.phase, held.order, held.since = coming, *table
        try:
            held.played("", real=True)
        except ValueError:  # A source that has a tie wrong tells no bracket.
            held.phase = held.order = None
    return held


def _phase_table(rows: list[dict], about: str) -> tuple[list[str], float] | None:
    """The table of the league phase of a European cup that is over, by the rules of UEFA as far as scores tell them,
    and when its ties begin. None where there is none, or where the cup itself is over."""
    own = [r for r in rows if not about or r.get("competition") == about]
    now = max(r["season"] for r in own) if own and all(r.get("season") for r in own) else None
    own = sorted((r for r in own if r["season"] == now), key=lambda r: r["date"]) if now else []
    if not own:
        return None
    cut = f"{int(own[0]['date'][:4]) + 1}-02-05"
    phase = [r for r in own if r["date"] < cut]
    table = {r[k]: [0] * 6 for r in phase for k in ("home", "away")}
    if len(table) != 36 or len(phase) not in (143, 144) or any(r["home_score"] == "" for r in phase):
        return None
    late = [r for r in own if r["date"] >= cut]
    if len(late) == 45 and all(r["home_score"] != "" for r in late):
        return None
    for r in phase:
        x, y = int(r["home_score"]), int(r["away_score"])
        for side, a, b, away in ((r["home"], x, y, 0), (r["away"], y, x, 1)):
            for i, by in enumerate((3 * (a > b) + (a == b), a - b, a, a * away, a > b, (a > b) * away)):
                table[side][i] += by
    return sorted(table, key=lambda t: [-x for x in table[t]]), datetime.fromisoformat(cut).replace(tzinfo=UTC).timestamp()


# Races.


@dataclass
class Races:
    batches: list["any_race.ForecastBatch"]

    @property
    def notes(self) -> list[str]:
        """Make clear which results support each set of settings."""
        out = []
        for batch in self.batches:
            if len(self.batches) > 1 and batch.fields:
                out.append(f"Results through {batch.through}")
            out.extend(batch.notes)
        return out

    def told(self) -> dict:
        return dict(
            kind="races",
            again=any(b.again for b in self.batches),
            races=[_field(r, f, b.through) for b in self.batches for r, f in b.fields],
            skipped=[entry for b in self.batches for entry in b.skipped],
        )

    def rivals(self, n: int, first: int) -> dict:
        """Use the original event and row order in told(), even after the page sorts."""
        fields = [pair for b in self.batches for pair in b.fields]
        if not 0 <= n < len(fields):
            raise ValueError("Choose an event from the forecast.")
        race, told = fields[n]
        names = _win_order(told)
        if not 0 <= first < len(names):
            raise ValueError("Choose an entrant from this event.")
        one = names[first]
        comparisons = told.rivals(one)
        labels = set(race.entries[one])
        return dict(kind="rivals", first=first, rivals=[
            None if name == one else dict(**comparisons[name]._asdict(),
                                          shared=sorted(labels.intersection(race.entries[name])))
            for name in names
        ])


def _win_order(told: Field) -> list[str]:
    return sorted(told.win, key=told.win.get, reverse=True)


def _field(race: Race, told: Field, through: str) -> dict:
    three, places, out, dots = told.top(3), told.places, told.out, _whole(told.win)
    date = _day(race.at)
    # A hypothetical repeat has no source timestamp or event name.
    when, title = date, race.event
    if isinstance(race, any_race.ListedRace):
        when, title = race.when, race.title
    return dict(
        event=race.event, date=date, when=when, title=title, through=through, on=race.on, field=[
            dict(name=n, appearances=told.appearances[n], win=told.win[n], dots=dots[n], three=three[n], out=out[n],
                 place=places[n], shared=[s.partition(":")[2] for s in race.entries[n]])
            for n in _win_order(told)],
        text="\n".join(any_race.table(told, race, limit=None)),
    )  # fmt: skip


def _whole(chance: Mapping[str, float], many: int = DOTS) -> dict[str, int]:
    """These chances as so many dots in all: whole ones, and the rest to the largest parts left."""
    out = Counter({n: int(p * many) for n, p in chance.items()})
    for n in sorted(chance, key=lambda n: out[n] - chance[n] * many)[: many - sum(out.values())]:
        out[n] += 1
    return dict(out)


def race(rows: list[dict], tell: Tell = _quiet) -> Races:
    return Races(any_race.forecasts(rows, tell=tell))


__all__ = ["Races", "Rest", "Who", "look", "race", "rest", "who"]
