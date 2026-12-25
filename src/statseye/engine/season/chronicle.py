"""A whole season replayed, a day at a time, as plain data for one page.

``gather`` projects a season each day from what was known that day, and
says what moved every team's chances: each result put in on its own, in
the order they were told, first for what it did to the table and then
for what it said of the two sides' strength. One that was corrected goes
in again for each correction. The shares add up to the change. So a
chance can be taken apart into the opening one and the games since, and
each game into the possessions that decided it and the actions on record.

It is a replay and grades nothing. The archive's season is put together
from files saved later, and what it lacks is said in the document.
"""

import json
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from functools import cache
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

from ...core import Fact, Scope, canonical, digest, stamp
from ..future import EventKey, Unsupported
from ..grammar import current
from ..rules import BASKETBALL_RULES
from ..semantics import readings
from ..trajectory import play
from ..translate import espn_basketball, espn_cast
from ..units import units
from .change import _news
from .competition import REGULAR
from .dashboard import (
    _apart,
    _asked,
    _field,
    _focus,
    _item,
    _mark,
    _moment,
    _point,
    _projection,
    _provider,
    _share,
    _source,
    _wins,
)
from .explore import _round, describe
from .night import _saved, _sides, _written
from .page import render
from .providers import Strengths
from .questions import opponents
from .refresh import refresh
from .snapshot import Fixture, Result
from .story import Attacks
from .timeline import UNUSABLE, Records, Source, Word, _plays

FORMAT = 1
LOOK = 7
"""Days from one time that everything is asked to the next."""
LAB = 3
"""Games of the scenario laboratory at each of them."""
SWINGS = 4
"""Possessions kept of each game: those that moved it most."""
OUTS = 6
"""Teams named of those that may put a team out."""
WAITING = 12
"""Days whose questions are worked on at once, before the next is projected."""


class Told(NamedTuple):
    """What is on record of how a game went."""

    actions: tuple
    source: str
    key: str
    """The game's ID there."""
    names: dict
    """What to call those the actions name."""


@dataclass(frozen=True)
class Year:
    """The records of one season, the chances to project it with, and how its games went."""

    records: Records
    provider: object
    """A provider, or a function from the season as read to one."""
    start: datetime
    end: datetime
    """The first day's time of asking, and the last's."""
    title: str
    note: str
    invented: bool
    games: Callable[[str], Told | None]
    """A game's actions by its ID here, or None where none are kept."""
    possessions: Callable[[object], object]
    """From a provider of the season, one that plays a game possession by possession."""
    planned: tuple[str, ...] = ()
    """What was made to go wrong, in an invented season."""
    lacks: tuple[str, ...] = ()
    """What is not in the records, for the reader."""
    hours: bool = True
    """Whether the records tell when on its day a game was, and may tell how it went."""

    def days(self, every: int = 1) -> list[datetime]:
        """The times to project, this many days apart by the competition's own clock."""
        if every < 1:
            raise ValueError("every is a number of days, one or more")
        zone, found = ZoneInfo(self.records.competition.zone), []
        at = self.start.astimezone(zone)
        while at <= self.end:
            found.append(at.astimezone(self.start.tzinfo))
            # The same time on the clock, also where the clocks have changed.
            at = datetime.combine(at.date() + timedelta(days=every), at.timetz(), tzinfo=zone)
        return found if found[-1] == self.end else [*found, self.end]

    def projector(self, **how):
        from .timeline import Projector

        return Projector(self.records, self.provider, **how)


# Made up.


def invented(ledger, season=None, *, provider=None, seed: int = 7) -> Year:
    """A whole invented season, played out once and written down as results came in.

    Every game is played possession by possession by ``provider``. The
    season is projected by another, which knows none of that and learns
    from the results alone, as it would have to of a real one. What goes
    wrong, in a season with games enough for it:

    - a result is told with its sides the wrong way round, and put right
      four days later
    - one is two points out until the next day
    - one is not heard of for two days
    - a game is put off for three days on the day it was to be played
    """
    from .synthetic import four, strengths

    if ledger.watermark:
        raise ValueError("a season to replay goes into a new ledger of its own")
    if season is None:
        season = four(-1)
    if any(f.status != "upcoming" for f in season.fixtures):
        raise Unsupported("a season to replay from its first day has no game played yet")
    rules = season.competition
    if provider is None:
        told = strengths().rating
        provider = Attacks.rated(
            {t: told[t] for t in rules.ids}, home=2.5, note="invented, and kept from the forecasts"
        )
    scope = Scope(rules.sport, rules.key, rules.season)
    source = Source(
        ledger, scope, "invented", stage=lambda id, value: (value.get("stage", REGULAR),
                                                            value.get("stage", REGULAR) == REGULAR),
        rules=BASKETBALL_RULES,
    )  # fmt: skip

    @cache
    def acted(id: str, home: str, away: str, stage: str, starts: datetime) -> tuple:
        f = Fixture(id, stage, home, away, "upcoming", starts)
        return play(
            BASKETBALL_RULES, _plays(provider, season, f),
            EventKey(scope.sport, scope.competition, scope.season, id),
            seed=seed, slot=f"{id} as it was played",
        ).actions  # fmt: skip

    def ended(f: Fixture) -> Result:
        *_, last = readings(BASKETBALL_RULES, acted(f.id, *f.sides, f.stage, f.starts))
        return Result.score(last.state.home, last.state.away)

    known, planned = min(f.starts for f in season.fixtures) - timedelta(days=30), []
    order = sorted(season.remaining, key=lambda f: (f.starts, f.id))
    said = dict(scope=scope, source="invented", basis="recorded")
    facts, played, late = [], [], timedelta(hours=3)
    wrong, out, silent, off = (
        order[k].id if len(order) > 8 else None
        for k in (2, len(order) // 3, len(order) // 2, 2 * len(order) // 3)
    )

    def listed(f, at, revision=1):
        told = {"participants": list(f.sides), "starts_at": stamp(f.starts),
                "status": "scheduled", "stage": f.stage}  # fmt: skip
        return Fact(event_id=f.id, kind="schedule", revision=revision, received_at=at,
                    value=told, **said)  # fmt: skip

    def result(f, home, away, at, revision=1):
        return Fact(event_id=f.id, kind="result", revision=revision, received_at=at,
                    value={"score": {f.home: home, f.away: away}}, **said)  # fmt: skip

    for f in order:
        facts.append(listed(f, known))
        if f.id == off:
            before, f = f, replace(f, starts=f.starts + timedelta(days=3))
            facts.append(listed(f, before.starts - timedelta(hours=10), 2))
            planned.append(f"{f.id}: it is put off for three days on the day it was to be played")
        won = ended(f)
        home, away, at = won.home, won.away, f.starts + late
        if f.id == wrong:
            facts += [result(f, away, home, at), result(f, home, away, at + timedelta(days=4), 2)]
            planned.append(f"{f.id}: the wrong side is said to have won, and put right in 4 days")
        elif f.id == out:
            more = (2, 0) if home > away else (0, 2)
            facts += [result(f, home + more[0], away + more[1], at),
                      result(f, home, away, at + timedelta(days=1), 2)]  # fmt: skip
            planned.append(f"{f.id}: its score is two points out until the next day")
        elif f.id == silent:
            facts.append(result(f, home, away, at + timedelta(days=2)))
            planned.append(f"{f.id}: its result is not heard of for two days")
        else:
            facts.append(result(f, home, away, at))
        played.append(replace(f, status="settled", result=won))
    after = max(f.starts for f in played)
    for f in _postseason(replace(season, fixtures=tuple(played)), after, ended, seed):
        facts += [listed(f, f.starts - timedelta(hours=20)),
                  result(f, f.result.home, f.result.away, f.starts + late)]  # fmt: skip
        played.append(f)
    ledger.append(facts, provenance={"writer": "statseye invented season", "simulated": True})
    held = {f.id: f for f in played}
    zone = ZoneInfo(rules.zone)
    noon = lambda t: datetime.combine(t.astimezone(zone).date(), time(12), tzinfo=zone)  # noqa: E731
    first, last = (pick(f.starts for f in played) for pick in (min, max))
    utc = first.tzinfo

    def games(id: str) -> Told | None:
        f = held.get(id)
        if f is None:
            return None
        rows = acted(f.id, *f.sides, f.stage, f.starts)
        return Told(tuple(_written(rows, f.starts + timedelta(minutes=4))), "invented", id, {})

    return Year(
        Records(rules, [source]),
        lambda now: Strengths.learned(now, scale=13.0, home=2.0),
        noon(first).astimezone(utc), noon(last + timedelta(days=1)).astimezone(utc),
        title="An invented season",
        note="Every team, player and result here is made up. The games were played once by chances "
             "that the forecasts are not told. They learn from the results alone, beginning with "
             "every team alike.",
        invented=True, games=games, possessions=_possessions, planned=tuple(planned),
    )  # fmt: skip


def _possessions(provider):
    """Ratings as a formula turns them into possessions. The doubt about them is left out."""
    if hasattr(provider, "policy"):
        return provider
    return Attacks.rated(provider.rating, home=provider.home, note=provider.note)


def _postseason(season, after: datetime, ended, seed: int) -> Iterable[Fixture]:
    """The bracket's games one after another, each between the sides the results before it left."""
    bracket, at = season.competition.bracket, after
    if bracket is None:
        return
    wins: dict[str, dict[str, int]] = {tie.key: {} for tie in bracket.ties}
    over = lambda tie: max(wins[tie.key].values(), default=0) >= tie.needed  # noqa: E731
    ties = {tie.key: tie for tie in bracket.ties}
    while not all(over(tie) for tie in bracket.ties):
        at += timedelta(days=2)
        # Who meets is certain once the ties before are over, so any one path tells it.
        path = season.simulate(1, seed=seed).path(0)
        ready = {
            tie.key for tie in bracket.ties
            if not over(tie) and all(over(ties[s.tie]) for s in (tie.a, tie.b) if hasattr(s, "tie"))
        }  # fmt: skip
        for k, told in enumerate(path.series):
            if told.tie not in ready:
                continue
            tie = ties[told.tie]
            n = sum(wins[tie.key].values())
            home, away, _ = told.games[n]
            f = Fixture(f"{tie.key.replace(' ', '-')}-game-{n + 1}", tie.stage, home, away,
                        "upcoming", at + timedelta(minutes=30 * (k % 6)),
                        counts=False, basis="synthetic")  # fmt: skip
            won = ended(f)
            f = replace(f, status="settled", result=won)
            side = home if won.winner > 0 else away
            wins[tie.key][side] = wins[tie.key].get(side, 0) + 1
            season = replace(season, fixtures=(*season.fixtures, f))
            yield f


# Put together from files.


def archived(
    ledger, year: int | str, *, data, plays=None, scale: float = 13.0, home: float = 2.0,
    before: int = 1,
) -> Year:  # fmt: skip
    """A past season of the NBA from the local archive, with the saved play lists where there are.

    Its chances are the repository's rating filter read off each day
    from the results known by then, with the parameters given here and
    none fitted. It starts from this many seasons ``before``, as the
    filter carries a rating over a summer. With none every team begins
    alike. ``plays`` is a folder of saved play lists, or several. A game
    in more than one is read from the first.
    """
    from . import nba

    if ledger.watermark:
        raise ValueError("a season to replay goes into a new ledger of its own")
    if before < 0:
        raise ValueError("before is a number of seasons")
    folders = [] if plays is None else [plays] if isinstance(plays, (str, Path)) else list(plays)
    whole = nba.archive(data, year)
    earlier = [nba.archive(data, int(year) - k) for k in range(before, 0, -1)]
    rules = whole.competition
    scope = Scope(rules.sport, rules.key, rules.season)
    said = dict(scope=scope, source="archive", basis="estimated", revision=1)
    begins = min(f.starts for f in whole.fixtures if f.stage == REGULAR)
    facts = []
    for f in whole.fixtures:
        # The archive never says when a date was set. Who meets later is known once they do.
        known = begins - timedelta(days=30) if f.stage == REGULAR else f.starts
        facts.append(Fact(event_id=f.id, kind="schedule", ready_at=known,
                          value={"participants": list(f.sides), "starts_at": stamp(f.starts),
                                 "status": "scheduled", "neutral": f.neutral}, **said))  # fmt: skip
        if f.result is not None:
            facts.append(Fact(event_id=f.id, kind="result", ready_at=f.starts + nba.RELEASE,
                              value={"score": {f.home: f.result.home, f.away: f.result.away}},
                              **said))  # fmt: skip
    ledger.append(facts, provenance={"writer": "statseye archived season", "season": str(year)})
    source = Source(
        ledger, scope, "archive", stage=lambda id, value: nba.stage(id), mode="historical"
    )
    zone, held = ZoneInfo(rules.zone), {f.id: f for f in whole.fixtures}
    noon = lambda t, n=0: datetime.combine(  # noqa: E731
        t.astimezone(zone).date() + timedelta(days=n), time(12), tzinfo=zone
    ).astimezone(begins.tzinfo)

    @cache
    def saved(date) -> dict:
        found = {}
        for folder in folders:
            try:
                held = _saved(Path(folder), date)
            except FileNotFoundError:
                continue
            for name, s in held.items():
                found.setdefault(_sides(s), (name, s))
        return found

    def games(id: str) -> Told | None:
        f = held.get(id)
        if f is None:
            return None
        name, summary = saved(f.starts.astimezone(zone).date()).get(f.sides, (None, None))
        if name is None:
            return None
        key = EventKey(scope.sport, scope.competition, scope.season, f.id)
        people = {p["id"]: p["name"] for p in espn_cast(summary)["players"]}
        return Told(tuple(espn_basketball(summary, key, keys=True)), "archive", name, people)

    return Year(
        Records(rules, [source]),
        lambda now: Strengths.learned(now, scale=scale, home=home, before=earlier),
        noon(begins), noon(max(f.starts for f in whole.fixtures if f.result is not None), 1),
        title=f"The NBA season of {int(year) - 1}–{str(year)[2:]}",
        note="Real games, replayed from files saved after them. Each day is projected from the "
             "results known by then. The chances are supplied and have not been tested, and "
             "nothing here grades them.",
        invented=False, games=games, possessions=_possessions,
        lacks=(
            "when a result could be read: it is taken as known twelve hours after the game began",
            "when each date was set: the dates are those the games were played on in the end",
            "corrections: the files hold only what was told last, so none can be shown",
            "who was injured or rested: the chances go by results alone",
        ),
    )  # fmt: skip


# The document.


def gather(
    year: Year, projector, *, every: int = 1, look: int = LOOK, focus: str | None = None,
    until: datetime | None = None, workers: int = 4, tell: Callable[[str], None] = lambda text: None,
) -> dict:  # fmt: skip
    """The season projected day by day, with all the page shows of it, as plain data.

    Every ``look`` days everything is asked: the table, the routes, who
    meets whom, and what the next games would do. ``until`` stops the
    replay at a time. ``tell`` hears of progress.
    """
    if projector.projections:
        raise ValueError("give a projector that has projected nothing yet")
    if look < 1:
        raise ValueError("look is a number of days, one or more")
    rules = projector.records.competition
    if rules.draws:
        raise Unsupported("the page is for games that somebody wins")
    if focus:
        focus = rules.team(focus).id
    days = [t for t in year.days(every) if until is None or t <= until]
    body, before, main, waiting = {}, None, [], []
    table, steps, looks = {t: {"wins": [], "seed": []} for t in rules.ids}, {}, []
    if projector.records.given:  # Said only where there are any.
        for held in table.values():
            held["given"] = []
    with ThreadPoolExecutor(workers) as pool:
        for n, at in enumerate(days):
            p = projector.at(at)
            if n % max(1, len(days) // 20) == 0:
                tell(f"{stamp(at)[:10]}, day {n + 1} of {len(days)}")
            if p.refused:
                for held in table.values():
                    for told in held.values():
                        told.append(None)
                continue
            future = projector.future(p)
            rows = {r["team"]: r for r in future.standings()}
            for t, held in table.items():
                held["wins"].append(rows[t]["wins"])
                held["seed"].append(rows[t].get("seed"))
                if "given" in held:
                    held["given"].append(rows[t].get("given", 0))
            if before is None:
                asked = list(_asked(future, rules.ids[0]))
                main = [a for a in ("champion", _field(rules)) if a in asked] or asked[:1]
                body = {"questions": asked, "main": main, "provider": _provider(projector, p)}
            else:
                # Read here, since a ledger belongs to one thread.
                told = projector.records.results(before.season, future.season)
                waiting.append((n, pool.submit(_steps, before, future, year.provider, main, told)))
            if not looks or n - looks[-1][0] >= look or n == len(days) - 1:
                looks.append((n, pool.submit(_look, future, main)))
            before = future
            # A day's seasons are let go of once nothing is being asked of them.
            for _, job in waiting[:-WAITING]:
                job.result()
    if before is None:
        raise Unsupported("there is no day of this season that can be projected")
    steps = {n: job.result() for n, job in waiting}
    tell("following each game possession by possession")
    games = _round(_games(year, projector, days), 5)
    body |= {
        "format": FORMAT,
        "title": year.title,
        "note": year.note,
        "invented": year.invented,
        "planned": list(year.planned),
        "lacks": [*year.lacks, *_untold(games)],
        "competition": describe(rules),
        "zone": rules.zone,
        "draws": projector.draws,
        "seed": projector.seed,
        "every": every,
        "sources": [_source(s) for s in projector.records.sources],
        "teams": list(rules.ids),
        "games": games,
        "projections": [_projection(p, games) for p in projector.projections],
        "chances": {
            t: {w: [_point(p, t, w) for p in projector.projections] for w in body["questions"]}
            for t in rules.ids
        },
        "table": table,
        "steps": [
            {"projection": n, **_packed(told, rules.ids)} for n, told in sorted(steps.items())
        ],
        "looks": [{"projection": n, **job.result()} for n, job in looks],
        "found": [_mark(projector, *told) for told in projector.found],
        "now": _now(projector, main),
        "kept": {"swings": SWINGS},
    }
    if not year.hours:  # Said only where it is so.
        body["hours"] = False
    body["focus"] = focus or _focus(body, None)
    body = json.loads(json.dumps(_round(body), allow_nan=False))
    return {"id": digest(canonical(body)), **body}


def _words(before, after, news, told) -> tuple[list, dict]:
    """Every result to put in, in the order it was told, and what of the news is no result.

    ``told`` is what ``Records.results`` says was told in between. The
    last word on each game is what the later season holds of it, and
    where that is not among them it is put there.
    """
    found, last = list(told), {}
    for n, w in enumerate(found):
        last[w.fixture.id] = n
    others: dict[str, set] = {k: set(v) for k, v in news.items() if k not in ("revisions", "results", "points")}  # fmt: skip
    for f in (x for kind in ("revisions", "results") for x in news[kind].values() if x is not None):
        n = last.get(f.id)
        was = before.season._by_id.get(f.id)
        if n is not None and found[n].fixture.result == f.result:
            found[n] = found[n]._replace(fixture=f)
        elif n is not None or was is None or was.result != f.result:
            at = after.season.cutoff
            found.append(Word(at if n is not None or f.known_at is None else f.known_at, f))
        else:
            others["schedule"].add(f.id)  # The same result, of a game that is listed another way.
    found.sort(key=lambda w: (w.at, w.fixture.starts or w.at, w.fixture.id))
    return found, others


def _steps(before, after, provider, main: Sequence[str], told: Iterable[Word] = ()) -> dict:
    """What each piece of news moved every team's chances, from one projection to the next.

    The results are put in one by one in the order they were told, and
    each correction of one is a piece of its own, however soon it came.
    ``told`` has them all. Without it there is only what the two seasons
    show, the last word on each game. For each: what it did with the
    chances of every other game left as they were, what it would have
    done with the other side winning by the same score, and what the
    strengths learned from it did. Whatever else changed comes last. A
    provider that finds its own settings (``keeping``) holds those of
    ``before`` until then, so what other settings did is told apart from
    any result. So is what it learned from results of other competitions
    (``elsewhere``), which is a step after all results of this one. Points taken away or given
    since are pieces too, after the results, and move the table alone.
    """
    teams, made = after.competition.ids, provider if callable(provider) else None
    if hasattr(provider, "keeping"):
        made = provider.keeping(before.provider)
    asked = {w: {t: _asked(after, t)[w] for t in teams} for w in main}
    news = _news(before.season, after.season, before.provider.id != after.provider.id)
    words, others = _words(before, after, news, told)
    play = set(before.plan.play) | set(after.plan.play)
    live = after.plan.live

    def season(now, *fixtures, without=None):
        held = {f.id: f for f in now.fixtures if f.id != without}
        held.update({f.id: f for f in fixtures})
        return replace(now, cutoff=after.season.cutoff, fixtures=tuple(held.values()))

    def played(last, now, chances):
        status = {f.id: f.status for f in now.fixtures}
        how = dict(
            provider=chances, partial=after.plan.partial,
            live={id: law for id, law in live.items() if status.get(id) == "in_progress"},
            play=tuple(id for id in sorted(play) if status.get(id) == "unresolved"),
        )  # fmt: skip
        return refresh(last, now, **how)[0]

    def shares_of(future):
        return {w: {t: _share(future, e) for t, e in events.items()} for w, events in asked.items()}

    now, last, was, found = before.season, before, shares_of(before), []
    chances = before.provider
    for at, f, listed in words:
        held = now._by_id.get(f.id)
        # One that was taken back and is told again is a result like the first.
        kind = "results" if held is None or held.result is None else "revisions"
        step = {"fixture": f.id, "kind": kind, "at": stamp(at),
                "winner": f.result and f.result.winner,
                "score": None if f.result is None or f.result.home is None
                else [f.result.home, f.result.away],
                "sides": list(f.sides), "listed": listed}  # fmt: skip
        now = season(now, f) if listed else season(now, without=f.id)
        try:
            table = played(last, now, chances)
        except (Unsupported, ValueError) as why:
            # No season can be played from what was said then. What it did is in what comes next.
            found.append({**step, **_effects(was, was, was, None), "why": str(why)})
            continue
        mid = shares_of(table)
        flipped = None
        if kind == "results" and f.result and f.result.winner:
            r = f.result
            swapped = Result(-r.winner) if r.home is None else Result.score(r.away, r.home)
            try:
                flipped = shares_of(played(last, season(now, replace(f, result=swapped)), chances))
            except (Unsupported, ValueError):
                flipped = None  # It cannot have gone the other way and what came after have been.
        if made is None:
            end, last = mid, table
        else:
            chances = made(now)
            last = played(table, now, chances)
            end = shares_of(last)
        found.append({**step, **_effects(was, mid, end, flipped)})
        was = end
    for given in news["points"].values():
        now = replace(season(now), given=(*now.given, given))
        step = {"fixture": None, "kind": "points", "at": given.known_at and stamp(given.known_at),
                "news": {"points": [[given.team, given.points]]}}  # fmt: skip
        try:
            last = played(last, now, chances)
        except (Unsupported, ValueError) as why:
            found.append({**step, **_effects(was, was, was, None), "why": str(why)})
            continue
        end = shares_of(last)
        found.append({**step, **_effects(was, end, end, None)})
        was = end
    if hasattr(provider, "elsewhere"):
        chances = provider.elsewhere(before.provider, after.season)
        if chances is not None:
            try:
                end = shares_of(played(last, season(now), chances))
                rest = _effects(was, was, end, None)
                if any(rest["by"].values()):
                    found.append({"fixture": None, "kind": "elsewhere", **rest,
                                  "news": {"elsewhere": ["results"]}})  # fmt: skip
                    was = end
            except (Unsupported, ValueError):
                pass  # What they did is in what comes next.
    end = shares_of(after)
    rest = _effects(was, end, end, None)
    if any(rest["by"].values()):
        others = {k: sorted(v) for k, v in others.items()}
        known = {w.fixture.id for w in words}
        taken = [id for id, f in news["revisions"].items() if f is None and id not in known]
        found.append({"fixture": None, "kind": "other", **rest,
                      "news": {**{k: v for k, v in others.items() if v and k != "provider"},
                               **({"taken back": taken} if taken else {}),
                               **({"settings": ["found again"]}
                                  if hasattr(provider, "keeping") else {})}})  # fmt: skip
    return {"from": stamp(before.season.cutoff), "steps": found}


def _effects(was, mid, end, flipped) -> dict:
    """For each question and team it touches: by the table, by strength, the other way, errors.

    The last two are the sampling error of the whole effect and that of
    the difference between the two ways the game could go.
    """
    found: dict = {}
    for what, teams in was.items():
        held = {}
        for t, one in teams.items():
            two, three = mid[what][t], end[what][t]
            other = None if flipped is None else flipped[what][t]
            if None in (one[0], two[0], three[0]):
                continue
            row = [
                two[0] - one[0], three[0] - two[0],
                None if other is None or other[0] is None else other[0] - one[0],
                _apart(one, three),
                None if other is None or other[0] is None else _apart(other, two),
            ]  # fmt: skip
            if any(abs(x or 0) >= 5e-7 for x in row[:3]):
                held[t] = row
        found[what] = held
    return {"by": found}


def _packed(told: dict, teams: Sequence[str]) -> dict:
    """The same with each effect a row of whole millionths, led by the team's place in the list.

    A season has some hundred thousand of them, and the page holds them all.
    """
    at = {t: i for i, t in enumerate(teams)}
    part = lambda x: None if x is None else round(1e6 * x)  # noqa: E731
    return told | {
        "steps": [
            step | {"by": {what: [[at[t], *map(part, row)] for t, row in held.items()]
                           for what, held in step["by"].items()}}
            for step in told["steps"]
        ]
    }  # fmt: skip


def _look(future, main) -> dict:
    """Everything asked of one day: the table, the routes, the opponents and the next games."""
    told = _moment(future, main, None, most=LAB)
    rules = future.competition
    for held in told["exits"].values():
        held["more"] += len(held["by"][OUTS:])
        held["by"] = [{k: e[k] for k in ("opponent", "chance", "meets")} for e in held["by"][:OUTS]]
    if rules.bracket is not None:
        told["opponents"] = {t: _met(future, t) for t in rules.ids}
        told["example"] = {t: _example(future, t) for t in rules.ids}
    provider = future.provider
    if isinstance(provider, Strengths):
        told["strength"] = {
            t: [provider.rating[t], (provider.error or {}).get(t)] for t in rules.ids
        }
    return told


def _met(future, team: str, most: int = 5) -> dict:
    try:
        told = opponents(future, team)
    except Unsupported:
        return {}
    return {
        round: {"reaches": met.reaches, "through": met.through,
                "by": [list(m) for m in met.by[:most]],
                "more": max(0, len(met.by) - most)}
        for round, met in told.items()
    }  # fmt: skip


def _example(future, team: str) -> dict | None:
    """The first simulated season in which a team wins the title, and how it went there."""
    try:
        draw = future.first_draw(future.team(team).champion)
    except Unsupported:
        return None
    path, i = future.path(draw), future.plan.at[team]
    series = []
    for s in path.series:
        if team in (s.a, s.b) and s.length:
            won = sum(g[2] == team for g in s.games)
            series.append([s.round, s.b if s.a == team else s.a, won, len(s.games) - won,
                           s.observed])  # fmt: skip
    held = future._held
    return {
        "draw": draw,
        "wins": int(held["wins"][draw, i]),
        "seed": int(held["seed"][draw, i]) if "seed" in held else None,
        "series": series,
    }


def _now(projector, main) -> dict:
    """Each projection that rested on a result since corrected, with the results as told now."""
    marks, found = projector.marks(), {}
    for n, p in enumerate(projector.projections):
        if p.refused or p.id not in marks or not marks[p.id].matters:
            continue
        try:
            future = projector.retold(p)
        except Unsupported as why:
            found[str(n)] = {"refused": str(why)}
            continue
        told = {}
        for t in future.competition.ids:
            events = _asked(future, t)
            told[t] = {w: _share(future, events[w])[0] for w in main}
        found[str(n)] = told
    return found


# The games themselves.


def _games(year: Year, projector, days) -> dict:
    """Every game that was listed: what was said of it and when, and what decided it."""
    first, last = (projector.records.read(t) for t in (days[0], days[-1]))
    words = [Word(f.known_at, f) for f in first.season.fixtures if f.result]
    words += projector.records.results(first.season, last.season)
    heard: dict[str, list] = {}
    for at, f, _ in words:
        r = f.result
        score = None if r is None or r.home is None else [r.home, r.away]
        heard.setdefault(f.id, []).append([stamp(at), score, r and r.winner])
    found, at = {}, {p.id: p for p in projector.projections}
    good = [p for p in at.values() if not p.refused]
    made: dict[str, object] = {}
    for f in last.season.fixtures:
        row = {
            "home": f.home, "away": f.away, "stage": f.stage,
            "starts": None if f.starts is None else stamp(f.starts),
            "results": heard.pop(f.id, []),
        }  # fmt: skip
        found[f.id] = row
        listed = dict(f.listed)
        for feed in last.feeds:
            id = listed.get(feed.source)
            if id is None:
                continue
            dates = [x for x in feed.view.changes(last.season.cutoff, kind="schedule", event_id=id)
                     if x.source == feed.source and not x.withdrawn]  # fmt: skip
            if len(dates) > 1:
                row["dates"] = [[stamp(x.available_at), x.data["starts_at"]] for x in dates]
            break
        if f.status != "settled" or not row["results"]:
            continue
        # The strengths are those of the last projection made before it began.
        then = [p for p in good if f.starts is None or p.at <= f.starts]
        if not then:
            continue
        p = then[-1]
        told = year.games(f.id)
        if told is None:
            continue
        if p.id not in made:
            made.clear()
            made[p.id] = year.possessions(projector._provided(_read(projector, p)))
        try:
            row["told"] = _decided(last.season, made[p.id], f, told)
        except UNUSABLE as why:
            row["unreadable"] = str(why)
    for f in (w.fixture for w in words if w.fixture.id in heard):
        # It had a result once, and no source lists it any more.
        found[f.id] = {"home": f.home, "away": f.away, "stage": f.stage, "gone": True,
                       "starts": f.starts and stamp(f.starts), "results": heard[f.id]}  # fmt: skip
    return found


def _untold(games: dict) -> list[str]:
    """Which games that were played have no actions on record, in words."""
    days = sorted(g["starts"][:10] for g in games.values()
                  if any(r[2] is not None for r in g["results"])
                  and not {"told", "unreadable", "gone"} & set(g))  # fmt: skip
    if not days:
        return []
    many = f"{len(days)} games" if len(days) > 1 else "one game"
    when = f"from {days[0]} to {days[-1]}" if len(days) > 1 else f"on {days[0]}"
    return [f"the play lists of {many} {when}: they can be traced to their results and no further"]


def _read(projector, p):
    return projector.records.read(p.at, p.record["watermarks"]).season


class Followed(NamedTuple):
    """A game's actions with the home side's chance after each, and what each possession did."""

    start: float
    rows: list
    """Each reading of the game, with the chance then."""
    possessions: list
    """How far each moved the chance, the possession itself and the actions put down to it."""


def shares(rules, actions) -> list[tuple]:
    """Each possession of a game, as the units say, with the actions put down to it.

    One in which nobody acted before time ran out has the end of the
    period, and the last one of all has whatever is told after it.
    """
    level, at, found = units(rules, actions).level("possession"), 0, []
    closing = ("period_end", "end")
    for k, unit in enumerate(level):
        upto, after = unit.last, level[k + 1] if k + 1 < len(level) else None
        if after is None:
            upto = actions[-1].sequence
        elif not unit.actions:
            upto = next((a.sequence for a in actions[at:] if a.kind in closing), 0)
        elif not after.actions:
            # The period ran out on the one after it, and not on this one.
            ends = (a.sequence for a in actions[at:] if a.kind in closing)
            upto = min(upto, next(ends, upto + 1) - 1)
        first = at
        while at < len(actions) and actions[at].sequence <= upto:
            at += 1
        found.append((unit, list(actions[first:at])))
    return found


def followed(rules, policy, actions) -> Followed:
    """A game one possession at a time, as far as its actions go.

    What a possession did is the chance when it ended less the chance
    when the one before did. Who has the ball is read from the actions
    where the source does not say it, as it is for the seasons.
    """
    rows = [(r, _wins(policy, state, r.action)) for r, state in policy.along(rules, actions)]
    chance, start = {r.action.id: c for r, c in rows}, _wins(policy, rules.initial(), None)
    found, prior = [], start
    for unit, share in shares(rules, actions):
        held = [a for a in share if a.id in chance]
        if held:
            end = chance[held[-1].id]
            found.append((end - prior, unit, held))
            prior = end
    return Followed(start, rows, found)


def _decided(season, provider, f, told: Told) -> dict:
    """The home side's chance minute by minute, and the possessions that moved it most."""
    rules, actions = BASKETBALL_RULES, current(told.actions)
    start, rows, found = followed(rules, _plays(provider, season, f), actions)
    if not rows or not rules.terminal(rows[-1][0].state):
        raise ValueError("its actions do not end a game")
    state = {r.action.id: r.state for r, _ in rows}
    minutes, shown = [[0, start]], 0
    for r, c in rows:
        spent = rules.elapsed(r.state)
        if spent >= shown + 60 or r is rows[-1][0]:
            minutes.append([round(spent), c])
            shown = spent
    night = _Names(told.names)
    best = sorted(range(len(found)), key=lambda k: (-abs(found[k][0]), k))[:SWINGS]
    swings = []
    for k in sorted(best):
        moved, unit, held = found[k]
        after = state[held[-1].id]
        plain = [a for a in held if a.kind in ("score", "attempt", "turnover", "foul")] or held[-1:]
        swings.append({
            "n": unit.number, "side": unit.side, "by": moved, "period": after.period,
            "clock": after.clock, "home": after.home, "away": after.away,
            "at": stamp(held[-1].available_at),
            "items": [{x: v for x, v in _item(night, a).items() if v is not None}
                      for a in plain[-5:]],
        })  # fmt: skip
    return {
        "source": told.source,
        "key": told.key,
        "basis": sorted({a.basis for a in actions}),
        "actions": len(actions),
        "possessions": len(units(rules, actions).level("possession")),
        "opened": start,
        "minutes": minutes,
        "swings": swings,
        "score": [rows[-1][0].state.home, rows[-1][0].state.away],
    }


class _Names(NamedTuple):
    actors: dict


def save(body: dict, folder: str | Path) -> dict[str, Path]:
    """The document and its page in a folder. Neither needs the other, or a network."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    found = {"json": folder / "season.json", "page": folder / "season.html"}
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    found["json"].write_text(text + "\n", encoding="utf-8")
    found["page"].write_text(render(body, "chronicle.html"), encoding="utf-8")
    return found


__all__ = ["Told", "Year", "archived", "gather", "invented", "save"]
