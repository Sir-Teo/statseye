"""Any sport from a file of its scores: it finds its own settings, then forecasts.

    statseye sport                                    # an invented league
    statseye sport games.csv "Home side" "Away side"  # yours
    statseye sport games.csv                          # its games that have no score yet
    statseye sport games.csv "Home side" "Away side" "FA Cup"
    statseye sport matches.csv "Ann Lee" "Cy Roy" "" clay

The file has the columns date (2026-12-22), home, away, home_score and away_score, and may have
season and neutral (1 where nobody is at home). Without a season, the year of the date is used.
For doubleheaders give both results distinct game_id values or start times.
Where sides play in more than one competition, add a column competition, put all the games in, and
name the one you ask about. The others are learned from where that has helped. Columns home_league
and away_league may tell which league each side comes from.

Give both scores or leave both cells blank, including their delimiters.
Games left blank are forecast from results on earlier dates only, even when the file
already contains later results. Naming two sides asks about a new game after the last result.

For lower scores use home_low_score and away_low_score in place of the two score columns.
For faster times use home_elapsed and away_elapsed (seconds, M:SS or H:MM:SS with optional
fractions). Equal results draw. A single DNF loses. Leave both blank for a future game.
These files teach only wins, draws and losses. Leave line and total_line blank. Odds can be used.

Whatever else was counted may come in pairs of columns, such as home_shots and away_shots. It is
learned from once the game is over, where that would have told past games clearly better. From 500 games on
that goes for how much is scored as well.

The closing line of each past game teaches more than its score. Give it as a column line, the margin
expected for the home side (4.5 where it is the favourite by that), or as the decimal odds home_odds
and away_odds, with draw_odds where a game may end level. The game you ask about needs none.

A column on may tell what each game was played on, such as clay or grass, where that suits some sides
more than others. Then name last what the next one is played on.

A column long may say 1 where a contest is longer than others, such as best of five among best of three. The
better side then wins more often, and how much more is found.

A column decided may say 1 where a game cannot end level, such as in basketball. With few results a draw is
given a chance otherwise, as nobody could tell yet.

Numbers known before a game go in pairs of columns such as home_known_rank and away_known_rank. Those
that would have told past games better are used. Put the games to come in the file as well, with these
and without a score. Give nothing here that is known only afterwards.

Where partners change, as in doubles, write every side as "Ann Lee / Bo Diaz". Each then has a strength of their
own, and a new pair of two who have played before is no stranger.

Who played may be told by a pair of columns home_players and away_players: the names of who started, parted by ";",
such as "Ann Lee;Bo Diaz". Keep one name to one person. It is used where past games were told better with it, and
only for a game that has both line-ups. So give them for a game to come once they are known, in the file or here:
    statseye sport games.csv "Home side" "Away side" "" "" "Ann Lee;Bo Diaz" "Cy Roy;Di Fox"
Do not name everybody who came on in the course of a game, as that tells something of how it went. A game with no
line-up, or with one of which more than half was never named before, is told from the sides alone, the same as
without these columns. So write everybody the same way each time. Capitals and accents may differ.

How much both sides score together is forecast too, where the file has real scores. A column total_line may
give the closing total of past games.

What looks wrong in the file, such as one side under two names, is told first. Nothing is changed.
"""

import random
import sys
from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from math import fsum, isfinite, log, sqrt
from statistics import NormalDist
from typing import NamedTuple

from statseye import _fast, duels, match_csv, result_csv, who_played
from statseye.adapt import Played, fit
from statseye.check import doubts
from statseye.scores import Scored
from statseye.scores import fit as fit_scores
from statseye.skill import Contest

DAY = 86400
ROUGH = 20
"""With fewer results than this, the starting settings are used."""
YES = ("1", "TRUE", "True", "true")


def invented():
    rng, day = random.Random(5), date(2023, 1, 1)
    true = {name: rng.gauss(0, 9) for name in ("Reds", "Blues", "Greens", "Golds", "Grays", "Pinks")}
    for i in range(1200):
        home, away = rng.sample(sorted(true), 2)
        gap = round(true[home] - true[away] + 3 + rng.gauss(0, 12)) or 1
        yield dict(date=str(day + timedelta(days=i)), home=home, away=away,
                   home_score=80 + max(0, gap), away_score=80 + max(0, -gap))


def together(r):
    """What both scored, the closing total and what else was counted of both."""
    home, away = (number(r, side + "_score") for side in ("home", "away"))
    return None if home is None or away is None else home + away, number(r, "total_line"), counted(r, 1)


def side(name, league=None):
    return {"team:" + name: 1.0} | ({"league:" + league: 1.0} if league else {})


def people(*sides):
    """The two of each pair, or more, where all sides are written as such."""
    return tuple(tuple(p.strip() for p in x.split(" / ")) for x in sides) if all(" / " in x for x in sides) else ((), ())


def score(r):
    """Home winning margin, or None if it is not played yet."""
    if "home_score" not in r or "away_score" not in r:
        r = duels.as_scores([r])[0]
    return duels.margin(r.get("home_score"), r.get("away_score"))


def decided(rows):
    """Whether the file says of every result that somebody always wins, and none is level."""
    some = [r for r in rows if score(r) is not None]
    return bool(some) and all(r.get("decided") in YES and score(r) != 0 for r in some)


def day_order(row: dict) -> tuple:
    """Keep updates in a reproducible order without sorting by the outcomes."""
    return (row["home"], row["away"], row.get("season") or "",
            row.get("neutral") in YES, row["date"], row.get("game_id") or "")  # fmt: skip


def day_game(day: str, row: dict, index: int) -> Played:
    # Read pairs from this game's names alone. Live decides at each fit whether
    # earlier results support rating the players individually.
    at = datetime.fromisoformat(day).replace(tzinfo=UTC).timestamp()
    contest = Contest(
        f"{day}-{index:09d}",
        at,
        row.get("season") or day[:4],
        side(row["home"]),
        side(row["away"]),
        neutral=row.get("neutral") in YES,
        people=people(row["home"], row["away"]),
    )
    return Played(contest, score(row), at + DAY, total=_score_total(row))


def _score_total(row):
    """Only a complete pair of nonnegative scores supplies a match total."""
    home, away = number(row, "home_score"), number(row, "away_score")
    if home is not None and away is not None and min(home, away) >= 0 and isfinite(home + away):
        return home + away
    return None


def counted(r, sign=-1):
    """Every other pair of numbers, home less away, or added up."""
    out = {}
    for key, value in r.items():
        name = (key or "").removeprefix("home_")
        if (
            name != key
            and name not in ("score", "league", "odds")
            and name not in duels.PAIRS
            and not name.startswith("known_")
            and "away_" + name in r
        ):
            try:
                out[name] = float(value) + sign * float(r["away_" + name])
            except (TypeError, ValueError):
                pass  # A blank, or a word.
    return out or None


def number(r, key):
    try:
        return float(r.get(key))
    except (TypeError, ValueError):
        return None  # Missing, blank or a word. A numeric zero is a result.


def known(rows):
    """Home less away, on a scale chosen from completed games alone."""
    out = [{} for _ in rows]
    names = {
        k.removeprefix("home_known_") for r in rows for k in r if k and k.startswith("home_known_")
    }
    if not names:
        return out
    past = [i for i, row in enumerate(rows) if score(row) is not None]
    for name in sorted(names):
        pairs = {}
        for i, row in enumerate(rows):
            a, b = number(row, "home_known_" + name), number(row, "away_known_" + name)
            if a is not None and b is not None and isfinite(a) and isfinite(b):
                pairs[i] = a, b
        some = [x for i in past if i in pairs for x in pairs[i]]
        # Ranks spanning a wide range work on a log scale. A future zero cannot
        # change the units of the fitted model, so leave that pair out.
        wide = some and min(some) > 0 and max(some) > 20 * min(some)
        for i, (a, b) in pairs.items():
            if wide and min(a, b) <= 0:
                continue
            out[i][name] = log(a) - log(b) if wide else a - b
    return out


def lines(rows):
    """The margin that was expected of each game, from its line or its odds."""
    gaps = [gap for r in rows if (gap := score(r)) is not None]
    # Where only who won is told, a line is in units of that.
    wide = sqrt(fsum(x * x for x in gaps) / max(1, len(gaps)))
    for r in rows:
        home, away, draw = (number(r, k + "_odds") for k in ("home", "away", "draw"))
        if (line := number(r, "line")) is None and home and away and min(home, away, draw or 2) > 1:
            level = 1 / draw if draw else 0
            line = wide * NormalDist().inv_cdf((1 / home + level / 2) / (1 / home + 1 / away + level))
        yield line


def read(rows):
    """Every game of the file. One that has no score has None for a margin. Who played is not read here, see
    :mod:`statseye.who_played`: whoever asks without a line-up must not learn from any."""
    yield from _read(who_played.without(duels.as_scores(list(rows))))


def _events(rows):
    """Break simultaneous training ties by fixture, keeping the source row for diagnostics.

    The filters sort on (time, event). Never use scores or post-match measures to
    order updates. Leave unscored fixtures in file order with their original IDs.
    """
    events = [f"{r['date']}-{i}" for i, r in enumerate(rows)]
    completed = defaultdict(list)
    for i, r in enumerate(rows):
        if score(r) is not None:
            completed[r["date"]].append(i)

    def fixture(i):
        r = rows[i]
        # Start with the pair so a venue switch does not move unrelated games.
        pair = sorted((r["home"], r["away"]))
        return (
            pair, r["home"], r.get("season") or "", r.get("competition") or "",
            r.get("neutral") in YES, r.get("long") in YES, r.get("on") or "",
            r.get("home_league") or "", r.get("away_league") or "", r.get("game_id") or "",
        )

    for when, indices in completed.items():
        if len(indices) > 1:
            for rank, i in enumerate(sorted(indices, key=fixture)):
                events[i] = f"{when}-{rank:09d}-{i}"
    return events


def row_index(event):
    """Zero-based file row, unchanged when a result is hidden for an earlier forecast."""
    return int(event.rsplit("-", 1)[1])


def _read(rows):
    # An unnamed pair in a future fixture must not erase the player histories.
    apart = all(any(people(r["home"], r["away"])) for r in rows if score(r) is not None)
    for event, r, line, facts in zip(_events(rows), rows, lines(rows), known(rows), strict=True):
        at = datetime.fromisoformat(r["date"]).replace(tzinfo=UTC).timestamp()
        game = Contest(event, at, r.get("season") or r["date"][:4],
                       side(r["home"], r.get("home_league")), side(r["away"], r.get("away_league")),
                       r.get("neutral") in YES, facts, long=r.get("long") in YES, where=r.get("competition") or "",
                       on=(r["on"],) if r.get("on") else (), people=people(r["home"], r["away"]) if apart else ((), ()))
        # Only the day is known, so a result teaches from the next day on.
        yield Played(game, score(r), at + DAY, line, counted(r), total=_score_total(r))


def outcome_line(told, home, away):
    """Win and draw probabilities without suggesting a scoring margin."""
    level = f", level {told.draw:.0%}" if told.level else ""
    return f"{home} beat {away}: {told.home:.0%}{level}"


def line(told, home, away):
    """Who wins, in a line."""
    low, high = told.range(0.8)
    return f"{outcome_line(told, home, away)}, by {told.mean:+.1f} (80%: {low:+.0f} to {high:+.0f})"


def line_both(told, home, away):
    """The same, and a line of how much is scored."""
    (low, high), (ours, theirs) = told.total.range(0.8), told.score
    return (f"{line(told.winner, home, away)}\n"
            f"   together {told.total.mean:.1f} (80%: {max(0, low):.0f} to {high:.0f}), {home} {max(0, ours):.1f} and {away} {max(0, theirs):.1f}")


def look(d):
    """What looks wrong, in a line."""
    whole = {"line": "the closing lines", "time": "the dates", "fact": "what was known beforehand"}
    return f"Look at {whole.get(d.what) or ' and '.join(x.removeprefix('team:') for x in d.about)}: {d.why}"


def look_at(wrong):
    """Print what looks wrong in a file, the first twenty of it."""
    for d in wrong[:20]:
        print(look(d))
    if len(wrong) > 20:
        print(f"and {len(wrong) - 20} more, see statseye.check.doubts")


class File(NamedTuple):
    """The games of a file."""

    past: list[Played]
    ahead: list[Contest]
    """Those that have no score yet, as the file has them."""
    sums: list[tuple]
    """What both sides scored in each past game, see :func:`together`."""
    hands: tuple[list, list] | None = None
    """Who played in each past game and in each of those ahead, or None where the file does not say."""
    usual: float = 0
    """How many names a side usually has."""


def split(rows):
    rows = duels.as_scores(list(rows))
    hands, rows = who_played.read(rows), who_played.without(rows)
    every = list(_read(rows))
    sums = [t for g, r in zip(every, rows, strict=True) if g.margin is not None and (t := together(r))]
    who = hands and tuple([p for g, p in zip(every, hands.people, strict=True) if (g.margin is None) == so] for so in (False, True))
    return File([g for g in every if g.margin is not None], [g.contest for g in every if g.margin is None], sums, who, hands.usual if hands else 0)


class Window(NamedTuple):
    """Rows for one fit. An empty day denotes the latest available history."""

    day: str
    rows: list[dict]
    through: str
    problem: str = ""


def _schedule(rows, about):
    """Keep the file order, using calendar dates even when kick-off times are given."""
    games = []
    through = ""
    for row in duels.as_scores(list(rows)):
        day = datetime.fromisoformat(row["date"]).date().isoformat()
        margin = score(row)
        if margin is not None:
            through = max(through, day)
        games.append((day, row, margin, not about or row.get("competition") == about))
    latest = [r for day, r, margin, _ in games if margin is not None or day > through]
    return games, Window("", latest, through)


def windows(rows, about="") -> Iterator[Window]:
    """Fit once per earlier fixture date, then once for all future fixtures.

    Slice before split() learns units, recognizes pairs and reads line-ups. Earlier
    results from other competitions may help, but only the requested one counts
    toward the minimum history for its forecasts.
    """
    games, latest = _schedule(rows, about)
    dates = {
        day for day, _, margin, own in games if own and margin is None and day <= latest.through
    }
    for day in sorted(dates):
        selected, through, count, decisive = [], "", 0, False
        for when, row, margin, own in games:
            if margin is None:
                if own and when == day:
                    selected.append(row)
            elif when < day:
                selected.append(row)
                through = max(through, when)
                if own:
                    count += 1
                    decisive |= margin != 0
        problem = ""
        where = f" in {about}" if about else ""
        if count < 2:
            problem = f"At least two earlier results{where} are needed."
        elif not decisive:
            problem = f"Every earlier game{where} ended level."
        yield Window(day, selected, through, problem)
    yield latest


def learned(file, about=""):
    """The settings of a sport as found from its past games: of who wins and how much is scored, or None, and of who wins."""
    # With one competition of several, or where a file tells only who won, there is no total to learn.
    both, past, sums = None, file.past, file.sums
    if not about and len({t for t, *_ in sums}) > 2 and min(t for t, *_ in sums) >= 0 and len(past) >= 20:
        both = fit_scores(Scored(g, *t) for g, t in zip(past, sums, strict=True))
    return both, both.winner if both else fit(past, about=about)


def by_names(file, both, found):
    """Whether who played helps, and the model that has learned with it. None where the file does not say."""
    return who_played.judge(file.past, file.hands[0], both, found, file.usual) if file.hands else None


def note_names(who, found, about=""):
    """What was found of who played, in a line."""
    if found.settings.each:
        return "The columns of who played are left out, as each side is written as its people"
    if about:
        return "Who played is left out where one competition of several is asked about, as it was never tried there"
    return who.note()


def games_of(past, about=""):
    """Games counted for the competition asked about, across all seasons in the file."""
    return [g for g in past if g.contest.where == about] if about else past


def notes(past, both, found, about="", on=""):
    """What was found of the sport, line by line."""
    n = len(games_of(past, about))
    where = f" in {about}" if about else ""
    yield f"{n:,} games{where}, {found.tries} setting{'s' if found.tries != 1 else ''} tried"
    yield f"Log loss of who won: {found.before:.4f} at the start, {found.after:.4f} with its own settings"
    if not about and any(g.measures for g in past):
        yield ("Strength is learned from the margin and " + ", ".join(found.settings.box.worth) if found.settings.box else
               "What else was counted did not clearly help, and is left out")
    if both and both.sport.usual:
        yield "How much is scored is learned from the scores and " + ", ".join(both.sport.usual)
    if about:
        yield ("The other competitions are learned from" if found.settings.apart else
               "The other competitions did not help, and are left out")
    if any(on in g.contest.on for g in past) and "on" in found.settings.kinds:
        own, all_over = (found.settings.kinds[k].sd for k in ("on", "team"))
        yield f"{own**2 / (own**2 + all_over**2):.0%} of how sides differ goes by what they play on"
    elif on:
        yield f"What they play on is left out: {'it did not help' if any(on in g.contest.on for g in past) else 'no game was on ' + on}"
    if any(g.contest.long for g in past):
        yield f"A longer contest widens the gap {found.settings.long:g} times"
    if found.settings.each:
        yield "Each player has a strength of their own, and a side is those who play in it"
    if any(g.contest.factors for g in past):
        yield "Of what was known beforehand, used: " + (", ".join(n for n in found.settings.factors if not n.endswith("*")) or "nothing")


def last_seen(past):
    """Each side with its most recent league, even in a newest-first file."""
    latest, seen = {}, {}
    for g in past:
        when = g.contest.at, g.contest.event
        for team in (g.contest.home, g.contest.away):
            name = next(p for p in team if p.startswith("team:"))
            if name not in latest or when >= latest[name]:
                latest[name] = when
                seen[name] = team
    return seen


def ask(past, found, home, away, about="", on="", **more):
    """A game of two sides of the file on the day after its last one."""
    seen, last = last_seen(past), max(past, key=lambda g: (g.contest.at, g.contest.event)).contest
    sides = [seen.get("team:" + x, side(x)) for x in (home, away)]
    if found.settings.each:
        known = {p for g in past for some in g.contest.people for p in some}
        missing = [p for some in people(home, away) for p in some if p not in known] if any(people(home, away)) else [home, away]
    else:
        missing = [s for s in (home, away) if "team:" + s not in seen]
    if missing:
        raise SystemExit(f"not in the file: {', '.join(missing)}")
    return Contest("next", last.at + DAY, last.season, *sides, where=about, on=(on,) if on else (),
                   people=people(home, away) if any(past[0].contest.people) else ((), ()), **more)


def names(contest):
    """The two sides of a game."""
    return tuple(next(iter(side)).removeprefix("team:") for side in (contest.home, contest.away))


def pair_warning(found, contest):
    """A doubles fixture without two named pairs cannot use the individual ratings."""
    if found.settings.each and not all(contest.people):
        return "Player ratings are unavailable for this game. Write both pairs as Ann Lee / Bo Diaz"
    return ""


def line_ups(home, away, two, names):
    """The two line-ups given for a game that is asked about, and what there is to say of them."""
    found = tuple(who_played.players(cell)[0] for cell in two)
    if not any(found):
        return who_played.NOBODY, []
    if names is None:
        raise SystemExit("the file does not say who played. It needs the columns home_players and away_players")
    if not all(found):
        raise SystemExit(f"name who plays for {away if found[0] else home} too, or give no line-up at all")
    found = tuple(map(names.called, found))
    if twice := sorted(set(found[0]) & set(found[1])):
        raise SystemExit(f"on both sides: {', '.join(twice)}")
    if not names.used:
        return found, []
    if who_played.few(found, names.usual):
        return who_played.NOBODY, [f"A side has fewer than half as many names as is usual in the file, which is {names.usual:g}. Who played is not used here"]
    return found, names.doubts([found])


def headings(columns, line):
    """Catch conflicting results before a dictionary can hide a repeated heading."""
    try:
        rule = duels.rule(result_csv.tidy(name) for name in columns)
    except ValueError as exc:
        raise ValueError(f"Check the headings on line {line}. {exc}") from None
    for i, column in enumerate(columns):
        if (name := result_csv.tidy(column)) in match_csv.OPTIONAL:
            columns[i] = name
    needed = ("date", "home", "away", *duels.PAIRS.get(rule, duels.SCORES))
    if missing := [name for name in needed if name not in columns]:
        raise ValueError(
            f"The header on line {line} has no column {', '.join(missing)}. "
            f"Use {', '.join(needed)}."
        )
    return rule


def read_csv(path):
    """Read either game command's file. Count physical lines, including quoted newlines."""
    rows, lines, rule = result_csv.load(path, headings)
    scored, notes = match_csv.prepare(rows, lines, rule)
    for note in notes:
        print(note, file=sys.stderr)
    return scored, rule


def main(path=None, home="", away="", about="", on="", home_players="", away_players=""):
    rule = ""
    if path:
        rows, rule = read_csv(path)
    else:
        rows, home, away = list(invented()), home or "Reds", away or "Blues"
    if (home_players or away_players) and not home:
        raise SystemExit("name the two sides too")
    if rule:
        print("Only wins, draws and losses are used. Margins and totals are unavailable.")
    batches = [_schedule(rows, about)[1]] if home else windows(rows, about)
    overlap = False
    skipped = []
    for batch in batches:
        if batch.day:
            overlap = True
        elif overlap and not any(
            score(r) is None and (not about or r.get("competition") == about) for r in batch.rows
        ):
            # Every selected fixture was historical. There is no latest game to ask about.
            break
        if batch.problem:
            skipped.extend(
                f"{batch.day} {r['home']} vs {r['away']} skipped. {batch.problem}"
                for r in batch.rows if score(r) is None
            )
            continue
        if skipped:
            print(*skipped, sep="\n")
            skipped.clear()
        _forecast(
            batch.rows, home, away, about, on, home_players, away_players,
            batch.through if overlap else "",
        )
    if skipped:
        # Increasing date cutoffs can only add to the set of usable results.
        raise ValueError("\n".join(skipped))


def _forecast(rows, home, away, about, on, home_players, away_players, through):
    file = split(rows)
    past, ahead, hands = file.past, file.ahead, file.hands
    if not home and not ahead:
        raise SystemExit("name two sides, or put games without a score in the file")
    look_at(doubts(past))
    if hands:
        for what, some in who_played.read(rows).wrong:
            print(f"Look at {len(some):,} game{'s'[len(some) == 1:]} {what}")
    both, found = learned(file, about)
    if quicker := _fast.missing(len(past)):
        print(quicker, file=sys.stderr)
    for said in notes(past, both, found, about, on):
        print(said)
    if len(games_of(past, about)) < ROUGH:
        print(f"Fewer than {ROUGH} results. Treat this as a rough guide. Other models may differ a lot")
    model, tell = (both or found).model(), line_both if both else line
    if not both and len({abs(g.margin) for g in games_of(past, about) if g.margin}) <= 1:
        tell = outcome_line
    who = by_names(file, both, found)
    if not (who and who.used):
        from .starter import early  # It is built on this module.

        model = early(past, found, model, decided(duels.as_scores(rows)))
    if who:
        print(note_names(who, found, about))
    if not home:
        if who:
            for said in who.doubts(two for c, two in zip(ahead, hands[1], strict=True) if c.where == about or not about):
                print(said)
        none, day = 0, ""
        for c, two in sorted(zip(ahead, hands[1] if hands else [who_played.NOBODY] * len(ahead), strict=True), key=lambda x: x[0].at):
            if c.where == about or not about:
                if through:
                    match_day = datetime.fromtimestamp(c.at, UTC).date().isoformat()
                    if match_day != day:
                        day = match_day
                        print(f"Games on {day}. Using results through {through}.")
                none += bool(who) and not who.takes(two)
                if warning := pair_warning(found, c):
                    print(f"{warning}.")
                print(tell(who.forecast(c, two, model) if who else model.forecast(c), *names(c)))
        if who and who.used and none:
            print(f"{none:,} of these {'has' if none == 1 else 'have'} no two line-ups that can be used, and so {'is' if none == 1 else 'are'} told from the sides alone")
        return
    asked = ask(past, found, home, away, about, on)
    two, more = line_ups(home, away, (home_players, away_players), who)
    for said in more:
        print(said)
    if who and who.used and not (home_players or away_players):
        print("No line-ups were given, so this is told from the sides alone")
    print(tell(who.forecast(asked, two, model) if who else model.forecast(asked), home, away))
