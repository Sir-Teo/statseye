"""Several sports in one document: each from its season down to a single action, in shared terms.

An ``Exhibit`` is one sport's season and some of its games. ``gather``
reads every exhibit with the same code. What a sport cannot answer here
is listed with the reason, and is never left to look like a zero.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ...core import canonical, digest, stamp
from ..analytics import summarize
from ..future import EventKey, Unsupported
from ..grammar import Action, current, trace
from ..rules import BASKETBALL_RULES, FOOTBALL_RULES, SOCCER_RULES, TENNIS_RULES, described
from ..trajectory import play
from ..units import units
from .change import SeasonComparison
from .explore import _round, _targets, describe
from .explore import explain as report
from .page import render
from .providers import Matchup
from .questions import next_games, ways
from .snapshot import Listing, Season, freeze
from .streams import uniforms

FORMAT = 1
COMING = 10
"""Games still to come that are tried both ways, at most."""
SWINGS = 8
"""Stretches of play kept for each game, those that moved its chance most."""
STATUS = ("supported", "conditional", "unavailable")


@dataclass(frozen=True)
class Played:
    """One game that has been played: its actions, its rules and what gives its chances."""

    home: str
    away: str
    actions: tuple[Action, ...]
    rules: object
    policy: object | None = None
    """Gives the chance after every action. None where nobody supplied one."""
    starts: object | None = None
    stage: str = ""
    source: str = ""


@dataclass(frozen=True)
class Exhibit:
    """One sport as the explorer shows it."""

    title: str
    note: str
    sport: object
    games: Mapping[str, Played]
    season: Season | None = None
    provider: object | None = None
    names: Mapping[str, str] = field(default_factory=dict)
    invented: bool = False
    lacks: Mapping[str, str] = field(default_factory=dict)
    """Why something is not here, by the name ``supports`` gives it."""
    live: Mapping[str, object] = field(default_factory=dict)
    """How each game under way may end, and ``play`` the late ones to play all the same."""
    play: tuple[str, ...] = ()
    future: object | None = None
    """The season as it was played out already, where it was. It is then not played again."""
    put: tuple[str, ...] = ()
    """What was put into that one, in words."""
    ahead: bool = False
    """Whether games to come have their chances here though none of the past can be followed."""


# What can be asked.

QUESTIONS = {
    "table": "The table as it stands",
    "title": "Each side's chance of the title",
    "coming": "What a game still to come would change",
    "before": "The chance of a game before it begins",
    "during": "The chance after every action",
    "actions": "A game action by action",
    "units": "A game in its natural stretches",
    "rates": "Scoring by the opportunity",
}


def supports(one: Exhibit) -> list[dict]:
    """Each question: whether it is answered here, on what condition, and why not where it is not."""
    rules = None if one.season is None else one.season.competition
    can = {} if rules is None else rules.capabilities()
    chances = "the chances are supplied and have not been tested"
    nobody = one.lacks.get("chances", "nobody supplied chances for this sport here")
    no_season = one.lacks.get("season", "no season of this sport is here")
    games = list(one.games.values())
    none = one.lacks.get("games", "no game of this sport is here")
    policies = [g.policy is not None for g in games]
    found = {}
    if rules is None:
        found |= dict.fromkeys(("table", "title", "coming"), ("unavailable", no_season))
    else:
        rank, title = can["ranking"], can["title"]
        found["table"] = (
            ("supported", "") if rank["supported"] else ("unavailable", "a knockout has no table")
            if rules.bracket is not None else ("unavailable", rank["why"])
        )  # fmt: skip
        if not title["supported"]:
            found["title"] = ("unavailable", title["why"])
        else:
            found["title"] = ("unavailable", nobody) if one.provider is None else (
                "conditional", chances
            )  # fmt: skip
        found["coming"] = found["title"]
        if one.provider is not None and not _ahead(one.season):
            found["coming"] = ("unavailable", "no game is left whose two sides are known")
    if not games:
        found |= dict.fromkeys(("before", "during", "actions", "units", "rates"),
                               ("unavailable", none))  # fmt: skip
        if one.ahead and one.provider is not None and _ahead(one.season):
            found["before"] = ("conditional", chances)
    else:
        found["before"] = found["during"] = (
            ("conditional", chances) if all(policies) else ("unavailable", nobody)
            if not any(policies) else ("conditional", f"{sum(policies)} of {len(games)} games")
        )  # fmt: skip
        found |= dict.fromkeys(("actions", "units", "rates"), ("supported", ""))
    return [
        {"key": key, "question": text, "status": found[key][0], "why": found[key][1]}
        for key, text in QUESTIONS.items()
    ]


def _ahead(season: Season) -> list:
    """Games not yet settled whose sides are both known, of the regular stage or a later one."""
    later = [f for stage in season._stages for f in season.after(stage)]
    return [f for f in (*season.remaining, *later) if f.remaining and None not in f.sides]


# One game.


def _ended(law) -> list[float]:
    """The chance that the home side wins, that nobody does, and that the away side does."""
    return [float(law.chance[law.winner == way].sum()) for way in (1, 0, -1)]


def _chances(told: Played):
    """The chance from where the rules stand after an action, or None where nobody gives one."""
    if told.policy is None:
        return lambda state, last: None
    if not told.rules.sport.draws and hasattr(told.policy, "wins"):

        def quick(state, last):
            won = told.policy.wins(state, last)
            return [won, 0.0, 1 - won]

        return quick
    return lambda state, last: _ended(told.policy.law(state, last))


def game(id: str, told: Played, result=None) -> dict:
    """One game as plain data: its score, its stretches of play and a row for every action.

    A row is the sequence number, period, clock, side, kind, points, what
    the source calls it, who, the score and then the chance of a home
    win and of no winner. The chance is None where nobody supplied one.
    """
    actions = current(told.actions)
    story, tree = summarize(told.rules, actions), units(told.rules, actions)
    ask = _chances(told)
    opened = ask(told.rules.initial(), None)
    rows, after = [], {}
    for action, state in trace(told.rules, actions, strict=False):
        if state.sequence != action.sequence:
            continue  # The rules passed over it, and the summary counts it.
        held = ask(state, action)
        after[action.sequence] = held
        score = [state.home, state.away]
        if told.rules.sport.clock is False and state.phase == "live":
            score += [list(state.periods[-1]), list(state.extras["points"])]
        rows.append([
            action.sequence, action.period, action.clock, action.side, action.kind, action.points,
            action.detail.get("type"), list(action.actors), score,
            None if held is None else [round(held[0], 6), round(held[1], 6)],
        ])  # fmt: skip
    parts = tree.level(tree.levels[0])
    stretches = [(u, n) for n, part in enumerate(parts) for u in part.children]
    moved, before = [], opened
    for n, (unit, _) in enumerate(stretches):
        held = range(unit.last, unit.first - 1, -1) if unit.actions else ()
        then = next((after[k] for k in held if k in after), before)
        if opened is not None:
            moved.append([n, round(then[0] - before[0], 6)])
        before = then
    moved.sort(key=lambda m: (-abs(m[1]), m[0]))
    final = [story.final[0], story.final[1]]
    # With nothing recorded but scores, nobody can say how often a side failed to.
    scores_only = told.rules.sport.clock and not any(
        a.kind not in ("score", "period_start", "period_end", "end") for a in actions
    )
    recorded = None if result is None else [result.home, result.away]
    return {
        "id": id,
        "home": told.home,
        "away": told.away,
        "starts": None if told.starts is None else stamp(told.starts),
        "stage": told.stage,
        "source": told.source,
        "finished": story.finished,
        "final": final,
        "result": recorded,
        "agrees": None if recorded is None else recorded == final,
        "opened": None if opened is None else [round(p, 6) for p in opened],
        "summary": {
            k: v for k, v in story.to_dict().items()
            if k in ("lead_changes", "ties", "largest_lead", "longest_run", "comeback", "periods",
                     "overtime", "early", "skipped", "winner")
        },
        "measure": tree.measure,
        "levels": list(tree.levels[:2]),
        "parts": [_unit(p) for p in parts],
        "stretches": [[*_unit(u), n] for u, n in stretches],
        "swings": [m for m in moved[:SWINGS] if m[1]],
        "rates": None if scores_only else tree.rates(),
        "faults": len(tree.faults),
        "unsound": tree.check(),
        "policy": None if told.policy is None else told.policy.id,
        "rules": digest(canonical(described(told.rules))),
        "rows": rows,
    }  # fmt: skip


def _unit(u) -> list:
    """A stretch: its number, side, start, end, scores, how it ended, first and last action, who won.

    One in which nothing was recorded has no first or last action.
    """
    ends = [u.first, u.last] if u.actions else [None, None]
    return [u.number, u.side, round(u.start, 3), round(u.end, 3), u.home, u.away, u.ended, *ends,
            u.won]  # fmt: skip


# Every sport in the same terms.

TERMS = {
    "opportunities": "opportunities for each side",
    "each": "what is scored from a hundred of them",
    "scored_in": "the share that end in a score",
    "lead_changes": "times the lead changed hands",
    "opened": "the favourite's chance before it began",
    "biggest": "the most that one stretch of play moved the chance",
}


def shared(games: list[dict]) -> dict:
    """The means of one sport's games in terms that every sport has. None where there are none.

    An opportunity is a possession, a drive, a sequence or a service
    game. They are not worth the same from one sport to the next.
    """
    held = {key: [] for key in TERMS}
    for g in games:
        sides = [r for r in (g["rates"] or {}).values() if r["opportunities"]]
        many = sum(r["opportunities"] for r in sides)
        if many:
            held["opportunities"].append(many / 2)
            good = [r["held"] if "held" in r else r["scored in"] * r["opportunities"]
                    for r in sides]  # fmt: skip
            held["scored_in"].append(sum(good) / many)
            if "held" not in sides[0]:
                held["each"].append(100 * sum(r["points"] for r in sides) / many)
        held["lead_changes"].append(g["summary"]["lead_changes"])
        if g["opened"] is not None:
            held["opened"].append(max(g["opened"][0], g["opened"][2]))
            held["biggest"].append(abs(g["swings"][0][1]) if g["swings"] else 0.0)
    return {k: {"mean": sum(v) / len(v) if v else None, "games": len(v)} for k, v in held.items()}


# One sport.


def _coming(future) -> list[dict]:
    """The next games, each put in every way it can go, with what that does to every side."""
    season, rules = future.season, future.competition
    ahead = {f.id: f for f in _ahead(season)}
    chosen = [id for id in next_games(future) if id in ahead][:COMING]
    if not chosen:
        return []
    events = {t: _targets(future, future.team(t)) for t in rules.ids}
    found = []
    for id, results in ways(future, chosen).items():
        f, then = ahead[id], {}
        law = future.plan.ends(id)
        for winner, other in results.items():
            both, by = SeasonComparison(future, other), {}
            for team, asked in events.items():
                for what, event in asked.items():
                    try:
                        c = both.probability(event)
                    except Unsupported:
                        continue
                    if c.delta:
                        by.setdefault(what, {})[team] = [c.before, c.after, c.standard_error]
            then["draw" if winner is None else winner] = by
        found.append({"id": id, "home": f.home, "away": f.away, "neutral": f.neutral,
                      "starts": None if f.starts is None else stamp(f.starts), "stage": f.stage,
                      "chance": _ended(law), "then": then})  # fmt: skip
    return found


def _matchup(season: Season, f) -> Matchup:
    return Matchup(f.home, f.away, f.stage, neutral=f.neutral, level=season.competition.draws,
                   starts=f.starts, fixture=f.id)  # fmt: skip


def _sport(one: Exhibit, draws: int, seed: int) -> dict:
    results = {} if one.season is None else {
        f.id: f.result for f in one.season.fixtures
        if f.status == "settled" and f.basis != "hypothetical"
    }  # fmt: skip
    games = [game(id, told, results.get(id)) for id, told in one.games.items()]
    said = supports(one)
    if games and not any(g["rates"] for g in games):
        said[-1] |= {"status": "unavailable", "why": "only the scores of these games are recorded"}
    body = {
        "title": one.title,
        "note": one.note,
        "invented": one.invented,
        "words": dict(one.sport.concepts),
        "unit": one.sport.unit,
        "draws": one.sport.draws,
        "clock": one.sport.clock,
        "periods": len(one.sport.periods),
        "names": dict(one.names),
        "supports": said,
        "games": games,
        "shared": shared(games),
        "season": None,
        "coming": [],
    }
    if one.season is None:
        return body
    can = {row["key"]: row["status"] for row in body["supports"]}
    if can["title"] == "unavailable":
        body["season"] = {
            "competition": describe(one.season.competition),
            "audit": one.season.audit().to_dict(),
            "now": one.season.standings().to_dict() if can["table"] == "supported" else None,
            "looks": None,
        }
        return body
    future = one.future
    if future is None:
        future = one.season.simulate(
            draws, seed=seed, provider=one.provider, live=one.live, play=one.play
        )
    said = report(future, title=one.title, note=one.note)
    body["season"] = {k: said[k] for k in ("id", "competition", "focus", "looks")}
    if one.put:
        body["put"] = list(one.put)
    if can["coming"] != "unavailable":
        body["coming"] = _coming(future)
    return body


def gather(exhibits: Mapping[str, Exhibit], *, draws: int = 4_000, seed: int = 42, tell=None):
    """The document for several sports, by key. The same exhibits give the same one."""
    if not exhibits:
        raise ValueError("give at least one sport")
    sports = {}
    for key, one in exhibits.items():
        sports[key] = _sport(one, draws, seed)
        if tell is not None:
            tell(f"{key}: {len(one.games)} games")
    body = {
        "format": FORMAT,
        "title": "Four sports, one set of questions"
        if len(sports) == 4
        else "Sports side by side"
        if len(sports) > 1
        else next(iter(sports.values()))["title"],
        "draws": draws,
        "seed": seed,
        "terms": TERMS,
        "sports": sports,
    }
    body = json.loads(json.dumps(_round(body)))
    return {"id": digest(canonical(body)), **body}


def save(body: Mapping, folder: str | Path) -> dict[str, Path]:
    """The document and its page in a folder. Neither needs a network."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = {name: folder / name for name in ("explorer.json", "explorer.html")}
    text = json.dumps(body, separators=(",", ":"), sort_keys=True, allow_nan=False)
    made["explorer.json"].write_text(text + "\n", encoding="utf-8")
    made["explorer.html"].write_text(render(body, "explorer.html"), encoding="utf-8")
    return made


# Invented exhibits.


def played(season: Season, provider, *, games: int, seed: int = 11) -> tuple[Season, dict]:
    """A season whose last settled games are played out, with the results those games came to.

    Each is played by the provider's own chances and its score replaces
    the one the season had, so that the season and its games agree.
    """
    rules = season.competition
    law = {"basketball": BASKETBALL_RULES, "soccer": SOCCER_RULES, "tennis": TENNIS_RULES}
    done = [f for f in season.fixtures if f.status == "settled" and not f.result.how]
    done = sorted(done, key=lambda f: (f.starts, f.id))[-games:]
    if len(done) < games:
        raise Unsupported(f"only {len(done)} games of this season ended on the field of play")
    found, results = {}, {}
    for f in done:
        policy = provider.policy(_matchup(season, f))
        event = EventKey(rules.sport, rules.key, rules.season, f.id)
        told = play(law[rules.sport], policy, event, seed=seed, slot=f"{f.id} as it was played")
        found[f.id] = Played(f.home, f.away, told.actions, law[rules.sport], policy, f.starts,
                             f.stage, "invented")  # fmt: skip
        results[f.id] = told.result
    listings = [
        Listing(source="invented", id=f.id, home=f.home, away=f.away, starts=f.starts, result=results.get(f.id, f.result),
                neutral=f.neutral, stage=f.stage, counts=f.counts, basis="synthetic")
        for f in season.fixtures
    ]  # fmt: skip
    origin = {**season.origin, "played": sorted(results), "seed": seed}
    made = freeze(rules, listings, season.cutoff, origin=origin)
    object.__setattr__(made, "provider", provider)
    return made, found


def invented(sports: Iterable[str] = ("basketball", "soccer", "tennis", "football"), *,
             size: str = "full", games: int = 4) -> dict[str, Exhibit]:  # fmt: skip
    """Every sport made up, with no data. ``size="small"`` has four basketball teams, not thirty."""
    makers = {
        "basketball": _basketball, "soccer": _soccer, "tennis": _tennis, "football": _football
    }  # fmt: skip
    unknown = sorted(set(sports) - set(makers))
    if unknown:
        raise ValueError(f"no invented {', '.join(unknown)}. Known: {', '.join(makers)}")
    if size not in ("full", "small"):
        raise ValueError("size is full or small")
    return {key: makers[key](size, games) for key in sports}


MADE_UP = "Every side, result and chance here is made up."


def _names(season: Season) -> dict[str, str]:
    return {t.id: t.name or t.id for t in season.competition.teams}


def _basketball(size: str, games: int) -> Exhibit:
    from .story import Attacks
    from .synthetic import four, nba_format, strengths

    season = four() if size == "small" else nba_format(85)
    rating = season.provider.rating if size == "small" else strengths().rating
    provider = Attacks.rated(rating, home=2.5, note="invented, and the same that play the games")
    season, found = played(season, provider, games=games)
    return Exhibit(
        "An invented basketball season",
        f"{MADE_UP} The games were played by the chances they are shown with.",
        BASKETBALL_RULES.sport, found, season, provider, _names(season), True,
    )  # fmt: skip


def _soccer(size: str, games: int) -> Exhibit:
    from .synthetic import league

    base = league(30)
    season, found = played(base, base.provider, games=games)
    return Exhibit(
        "An invented soccer league",
        f"{MADE_UP} Twenty clubs under the Premier League's rules. Only goals were played, so "
        "there are no passes or shots, and a stretch of play runs from goal to goal.",
        SOCCER_RULES.sport, found, season, base.provider, _names(season), True,
    )  # fmt: skip


def _tennis(size: str, games: int) -> Exhibit:
    from .synthetic import draw

    base = draw()
    season, found = played(base, base.provider, games=games)
    return Exhibit(
        "An invented tennis draw",
        f"{MADE_UP} A knockout of 28 on the tour's lines, in its first round.",
        TENNIS_RULES.sport, found, season, base.provider,
        {t: t.replace("-", " ").capitalize() for t in season.competition.ids}, True,
    )  # fmt: skip


def _football(size: str, games: int) -> Exhibit:
    sides = [("Pelham", "Quarry"), ("Redfield", "Umber"), ("Westbury", "Yarrow"),
             ("Zephyr", "Ashdown"), ("Birchport", "Kestrel"), ("Larkhill", "Norrow")]  # fmt: skip
    if games > len(sides):
        raise Unsupported(f"there are {len(sides)} invented football games")
    found = {}
    for n, (home, away) in enumerate(sides[:games], 1):
        id = f"football-{n}"
        found[id] = Played(home, away, gridiron(id), FOOTBALL_RULES, source="invented")
    return Exhibit(
        "Invented football games",
        f"{MADE_UP} The drives were drawn from chances that fit no league.",
        FOOTBALL_RULES.sport, found, names={t: t for pair in sides[:games] for t in pair},
        invented=True, lacks=FOOTBALL_LACKS,
    )  # fmt: skip


FOOTBALL_LACKS = {
    "season": "no football competition is declared here: its tie-break rules have not been read",
    "chances": "nothing here plays football forward, so no chance can be worked out",
}


def gridiron(id: str, *, seed: int = 11) -> tuple[Action, ...]:
    """An invented football game, drive by drive. It is drawn again while it ends level."""
    event = EventKey("american-football", "invented", "2027", id)
    for attempt in range(50):
        luck = iter(uniforms(seed, ("american-football", "invented", "2027"), id,
                             f"drives {attempt}", 0, 4_000))  # fmt: skip
        rows = _drives(event, luck)
        home = sum(a.points for a in rows if a.side == "home")
        if 2 * home != sum(a.points for a in rows):
            return tuple(rows)
    raise RuntimeError("no game of fifty ended with a winner")


def _drives(event: EventKey, luck) -> list[Action]:
    rows, other = [], {"home": "away", "away": "home"}
    clock, quarter = 900.0, 1

    def add(kind, side=None, points=0, at=None, **detail):
        rows.append(Action(event, len(rows) + 1, kind, quarter, clock if at is None else at,
                           side, points, detail=detail))  # fmt: skip

    add("period_start")
    side = first = "home" if next(luck) < 0.5 else "away"
    yard, kicked = 75, True
    while True:
        if kicked:
            add("play", type="kickoff", possession=side)
            yard, kicked = 75, False
        down, distance, over = 1, 10, None
        while over is None:
            spent = 18 + 22 * next(luck)
            if clock <= spent:
                clock = 0.0
                add("period_end")
                if quarter == 4:
                    add("end", at=0.0)
                    return rows
                quarter, clock = quarter + 1, 900.0
                add("period_start")
                if quarter == 3:
                    # The second half begins with a kick to the side that kicked first.
                    side, over, kicked = other[first], "half", True
                continue
            clock -= spent
            where = dict(possession=side, down=down, distance=distance, yardline=yard)
            if down == 4 and distance > 1:
                if yard <= 38:
                    good = next(luck) < 0.85 - yard / 120
                    add("score" if good else "attempt", side, 3 if good else 0,
                        type="field_goal", **where)  # fmt: skip
                    over, kicked = "kick", good
                    yard = 75 if good else max(20, 100 - yard - 7)
                else:
                    add("play", side, type="punt", **where)
                    over, yard = "punt", min(95, max(55, 100 - yard + 42))
                side = other[side]
                continue
            passed, roll = next(luck) < 0.58, next(luck)
            kind = "pass" if passed else "run"
            if roll < 0.025:
                add("turnover", side, type=kind, **where)
                side, over, yard = other[side], "lost", min(95, max(5, 100 - yard))
                continue
            gain = 0 if passed and roll < 0.38 else int(round((1 - roll) * (19 if passed else 9)))
            if gain >= yard:
                add("score", side, 6, type=kind, **where)
                add("score", side, 1, type="extra_point", possession=side)
                side, over, kicked = other[side], "score", True
                continue
            add("play", side, type=kind, **where)
            yard, distance = yard - gain, distance - gain
            down, distance = (1, min(10, yard)) if distance <= 0 else (down + 1, distance)
            if down > 4:
                side, over, yard = other[side], "downs", min(95, max(5, 100 - yard))


# Exhibits from files already here. Nothing is fetched.


def basketball(data, year, *, plays, as_of=None, games: int = 4, scale: float = 13.0,
               home: float = 2.0) -> Exhibit:  # fmt: skip
    """An NBA season from the local archive, with the last games that have a saved play list."""
    from ..translate import espn_basketball
    from . import nba
    from .night import ZONE, _saved, _sides
    from .providers import Strengths
    from .story import Attacks

    season = nba.archive(data, year, as_of=as_of)
    strengths = Strengths.learned(season, scale=scale, home=home)
    provider = Attacks.rated(
        strengths.rating, home=home,
        note=f"{strengths.note}, as possessions. Its doubt about each team is left out",
    )  # fmt: skip
    folders = [plays] if isinstance(plays, (str, Path)) else list(plays)
    days, found = {}, {}
    done = [
        f for f in season.fixtures if f.status == "settled" and f.starts and None not in f.sides
    ]
    for f in sorted(done, key=lambda f: (f.starts, f.id), reverse=True):
        days.setdefault(f.starts.astimezone(ZONE).date(), []).append(f)
    for date, held in list(days.items())[:30]:
        saved = {}
        for folder in folders:
            try:
                for summary in _saved(Path(folder), date).values():
                    saved.setdefault(_sides(summary), summary)
            except FileNotFoundError:
                continue
        for f in held:
            if f.sides in saved and len(found) < games:
                event = EventKey("basketball", "nba", str(year), f.id)
                found[f.id] = Played(
                    f.home, f.away, tuple(espn_basketball(saved[f.sides], event)),
                    BASKETBALL_RULES, provider.policy(_matchup(season, f)), f.starts, f.stage,
                    "ESPN play list",
                )  # fmt: skip
        if len(found) >= games:
            break
    return Exhibit(
        f"The NBA season of {int(year) - 1}–{int(year) % 100:02}",
        "Real results and real play lists, from files saved after the games. The chances are the "
        "repository's rating filter turned into possessions. They have not been tested.",
        BASKETBALL_RULES.sport, found, season, provider, _names(season),
        lacks={"games": "no saved play list is of a game in the last thirty days played"},
    )  # fmt: skip


def soccer(folder, *, as_of=None, games: int = 4) -> Exhibit:
    """The 2017-18 Premier League from the public match archive, with its last matches played."""
    from ..translate import wyscout_format, wyscout_soccer
    from .soccer import archive

    folder = Path(folder)
    season = archive(folder, as_of=as_of)
    read = lambda name: json.loads((folder / name).read_text(encoding="utf-8"))  # noqa: E731
    done = [f for f in season.fixtures if f.status == "settled"]
    done = {f.id: f for f in sorted(done, key=lambda f: (f.starts, f.id))[-games:]}
    formats = {c["wyId"]: c for c in read("competitions.json")}
    listed = {str(m["wyId"]): m for m in read("matches_England.json") if str(m["wyId"]) in done}
    events: dict[str, list] = {id: [] for id in done}
    for row in read("events_England.json"):
        if str(row["matchId"]) in events:
            events[str(row["matchId"])].append(row)
    found = {}
    for id, f in done.items():
        rules = wyscout_format(formats[listed[id]["competitionId"]], listed[id])
        event = EventKey("soccer", "premier-league", "2018", id)
        told = wyscout_soccer(listed[id], events[id], event, rules=rules)
        found[id] = Played(f.home, f.away, tuple(told), rules, None, f.starts, f.stage,
                           "public soccer match event data set")  # fmt: skip
    return Exhibit(
        "The Premier League season of 2017–18",
        "Real matches from the public soccer match event data set of Pappalardo and others "
        "(CC BY 4.0). Times of arrival are not in it.",
        SOCCER_RULES.sport, found, season, None, _names(season),
        lacks={"chances": "the archive has no chances, and no model here was fitted to give any"},
    )  # fmt: skip


def tennis(folder, *, games: int = 4, file: str = "pbp_matches_atp_main_archive.csv") -> Exhibit:
    """The last matches of one file of the public point-by-point archive that can be read whole."""
    import csv
    from collections import deque

    from ..translate import pointbypoint_format, tennis_points

    with (Path(folder) / file).open(encoding="utf-8", errors="replace", newline="") as held:
        rows = deque(enumerate(csv.DictReader(held), 1), maxlen=50 * games)
    found, names = {}, {}
    for number, row in reversed(rows):
        rules = pointbypoint_format(row["tny_name"], row["tour"], row["draw"])
        id = f"{Path(file).stem}:{number}"
        event = EventKey("tennis", row["tour"].lower() or "tour", "archive", id)
        try:
            told = tennis_points(row["pbp"], event, first="home", rules=rules)
        except ValueError:
            continue
        if not told or not summarize(rules, told).finished:
            continue
        home, away = row["server1"], row["server2"]
        names |= {home: home, away: away}
        found[id] = Played(home, away, tuple(told), rules, stage=row["tny_name"],
                           source="public point-by-point archive")  # fmt: skip
        if len(found) >= games:
            break
    return Exhibit(
        "Tennis matches point by point",
        "Real matches from the public point-by-point archive. The first side is the one that "
        "served first.",
        TENNIS_RULES.sport, found, names=names,
        lacks={"season": "the archive has matches and no draw they belong to",
               "chances": "the archive has no chances, and none were supplied",
               "games": "no match at the end of the file can be read whole"},
    )  # fmt: skip


def football(path, *, games: int = 4) -> Exhibit:
    """The last games of one nflverse play-by-play file, a CSV or a Parquet one."""
    import duckdb

    from ..translate import NFLVERSE, nflverse

    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not a file of nflverse plays")
    parquet = path.suffix == ".parquet"
    columns = ", ".join(f'"{name}"' for name in NFLVERSE)
    with duckdb.connect(config={"threads": 1}) as db:
        how = "read_parquet(?, file_row_number=true)" if parquet else "read_csv_auto(?)"
        order = " ORDER BY file_row_number" if parquet else ""
        ids = [r[0] for r in db.execute(
            f"SELECT DISTINCT game_id FROM {how} ORDER BY game_id DESC LIMIT {int(games)}",
            [str(path)]).fetchall()]  # fmt: skip
        read = db.execute(
            f"SELECT game_id, home_team, away_team, {columns} FROM {how} "
            f"WHERE game_id IN ({', '.join('?' * len(ids))}){order}", [str(path), *ids],
        )  # fmt: skip
        heads = [d[0] for d in read.description]
        held: dict[str, list] = {id: [] for id in ids}
        for values in read.fetchall():
            held[values[0]].append(dict(zip(heads, values, strict=True)))
    found, names = {}, {}
    for id, rows in held.items():
        home, away = rows[0]["home_team"], rows[0]["away_team"]
        names |= {home: home, away: away}
        event = EventKey("american-football", "nfl", id[:4], id)
        told = nflverse(rows, event, home=home, away=away)
        found[id] = Played(home, away, tuple(told), FOOTBALL_RULES, source="nflverse plays")
    return Exhibit(
        "NFL games drive by drive", "Real games, from a file of nflverse plays.",
        FOOTBALL_RULES.sport, found, names=names, lacks=FOOTBALL_LACKS,
    )  # fmt: skip


__all__ = [
    "QUESTIONS", "TERMS", "Exhibit", "Played", "basketball", "football", "game", "gather",
    "gridiron", "invented", "played", "save", "shared", "soccer", "supports", "tennis",
]  # fmt: skip
