"""A season in which several things are different at once: each by itself, all of them, and a way
the knockout rounds could go on top.

    app.answer("studio", app.select({"scenario": {
        "force": {"game-07": {"winner": "ada"}},                      # a result
        "out": {"somebody": {"team": "cy", "games": 5, "worth": 4}},  # who is out, or back
        "move": {"game-08": "2026-12-28T00:00:00Z"},                  # another date
        "cancel": ["game-09"]}}),                                     # a game called off
        team="ada", path='["meets(ada, dot, final)"]')

What is put in is a scenario as everywhere else, so every other view
shows the season with it too. This one takes it apart. Each change is
played by itself and all are played together, from the same random
numbers, and what they do at once beyond the sum has an error of its own.

A way through the knockout rounds is not put in. It is looked up: of the
seasons that were played with the changes, those that went that way. That
is learning that it happened and not making it happen, and the number of
such seasons is said with it.

``can`` says for every kind of change whether a competition has it at
that moment, and why not. Nothing here is graded, as no season was ever
played with these things in it. How likely any of them is, nobody says.
"""

import json
from collections.abc import Iterable, Mapping
from datetime import datetime

from ..future import Unsupported
from .change import SeasonComparison
from .competition import REGULAR
from .outlook import SeasonFuture
from .workspace import Clash, Scenario, _set, _value, beyond

MOST = 8
"""Changes that are each played by themselves. With more there is only what all do together."""
STEPS = 4
"""Things a way through the rounds can be made of."""
FEW = 30
"""Simulated seasons that have to go a way before anything is told of them."""
OTHERS = 8
KINDS = {
    "force": "A result",
    "out": "Out or back",
    "move": "Another day",
    "cancel": "Called off",
    "withdrawn": "Withdrawn",
    "path": "Knockout path",
}
"""Everything that can be different, by its name in a scenario, and what it is called."""
OPEN = ("upcoming", "postponed")


def can(place, world) -> list[dict]:
    """Every kind of change, and whether this competition has it at this moment. ``supported``,
    ``conditional`` where somebody has to supply a number nothing here knows, or ``unavailable``."""
    season, provider = world.season, world.before.plan.provider
    rules = season.competition
    held = [f for f in (*season.regular, *(f for x in season._stages for f in season.after(x)))
            if f.remaining and None not in f.sides]  # fmt: skip
    left = [f.id for f in sorted(held, key=lambda f: (f.starts is None, f.starts, f.id))]
    later = [id for id in left if season.fixture(id).status in OPEN]
    table = [id for id in later if season.fixture(id).stage == REGULAR]
    over = [f for f in season.fixtures if f.status == "settled"]
    none = "no game that is listed is still to come"
    found = {
        "force": ("supported", "", {"games": left}) if left else
                 ("supported", "Every game that is listed is over. Another result can be put in "
                  "for one of those", {"games": []}) if over else ("unavailable", none, {}),
        "move": ("supported", "The chances know nothing of rest or travel, so a game has the same "
                 "ones on any day. What changes is which games fall into the next days, and "
                 "which ones somebody misses", {"games": later})
                if later else ("unavailable", none, {}),
        "cancel": ("supported", "It is never played, and the table is made without it",
                   {"games": table}) if table else
                  ("unavailable", "somebody has to go through from a knockout game. Put a result "
                   "in, or withdraw somebody" if later else none, {}),
        "out": _out(place, season, provider),
        "withdrawn": _withdrawn(season),
        "path": ("supported", "It looks at those simulated seasons that went this way. It does "
                 "not make them go it", {"rounds": list(rules.bracket.rounds)})
                if rules.bracket else
                ("unavailable", "this competition has no knockout rounds. Its table decides it",
                 {}),
    }  # fmt: skip
    return [{"kind": k, "called": KINDS[k], "state": found[k][0], "why": found[k][1],
             **found[k][2]} for k in KINDS]  # fmt: skip


def _out(place, season, provider) -> tuple[str, str, dict]:
    if provider.unit is None:
        try:
            provider.without({})
        except Unsupported as why:
            return "unavailable", str(why), {}
    teams = {f.id for f in season.competition.teams}
    try:
        book = place.book(season)
        who = {t: sorted(([p, book.names.get(p, p)] for p in book.roster(t)), key=lambda x: (x[0] == x[1], x[1]))
               for t in sorted(teams)}  # fmt: skip
    except Unsupported:
        who = None
    if who and all(p == name for held in who.values() for p, name in held):
        who = None  # An archive that has them by number only. A name is better typed.
    return ("conditional", f"How many {provider.unit} a game a team is worse by without somebody "
            "is yours to say. Nothing here works it out. The chances rest on the results so far, "
            "so if they have missed games already, part of it is in them",
            {"unit": provider.unit, "players": who})  # fmt: skip


def _withdrawn(season) -> tuple[str, str, dict]:
    found, why = [], "only an entrant of a drawn knockout can withdraw from it"
    for t in season.competition.ids:
        try:
            found.append(season._withdraw(t))
        except Unsupported as no:
            why = str(no) if season.competition.ranking is None else why
    if not found:
        return "unavailable", why, {}
    return "supported", "Whoever was to meet them goes through", {"teams": found}


def pieces(s) -> list[dict]:
    """Everything a selection has in it, each as what to select for it alone."""
    found = [{"kind": kind, "id": id, "put": {"scenario": one.to_dict(), "turned": None}}
             for kind, id, one in s.scenario.alone()]  # fmt: skip
    if s.turned:
        found.append({"kind": "turned", "id": s.turned.game,
                      "put": {"scenario": None, "turned": s.turned.to_dict()}})  # fmt: skip
    return found


def route(rules, path: str | list[str] | None) -> list[str]:
    """What a way is made of, each in the language of ``ask``, from words or from that."""
    from .phrases import event

    if isinstance(path, str):
        try:
            path = json.loads(path)
        except ValueError:
            raise ValueError("a path is a list of things that happen") from None
    if path is not None and (
        not isinstance(path, (list, tuple))
        or not all(isinstance(x, str) and x.strip() for x in path)
    ):
        raise ValueError("a path is a list of things that happen")
    path = list(path or ())
    if len(path) > STEPS:
        raise ValueError(f"a path has {STEPS} things in it at most")
    if path and rules.bracket is None:
        raise Unsupported("this competition has no knockout rounds. Its table decides it")
    return list(dict.fromkeys(event(rules, x) for x in path))


def _typed(path) -> list[str]:
    """What was asked for, as it came, so that a thing too many can be taken out again."""
    try:
        held = json.loads(path) if isinstance(path, str) else path
    except ValueError:
        return []
    return [x for x in held if isinstance(x, str)] if isinstance(held, (list, tuple)) else []


def along(future, path: Iterable[str]) -> tuple[SeasonFuture, list[dict]]:
    """The seasons that went a way, with how many did after each thing. Refused if too few did."""
    from .ask import World, event

    world, steps, on = World(future=future), [], future
    whole = int((future._share > 0).sum())
    for text in path:
        says, made = event(world, text)
        try:
            on = on.given(made)
        except Unsupported:
            raise Unsupported(f"none of {whole:,} seasons goes this way: {says}") from None
        n = int((on._share > 0).sum())
        steps.append({"says": says, "seasons": n})
    if not future.exact and path and steps[-1]["seasons"] < FEW:
        raise Unsupported(f"only {steps[-1]['seasons']} of {whole:,} seasons go this way, and "
                          f"under {FEW} say too little. Play more seasons, or ask for "
                          "less")  # fmt: skip
    return on, steps


def asked(future, team: str) -> dict:
    """What is told of a team: how many games it wins, and wherever its season can end."""
    from .timeline import _asked

    held = future.team(team)
    wins = {"wins": held.wins} if future.competition.ranking is not None else {}
    return wins | _asked(future, team)


def says(rules, team: str, what: str) -> str:
    """The same as a question in the language."""
    from .phrases import _Teams

    t = _Teams(rules).called(team)
    if what == "wins":
        return f"average of wins({t})"
    if what == "champion":
        return f"chance of champion({t})"
    if what.startswith("reaches "):
        return f"chance of reaches({t}, {what[8:]})"
    return f"chance of finishes({t}, {json.dumps(what)})"


def studio(app, s, team: str | None = None, path: str | None = None) -> dict:
    """What can be different here, what is, and what comes of it: of one team in full, and of the
    others where they move most."""
    from .application import _main
    from .trust import of as relied
    from .views import _says

    world = app.world(s)
    if world.refused:
        raise Unsupported(world.refused)
    place, season, before = world.place, world.season, world.before
    rules, after = season.competition, None if world.clash else world.after
    main = _main(before)[0]
    if team is None:
        best = lambda t: (before.estimate(asked(before, t)[main]).probability, t)  # noqa: E731
        id = max(rules.ids, key=best)
    else:
        id = rules.team(team).id
    held, base = (
        pieces(s),
        {k: v for k, v in s.to_dict().items() if k not in ("scenario", "turned")},
    )
    for x in held:
        one = app.select({**base, **{k: v for k, v in x["put"].items() if v}})
        x["says"] = (_says(one.scenario, season, place) or ["a possession goes another way"])[0]
        x["worlds"] = app.world(one)
        x["clash"] = x["worlds"].clash
    way, steps, stuck = None, [], None
    try:
        asks = route(rules, path)
        if after is not None and asks:
            way, steps = along(after, asks)
    except (Unsupported, ValueError, KeyError) as why:
        asks, stuck = _typed(path), str(why.args[0] if isinstance(why, KeyError) else why)
    both = " and ".join(f"({x})" if " or " in x else x for x in asks)
    given = f" given {both}" if way else ""
    rows = []
    for what, ask in asked(before, id).items():
        row = {"what": what, "now": _value(before, ask), "asks": says(rules, id, what) + given}
        row["with"] = _set(SeasonComparison(before, after), ask) if after and held else None
        row["way"] = _set(SeasonComparison(after, way), ask) if way else None
        seen = way or after or before
        row["trust"] = relied(app, place, row["asks"], seen.season, s if held else None)
        rows.append(row)
    several = after is not None and 1 < len(held) <= MOST and not any(x["clash"] for x in held)
    if several:
        for row in rows:
            ask = asked(before, id)[row["what"]]
            sole = [x["worlds"].after for x in held]
            if (parts := beyond(before, sole, after, ask)) is not None:
                parts["sure"] = [_set(SeasonComparison(before, f), ask)["clear"] for f in sole]
            row["parts"] = parts
    return {
        "team": id, "main": main, "seasons": s.draws, "can": can(place, world),
        "put": [{k: x[k] for k in ("kind", "id", "says", "clash")} for x in held],
        "clash": world.clash, "rows": rows, "apart": several,
        "most": MOST if len(held) > MOST else None,
        "path": {"asks": asks, "steps": steps, "refused": stuck, "most": STEPS,
                 "of": int((after._share > 0).sum()) if after else None},
        "others": _others(before, way or after, main, id) if after and (held or way) else [],
        "notes": _notes(world, held), "assumes": list((after or before).plan.assumptions),
        "called": _called(rules), "names": {"players": dict(place.names)} if place.invented else {},
    }  # fmt: skip


def _called(rules) -> dict[str, str]:
    """How a question names each team."""
    from .phrases import _Teams

    known = _Teams(rules)
    return {t: known.called(t) for t in rules.ids}


def _others(before, after, main: str, team: str) -> list[dict]:
    """The other teams whose chance moves most, beyond what sampling would do."""
    pair, found = SeasonComparison(before, after), []
    for t in before.competition.ids:
        ask = asked(before, t)[main]
        told = _set(pair, ask)
        if t != team and told["clear"]:
            found.append({"team": t, "now": _value(before, ask), **told})
    return sorted(found, key=lambda x: (-abs(x["change"]), x["team"]))[:OTHERS]


def _notes(world, held: Iterable[Mapping]) -> list[str]:
    """What has to be said of what was put in, and only of that."""
    s, season, found = world.selection, world.season, []
    playing = {t for f in season.fixtures if f.status == "in_progress" for t in f.sides}
    if on := sorted({x["team"] for x in s.scenario.out.values()} & playing):
        found.append(f"{', '.join(season.competition.team(t).name or t for t in on)} has a game "
                     "on. It goes on as it stands, whoever is out")  # fmt: skip
    if s.scenario.move:
        found.append("a game that is moved has the same chances as before. Nothing here knows of "
                     "rest or travel")  # fmt: skip
        if late := _late(world):
            found.append(f"{', '.join(late)} {'is' if len(late) == 1 else 'are'} moved to after "
                         "every other game of the table. The knockout rounds wait for it all "
                         "the same")  # fmt: skip
    if [f for f in map(season.fixture, s.scenario.cancel) if f.stage != REGULAR]:
        found.append("a knockout game that is called off is played all the same, as somebody has "
                     "to go through")  # fmt: skip
    if any(x["kind"] == "turned" for x in held):
        found.append("all of this is at the moment that possession was over")
    return found


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _late(world) -> list[str]:
    """Games of the table that were moved to after the last of the others."""
    season, moved = world.season, world.selection.scenario.move
    if season.competition.bracket is None:
        return []
    rest = [f.starts for f in season.fixtures
            if f.stage == REGULAR and f.remaining and f.starts and f.id not in moved]  # fmt: skip
    name = lambda t: season.competition.team(t).name or t  # noqa: E731
    return [f"{name(f.away)} at {name(f.home)}" for f in map(season.fixture, sorted(moved))
            if rest and f.stage == REGULAR
            and datetime.fromisoformat(moved[f.id]) > max(rest)]  # fmt: skip


def words(body: Mapping, name=lambda t: t) -> str:
    """A studio as a page of text."""
    pct = lambda x: "—" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    put = lambda what, x: pct(x) if what != "wins" else "—" if x is None else f"{x:.1f}"  # noqa: E731

    def move(what, x):
        if x is None or x["change"] is None:
            return "—"
        if abs(x["change"]) < 1e-12:
            return f"{put(what, x['value'])} (no change)"
        by = f"{x['change']:+.2f}" if what == "wins" else f"{100 * x['change']:+.1f}"
        return f"{put(what, x['value'])} ({by}{'' if x['clear'] else ', unclear'})"

    out = [f"# What if: {name(body['team'])}", ""]
    out += [f"- {x['says']}" + (f". It does not hold: {x['clash']}" if x["clash"] else "")
            for x in body["put"]] or ["Nothing is put in."]  # fmt: skip
    if body["clash"]:
        out += ["", f"Together these do not hold here: {body['clash']}."]
    path = body["path"]
    if path["refused"]:
        out += ["", f"The way asked for cannot be told: {path['refused']}."]
    for text, x in zip(path["asks"], path["steps"], strict=False):
        out.append(f"- {x['seasons']:,} of {path['of']:,} seasons go this way: {text}")
    with_, way = any(r["with"] for r in body["rows"]), any(r["way"] for r in body["rows"])
    head = ["", "As it is", *(["With what is put in"] if with_ else []),
            *(["And that way"] if way else []), "Can it be relied on"]  # fmt: skip
    out += ["", f"| {' | '.join(head)} |", f"|{'---|' * len(head)}"]
    for r in body["rows"]:
        cells = [r["what"], put(r["what"], r["now"]), *([move(r["what"], r["with"])] if with_ else []),
                 *([move(r["what"], r["way"])] if way else []), r["trust"]["says"]]  # fmt: skip
        out.append(f"| {' | '.join(cells)} |")
    if body["apart"]:
        out += ["", "Each by itself, and what they do at once beyond the sum:", ""]
        heads = [r["what"] for r in body["rows"] if r.get("parts")]
        out += [f"| | {' | '.join(heads)} |", f"|{'---|' * (len(heads) + 1)}"]

        def said(what, x, clear):
            if abs(x) < 1e-12:
                return "no change"
            return (f"{x:+.2f}" if what == "wins" else f"{100 * x:+.1f}") + (
                "" if clear else ", unclear")  # fmt: skip

        parts = {r["what"]: r["parts"] for r in body["rows"] if r.get("parts")}
        for k, x in enumerate(body["put"]):
            row = (said(w, parts[w]["alone"][k], parts[w]["sure"][k]) for w in heads)
            out.append(f"| {x['says']} | {' | '.join(row)} |")
        rest = (said(w, parts[w]["beyond"], parts[w]["clear"]) for w in heads)
        out.append(f"| Beyond the sum | {' | '.join(rest)} |")
    if body["others"]:
        out += ["", f"Who else moves, in {body['main']}:", ""]
        out += [
            f"- {name(x['team'])}: {pct(x['now'])} to {pct(x['value'])}" for x in body["others"]
        ]
    out += ["", *(f"- {_cap(n)}." for n in body["notes"])]
    out += ["", "What can be different here:", ""]
    out += [f"- {x['called']}: {x['state']}" + (f". {_cap(x['why'])}" if x["why"] else "") + "."
            for x in body["can"]]  # fmt: skip
    if with_ or way:
        out += ["", "Unclear is a change within three standard errors of nothing."]
    out += ["", "None of this says how likely what was put in is."]
    return "\n".join(out).replace("\n\n\n", "\n\n")


__all__ = ["Clash", "KINDS", "Scenario", "along", "can", "pieces", "route", "studio", "words"]
