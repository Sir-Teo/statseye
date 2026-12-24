"""Look past games over before they are learned from.

    from statseye.check import doubts, rename

    for d in doubts(past):
        print(d.what, d.about, d.why)
    past = rename(past, {"team:Rhein Neckar Löwen": "team:Rhein-Neckar Löwen"})
    past = rename(past, {d.about[1]: d.about[0] for d in doubts(past) if d.what == "name"})   # or all of them

Two faults of a file are looked for: a margin that cannot be true, and one side under two names. So
are closing lines the wrong way round, as bookmakers write -4.5 for a favourite, numbers known beforehand
that contradict each other in some games, as where two columns were swapped, and days that hold many
games of one side, as where all of an event carry its first day. The first two are the ones that cost
most accuracy of those that can be seen. A game told twice, a host and guest
swapped or a date some weeks out were tried on eleven histories and cost next to nothing. A wrong
winner costs most, and cannot be seen. Nothing is changed here: what is said is for you to judge.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import replace
from difflib import SequenceMatcher
from math import log
from statistics import median
from typing import NamedTuple

from .adapt import FREAK, Played

BAR, APART, LONG = 0.65, 0.05, 1
"""How alike two names must be, what each day on which both should have played but never did adds
to it, for six such days at most, and the seasons of the file between them after which they are let be."""
OTHER = re.compile(r"i{2,3}|b|\d|u\d\d|women|ladies|w|res|reserves|youth|jr")
"""A word that tells a second side of a club from the first."""

GROUP = 4
"""How many sides that never met the others are told of. Fewer are newcomers."""


class Doubt(NamedTuple):
    what: str
    """``margin``, ``name``, ``line``, ``fact``, ``time`` or ``apart``."""
    about: tuple[str, ...]
    """The event, or the two names, the one with more games first. For a fact, all the events.
    Nothing for lines and times, which are looked at together."""
    why: str
    size: float
    """How many times the usual margin, or how alike the two are. The largest come first."""


def _words(name: str) -> list[str]:
    for a, b in (("ß", "ss"), ("ø", "o"), ("ł", "l"), ("æ", "ae"), ("&", " and "), ("'", ""), ("’", "")):
        name = name.lower().replace(a, b)
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    return re.findall(r"\w+", plain)


def _alike(a: str, b: str) -> float:
    if a == b:
        return 1.0
    a, b = sorted((a, b), key=len)
    if len(a) < 3 or a[0] != b[0] or any(c.isdigit() for c in a + b):
        return 0.0
    if b.startswith(a):  # Shortened, as Neb. for Nebraska.
        return 0.75
    near = SequenceMatcher(None, a, b).ratio() if len(a) > 3 else 0.0
    return near if near >= 0.78 else 0.0


def _names(games: list[Played], kind: str) -> list[Doubt]:
    """Pairs that read alike, never met, and never played on one day."""
    played, met, all_days = defaultdict(Counter), set(), Counter()
    order = {s: i for i, s in enumerate(dict.fromkeys(g.contest.season for g in sorted(games, key=lambda g: g.contest.at)))}
    first, last = {}, {}
    for g in games:
        day, season = int(g.contest.at // 86400), order[g.contest.season]
        home, away = ([p for p in side if p.startswith(kind)] for side in (g.contest.home, g.contest.away))
        for p in (*home, *away):
            played[p][day] += 1
            first[p], last[p] = min(season, first.get(p, season)), max(season, last.get(p, season))
        all_days[day] += 1
        met.update((a, b) if a < b else (b, a) for a in home for b in away)

    def apart(a, b):
        return (min(a, b), max(a, b)) in met or not played[a].keys().isdisjoint(played[b])

    words = {p: _words(p[len(kind):]) for p in played}
    aside = {p: {w for x in re.findall(r"\((.*?)\)", p) for w in _words(x)} for p in played}
    common = Counter(w for some in words.values() for w in set(some))
    # A word that many share, or a short one such as FC, says little.
    weight = {w: log((len(played) + 1) / n) * (1.0 if len(w) > 3 else 0.35) for w, n in common.items()}
    near, tried, out = defaultdict(list), set(), []
    for p in sorted(played):
        for w in {w[:3] for w in words[p]}:
            near[w].append(p)
    for some in near.values():
        for i, a in enumerate(some):
            for b in some[i + 1:]:
                if (a, b) in tried:
                    continue
                tried.add((a, b))
                if apart(a, b) or (aside[a] and aside[b] and aside[a] != aside[b]):
                    continue
                if any(OTHER.fullmatch(w) for w in set(words[a]) ^ set(words[b])):
                    continue
                same, left, rest = 0.0, 0.0, [*words[b]]
                for w in sorted(words[a], key=lambda w: -weight[w]):
                    like, found = max(((_alike(w, x), x) for x in rest), default=(0.0, ""))
                    if like:
                        rest.remove(found)
                        both = (weight[w] + weight[found]) / 2
                        same, left = same + like * both, left + (1 - like) * both
                    else:
                        left += weight[w]
                size = same / (same + left + sum(weight[w] for w in rest) or 1.0)
                if size < BAR - 6 * APART:
                    continue
                if max(first[a], first[b]) - min(last[a], last[b]) > LONG + 1:
                    continue
                since, until = max(min(played[a]), min(played[b])), min(max(played[a]), max(played[b]))
                # On how many days would both have played, were they two sides?
                whole = sum(n for d, n in all_days.items() if since <= d <= until)
                theirs = sum(n for d, n in played[b].items() if since <= d <= until)
                days = sum(theirs * all_days[d] / whole for d in played[a] if since <= d <= until) if whole else 0.0
                size += APART * min(6.0, days)
                if size >= BAR:
                    n = {p: sum(played[p].values()) for p in (a, b)}
                    a_, b_ = sorted((a, b), key=lambda p: (-n[p], p))
                    out.append(Doubt("name", (a_, b_), f"alike, {n[a_]} and {n[b_]} games, never against each other or on one day"
                                     + (f", where {days:.0f} such days were to be expected" if days >= 1 else ""), size))
    # The likeliest first, and none that could not be true together with those before it.
    kept, one = [], {p: [p] for p in played}
    for d in sorted(out, key=_order):
        a, b = (one[p] for p in d.about)
        if a is not b and not any(apart(x, y) for x in a for y in b):
            a += b
            one.update(dict.fromkeys(b, a))
            kept.append(d)
    return kept


def _order(d: Doubt) -> tuple:
    return -d.size, d.about


def _lines(games: list[Played]) -> list[Doubt]:
    """Whether closing lines point at those who lost."""
    has = [g for g in games if g.line and g.margin]
    right = sum(g.line * g.margin > 0 for g in has)
    if len(has) < 50 or right > 0.4 * len(has):
        return []
    return [Doubt("line", (), f"only {right} of {len(has)} closing lines are for the side that won. A line is the margin "
                  "expected for the home side, above zero where it is the favourite", 1 - right / len(has))]


def _facts(games: list[Played]) -> list[Doubt]:
    """Where two numbers that nearly always favour the same side favour opposite ones, and by much."""
    names, out = sorted({n for g in games for n in g.contest.factors}), []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            has = [(g.contest.event, x, y) for g in games if (x := g.contest.factors.get(a)) and (y := g.contest.factors.get(b))]
            if len(has) < 50:
                continue
            wide = [median(abs(r[k]) for r in has) for k in (1, 2)]
            much = [(e, x * y > 0) for e, x, y in has if abs(x) > wide[0] and abs(y) > wide[1]]
            same = sum(s for _, s in much)
            odd = [e for e, s in much if s != (2 * same > len(much))]
            if odd and len(much) >= 50 and len(odd) <= 0.1 * len(much):
                out.append(Doubt("fact", tuple(odd), f"{a} and {b} contradict each other in {len(odd)} games, and hardly ever elsewhere. "
                                 "Look for swapped columns", len(odd) / len(much)))
    return out


def _times(games: list[Played], kind: str) -> list[Doubt]:
    """Whether sides often have three games or more at one moment, and so in no known order."""
    at = Counter((p, g.contest.at) for g in games for side in (g.contest.home, g.contest.away) for p in side if p.startswith(kind))
    by = Counter()
    for (_, when), n in at.items():
        by[when] += n * (n > 2)
    many = sum(by.values())
    if many <= 0.02 * sum(at.values()):
        return []
    return [Doubt("time", (), f"{many / sum(at.values()):.0%} of the time a side has three games or more at one moment. If these are the first "
                  "days of events, a game teaches later or earlier than it should, and counting games or days of rest tells who won",
                  many / sum(at.values()))]


def _apart(games: list[Played], kind: str) -> list[Doubt]:
    """Groups of sides that never met, nor met others who did. Nothing tells which of them is stronger."""
    leads: dict[str, str] = {}

    def lead(p):
        while leads.setdefault(p, p) != p:
            leads[p] = p = leads[leads[p]]
        return p

    for g in games:
        sides = [p for side in (g.contest.home, g.contest.away) for p in side if p.startswith(kind)]
        for p in sides:
            leads[lead(p)] = lead(sides[0])
    groups: dict[str, list[str]] = {}
    for p in sorted(leads):
        groups.setdefault(lead(p), []).append(p)
    most, *others = sorted(groups.values(), key=lambda x: (-len(x), x)) or [[]]
    return [Doubt("apart", (most[0], some[0]), f"{len(some)} sides, this last one among them, never met the {len(most)} of the first, "
                  "so how they compare is not known", len(some) / len(leads)) for some in others if len(some) >= GROUP]


def doubts(games: Iterable[Played], *, kind: str = "team") -> list[Doubt]:
    """What looks wrong in past games, the likeliest of each sort first."""
    games = list(games)
    wide = [abs(g.margin) for g in games if g.margin]
    usual = median(wide) if wide else 0.0
    out = [Doubt("margin", (g.contest.event,), f"won by {abs(g.margin):g}, where {usual:g} is usual", abs(g.margin) / usual)
           for g in games if abs(g.margin) > FREAK * usual]
    return _lines(games) + _facts(games) + _times(games, kind + ":") + sorted(out, key=_order) + _names(games, kind + ":") + _apart(games, kind + ":")


def rename(games: Iterable[Played], names: Mapping[str, str]) -> list[Played]:
    """The same games with parts called by other names, such as ``{"team:Old": "team:New"}``."""
    def of(side):
        out = {}
        for p, w in side.items():
            seen = {p}
            while p in names and names[p] not in seen:
                p = names[p]
                seen.add(p)
            out[p] = out.get(p, 0.0) + w
        return out

    return [g._replace(contest=replace(g.contest, home=of(g.contest.home), away=of(g.contest.away))) for g in games]


__all__ = ["Doubt", "doubts", "rename"]
