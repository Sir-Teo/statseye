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
from dataclasses import dataclass
from datetime import UTC, datetime
from threading import Lock

from .. import any_race, any_season, any_sport
from ..adapt import Fitted, Played, fit
from ..check import doubts
from ..doubt import Wider
from ..doubt import learn as widen
from ..race import Field, Race
from ..race import doubts as race_doubts
from ..race import fit as fit_race
from ..skill import HOME, Contest, Forecast
from ..table import play_out

DOTS = 100
"""How many ways a game may end are shown. Each is as likely as the next."""
MOST = 60
"""How many doubts about a file are told. The commands tell twenty."""
FEWEST = 20
"""Under this many games nothing is looked for."""

Tell = Callable[[str], None]


def _quiet(said: str) -> None:
    pass


def _day(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).date().isoformat()


# What is wrong with a file.


def look(kind: str, rows: list[dict], lines: list[int], tell: Tell = _quiet) -> list[dict]:
    """What looks wrong among what could be read, each with the lines it is about."""
    tell("Looking for what may be wrong in the file")
    if kind == "races":
        past, _ = any_race.split(any_race.read(rows))
        return [dict(said=any_race.look(d) + ".", lines=[], more=0) for d in race_doubts(past)]
    past = any_sport.split(rows).past
    found = doubts(past)
    out = []
    for d in found[:MOST]:
        if d.what in ("margin", "fact"):
            on = [int(e.rsplit("-", 1)[1]) for e in d.about]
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

    def __post_init__(self):
        self.whole = all(float(g.margin).is_integer() for g in self.past)
        self.apart = len({abs(g.margin) for g in self.past if g.margin}) > 1
        self.after = max(g.contest.at for g in self.past)
        self._one = Lock()

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_one"}

    def __setstate__(self, held):
        self.__dict__.update(held)
        self._one = Lock()

    def game(self, home: str, away: str, on: str = "", neutral: bool = False,
             long: bool = False) -> dict:  # fmt: skip
        """Two sides on the day after the last game, as ``statseye sport`` asks it."""
        if not home or not away:
            raise SystemExit("name two sides")
        if home == away:
            raise SystemExit("a side cannot meet itself. Name two")
        if self.found.settings.each and (one := [x for x in (home, away) if " / " not in x]):
            raise SystemExit(f"{one[0]} is one name, and sides are pairs in this file. "
                             "Write both, as Ann Lee / Bo Diaz")  # fmt: skip
        contest = any_sport.ask(self.past, self.found, home, away, self.about, on,
                                neutral=neutral, long=long)  # fmt: skip
        # All of these are asked of one day, so the clock of the model moves once and stays.
        with self._one:
            told = self.model.forecast(contest)
        return self._told(contest, told, home, away)

    def coming(self) -> dict:
        games = []
        for n, (c, told) in enumerate(self.ahead):
            w, (home, away) = told.winner if self.both else told, any_sport.names(c)
            games.append(dict(
                n=n, date=_day(c.at), home=home, away=away, about=c.where, on=", ".join(c.on),
                win=w.home, level=w.draw if w.level else None, lose=w.away, mean=w.mean,
                late=c.at <= self.after,
            ))  # fmt: skip
        return dict(kind="coming", games=games, margin=self.apart,
                    text="\n".join(self._line(told, *any_sport.names(c)) for c, told in self.ahead))

    def one(self, n: int) -> dict:
        """One of the games to come, with whatever the file tells of it."""
        if not 0 <= n < len(self.ahead):
            raise SystemExit("there is no such game to come in this file")
        c, told = self.ahead[n]
        return self._told(c, told, *any_sport.names(c)) | {"n": n}

    def ranked(self) -> dict:
        people = self.found.settings.each
        last = any_sport.names(max(self.past, key=lambda g: g.contest.at).contest)
        return dict(kind="sides", sides=self.sides, margin=self.apart, date=_day(self.after),
                    people=people, pair=last if people else [s["name"] for s in self.sides[:2]])

    def _line(self, told, home: str, away: str) -> str:
        return (any_sport.line_both if self.both else any_sport.line)(told, home, away)

    def _told(self, c: Contest, told, home: str, away: str) -> dict:
        w: Forecast = told.winner if self.both else told
        low, high = w.range(0.8)
        out = dict(
            kind="game", home=home, away=away, date=_day(c.at), about=c.where, on=", ".join(c.on),
            neutral=c.neutral, long=c.long, win=w.home, level=w.draw if w.level else None,
            lose=w.away, mean=w.mean, low=low, high=high, edge=w.level,
            margin=self.apart, whole=self.whole,
            dots=[_short(w.quantile((i + 0.5) / DOTS)) for i in range(DOTS)],
            steps=self._steps(w) if self.apart else [], parts=_parts(w, c, home, away),
            total=None, text=self._line(told, home, away),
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
            by = k * step
            if by > far and out:
                break
            # The least a side can win by is a win.
            win = self.whole and by == 1
            out.append(dict(by=by, home=w.home if win else w.above(by - half),
                            away=w.away if win else 1 - w.above(half - by)))  # fmt: skip
        return out


def _short(x: float) -> float:
    """A margin with as much of it as a drawing needs."""
    return round(x, 1 if abs(x) >= 20 else 2)


SEEN = {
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
    for g in sorted(past, key=lambda g: g.contest.at):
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
    """Find the settings of a sport of two sides and learn from every game."""
    file = any_sport.split(rows)
    _enough(file.past, about)
    tell("Trying settings on the past games, one after another")
    both, found = any_sport.learned(file, about)
    tell("Learning from every game with the settings found")
    model = (both or found).model()
    # A question moves the clock of a model on, so the games to come have one of their own.
    sides, ahead = _sides(file.past, found, model.winner if both else model), []
    if some := [c for c in file.ahead if c.where == about or not about]:
        tell(f"Forecasting {len(some):,} games to come")
        other = deepcopy(model)
        ahead = [(c, other.forecast(c)) for c in sorted(some, key=lambda c: c.at)]
    notes = list(any_sport.notes(file.past, both, found, about))
    if len(file.past) < FEWEST:
        notes.append(f"With under {FEWEST} games nothing is looked for, "
                     "so take this as a rough start")  # fmt: skip
    return Who(file.past, about, bool(both), found, model, notes, sides, ahead)


def _enough(past: Sequence[Played], about: str = "") -> None:
    some = [g for g in past if g.contest.where == about or not about]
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

    def end(self, points: str) -> dict:
        """The table at the end, as ``statseye season`` tells it."""
        worth = any_season.worth(points)
        end = play_out(self.past, self.coming, self.found, points=worth, wider=self.wider)
        chance = {t: [float((end.places[:, i] == k + 1).mean()) for k in range(len(end.teams))]
                  for i, t in enumerate(end.teams)}  # fmt: skip
        teams = []
        for t in sorted(end.teams, key=lambda t: -end.points(t)[0]):
            mean, low, high = end.points(t)
            teams.append(dict(name=t, now=end.now[t], left=end.left[t], mean=mean, low=low,
                              high=high, places=chance[t]))  # fmt: skip
        return dict(
            kind="season", season=self.coming[0].season, about=self.coming[0].where, points=points,
            past=len(self.past), coming=len(self.coming), wider=self.wider.times, teams=teams,
            played=len(end.places), groups=len(self.groups),
            apart=any_season.apart(self.groups) if len(self.groups) > 1 else None,
            text="\n".join(any_season.table(self.past, self.coming, end)),
        )  # fmt: skip


def rest(rows: list[dict], about: str = "", tell: Tell = _quiet) -> Rest:
    """Get the rest of a season ready to be played out, whatever the points are."""
    past, coming, about = any_season.split(list(any_sport.read(rows)), about)
    _enough(past, about)
    tell("Trying settings on the past games, one after another")
    found = fit(past, about=about)
    if found.settings.each:
        raise SystemExit("where a side is a pair of people there is no table of sides. "
                         "Ask for the games to come instead")  # fmt: skip
    tell("Looking at how unsure strengths were in the past")
    return Rest(past, coming, about, found, widen(past, found.settings),
                any_season.meet(past, coming))  # fmt: skip


# Races.


@dataclass
class Races:
    fields: list[tuple[Race, Field]]
    again: bool
    """Whether no race is to come, and the last one is asked of once more."""
    notes: list[str]

    def told(self) -> dict:
        out = []
        for race, told in self.fields:
            three, places, dots = told.top(3), told.places, _whole(told.win)
            out.append(dict(
                event=race.event, date=_day(race.at), on=race.on, field=[
                    dict(name=n, win=told.win[n], dots=dots[n], three=three[n], out=told.out[n],
                         place=places[n], shared=[s.partition(":")[2] for s in race.entries[n]])
                    for n in sorted(told.win, key=told.win.get, reverse=True)],
                text="\n".join(any_race.table(told, race)),
            ))  # fmt: skip
        return dict(kind="races", again=self.again, races=out)


def _whole(chance: Mapping[str, float], many: int = DOTS) -> dict[str, int]:
    """These chances as so many dots in all: whole ones, and the rest to the largest parts left."""
    out = Counter({n: int(p * many) for n, p in chance.items()})
    for n in sorted(chance, key=lambda n: out[n] - chance[n] * many)[: many - sum(out.values())]:
        out[n] += 1
    return dict(out)


def race(rows: list[dict], tell: Tell = _quiet) -> Races:
    past, ahead = any_race.split(any_race.read(rows))
    tell("Trying settings on the past races, one after another")
    found = fit_race(past)
    tell("Learning from every race with the settings found")
    model = found.model()
    fields = [(r, model.forecast(r)) for r in any_race.coming(past, ahead)]
    return Races(fields, not ahead, list(any_race.notes(past, found)))


__all__ = ["Races", "Rest", "Who", "look", "race", "rest", "who"]
