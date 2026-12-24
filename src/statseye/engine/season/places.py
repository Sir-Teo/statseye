"""The competitions the application can open: invented ones, and the NBA from files already here.

``invented`` needs no data. Its basketball league has everything the
application shows in one ledger: the schedule, every action with who
did it and when it arrived, results, and what was told wrong and put
right. So any minute of its season can be asked about. The other sports
come from the explorer's exhibits.

``archived`` puts a past season of the NBA together from local files,
``premier_league`` the one of soccer in the public match archive, and
``slam`` a Grand Slam draw from the public archive of tennis points.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable, Iterable
from dataclasses import asdict, replace
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

from ...core import Fact, Scope, instant, stamp
from ...ledger import Ledger
from ..context import lines as timed
from ..future import EventKey, Unsupported
from ..lineups import lineups
from ..rules import BASKETBALL_RULES, FOOTBALL_RULES, SOCCER_RULES, TENNIS_RULES
from ..trajectory import play
from . import explorer, people, synthetic
from .application import Place
from .chronicle import _postseason
from .competition import REGULAR
from .night import _written
from .providers import Goals, Matchup, Strengths
from .snapshot import Result
from .story import Attacks, Doubted
from .tennis import Serves
from .timeline import Records, Source

RULES = {
    "basketball": BASKETBALL_RULES, "soccer": SOCCER_RULES, "tennis": TENNIS_RULES,
    "football": FOOTBALL_RULES,
}  # fmt: skip
KNOWN = timedelta(days=30)
"""How long before its first game an invented schedule is known."""
LASTS = {"soccer": timedelta(minutes=110), "tennis": timedelta(hours=2)}
"""How long an invented game takes from first action to last."""
SCALE, HOME = 13.0, 2.0
"""The repository's rating filter, with the parameters it has had all along."""
AWAY, EDGE, GAMES = 1.2, 1.25, 10
"""What ``counted`` takes of soccer before anything is counted: the goals an away side scores on
average, how many times that the home side does, and how many games that weighs as much as. They
are round numbers. They were written down before any forecast made with them was set beside a
result, and no other ones were tried."""
LAWS = 20_000
"""Pairings whose laws are kept."""
NEAR = 0.0005
"""Chances of two that two games may differ by and be taken as alike, in ``near``: about a tenth
of a point in how far apart the two sides are."""


def _stage(id: str, value) -> tuple[str, bool]:
    return value.get("stage", REGULAR), bool(value.get("counts", True))


def _opens(path: Path, competition, scope: Scope, rules) -> Callable[[], Records]:
    """Opens the records of one competition. Each caller has a connection of its own."""

    def made() -> Records:
        source = Source(Ledger(path), scope, "invented", stage=_stage, rules=rules)
        return Records(competition, [source])

    return made


def _write(path: Path, facts: Iterable[Fact]) -> None:
    if path.exists():
        raise ValueError(f"{path} is there already. An invented competition goes into a new file")
    with Ledger(path) as ledger:
        ledger.append(list(facts), provenance={"writer": "statseye invented", "simulated": True})


class _Shared(Attacks):
    """Attacks that take from one another the laws of games between the same two numbers.

    A result changes what is thought of the two teams that played. Every
    other pairing is as it was, and the law of one takes some time.
    """

    _known: OrderedDict = OrderedDict()
    _lock = threading.Lock()

    def law(self, matchup: Matchup):
        key = self.key(matchup)
        if key not in self._laws:
            policy = self.policy(matchup)
            told = policy.attacks["home"], policy.attacks["away"]
            with self._lock:
                law = self._known.get(told)
            if law is None:
                law = _worked_out(policy)
                with self._lock:
                    self._known[told] = law
                    while len(self._known) > LAWS:
                        self._known.popitem(last=False)
            self._laws[key] = law
        return self._laws[key]

    def near(self) -> "_Near":
        """Nearly the same chances, for playing many seasons that each have ratings of their own."""
        return _Near(self.attacks, home=self.home, times=self.times, rules=self.rules,
                     points=self.points, players=self.players,
                     note=f"{self.note}, each game's to the nearest of a few")  # fmt: skip


class _Near(_Shared):
    """Attacks that tell games apart only by how far apart the two sides are, to ``NEAR``.

    The law of a game takes some time, and ratings learned again are all a
    little different. There are only so many laws here, whatever the
    ratings. It is for setting such seasons against each other, and no
    chance is published from it.
    """

    def policy(self, matchup: Matchup):
        if (key := self.key(matchup)) not in self._held:
            own = super().policy(matchup)
            one, two = own.attacks["home"], own.attacks["away"]
            middle = round(sum(a.two for a in self.attacks.values()) / len(self.attacks), 2)
            half = round((one.two - two.two) / NEAR) * NEAR / 2
            self._held[key] = type(own)(
                replace(one, two=middle + half), replace(two, two=middle - half),
                times=self.times, rules=self.rules, note=self.note,
            )  # fmt: skip
        return self._held[key]


KEPT = None
"""Where work is kept between runs, if anywhere: a ``cache.Kept``. Set it with ``keep``."""


def keep(folder) -> None:
    """Keep the laws of games and the players of seasons in a folder, from one run to the next.

    None keeps nothing. What is kept is the same as what would be worked
    out: it is found only by everything it was made from.
    """
    from .cache import Kept

    global KEPT
    KEPT = None if folder is None else Kept(folder)


def _worked_out(policy):
    """A game's law, from the folder where it was kept if it is there."""
    from ..rules import described

    if KEPT is None:
        return policy.law()
    asked = [
        type(policy).__qualname__, described(policy.rules), sorted(policy.times.items()),
        *(asdict(policy.attacks[side]) for side in ("home", "away")),
    ]  # fmt: skip
    # A law read back holds arrays nobody can write to, since they rest on the bytes read.
    found, law = KEPT.get("law", asked)
    return law if found else KEPT.put("law", asked, policy.law())


def learned(season) -> Attacks:
    """Ratings learned from the results so far, as possessions. The doubt about them is left out.

    The NBA was forecast so until December 24, 2026. ``exactly`` asks for it.
    """
    told = Strengths.learned(season, scale=SCALE, home=HOME)
    return _Shared.rated(
        told.rating, home=told.home,
        note="ratings learned from the results known, turned into possessions by a formula",
    )  # fmt: skip


def unsure(season) -> Doubted:
    """The same ratings, played by the same possessions, with the filter's doubt about them kept.

    The NBA is forecast so, by the owner's decision of December 24, 2026. An invented league is
    only where it is asked for. See ``research/doubted``.
    """
    told = Strengths.learned(season, scale=SCALE, home=HOME)
    return Doubted.rated(
        told.rating, error=told.error, home=told.home,
        note="ratings learned from the results known, with the doubt about them, turned into "
             "possessions by a formula",
    )  # fmt: skip


def doubting(places: Iterable[Place]) -> list[Place]:
    """The same competitions with the doubt about each team kept, where ratings are learned."""
    return _made_by(unsure, places, "--doubt")


def exactly(places: Iterable[Place]) -> list[Place]:
    """The same competitions with the ratings taken to be exact, where ratings are learned."""
    return _made_by(learned, places, "--exact")


def _made_by(provider: Callable, places: Iterable[Place], asked: str) -> list[Place]:
    places, either = list(places), (learned, unsure)
    if not any(p.provider in either for p in places):
        raise ValueError(f"{asked} is for seasons whose ratings are learned from their results")
    return [replace(p, provider=provider) if p.provider in either else p for p in places]


def option(place: Place) -> str | None:
    """What a forecast that keeps the doubt about each team is called, and None for any other.

    Editions, watches and services say it, so that no two forecasts are read as one. Those made
    before there was such a forecast say nothing, and are read as what they are.
    """
    return Doubted.name if place.provider is unsure else None


def named(name: str | None) -> Callable:
    """The forecast that ``option`` calls so."""
    known = {None: learned, Doubted.name: unsure}
    if name not in known:
        raise ValueError(f"no forecast here is called {name!r}")
    return known[name]


def counted(season) -> Goals:
    """Rates of goals from the results known, by a formula with nothing in it that was fitted.

    A team's attack is the goals it scored beside those that an average
    side scores in as many games, home and away, with ``GAMES`` average
    games put to both. What it concedes is the same of the goals against
    it. Whom it played makes no difference. So it is a plain way to have
    chances where there is no model, and it is no candidate for one.
    """
    played = [f for f in season.fixtures if f.result is not None and f.result.home is not None]
    home = (sum(f.result.home for f in played) + GAMES * AWAY * EDGE) / (len(played) + GAMES)
    away = (sum(f.result.away for f in played) + GAMES * AWAY) / (len(played) + GAMES)
    teams = season.competition.ids
    scored, due = (dict.fromkeys(teams, GAMES * (home + away) / 2) for _ in range(2))
    let, owed = dict(scored), dict(due)
    for f in played:
        for team, goals, against, mine, theirs in (
            (f.home, f.result.home, f.result.away, home, away),
            (f.away, f.result.away, f.result.home, away, home),
        ):
            scored[team] += goals
            due[team] += mine
            let[team] += against
            owed[team] += theirs
    return Goals(
        {t: scored[t] / due[t] for t in teams}, {t: let[t] / owed[t] for t in teams},
        base=away, home=home / away,
        note=f"goals counted over {len(played)} results, drawn toward an average side's by "
             f"{GAMES} games",
    )  # fmt: skip


def alike(season, provider):
    """The same chances if every team were as good as every other: only the venue is left."""
    teams = season.competition.ids
    note = "every team taken to be as good as every other"
    if isinstance(provider, Attacks):
        return _Shared.rated(dict.fromkeys(teams, 0.0), home=HOME, note=note)
    if isinstance(provider, Serves):
        none = dict.fromkeys(teams, 0.0)
        return Serves(none, none, base=provider.base, rules=provider.rules, note=note)
    if isinstance(provider, Goals):
        one = dict.fromkeys(teams, 1.0)
        return Goals(one, one, base=provider.base, home=provider.home, note=note)
    raise Unsupported(f"nothing says what {provider.name} is with every team alike")


def invented(
    folder: str | Path, sports: Iterable[str] = ("basketball", "soccer", "tennis", "football"),
    *, games: int = 12, seed: int = 3,
) -> list[Place]:  # fmt: skip
    """Invented competitions, written into ledgers in an empty folder."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = {"basketball": lambda: league(folder / "basketball.sqlite", games=games, seed=seed)}
    sports = list(dict.fromkeys(sports))
    if unknown := sorted(set(sports) - set(RULES)):
        raise ValueError(f"no invented {', '.join(unknown)}. Known: {', '.join(RULES)}")
    return [
        made[s]() if s in made else exhibit(folder / f"{s}.sqlite", s, seed=seed) for s in sports
    ]


# Basketball, with everything.


def league(path: Path, *, games: int = 12, seed: int = 3) -> Place:
    """Four invented teams of nine, every game of theirs action by action, and a postseason."""
    book = people.invented(games=games, seed=seed)
    competition = replace(book.season.competition, zone="America/New_York")
    scope = Scope(competition.sport, competition.key, competition.season)
    said = dict(scope=scope, source="invented", basis="recorded")
    truth = Attacks.rated(
        synthetic.four().provider.rating, home=2.5, note="invented, and kept from the forecasts"
    )
    squads = {t: sorted(book.roster(t), key=lambda p: int(p.rsplit("-", 1)[1]))
              for t in competition.ids}  # fmt: skip
    floors = dict(book.floors)
    lines = list(book.lines.values())

    @cache
    def ended(f) -> Result:
        """A game of the postseason, played with everybody there."""
        event = EventKey(competition.sport, competition.key, competition.season, f.id)
        told = play(BASKETBALL_RULES, truth.policy(Matchup(f.home, f.away, f.stage)), event,
                    seed=seed, slot=f"{f.id} as it was played")  # fmt: skip
        there = {"home": squads[f.home], "away": squads[f.away]}
        actions, first, counts = people._cast(told.actions, there, seed, competition, f.id)
        over = f.starts + timedelta(hours=3)
        floor = people.Floor(lineups(BASKETBALL_RULES, actions, first),
                             {"home": f.home, "away": f.away}, over, "invented", tuple(actions))  # fmt: skip
        floors[f.id] = floor
        lines.extend(
            replace(line, counts=counts[line.participant])
            for line in timed(floor.lineups, floor.teams, known_at=over, source="invented",
                              basis="synthetic")
        )  # fmt: skip
        return told.result

    season = book.season
    object.__setattr__(season, "provider", truth)
    after = max(f.starts for f in season.fixtures)
    late = [*_postseason(season, after, ended, seed)]
    known = min(f.starts for f in season.fixtures) - KNOWN
    order = sorted(season.fixtures, key=lambda f: (f.starts, f.id))
    # What is told wrong. Nothing of it changes what happened.
    turned, silent, recounted = (order[len(order) * k // 8].id for k in (2, 4, 6))
    facts, planned = [], []
    for f in [*order, *late]:
        regular = f.stage == REGULAR
        facts.append(Fact(
            event_id=f.id, kind="schedule", revision=1,
            received_at=known if regular else f.starts - timedelta(hours=20),
            value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                   "status": "scheduled", "stage": f.stage, "counts": f.counts},
            **said,
        ))  # fmt: skip
        rows = _written(floors[f.id].actions, f.starts + timedelta(minutes=4))
        if f.id == recounted:
            two = next(a for a in rows if a.points == 2 and a.period == 2)
            put = two.available_at + timedelta(minutes=15)
            rows += [replace(two, revision=2, available_at=put)]
            rows[rows.index(two)] = replace(two, points=3)
            planned.append(f"{f.id}: a two is told as a three, and put right after 15 minutes")
        facts += [a.fact("invented") for a in rows]
        done = max(a.available_at for a in rows) + timedelta(minutes=9)
        score = {f.home: f.result.home, f.away: f.result.away}
        result = dict(event_id=f.id, kind="result", **said)
        if f.id == turned:
            other = {f.home: f.result.away, f.away: f.result.home}
            facts += [
                Fact(revision=1, received_at=done, value={"score": other}, **result),
                Fact(revision=2, received_at=done + timedelta(days=1), value={"score": score},
                     **result),
            ]  # fmt: skip
            planned.append(f"{f.id}: its result names the other side for a day")
        else:
            wait = timedelta(days=2) if f.id == silent else timedelta(0)
            facts.append(
                Fact(revision=1, received_at=done + wait, value={"score": score}, **result)
            )
            if wait:
                planned.append(f"{f.id}: no result is sent for two days. Its actions say who won")
    _write(path, facts)
    start, end = order[0].starts - timedelta(hours=12), late[-1].starts + timedelta(hours=16)
    # Both second games of the semifinals are on.
    evening = next(f for f in late if f.id.endswith("game-2"))
    return Place(
        "basketball", competition.key, "An invented league of four",
        "Every team, player, game and absence here is made up. The games were played once by "
        "chances the forecasts are not told. Who shot was drawn by lot, so no difference between "
        "two players means anything.",
        BASKETBALL_RULES, invented=True, open=_opens(path, competition, scope, BASKETBALL_RULES),
        provider=learned, start=start, end=end, opening=evening.starts + timedelta(minutes=95),
        people=dict(
            lines=tuple(lines), reports=tuple(r for held in book.reports.values() for r in held),
            floors=tuple(floors.values()), names=book.names, regulation=book.regulation,
            note=book.note,
        ),
        names=book.names, planned=tuple(planned),
    )  # fmt: skip


# The other sports.


def exhibit(path: Path, sport: str, *, seed: int = 3) -> Place:
    """One of the explorer's invented sports, with its season in a ledger where it has one."""
    made = explorer.invented([sport])[sport]
    note = made.note
    if made.season is None:
        return Place(sport, "invented", made.title, note, RULES[sport], invented=True,
                     played=made.games, names=made.names, lacks=made.lacks)  # fmt: skip
    competition = made.season.competition
    scope = Scope(competition.sport, competition.key, competition.season)
    said = dict(scope=scope, source="invented", basis="recorded")
    known, facts = min(f.starts for f in made.season.fixtures) - KNOWN, []
    for f in made.season.fixtures:
        facts.append(Fact(
            event_id=f.id, kind="schedule", revision=1, received_at=known,
            value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                   "status": "scheduled", "stage": f.stage, "counts": f.counts,
                   "neutral": f.neutral},
            **said,
        ))  # fmt: skip
        over = f.starts + timedelta(hours=3)
        if f.id in made.games:
            rows = _spread(made.games[f.id].actions, f.starts, LASTS[sport])
            facts += [a.fact("invented") for a in rows]
            over = rows[-1].available_at + timedelta(minutes=5)
        if f.result is not None:
            r = f.result
            value = {"score": {f.home: r.home, f.away: r.away}}
            if r.home is None or r.how:
                # Won without being played out, so the score would say nothing.
                value = {"winner": f.home if r.winner > 0 else f.away}
            facts.append(Fact(event_id=f.id, kind="result", revision=1, received_at=over,
                              value=value, **said))  # fmt: skip
    _write(path, facts)
    return Place(
        sport, competition.key, made.title,
        f"{note} When each action happened is made up too.", RULES[sport], invented=True,
        open=_opens(path, competition, scope, RULES[sport]), provider=made.provider,
        start=known + timedelta(days=1), end=made.season.cutoff, names=made.names, back=14,
        lacks={"players": "who played is not on record of this competition"},
    )  # fmt: skip


def _spread(actions, starts: datetime, lasts: timedelta) -> list:
    """Actions with times, evenly from the start of a game to its end."""
    rows, each = [], lasts / max(1, len(actions) - 1)
    for n, a in enumerate(actions):
        at = starts + n * each
        rows.append(replace(a, groups={}, key=f"a{a.sequence}", effective_at=at,
                            available_at=at + timedelta(seconds=12)))  # fmt: skip
    return rows


# The NBA, from files already here. Nothing is fetched.


def archived(path: Path, year: int | str, *, data, plays, who: bool = True) -> Place:
    """A past season of the NBA. Its play lists stay in their files until a game is looked at.

    The records hold each result and when it can have been known. What
    was known while a game was on is not in them, so a possession can be
    looked at but the season is not played on from it. ``evening`` has that.
    Without ``who`` nothing is read of the players, which takes longest.
    """
    from . import chronicle
    from .nba import unset

    with Ledger(path) as ledger:
        made = chronicle.archived(ledger, year, data=data, plays=plays, scale=SCALE, home=HOME)
        open_ = _again(made.records, path)
    return Place(
        "basketball", made.records.competition.key, made.title, made.note, BASKETBALL_RULES,
        open=open_, provider=unsure, start=made.start, end=made.end, back=3,
        actions=cache(made.games), planned=made.planned,
        rebuilt="Put together from an archive. When each result could be read is an estimate",
        lacks=dict.fromkeys(made.lacks, ""), unset=unset,
        **(_players(data, year, plays) if who else {}),
    )  # fmt: skip


def premier_league(path: Path, folder) -> Place:
    """The Premier League season of 2017-18, from the public soccer match archive."""
    return soccer_league(path, folder)


def soccer_leagues(into: Path, folder, countries: Iterable[str] | None = None) -> list[Place]:
    """Each league of the public soccer match archive that is asked for, or all five, each in a
    file of its own under a folder."""
    from .soccer import COUNTRIES

    Path(into).mkdir(parents=True, exist_ok=True)
    return [soccer_league(Path(into) / f"soccer-{c}.sqlite", folder, c)
            for c in dict.fromkeys(countries or COUNTRIES)]  # fmt: skip


def soccer_league(path: Path, folder, country: str = "england") -> Place:
    """The 2017-18 season of one league, from the public soccer match archive.

    As with the NBA, each result counts as known twelve hours after its
    match began, and the dates are those it was played on in the end.
    """
    from .nba import RELEASE
    from .soccer import LEAGUES, archive

    whole = archive(folder, country=country)
    rules = whole.competition
    name = "Premier League" if country == "england" else LEAGUES[country].name
    rules = replace(rules, places={"top-four": (1, 2, 3, 4), **rules.places})
    scope = Scope(rules.sport, rules.key, rules.season)
    said = dict(scope=scope, source="archive", basis="estimated", revision=1)
    begins = min(f.starts for f in whole.fixtures)
    facts = []
    for f in whole.fixtures:
        facts.append(Fact(event_id=f.id, kind="schedule", ready_at=begins - KNOWN,
                          value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                                 "status": "scheduled"}, **said))  # fmt: skip
        facts.append(Fact(event_id=f.id, kind="result", ready_at=f.starts + RELEASE,
                          value={"score": {f.home: f.result.home, f.away: f.result.away}},
                          **said))  # fmt: skip
    if path.exists():
        raise ValueError(f"{path} is there already. A season to replay goes into a new file")
    with Ledger(path) as ledger:
        ledger.append(facts, provenance={"writer": "statseye archived season", "season": "2018"})
        open_ = _again(Records(rules, [Source(ledger, scope, "archive", mode="historical")]), path)
    zone = ZoneInfo(rules.zone)
    noon = lambda t, n: datetime.combine(  # noqa: E731
        t.astimezone(zone).date() + timedelta(days=n), time(12), tzinfo=zone
    ).astimezone(begins.tzinfo)
    return Place(
        "soccer", rules.key, f"The {name} season of 2017–18",
        "Real matches from the public soccer match event data set of Pappalardo and others "
        "(CC BY 4.0). Each day is projected from the goals counted by then, by a formula. Its "
        "chances have not been tested.",
        SOCCER_RULES, open=open_, provider=counted, start=noon(begins, 0),
        end=noon(max(f.starts for f in whole.fixtures), 1), names=_called(rules), back=14,
        rebuilt="Put together from an archive. When each result could be read is an estimate",
        lacks={"players": "who played is not read from this archive here",
               "actions": "what happened in each match is not read from this archive here"},
    )  # fmt: skip


def slam(path: Path, folder, *, event: str = "Women'sAustralianOpen.", year: int = 2014,
         file: str = "pbp_matches_wta_main_archive.csv",
         title: str = "The women's singles of the 2014 Australian Open",
         zone: str = "Australia/Melbourne") -> Place:  # fmt: skip
    """A Grand Slam draw gone by, from the public archive of tennis points.

    Who met whom later on is known once both have got there, and not
    before. The archive has the day of a match and not the hour, so each
    is put at one in the afternoon there, and its result counts as known
    twelve hours later. The clock goes by noon, so a day's matches are
    never known in it before the next.
    """
    from ..translate import pointbypoint_format
    from . import tennis
    from .bracket import knockout
    from .competition import Competition, Team
    from .nba import RELEASE

    source = Path(folder) / file
    lines, rounds = tennis.played(tennis.matches(source, event=event, year=year))
    zone_, gone = ZoneInfo(zone), lines.count(None)
    early = [f"{x}_round" for x in ("first", "second", "third", "fourth")]
    called = [*early[: max(0, len(rounds) - 3)], *tennis.LATE][-len(rounds) :]
    key = {p: p.lower().replace(" ", "-").replace("'", "") for p in lines if p is not None}
    rules = Competition(
        sport="tennis", key="slam", season=str(year), version="archive-1", zone=zone,
        teams=tuple(Team(key[p], p) for p in lines if p is not None),
        bracket=knockout([p and key[p] for p in lines], rounds=called),
        sources=(f"{file} of the public point-by-point archive",),
        notes=("the draw was put together from who met whom",),
    )  # fmt: skip
    at = lambda day, hour=13: datetime.combine(day, time(hour), tzinfo=zone_)  # noqa: E731
    began = at(min(m.day for m in rounds[1]))
    scope = Scope("tennis", rules.key, rules.season)
    said, facts = dict(scope=scope, source="archive", basis="estimated", revision=1), []
    ready = dict.fromkeys(key, began - timedelta(days=3))
    for held in rounds.values():
        for n, m in enumerate(sorted(held, key=lambda m: (m.day, sorted(m.sides)))):
            # The sides stand by name, since the file puts whoever served first in front.
            sides, starts = sorted(m.sides), at(m.day)
            id = f"{m.day:%m%d}-{n + 1}"
            facts.append(Fact(event_id=id, kind="schedule", ready_at=max(map(ready.get, sides)),
                              value={"participants": [key[p] for p in sides],
                                     "starts_at": stamp(starts), "status": "scheduled",
                                     "stage": "knockout", "counts": False, "neutral": True},
                              **said))  # fmt: skip
            sets = dict(zip((m.winner, m.loser), m.sets, strict=True))
            facts.append(Fact(event_id=id, kind="result", ready_at=starts + RELEASE,
                              value={"score": {key[p]: sets[p] for p in sides}}, **said))  # fmt: skip
            ready[m.winner] = starts + RELEASE
    if path.exists():
        raise ValueError(f"{path} is there already. A season to replay goes into a new file")
    with Ledger(path) as ledger:
        ledger.append(facts, provenance={"writer": "statseye archived draw", "season": str(year)})
        open_ = _again(
            Records(rules, [Source(ledger, scope, "archive", stage=_stage, mode="historical")]),
            path,
        )
    last = max(m.day for m in rounds[len(rounds)])
    history = [replace(m, sides=tuple(key.get(p, p) for p in m.sides), winner="")
               for m in tennis.matches(source) if m.day <= last]  # fmt: skip
    form = pointbypoint_format(event, "WTA" if "wta" in file else "ATP", "Main")

    def points(season) -> Serves:
        # A day's matches are known at noon of the next, as their results are.
        until = (season.cutoff - RELEASE).astimezone(zone_).date()
        until += timedelta(days=at(until) + RELEASE <= season.cutoff)
        return tennis.counted(history, season.competition.ids, until, rules=form)

    return Place(
        "tennis", rules.key, title,
        "Real matches from a public archive of tennis points (ppaulojr/tennis_pointbypoint). "
        "Each day is projected from the points won on serve and return in the 52 weeks before, by "
        "a formula. Its chances have not been tested.",
        TENNIS_RULES, open=open_, provider=points, start=at(began.date(), 12), end=at(
            last + timedelta(days=1), 12), names=_called(rules), back=3,
        rebuilt="Put together from an archive. When each result could be read is an estimate",
        told=(
            "The file has the day of each match and not the hour. Each is put at one in the "
            "afternoon there",
            "The draw was put together from who met whom. Who was on which line is not on file, so "
            "the two halves of every part of it stand by name",
            *([f"{'One match' if gone == 1 else f'{gone} matches'} of the first round "
               f"{'is' if gone == 1 else 'are'} not on file. The file leaves out what ended early, "
               "so whoever won goes on as if by a bye"] if gone else []),
        ),
        lacks={"players": "a draw has nobody but its players",
               "actions": "the points of each match are not read from this archive here"},
    )  # fmt: skip


def _called(rules) -> dict[str, str]:
    return {t.id: t.name or t.id for t in rules.teams}


def evening(path: Path, day: str, *, data, plays) -> Place:
    """A past night of the NBA put together again, from noon of the day to its last game.

    It is made from what the source showed after the games. Each play
    has the time it happened, and when it could be read is an estimate.
    What was told during the night and corrected since is not in it.
    """
    from .night import ZONE
    from .night import archived as saved

    folders = [plays] if isinstance(plays, (str, Path)) else list(plays)
    name = f"{datetime.fromisoformat(day):%Y%m%d}.gz"
    folder = next((f for f in folders if (Path(f) / name).is_file()), None)
    if folder is None:
        raise Unsupported(f"no list of the games of {day} is in {', '.join(map(str, folders))}")
    with Ledger(path) as ledger:
        made = saved(ledger, day, data=data, plays=folder, scale=SCALE, home=HOME)
        open_ = _again(made.records, path)
    date = datetime.fromisoformat(day)
    known = _players(data, date.year + (date.month >= 9), folders)
    return Place(
        "basketball", made.records.competition.key, made.title, made.note, BASKETBALL_RULES,
        open=open_, provider=unsure, start=instant(date.replace(hour=12, tzinfo=ZONE)),
        end=made.end, opening=made.start + (made.end - made.start) * 0.6,
        rebuilt="Put together from files saved after the games. When each play could be read is an "
                "estimate",
        lacks={"results": "a game is over by its own plays. No result is on record that night"},
        **{**known, "names": {**made.names, **made.actors, **known["names"]}},
    )  # fmt: skip


def _again(records, path: Path) -> Callable[[], Records]:
    """The same records opened again, since each thread needs its own."""
    competition, (one,) = records.competition, records.sources
    return lambda: Records(competition, [replace(one, ledger=Ledger(path))])


def _players(data, year, plays) -> dict:
    folders = [plays] if isinstance(plays, (str, Path)) else list(plays)
    if KEPT is not None:
        from .cache import files

        # Every file the players are read from, by its bytes.
        held = sorted(Path(data).glob(f"*-{int(year)}.parquet"))
        asked = [int(year), files(held), files(folders)]
        found, told = KEPT.get("people", asked)
        if found:
            return told
        return KEPT.put("people", asked, _read_players(data, year, folders))
    return _read_players(data, year, folders)


def _read_players(data, year, plays) -> dict:
    told = people.basketball(data, year, plays=plays)
    return {
        "people": dict(
            lines=tuple(told.lines.values()),
            reports=tuple(r for held in told.reports.values() for r in held),
            floors=tuple(told.floors.values()), names=told.names, regulation=told.regulation,
            note=told.note,
        ),
        "names": told.names, "numbers": told.numbers,
    }  # fmt: skip


__all__ = ["archived", "evening", "exhibit", "invented", "league", "learned", "unsure"]
