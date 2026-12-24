"""A week on: three things said of one team on a day nobody chose, said again a week later, and
what moved the forecast in between.

    app.act({"do": "open"})
    app.act({"do": "first", "remembers": "no", "game": 0.6, "low": 38, "high": 46, "chance": 0.7})
    app.act({"do": "second", "amount": {"low": 40, "high": 46, "why": "they won all three"},
             "chance": {"keep": True}})
    app.answer("weekon", app.select())["data"]
    app.answer("weektold", app.select())["data"]
    app.act({"do": "ends"})                           # How that season ended, for all of them.

A number that is drawn deals a season that is over and a team of it. The day is the earliest one
of that season that somebody has not been past yet, of those ``travel.openings`` gives, which go
by the schedule as it was before the season began. The team is one that has a game in the seven
days after it and for whom the question is still open on that day. So nothing that came later has
a part in what is dealt, and nobody picked it for how it went.

Three things are asked together: the chance that they win their next game, a range for what they
end the table with (their wins, or their points where the table goes by those), and the chance of
one thing the season can end in for them. Then it is a week later. The results of that week are
told, and nothing of the forecast. What they end with and how the season ends are asked again:
each is kept or changed, with why. Only then are the forecast's own figures of both days told,
with what moved them: the games that were played, changes to the schedule, and how good the teams
are taken to be, worked out again. See ``insight.kinds``.

Both answers are kept, and each is held to what came. The game is over within the week. How the
season ended is told of no team by itself: it would tell something of every other team, and the
next one dealt in that season would be no test any more. It is told for all of them at once when
somebody asks how the season ended, and from then on that season is one they know.

The forecast's figures are set beside the answers and are not scored here: that is for a study
with its terms set down beforehand. What the forecast of the first day had in the seasons where
the game went the other way is told as well. That did not happen, so nothing is ever held
against it.

An answer counts as somebody's own where they said that they do not remember the season, had not
been later in it in a round or a question that was dealt, and had been shown no forecast of that
day or a later one. The others are kept and told as practice.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from math import fsum
from zoneinfo import ZoneInfo

from ...core import instant, stamp
from ..future import Unsupported
from . import challenge
from .blind import KNEW, _first
from .settle import NO, OPEN, YES, ahead, came_about, listed

STEPS = ("open", "first", "second", "ends", "shut")
DAYS = 7
"""How much later it is asked again, in days. Fewer where a competition is over sooner than that
would leave room for: see ``later``."""
LEVEL = 0.8
"""How sure somebody is asked to be that what they end with is inside their range."""
OUTCOMES = {
    "game": "their next game",
    "amount": "what they end the table with",
    "chance": "how the season ends for them",
}
"""What is asked, in the order it is asked. The first is settled within the week."""
AMOUNTS = {"wins": "games won when the table is done", "points": "points when the table is done"}
AGAIN = ("amount", "chance")
"""What is asked again a week on."""
WHY = {
    "remembered": "you said that you remember this season, or some of it",
    "later": "you had been later in this season already",
    "forecast": "a forecast of that day or a later one had been shown to you",
    "heard": "you had been told, in a question that was dealt, of something later that bears on it",
    "first": "the first answer was not your own",
}
"""Why an answer is not counted as somebody's own."""
MAIN = ("results", "schedule", "provider")
"""The kinds of news that are always told of, also where there was none. See ``insight.KINDS``."""


@dataclass
class Week:
    """One of these, as far as its steps have taken it."""

    id: int
    place: tuple[str, str, str, str]
    at: datetime
    to: datetime
    until: datetime
    """The end of the season, when what came of it is known."""
    known: dict[str, str]
    """What was known on each of the two days, by its name. See ``travel.known``."""
    team: str
    what: str
    game: str
    amount: str | None
    wall: str
    first: dict | None = None
    second: dict | None = None
    left: bool = False
    ended: bool = False
    """Whether somebody has been told how its season ended."""
    aided: dict = field(default_factory=dict)
    """Why each of the two answers is not somebody's own, by ``WHY``. None where it is."""

    @property
    def season(self) -> tuple[str, str, str]:
        return self.place[:3]

    @property
    def over(self) -> bool:
        return self.second is not None

    @property
    def stage(self) -> str:
        return "over" if self.over else "second" if self.first is not None else "first"

    @property
    def ask(self) -> dict:
        """The game, as ``challenge`` asks of games."""
        return {"kind": "games", "team": self.team, "games": [self.game], "least": 1}

    def take(self, step: Mapping, was: datetime | None, seen: datetime | None,
             heard: bool) -> None:  # fmt: skip
        """One more step of it. ``was`` is how far they had been in the season before it,
        ``seen`` the latest day a forecast of it had been shown to them, and ``heard`` whether a
        question that was dealt had told them of something later that bears on it."""
        do = step["do"]
        if do == "first":
            self.first = {k: step.get(k) for k in ("remembers", *OUTCOMES)} | {"wall": step["wall"]}
            self.aided["first"] = (
                "remembered" if step["remembers"] != "no"
                else "later" if was is not None and was > self.at
                else "forecast" if seen is not None and seen >= self.at
                else "heard" if heard else None
            )  # fmt: skip
        elif do == "second":
            self.second = {k: step.get(k) for k in AGAIN} | {"wall": step["wall"]}
            self.aided["second"] = (
                "first" if self.aided.get("first")
                else "later" if was is not None and was > self.to
                else "forecast" if seen is not None and seen >= self.at
                else "heard" if heard else None
            )  # fmt: skip
        elif do == "shut":
            self.left = True
        elif do == "ends":
            self.ended = True
        else:
            raise ValueError(f"step {step['n']} is of no kind that is known: {do!r}")

    def said(self, name: str, again: bool = False) -> dict | float | None:
        """An answer as it stood at first, or a week on: what was kept is the first one still."""
        first = (self.first or {}).get(name)
        if not again or first is None:
            return first
        given = (self.second or {}).get(name)
        if given is None:
            return None
        if given["keep"]:
            return first
        return given["chance"] if name == "chance" else {k: given[k] for k in ("low", "high")}


def begun(step: Mapping) -> Week:
    """A new one, from the step that dealt it."""
    return Week(
        step["weekon"], (*step["place"], step["season"], step["mode"]), instant(step["at"]),
        instant(step["to"]), instant(step["until"]),
        {step["at"]: step["known"], step["to"]: step["known_to"]}, step["team"], step["what"],
        step["game"], step["amount"], step["wall"],
    )  # fmt: skip


def all_(app) -> list[Week]:
    """Every one that was dealt, the earliest first."""
    from .travel import folded

    return folded(app.journal.steps, app._of)[3]


def on(app) -> Week | None:
    """The last one that was dealt, also when it is over, unless it was left or its season is not
    here as it was."""
    made = all_(app)
    last = made[-1] if made and not made[-1].left else None
    return last if last is not None and app.here(last) is not None else None


# Dealing.


def later(days: list[str]) -> int:
    """How many days on it is asked again, by the days a competition can be begun on. They go by
    the schedule as it was beforehand. It is a week where there are two weeks of them or more, and
    half of what there is in something shorter, such as a draw."""
    if not days:
        return DAYS
    span = (datetime.fromisoformat(days[-1]) - datetime.fromisoformat(days[0])).days
    return DAYS if span >= 2 * DAYS else max(1, span // 2)


def deal(app, salt: str, *, sport: str | None = None, competition: str | None = None) -> dict:
    """What a number deals: a season, a day of it, a team and what is asked of it.

    Days that somebody has been past already are dealt once there are no others.
    """
    from .travel import _noon, openings

    whole = {k: p for k, p in app.whole.items()
             if sport in (None, p.sport) and competition in (None, p.competition)}  # fmt: skip
    if not whole:
        raise KeyError(f"nothing of {competition or sport} is here")
    over = [k for k in _first(salt, whole) if app.decided(k)]
    if not over:
        raise Unsupported("no season here is over, so nothing could be said to have come of it")
    been, made = app.been, all_(app)
    for fresh in (True, False):
        for key in over:
            place = whole[key]
            zone = ZoneInfo(place.records.competition.zone)
            days = openings(place)
            # The earliest day nobody has been past. Where there is none, any, and it is practice.
            for day in days if fresh else _first(salt, days):
                day = datetime.fromisoformat(day).date()
                at, to = _noon(day, zone), _noon(day + timedelta(days=later(days)), zone)
                if to >= place.end or fresh is (key[:3] in been and been[key[:3]] > at):
                    continue
                # Nobody twice on one day, and nobody whose forecast of that day was shown.
                taken = {w.team for w in made if w.place == key
                         and (w.at == at or w.over and w.to >= at)}  # fmt: skip
                asked = _question(app._then(key, at), salt, app.decided(key), taken)
                if asked is None:
                    continue
                team, what, game, amount = asked
                return {
                    **app._stands(key, at), "at": stamp(at), "to": stamp(to),
                    "until": stamp(place.end), "known_to": app._said(key, stamp(to)),
                    "team": team, "what": what, "game": game, "amount": amount,
                }  # fmt: skip
    raise Unsupported("there is nothing of that to deal, or nothing that has not been dealt")


def _question(season, salt: str, ends: frozenset, taken: set) -> tuple | None:
    """A team of a season as it was known on a day, and what is asked of it: how its season
    ends, its next game and what it ends the table with. Nothing after that day has a part in it.

    Where there is a table and rounds after it, what is asked is whether they play in those. The
    rest is in an order that the drawn number decides. ``ends`` is what the season says the end
    of (see ``blind.decided``), and ``taken`` the teams that were dealt for this day before.
    """
    from .travel import questions

    rules = season.competition
    proper = rules.bracket is not None and rules.ranking is not None and (
        f"reaches {rules.bracket.field}")  # fmt: skip
    asks = [q["what"] for q in questions(rules) if q["what"] in ends]
    asks = [a for a in asks if a == proper] + _first(salt, [a for a in asks if a != proper])
    amount = None
    if rules.ranking is not None and "games" in ends:
        amount = "points" if rules.points is not None else "wins"
    for what in asks:
        for team in _first(salt, rules.ids):
            if team in taken or came_about(season, team, what) != OPEN:
                continue
            games = [f for f in ahead(season, team, DAYS) if None not in f.sides]
            if games:
                return team, what, games[0].id, amount
    return None


# The steps.


def steps_of(app) -> dict[str, Callable]:
    """The ``STEPS`` somebody can take, by name. Each gives what is written down of it."""

    def open_(sport=None, competition=None) -> dict:
        w = on(app)
        if w is not None and not w.over:
            raise Unsupported("one is on already. Finish it, or leave it")
        salt = app.salt()
        return {"weekon": len(all_(app)) + 1, "salt": salt,
                **deal(app, salt, sport=sport, competition=competition)}  # fmt: skip

    def first(remembers=None, game=None, low=None, high=None, chance=None) -> dict:
        w = _at(app, "first")
        if remembers not in KNEW:
            raise ValueError(f"say whether you remember how it went: {', '.join(KNEW)}")
        if (low is None) != (high is None):
            raise ValueError("a range has a low and a high end")
        if low is not None and w.amount is None:
            raise ValueError("no amount is asked of here")
        said = {"game": _chance(game), "amount": None if low is None else _range(low, high),
                "chance": _chance(chance)}  # fmt: skip
        if all(v is None for v in said.values()):
            raise ValueError("say at least one of them")
        return {"weekon": w.id, "remembers": remembers, **said}

    def second(amount=None, chance=None) -> dict:
        w = _at(app, "second")
        said = {}
        for name, given in (("amount", amount), ("chance", chance)):
            if w.first[name] is None:
                if given is not None:
                    raise ValueError("you said nothing of that at first, so there is nothing to "
                                     "say again")  # fmt: skip
                said[name] = None
            else:
                said[name] = _again(name, given)
        return {"weekon": w.id, **said}

    def ends(week=None) -> dict:
        made = all_(app)
        w = next((x for x in made if x.id == week), None) if week is not None else (
            made[-1] if made else None)  # fmt: skip
        if w is None or app.here(w) is None:
            raise Unsupported("nothing is dealt" if week is None else "there is no such one here")
        if any(not (x.over or x.left) for x in made if x.place == w.place):
            raise Unsupported("finish the one that is on first, or leave it")
        if w.ended:
            raise Unsupported("how that season ended has been told")
        return {"weekon": w.id}

    def shut() -> dict:
        w = on(app)
        if w is None:
            raise Unsupported("nothing is dealt")
        return {"weekon": w.id}

    return dict(zip(STEPS, (open_, first, second, ends, shut), strict=True))


def _at(app, stage: str) -> Week:
    w = on(app)
    if w is None:
        raise Unsupported("nothing is dealt")
    if w.stage != stage:
        raise Unsupported({"first": "give your first answers before anything else",
                           "second": "it is a week later now: say each again, or keep it",
                           "over": "that one is over. Have another dealt"}[w.stage])  # fmt: skip
    return w


def _chance(p) -> float | None:
    if p is None:
        return None
    if type(p) not in (int, float) or not 0 <= p <= 1:
        raise ValueError("a chance is from 0 to 100%")
    return float(p)


def _range(low, high) -> dict:
    for v in (low, high):
        if type(v) not in (int, float) or not 0 <= v <= 10_000 or v != v:
            raise ValueError("the ends of a range are numbers, and none is below nothing")
    if low > high:
        raise ValueError("the low end of a range is not above its high end")
    return {"low": float(low), "high": float(high)}


def _again(name: str, given) -> dict:
    """An answer of a week on, as it is kept: the first one kept, or another, and why."""
    from .travel import _words

    if not isinstance(given, Mapping):
        raise ValueError(f"say of {OUTCOMES[name]} whether you keep your answer, or give another")
    given = dict(given)
    keep, why, basis = given.pop("keep", False), given.pop("why", None), given.pop("basis", None)
    if type(keep) is not bool:
        raise ValueError("say whether you keep it, yes or no")
    basis = [] if basis is None else basis
    if not isinstance(basis, (list, tuple)) or not set(basis) <= set(challenge.BASES):
        raise ValueError(f"an answer rests on some of: {', '.join(challenge.BASES)}")
    told = {"keep": keep, "why": _words(why), "basis": [k for k in challenge.BASES if k in basis]}
    wanted = set() if keep else {"chance"} if name == "chance" else {"low", "high"}
    if set(given) != wanted:
        raise ValueError("keep it and give nothing else, or give another answer of the same kind")
    if keep:
        return told
    return told | ({"chance": _chance(given["chance"])} if name == "chance"
                   else _range(given["low"], given["high"]))  # fmt: skip


# Looking at it.


def weekon(app, s=None) -> dict:
    """The one that is on, as far as it has been told, and how somebody has done so far."""
    if not hasattr(app, "been"):
        raise Unsupported("no season is being travelled here")
    w, sports = on(app), {}
    for key, place in app.whole.items():
        row = sports.setdefault(place.sport, {"sport": place.sport, "seasons": 0, "over": 0})
        row["seasons"] += 1
        row["over"] += bool(app.decided(key))
    return {"after": len(app.journal.steps), "knew": KNEW, "bases": challenge.BASES,
            "level": LEVEL, "days": DAYS, "outcomes": [list(x) for x in OUTCOMES.items()], "why": WHY,
            "sports": list(sports.values()), "on": w and _on(app, w), "how": tally(app),
            "seasons": _seasons(app)}  # fmt: skip


def _seasons(app) -> list[dict]:
    """The seasons somebody has been dealt something of, and whether they know how each ended."""
    found: dict[tuple, dict] = {}
    for w in all_(app):
        if w.first is None or app.here(w) is None:
            continue
        place = app.whole[w.place]
        row = found.setdefault(w.place, {
            "sport": place.sport, "competition": place.competition, "season": w.place[2],
            "title": place.title, "week": w.id, "weeks": 0, "ended": w.ended, "on": False})  # fmt: skip
        row["weeks"] += 1
        row["on"] = row["on"] or not (w.over or w.left)
    return list(found.values())


def _row(season, name: Callable, f) -> dict:
    """A game as it is told: who played, when, and how it ended where it has."""
    r = f.result
    return {"game": f.id, "home": name(f.home), "away": name(f.away), "status": f.status,
            "starts": f.starts and stamp(f.starts),
            "winner": r and {1: f.home, -1: f.away}.get(r.winner),
            "score": r and (None if r.home is None else [r.home, r.away])}  # fmt: skip


def _named(place, rules) -> Callable:
    return lambda t: {"id": t, "name": place.names.get(t) or rules.team(t).name or t}


def _stands_at(season, w: Week) -> dict:
    """What they have of the amount on a day, and how many games of the table they have left."""
    from .travel import table

    if w.amount is None:
        return {"now": None, "left": None, "owed": None}
    row = next(r for r in table(season) if r["team"] == w.team)
    left = sum(1 for f in season.regular if f.remaining and w.team in f.sides)
    # Games the rules owe them that no source lists yet, such as those a cup decides.
    owed = season.audit().short.get(w.team, 0)
    return {"now": row["points"] if w.amount == "points" else row["won"], "left": left,
            "owed": owed}  # fmt: skip


def _on(app, w: Week) -> dict:
    from .travel import Clock, question, table

    place, then = app.whole[w.place], app._then(w.place, w.at)
    rules = then.competition
    name = _named(place, rules)
    played = sorted((f for f in then.fixtures if f.result is not None and w.team in f.sides
                     and f.starts is not None), key=lambda f: (f.starts, f.id))  # fmt: skip
    body = {
        "id": w.id, "sport": place.sport, "competition": place.competition, "season": w.place[2],
        "title": place.title, "zone": rules.zone, "at": stamp(w.at), "to": stamp(w.to),
        "day": Clock(w.at, rules.zone).says(), "later": Clock(w.to, rules.zone).says(),
        "days": round((w.to - w.at).total_seconds() / 86_400),
        "team": name(w.team), "stage": w.stage, "over": w.over,
        "names": {t: name(t)["name"] for t in rules.ids},
        "asks": {
            "game": _row(then, name, listed(then, w.game)),
            "amount": w.amount and {"what": w.amount, "words": AMOUNTS[w.amount],
                                    **_stands_at(then, w)},
            "chance": {"what": w.what, "words": question(rules, w.what)["words"]},
        },
        "then": {"table": table(then), "last": [_row(then, name, f) for f in played[-5:]]},
        "first": w.first, "second": w.second, "week": None, "came": None,
        "aided": {k: v and {"why": v, "words": WHY[v]} for k, v in w.aided.items()},
    }  # fmt: skip
    if w.first is not None:
        body["week"] = _week(app, w, then, name)
    if w.over:
        body["came"] = came(app, w)
    body["ended"] = _ended(app, w) if w.ended else None
    return body


def _week(app, w: Week, then, name: Callable) -> dict:
    """What the week brought: the results, where the team stands, and what of the schedule
    changed. Nothing of the forecast."""
    from .change import _news
    from .travel import table

    now = app._then(w.place, w.to)
    news = _news(then, now, False)
    mine = lambda held: [(then._by_id.get(id), f) for id, f in held.items()  # noqa: E731
                         if w.team in (f or then._by_id[id]).sides]  # fmt: skip
    pair = lambda old, f: {"was": old and _row(then, name, old),  # noqa: E731
                           "now": f and _row(now, name, f)}  # fmt: skip
    own = sorted((f for _, f in mine(news["results"])), key=lambda f: (f.starts, f.id))
    return {
        "results": [_row(now, name, f) for f in own],
        "others": len(news["results"]) - len(own),
        # A result of before that day that was told another way since.
        "corrected": [pair(old, f) for old, f in mine(news["revisions"])],
        "schedule": [pair(old, f) for old, f in mine(news["schedule"])],
        "moved": len(news["schedule"]), "table": table(now),
        "game": challenge.stands(w.ask, now), **_stands_at(now, w),
    }  # fmt: skip


def interval(low: float, high: float, came_: float) -> float:
    """How a range did: how wide it is, and ten times how far outside of it what came was. That
    is what a range somebody is 80% sure of is held to, and narrower is better only as long as
    it holds. See ``LEVEL``."""
    return (high - low) + 2 / (1 - LEVEL) * max(low - came_, 0.0, came_ - high)


def came(app, w: Week) -> dict:
    """What came of each thing, and what every answer comes to. The game is told as it stood a
    week on. How the season ended is held back until somebody has asked for that: see ``ends``."""
    from .travel import table

    place, held = app.whole[w.place], not w.ended
    end = app._then(w.place, w.to if held else place.end)
    found: dict = {}
    stands = challenge.stands(w.ask, end)
    said = w.said("game")
    found["game"] = {"stands": stands, "held": False, "first": said, "second": None, "scores": {
        "first": challenge.score({"chance": said}, stands == YES)["low"]
        if said is not None and stands in (YES, NO) else None, "second": None}}  # fmt: skip
    stands = None if held else came_about(end, w.team, w.what)
    answers = {k: w.said("chance", k == "second") for k in ("first", "second")}
    found["chance"] = {"stands": stands, "held": held, **answers, "scores": {
        k: challenge.score({"chance": p}, stands == YES)["low"]
        if p is not None and stands in (YES, NO) else None for k, p in answers.items()}}  # fmt: skip
    if w.amount is not None:
        final = None
        if not held:
            row = next(r for r in table(end) if r["team"] == w.team)
            final = row["points"] if w.amount == "points" else row["won"]
        answers = {k: w.said("amount", k == "second") for k in ("first", "second")}
        found["amount"] = {"stands": final, "held": held, **answers, "scores": {
            k: None if a is None or held else interval(a["low"], a["high"], final)
            for k, a in answers.items()}, "inside": {
            k: None if a is None or held else a["low"] <= final <= a["high"]
            for k, a in answers.items()}}  # fmt: skip
    for name, x in found.items():
        one, two = x["scores"]["first"], x["scores"]["second"]
        kept = name == "game" or w.second is None or (w.second[name] or {}).get("keep", True)
        x["revised"] = not kept
        x["nearer"] = None if kept or None in (one, two) or one == two else two < one
    return found


def _ended(app, w: Week) -> list[dict]:
    """Every one of a season whose end has been told, the earliest first, with what came of it."""
    place = app.whole[w.place]
    name = _named(place, place.records.competition)
    return [{"id": x.id, "at": stamp(x.at), "to": stamp(x.to), "team": name(x.team),
             "what": x.what, "amount": x.amount, "aided": x.aided.get("first"),
             "came": came(app, x)}
            for x in all_(app) if x.place == w.place and x.first is not None]  # fmt: skip


def told(app, s=None) -> dict:
    """What the forecast said on both days, and what moved it, once both answers are in."""
    if not hasattr(app, "been"):
        raise Unsupported("no season is being travelled here")
    w = on(app)
    if w is None or not w.over:
        raise Unsupported("the forecast is told after your own answers of both days")
    return app._job(*forecast(app, w))


def forecast(app, w: Week) -> tuple[tuple, Callable]:
    """The forecast of both days, from the same draws, and what moved it by kind of news, as a
    job for ``Application._job``. It is worked out apart from what the application is at."""
    from .application import Application
    from .ask import World
    from .ask import event as settled
    from .insight import KINDS, kinds
    from .predictions import _Asker
    from .travel import Clock, _counted, clocked

    place = app.whole[w.place]

    def make(tell) -> dict:
        apart = Application([clocked(place, Clock(w.to, place.records.competition.zone))])
        picked = [apart.select({"cutoff": stamp(t)}) for t in (w.at, w.to)]
        try:
            worlds = [apart.world(s) for s in picked]
            if refused := next((x.refused for x in worlds if x.refused), None):
                return {"refused": _counted(refused)}
            was, now = (x.future for x in worlds)
            asker = _Asker(was)
            won = asker.result(listed(was.season, w.game), w.team)
            thing = asker.outcome(w.team, w.what)
            asks = {"chance": settled(World(future=now), thing)[1]}
            if w.amount is not None:
                asks["amount"] = getattr(now.team(w.team), w.amount)
            tell("putting in each kind of news and playing the season again")
            results, rows = kinds(was, now, asks)
            game = asker("chance", won)
        except Unsupported as why:
            return {"refused": str(why)}
        for row in rows.values():
            have = {p["kind"] for p in row["parts"]}
            row["parts"] += [{"kind": k, "words": KINDS[k], "news": 0, "by": 0.0}
                             for k in MAIN if k not in have]  # fmt: skip
        if w.amount is not None:
            rows["amount"]["ranges"] = [
                dict(zip(("low", "high"), getattr(f.team(w.team), w.amount).quantiles(
                    [(1 - LEVEL) / 2, (1 + LEVEL) / 2]), strict=True)) for f in (was, now)]  # fmt: skip
        # What the first day's seasons had where the game went each way. One of the two did not
        # happen, and that one is told as what might have been.
        ways = {}
        for way, given in (("won", won), ("not", f"not {won}")):
            ways[way] = {}
            for name, (ask_, of) in {"chance": ("chance", thing), "amount": (
                    "average", f"{w.amount}({asker.called(w.team)})")}.items():  # fmt: skip
                if name == "amount" and w.amount is None:
                    continue
                try:
                    x = asker(ask_, of, given)
                    ways[way][name] = {k: x[k] for k in ("value", "error", "seasons")}
                except Unsupported as why:
                    ways[way][name] = {"value": None, "why": str(why)}
        return {"draws": picked[0].draws, "simulations": [was.id, now.id],
                "game": {k: game[k] for k in ("value", "error", "how", "why")}, **rows,
                "results": results, "given": ways}  # fmt: skip

    return ("weekon", w.place, stamp(w.at), stamp(w.to), w.team, w.what, w.game, w.amount), make


# How somebody does.


def tally(app) -> dict:
    """What somebody's answers come to, over every one of these that is over or was left after its
    first answers. The one that is on is left out, since its scores would tell how it went.
    ``waiting`` is how many answers are of a season whose end has not been asked for yet.

    Answers are put together by what they are of and by season. Two of one season are not two
    separate trials: its teams end where they do together. So every season counts once, by the
    mean of its answers. A range and a chance are never put on one scale.
    """
    rows: list[dict] = []
    current, waiting = on(app), 0
    for w in all_(app):
        if w.first is None or app.here(w) is None:
            continue
        if current is not None and w.id == current.id and not w.over:
            continue
        for name, x in came(app, w).items():
            waiting += x["held"] and x["first"] is not None
            if x["scores"]["first"] is None:
                continue
            rows.append({
                "week": w.id, "season": list(w.season), "outcome": name,
                "why": w.aided.get("first"), "first": x["scores"]["first"],
                # A second answer that was not somebody's own is no second answer here.
                "second": None if w.aided.get("second") else x["scores"]["second"],
                "revised": x["revised"], "nearer": x["nearer"],
            })  # fmt: skip
    fair = [r for r in rows if r["why"] is None]
    left = {k: sum(r["why"] == k for r in rows) for k in WHY if k != "first"}
    return {"answers": len(rows), "counted": len(fair), "left": left, "waiting": waiting,
            "seasons": len({tuple(r["season"]) for r in fair}),
            "outcomes": {name: _outcome([r for r in fair if r["outcome"] == name])
                         for name in OUTCOMES},
            "practice": {name: _outcome([r for r in rows if r["why"] and r["outcome"] == name])
                         for name in OUTCOMES},
            "groups": _groups(fair)}  # fmt: skip


def _groups(rows: list[dict]) -> list[dict]:
    """The answers of each season to each kind of thing, as one."""
    held: dict[tuple, list] = {}
    for r in rows:
        held.setdefault((*r["season"], r["outcome"]), []).append(r)
    found = []
    for (sport, competition, season, name), mine in sorted(held.items()):
        again = [r for r in mine if r["second"] is not None]
        found.append({
            "sport": sport, "competition": competition, "season": season, "outcome": name,
            "answers": len(mine), "first": fsum(r["first"] for r in mine) / len(mine),
            "again": len(again),
            "before": fsum(r["first"] for r in again) / len(again) if again else None,
            "second": fsum(r["second"] for r in again) / len(again) if again else None,
            "revised": sum(r["revised"] for r in again),
            "nearer": sum(r["nearer"] is True for r in again),
            "further": sum(r["nearer"] is False for r in again),
        })  # fmt: skip
    return found


def _outcome(rows: list[dict]) -> dict:
    """What the answers to one kind of thing come to, each season counting once."""
    groups = _groups(rows)
    again = [g for g in groups if g["again"]]
    mean = lambda held, k: fsum(g[k] for g in held) / len(held) if held else None  # noqa: E731
    return {"answers": len(rows), "seasons": len(groups), "first": mean(groups, "first"),
            "again": sum(g["again"] for g in groups), "before": mean(again, "before"),
            "second": mean(again, "second"), "revised": sum(g["revised"] for g in groups),
            "nearer": sum(g["nearer"] for g in groups),
            "further": sum(g["further"] for g in groups)}  # fmt: skip


__all__ = ["AGAIN", "AMOUNTS", "DAYS", "LEVEL", "OUTCOMES", "STEPS", "WHY", "Week", "all_", "begun",
           "came", "deal", "forecast", "interval", "on", "steps_of", "tally", "told", "weekon"]  # fmt: skip
