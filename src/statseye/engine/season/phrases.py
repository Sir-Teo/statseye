"""Plain sentences about a season to come, read into the language of ``ask``.

    from statseye.engine.season.phrases import compose, read

    read(rules, "P(Boston wins championship | Boston finishes first)")
    #  chance of champion(BOS) given first(BOS)
    read(rules, "Expected wins for Memphis over the next 10 games")
    #  average of wins(MEM, next(10))
    read(rules, "Which three remaining games most affect San Antonio's championship probability?")
    #  stakes of champion(SAS) top 3
    compose("BOS", "champion", given=["first(BOS)"])
    #  chance of champion(BOS) given first(BOS)

This is a list of sentence forms, and no more than that. A sentence is one
of them or it is refused, with the part that could not be read and what can
stand there. Nothing is guessed: a name that fits two teams is refused with
both. The question it was read as goes with every answer, so that a reader
sees what was asked.

``If`` is refused in a sentence. It can mean either of two questions, which
have two answers: the seasons in which something happens (``given``), or
the season with a result put in and played again (``if GAME = TEAM``).

``compose`` writes a question from its parts: a team, a target, a time and
a set of conditions, each said in either way.
"""

import json
import re
from collections.abc import Callable, Iterable, Mapping
from functools import lru_cache

from .ask import Mistake, Name, _near
from .ask import read as _question

NBA = {
    "ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets",
    "CHA": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
    "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons",
    "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
    "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies",
    "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
    "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder",
    "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
    "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs",
    "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards",
}  # fmt: skip
"""The names people use. The records have the league's own short ones alone."""
KNOWN = {("basketball", "nba"): NBA}
MOST = 12
"""Things joined in one sentence, at most."""

ONES = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
        "fifteen sixteen seventeen eighteen nineteen twenty").split()  # fmt: skip
NUMBERS = {w: n for n, w in enumerate(ONES, 1)}
ORDINALS = {w: n for n, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
    "thirteenth fourteenth fifteenth".split(), 1)}  # fmt: skip
N = rf"(?:\d{{1,3}}|{'|'.join(ONES)})"
TH = rf"(?:\d{{1,2}}(?:st|nd|rd|th)|{'|'.join(ORDINALS)})"
ITS = r"(?:its|their|the|his|her)"
TITLE = r"(?:the )?(?:(?:nba|league|overall|season) )?(?:championship|title)"
"""The title of the whole competition. A division's or a conference's is another thing."""
FORMS = (
    "wins the championship", "finishes first", "finishes 3rd", "makes the playoffs",
    "misses the playoffs", "reaches the conference finals", "beats TEAM", "loses to TEAM",
    "beats TEAM on 2026-12-25", "wins its next game", "loses its next three games",
    "wins at least 7 of its next 10 games", "wins at least 50 games",
    "wins at least 3 more games", "wins more games than TEAM", "meets TEAM", "finishes last",
    "finishes in the top 3",
)  # fmt: skip
"""What can be said of a team, each by an example."""
SENTENCES = (
    "P(Boston wins championship | Boston finishes first)",
    "chance that Denver makes the playoffs and Dallas misses the playoffs",
    "what is the probability that Cleveland reaches the finals given Cleveland loses its next "
    "three games",
    "expected wins for Memphis over the next 10 games",
    "how many games will Memphis win over its next 10 games",
    "how many more games will Memphis win",
    "which three remaining games most affect San Antonio's championship probability",
    "who wins the championship",
    "how likely is Denver to win the championship",
    "what are Boston's chances of making the playoffs given Boston loses its next game",
    "which team is most likely to finish last",
    "where will Memphis finish",
)  # fmt: skip
"""Whole sentences, each by an example of the NBA."""
_WINS = r"how often (?:does|do|did) the {} (?:team|side)s? win"
PAST = {
    "how often does the home team win": (_WINS.format("home"), "past share of home_win"),
    "how often does the away team win": (
        _WINS.format("(?:away|visiting|road)"), "past share of away_win"),
    "how often do games go to overtime": (
        r"how often (?:do|did) games go (?:in)?to overtime", "past share of overtime"),
    "how often do games end in a draw": (
        r"how often (?:do|did) games end (?:in a draw|level)", "past share of drawn"),
    "how often does a team that trails at halftime come back to win": (
        r"how often (?:does|do|did) (?:a |the )?(?:teams?|sides?) (?:(?:that|which|who) )?"
        r"(?:trails?|trailed|trailing|(?:is|are|was|were) behind|behind) at half-?time "
        r"(?:come back (?:to|and) )?win", 'past share of came_back("halftime")'),
    "what was the average margin of victory": (
        r"what (?:is|was) the (?:average|mean|usual) (?:margin of victory|winning margin)",
        "past average of winning_margin"),
}  # fmt: skip
"""Sentences about games that are over: each with its form, and the question it is."""


class Unknown(Mistake):
    """A text that is none of the sentences known here, not even in its outline."""


def _number(text: str) -> int:
    return NUMBERS.get(text) or int(text)


def _plain(text: str) -> str:
    """Words alone, in small letters, for names to be held against each other."""
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _bare(text: str) -> str:
    """A text without the quotes around all of it."""
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] == '"':
        try:
            return str(json.loads(text))
        except ValueError:
            return text[1:-1]
    return text


class _Teams:
    """Teams by every way of naming one: its ID, its name, and any part of a name that is of no
    other. A part two teams share names neither."""

    def __init__(self, rules):
        self.rules, self.whole, self.part, raw = rules, {}, {}, 0
        more = KNOWN.get((rules.sport, rules.key), {})
        for t in rules.teams:
            for name in dict.fromkeys((t.id, t.name, more.get(t.name, t.name))):
                words = _plain(name).split()
                self.whole.setdefault(" ".join(words), set()).add(t.id)
                for i in range(len(words)):
                    for j in range(i + 1, len(words) + 1):
                        self.part.setdefault(" ".join(words[i:j]), set()).add(t.id)
                raw = max(raw, len(name.split()))
        # A sign such as & stands among the words of a text and not among those held here.
        self.longest = max(raw, *(len(x.split()) for x in self.whole))
        self.exact = {x: t.id for t in rules.teams for x in (t.name, t.id)}

    def called(self, id: str) -> str:
        """A team as a question names it: by its ID, or where that is a bare number its name."""
        return str(Name(self.rules.team(id).name if id.isdigit() else id))

    def named(self, text: str) -> set[str]:
        """The teams a text may mean: the one whose ID or name it is to the letter, or else those
        it could be, whatever its capitals and signs."""
        if (id := self.exact.get(_bare(text))) is not None:
            return {id}
        words = _plain(text).removeprefix("the ")
        return self.whole.get(words) or self.part.get(words) or set()

    def one(self, text: str) -> str:
        found = self.named(text)
        if len(found) == 1:
            return next(iter(found))
        if found:
            which = ", ".join(sorted(map(self.called, found)))
            raise Mistake(f"{text.strip()!r} is more than one team: {which}")
        raise _near(text.strip(), self.whole, "team", 0)

    def leading(self, text: str) -> tuple[str, str] | None:
        """The team a text begins with, by the longest name that fits, and what follows it."""
        words, several = text.split(), None
        start = 1 if words and words[0].casefold() == "the" else 0
        for n in range(min(self.longest, len(words) - start), 0, -1):
            found = self.named(" ".join(words[start : start + n]))
            if len(found) == 1:
                return next(iter(found)), " ".join(words[start + n :])
            several = several or (found and " ".join(words[start : start + n]))
        if several:
            self.one(several)  # Says which they are.
        return None


@lru_cache(maxsize=64)
def _rounds(rounds: tuple[str, ...]) -> dict[str, str]:
    return {_plain(r): r for r in rounds}


class _Reader:
    def __init__(self, rules):
        self.rules, self.teams = rules, _Teams(rules)
        rounds = tuple(rules.bracket.rounds) if rules.bracket is not None else ()
        self.rounds, self.last = _rounds(rounds), rounds[-1] if rounds else None

    # What may happen.

    def event(self, text: str) -> str:
        """Something that happens, or several joined by and, or: each a team and what it does, or
        a part of the language itself."""
        pieces = re.split(r"(\s+(?:and|or)\s+)", text.strip(), flags=re.IGNORECASE)
        if len(pieces) > 2 * MOST:
            raise Mistake(f"at most {MOST} things are joined by and, or")
        wrong: dict[int, Mistake | None] = {}

        def rest(i: int) -> list[str] | None:
            """The pieces from one on, each with the word before the next. The word may be part of
            a piece, as in a name, or in 3 or fewer: then it is read on to a later one."""
            if i in wrong:
                return None
            why = None
            for j in range(i, len(pieces), 2):
                try:
                    said = self._one("".join(pieces[i : j + 1]))
                except Mistake as first:
                    said, why = None, why or first
                if said is not None:
                    if j + 1 == len(pieces):
                        return [said]
                    if (more := rest(j + 2)) is not None:
                        return [said, pieces[j + 1].strip().lower(), *more]
            wrong[i] = why
            return None

        if found := rest(0):
            return " ".join(found)
        last = max(wrong)
        if wrong[last] is not None:
            raise wrong[last]
        held = "".join(pieces[last:]).strip()
        if self.teams.leading(held.removeprefix("not ")) is None:
            raise Mistake(f"this begins with no team known here: {held!r}")
        raise Mistake(f"this is not something a team does: {held!r}. Name a team, and say one of: "
                      f"{'; '.join(FORMS)}")  # fmt: skip

    def _one(self, text: str) -> str | None:
        text = text.strip()
        if text.casefold().startswith("not "):
            inner = self._one(text[4:])
            return inner and f"not ({inner})"
        try:
            asked = _question(f"chance of {text}")
        except Mistake:
            asked = None
        if asked is not None and str(asked) == f"chance of {asked.of}" and "(" in text:
            return str(asked.of)
        held = self.teams.leading(text)
        if held is None:
            return None
        team, rest = held
        return self._does(
            self.teams.called(team), re.sub(r"\s+", " ", rest.casefold()).strip(" .?!")
        )

    def _does(self, team: str, rest: str) -> str | None:
        """What a team does, as the language says it."""
        is_ = lambda form: re.fullmatch(form, rest)  # noqa: E731
        if m := is_(r"(?:(?:does|do|will|can) ?not|(?:do|does|wo)n['’]t|never) (.+)"):
            said = self._does(team, m[1])
            return said and f"not ({said})"
        rest = re.sub(r"^(?:(?:is|are) going to|will|to|does|do|can) ", "", rest)
        if m := is_(r"and (.+?) both (.+)"):
            two = self._does(self.teams.called(self.teams.one(m[1])), m[2])
            one = two and self._does(team, m[2])
            return one and f"(({one}) and ({two}))"
        if is_(rf"wins? (?:{TITLE}|it all)") or is_(r"(?:is|are|be|becomes?) (?:the )?champions?"):
            return f"champion({team})"
        if self.last and is_(rf"wins? (?:the )?{re.escape(_plain(self.last))}"):
            return f"champion({team})"
        if m := is_(rf"(?:finish(?:es)?|ends?|comes?|places?)(?: up)?(?: in)? ({TH})(?: place)?"
                    r"(?: in (?:its|their|the) (\w+))?"):  # fmt: skip
            # A place is of the group the table is ordered by, and of no other.
            level = self.rules.ranking.level if self.rules.ranking is not None else None
            if m[2] and m[2] not in ("group", *((level,) if level else ("table", "league"))):
                return None
            place = ORDINALS.get(m[1]) or int(re.match(r"\d+", m[1])[0])
            return f"seed({team}) = {place}"
        if m := is_(rf"(?:finish(?:es)?|ends?|comes?)(?: up)? (?:(?:in )?(last)|in the "
                    rf"(top|bottom) ({N}))(?: place)?"):  # fmt: skip
            if m[2] == "top":
                return f"seed({team}) <= {_number(m[3])}"
            level = self.rules.ranking.level if self.rules.ranking is not None else None
            sizes = {len(g) for g in self.rules.groups(level).values()}
            if len(sizes) > 1:
                raise Mistake(f"{rest!r} is another place in each group, as they are not of one "
                              "size. Say which place, as in finishes 5th")  # fmt: skip
            (size,) = sizes
            if m[1]:
                return f"seed({team}) = {size}"
            if _number(m[3]) >= size:
                raise Mistake(f"{rest!r} is all of them, as each group has {size}")
            return f"seed({team}) >= {size + 1 - _number(m[3])}"
        held = self.rules.bracket is not None
        if held and is_(r"(?:makes?|reach(?:es)?|qualif(?:y|ies) for|gets? (?:in)?to) "
                        r"(?:the )?playoffs"):  # fmt: skip
            return f"playoffs({team})"
        if held and is_(r"miss(?:es)? (?:the )?playoffs"):
            return f"not playoffs({team})"
        if m := is_(r"(?:reach(?:es)?|makes?|plays? in|gets? to) (?:the )?(.+)"):
            round_ = self.rounds.get(_plain(m[1]))
            return round_ and f"reaches({team}, {Name(round_)})"
        if m := is_(r"(?:and (.+?) meet|meets? (.+?))(?: each other)?(?: in (?:the )?(.+))?"):
            if m[1] and not m[3]:
                raise Mistake("two teams may meet in the table or after it. Say in which round, "
                              "as in meet in the finals")  # fmt: skip
            round_ = self.rounds.get(_plain(m[3])) if m[3] else None
            if m[3] and round_ is None:
                return None
            other = self.teams.called(self.teams.one(m[1] or m[2]))
            return f"meets({team}, {other}" + (f", {Name(round_)})" if round_ else ")")
        if m := is_(r"(wins?|los(?:es?)) (?:its|their|the) next game"):
            return f"{'beats' if m[1][0] == 'w' else 'loses'}({team}, next)"
        if m := is_(rf"(wins?|los(?:es?)) (?:all (?:of )?)?{ITS} next ({N}) games"):
            n = _number(m[2])
            return f"{'wins' if m[1][0] == 'w' else 'losses'}({team}, next({n})) = {n}"
        if m := is_(r"(wins?|los(?:es?)) more games than (.+)"):
            what = "wins" if m[1][0] == "w" else "losses"
            return f"{what}({team}) > {what}({self.teams.called(self.teams.one(m[2]))})"
        many = rf"(at least|at most|exactly|more than|fewer than|less than)? ?({N})( or more| or fewer)?"
        if m := is_(rf"(wins?|los(?:es?)) {many}( more)?(?: games?)?(?: (?:of|in|over) {ITS} next "
                    rf"({N})(?: games)?)?"):  # fmt: skip
            if bool(m[2]) == bool(m[4]):
                raise Mistake(f"{rest!r} can mean two things. Say at least, at most or exactly "
                              "how many")  # fmt: skip
            op = {"at least": ">=", "at most": "<=", "exactly": "=", "more than": ">",
                  "fewer than": "<", "less than": "<", " or more": ">=",
                  " or fewer": "<="}[m[2] or m[4]]  # fmt: skip
            what = "wins" if m[1][0] == "w" else "losses"
            time = f", next({_number(m[6])})" if m[6] else ", left" if m[5] else ""
            return f"{what}({team}{time}) {op} {_number(m[3])}"
        if m := is_(r"(beats?|defeats?|loses? to) (.+?)(?: on (\d{4}-\d\d-\d\d)|"
                    r" in (?:their|its|the) next (?:game|match|meeting)| (?:the )?next time they "
                    r"(?:meet|play))?"):  # fmt: skip
            what = "loses" if m[1].startswith("lose") else "beats"
            other = self.teams.called(self.teams.one(m[2]))
            return f"{what}({team}, {other}" + (f", {m[3]})" if m[3] else ")")
        return None

    # Whole sentences.

    def question(self, text: str) -> str:
        said = re.sub(r"\s+", " ", text.replace("’", "'")).strip().rstrip("?.! ")
        said = re.sub(r"^(who|which team)'s ", r"\1 is ", said, flags=re.IGNORECASE)
        is_ = lambda form: re.fullmatch(form, said, re.IGNORECASE)  # noqa: E731
        if m := is_(r"P ?\((.+)\)"):
            return self._chance(*self._split(m[1]))
        if m := is_(r"E ?\((.+)\)"):
            what, given = self._split(m[1])
            return f"average of {self._figure(what)}" + self._given(given)
        if m := is_(rf"which (?:(?:are|is) the )?(?:({N}) )?(?:(?:remaining|upcoming|next) )?"
                    r"(games?)(?: left| remaining| to come)? (?:that )?(?:most )?"
                    r"(?:affects?|matters?|moves?|decides?|changes?)(?: the)?(?: most)?"
                    r"(?: to| for)? (.+?)(?: (?:the )?most)?"):  # fmt: skip
            aim, given = self._split(m[3])
            one = " top 1" if m[2].lower() == "game" else ""
            top = f" top {_number(m[1].lower())}" if m[1] else one
            return f"stakes of {self._aim(aim)}{self._given(given)}{top}"
        if m := is_(r"(?:who|which teams?) (?:(?:is|are) (?:the )?(most likely|likeliest|"
                    r"favou?red) )?(.+ .+)"):  # fmt: skip
            what, given = self._split(m[2])
            return self._who(what) + self._given(given) + (" top 3" if m[1] else "")
        if m := is_(r"where (?:will|does|do) (.+?) (?:finish|end up)( .+)?"):
            time, given = self._split(m[2] or "")
            if not time.strip():
                team = self.teams.called(self.teams.one(m[1]))
                return f"distribution of seed({team})" + self._given(given)
        if m := is_(r"(?:what(?:'s| is| are) )?(?:the )?(?:expected|average|mean) "
                    r"(?:number of )?(.+)"):  # fmt: skip
            what, given = self._split(m[1])
            return f"average of {self._figure(what)}" + self._given(given)
        if m := is_(r"(?:what(?:'s| is| are) )?(.+?)(?:'s|(?<=s)') (?:expected|average) "
                    r"(?:number of )?(wins|losses|draws|points)(.*)"):  # fmt: skip
            time, given = self._split(m[3])
            return f"average of {self._figure(f'{m[2]} for {m[1]}{time}')}" + self._given(given)
        if m := is_(r"how many (more )?(?:games )?(?:will|does|do|should) (.+) (win|lose)(.*)"):
            time, given = self._split(m[4])
            what = "wins" if m[3].lower() == "win" else "losses"
            return (f"average of {what}({self.teams.called(self.teams.one(m[2]))}"
                    f"{self._time(time, more=bool(m[1]))})" + self._given(given))  # fmt: skip
        if m := is_(r"(?:what(?:'s| is| are) )?(?:the )?(?:chances?|probability|odds|likelihood) "
                    r"(?:(?:that|of) (.+)|([^(]+))") or is_(r"how likely is it (?:that )?(.+)"):  # fmt: skip
            return self._chance(*self._split(m[m.lastindex]))
        if m := is_(r"(?:will|how likely (?:is|are)) (.+)"):
            return self._chance(*self._split(m[1]))
        if m := is_(r"(?:(?:is|are) )(.+?) going to (.+)"):
            return self._chance(*self._split(f"{m[1]} will {m[2]}"))
        if m := is_(r"(?:what(?:'s| is| are| happens to) )?(.+?(?:'s|(?<=s)') (?:.+ )?"
                    r"(?:probability|chances?|odds|hopes)\b.*)"):  # fmt: skip
            aim, given = self._split(m[1])
            return f"chance of {self._aim(aim)}" + self._given(given)
        raise Unknown("no sentence known here reads so")

    def _who(self, text: str) -> str:
        """The chance of each team to do what is said."""
        does = self._does("team", re.sub(r"\s+", " ", text.casefold()).strip())
        if does is None or re.search(r"\b(?:beats|loses|meets)\(team, (?!next\b)", does):
            raise Mistake(f"this is not something each team can be asked of: {text!r}. Say one of: "
                          f"{'; '.join(x for x in FORMS if 'TEAM' not in x)}")  # fmt: skip
        return f"chance of {'first(team)' if does == 'seed(team) = 1' else does} for each team"

    def _split(self, text: str) -> tuple[str, str | None]:
        """What is asked, and what is given."""
        parts = re.split(r"\s*\|\s*|\s+(?:given(?: that)?|knowing(?: that)?)\s+", text,
                         flags=re.IGNORECASE)  # fmt: skip
        if len(parts) > 2:
            raise Mistake("say what is given once, joined by 'and' where it is several things")
        if re.search(r"\bif\b|\bassuming\b", text, re.IGNORECASE):
            raise Mistake("'if' can mean two things here. For the seasons in which something "
                          "happens say 'given'. To put a result in and play the rest again, ask "
                          "in the language: chance of champion(TEAM) if GAME = TEAM")  # fmt: skip
        return parts[0], parts[1] if len(parts) > 1 else None

    def _given(self, text: str | None) -> str:
        return "" if text is None else f" given {self.event(text)}"

    def _chance(self, what: str, given: str | None) -> str:
        return f"chance of {self.event(what)}" + self._given(given)

    def _time(self, text: str, more: bool = False) -> str:
        """Over its next games, over all it has left or by a day, as what a count may also take.
        ``more`` is of games still to come alone, and of none it has played."""
        text = text.strip().casefold()
        if re.fullmatch(r"(?:games )?(?:(?:over|in|for|from) )?(?:the rest of (?:the|its|their) "
                        r"season|(?:its|their|the) remaining games|here(?: on)?|now on)", text):  # fmt: skip
            return ", left"
        if not text or re.fullmatch(r"(?:in all|this season|in the season|games)", text):
            return ", left" if more else ""
        if m := re.fullmatch(rf"(?:games )?(?:(?:over|in|of|from|across) )?{ITS} next (?:({N}) )?"
                             r"games?", text):  # fmt: skip
            return f", next({_number(m[1]) if m[1] else 1})"
        if m := re.fullmatch(r"(?:games )?(?:by|through) (\d{4}-\d\d-\d\d)", text):
            if more:
                raise Mistake("how many more by a day is not asked in words, as a count by a day "
                              "has those so far in it. Leave out 'more' for that, or say over its "
                              "next 10 games")  # fmt: skip
            return f", {m[1]}"
        raise Mistake(f"this is not a time: {text!r}. Say over its next 10 games, or by 2026-12-25")

    def _figure(self, text: str) -> str:
        """Something counted of a team over a time."""
        if "(" in text:
            try:
                return str(_question(f"average of {text}").of)
            except Mistake:
                try:  # The name of a team may have a bracket in it.
                    return self._counted(text)
                except Mistake:
                    pass
                raise
        return self._counted(text)

    def _counted(self, text: str) -> str:
        more = re.match(r"(?:more|remaining|further|additional) (?=wins|losses|draws|points)", text,
                        re.IGNORECASE)  # fmt: skip
        text = text[more.end():] if more else text  # fmt: skip
        m = re.fullmatch(r"(wins|losses|draws|points) (?:for|of|by) (.+?)"
                         r"((?: over| in| across| by| through| for the rest| from here| from now) .+"
                         r"| from here)?", text, re.IGNORECASE)  # fmt: skip
        if m is None:
            m = re.fullmatch(r"(.+?)(?:'s|') (wins|losses|draws|points)(.*)", text, re.IGNORECASE)
            m = m and (None, m[2], m[1], m[3])
        if m is None:
            raise Mistake(f"this is not something counted of a team: {text!r}. Say wins, losses, "
                          "draws or points for a team, as in wins for TEAM over its next 10 games")  # fmt: skip
        return (f"{m[1].lower()}({self.teams.called(self.teams.one(m[2]))}"
                f"{self._time(m[3] or '', more=bool(more))})")  # fmt: skip

    def _aim(self, text: str) -> str:
        """A chance named as a thing, as in a team's championship probability."""
        m = re.fullmatch(r"(.+?)(?:'s|(?<=s)') (?:(.+?) )?(?:probability|chances?|odds|hopes)"
                         r"(?: (?:of|to) (.+))?", text, re.IGNORECASE)  # fmt: skip
        if m is not None:
            team = self.teams.called(self.teams.one(m[1]))
            named = (m[2] or "").casefold().strip()
            if not m[3] and re.fullmatch(TITLE, named):
                return f"champion({team})"
            if not m[3] and re.fullmatch(r"playoffs?", named):
                return f"playoffs({team})"
            if not m[3] and self.rounds.get(_plain(named)):
                return f"reaches({team}, {Name(self.rounds[_plain(named)])})"
            if m[3] and not named:
                does = re.sub(r"^(\w+)ing\b", lambda x: _verb(x[1].casefold()), m[3].casefold())
                if found := self._does(team, does):
                    return found
            raise Mistake(f"this is not a chance known here: {text!r}. Say championship or "
                          "playoff, or a round, as in TEAM's championship probability")  # fmt: skip
        return self.event(text)


def _verb(stem: str) -> str:
    """``winning`` back to ``win``, ``making`` to ``make``."""
    if len(stem) > 2 and stem[-1] == stem[-2] and stem[-1] != "s":
        return stem[:-1]
    return {"mak": "make", "los": "lose", "qualify": "qualify"}.get(stem, stem)


def read(rules, text: str) -> str:
    """A sentence as a question of the language, checked to be one. ``Mistake`` where it is none
    of the forms."""
    try:
        return str(_question(_Reader(rules).question(text)))
    except Mistake as why:
        raise type(why)(why.why, None) from None


def past(text: str) -> str | None:
    """A sentence about games that are over as a question of the language. None where it is none
    of ``PAST``. It names no team, so it needs no season."""
    said = re.sub(r"\s+", " ", text).strip().rstrip("?.! ")
    said = re.sub(r" in (?:the )?past(?: games)?$", "", said, flags=re.IGNORECASE)
    for form, question in PAST.values():
        if re.fullmatch(form, said, re.IGNORECASE):
            return str(_question(question))
    return None


def event(rules, text: str) -> str:
    """Something that happens, said in words or in the language, as the language says it."""
    return _Reader(rules).event(text)


TARGETS: Mapping[str, tuple[str, str, bool]] = {
    "champion": ("wins the title", "chance of champion({team})", False),
    "first": ("finishes first", "chance of first({team})", False),
    "playoffs": ("makes the playoffs", "chance of playoffs({team})", False),
    "wins": ("wins expected", "average of wins({team}{time})", True),
    "losses": ("losses expected", "average of losses({team}{time})", True),
    "points": ("points expected", "average of points({team}{time})", True),
    "beats": ("wins its next game", "chance of beats({team}, next)", False),
    "stakes": ("the games left that say most of its title", "stakes of champion({team})", False),
}
"""What a question begins with, what it is called, and whether it is asked of a time."""


def examples(rules) -> tuple[list[str], list[str]]:
    """``FORMS`` and ``SENTENCES`` as they are said of a competition: those that can be, of its
    own teams."""
    names = [t.name for t in rules.teams]
    own = KNOWN.get((rules.sport, rules.key)) is not None
    if not own:
        said = dict.fromkeys(re.findall(r"San Antonio|\b(?!P\b)[A-Z][a-z]+", " ".join(SENTENCES)))
        new = {x: names[k % len(names)] for k, x in enumerate(said)}

    def can(how: Callable, text: str) -> bool:
        try:
            how(rules, text)
        except Mistake:
            return False
        return True

    sentences = [x if own else re.sub("|".join(new), lambda m: new[m[0]], x) for x in SENTENCES]
    return ([x for x in FORMS if can(event, f"{names[0]} {x.replace('TEAM', names[1])}")],
            [x for x in sentences if can(read, x)])  # fmt: skip


def targets(rules) -> list[dict]:
    """Those of ``TARGETS`` a competition has: points where its table is ordered by them, the
    playoffs where it has a bracket, and the title where something decides it."""
    title = rules.bracket is not None or "champion" in rules.places
    has = {"champion": title, "stakes": title, "playoffs": rules.bracket is not None,
           "points": rules.points is not None}  # fmt: skip
    return [{"key": k, "words": words, "timed": timed}
            for k, (words, _, timed) in TARGETS.items() if has.get(k, True)]  # fmt: skip


def compose(rules, team: str, target: str, time: str | None = None, *,
            given: Iterable[str] = (), top: int | None = None) -> str:  # fmt: skip
    """A question from its parts: a team; a target, one of ``TARGETS`` or something said of the
    team, such as ``wins at least 50 games``; a time where the target is counted over one, a day,
    ``next 10``, or ``left`` for all it has left; and what is given, each said in words or in the
    language. Of several things
    given, all."""
    reader = _Reader(rules)
    id = reader.teams.called(reader.teams.one(team))
    if target in TARGETS:
        _, form, timed = TARGETS[target]
    else:
        does = reader._does(id, re.sub(r"\s+", " ", target.casefold()).strip(" .?!"))
        if does is None:
            raise Mistake(f"{target!r} is nothing known to ask of a team. Ask "
                          f"{', '.join(TARGETS)}, or say one of: {'; '.join(FORMS)}")  # fmt: skip
        form, timed = f"chance of {does}", False
    when = ""
    if time:
        if not timed:
            raise Mistake(f"{target!r} is not counted over a time")
        n = re.fullmatch(rf"next ({N})(?: games)?", time.strip(), re.IGNORECASE)
        left = time.strip().casefold() == "left"
        when = (f", next({_number(n[1].lower())})" if n else ", left" if left else
                f", {Name(time.strip())}")  # fmt: skip
    text = form.format(team=id, time=when)
    if held := [reader.event(x) for x in given if x.strip()]:
        text += " given " + " and ".join(f"({x})" if len(held) > 1 else x for x in held)
    return str(_question(text + (f" top {int(top)}" if top else "")))


__all__ = ["FORMS", "PAST", "SENTENCES", "TARGETS", "Unknown", "compose", "event", "examples", "past", "read",
           "targets"]  # fmt: skip
