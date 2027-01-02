"""The play-offs of the NFL: who is in, by the rules of the league, and how likely that is."""

import random
import re
from pathlib import Path

import pytest

pytest.importorskip("numpy")

from statseye.gui import answer
from tools import playoffs
from tools.leagues import TEAMS

ROOT = Path(__file__).parents[1]
LINES = (ROOT / "research/playoffs/seasons.txt").read_text("utf-8").splitlines()[1:]


def parsed(text):
    return [(TEAMS[a], TEAMS[b], {">": 1, "<": -1, "=": 0}[by]) for a, by, b in re.findall(r"([A-Z]+)([<>=])([A-Z]+)", text)]


@pytest.mark.parametrize("line", LINES, ids=[x[:4] for x in LINES])
def test_the_seeds_of_past_seasons_are_those_of_the_league(line):
    regular, first = map(parsed, line.split(" | "))
    places = 7 if int(line[:4]) >= 2020 else 6
    told = playoffs.seeds(regular, places=places)
    assert all(len(x) == places for x in told.values())
    assert {(x[k], x[7 - k]) for x in told.values() for k in range(8 - places, 4)} == {(a, b) for a, b, _ in first}


def test_the_chances_share_out_the_places_and_hold_to_what_is_decided():
    """Two seasons of the same fixtures with made-up scores, of which the last forty games are to come."""
    fixtures, rng, rows = parsed(LINES[-1].split(" | ")[0]), random.Random(4), []
    good = {s: rng.gauss(0, 6) for s in playoffs.DIVISION}
    for year in (2025, 2026):
        for n, (a, b, _) in enumerate(fixtures):
            by = round(good[a] - good[b] + 2 + rng.gauss(0, 12)) or 3
            over = year == 2025 or n < len(fixtures) - 40
            rows.append(dict(date=f"{year}-{9 + n // 84:02}-{n % 84 // 3 + 1:02}", season=str(year), home=a, away=b,
                             home_score=str(30 + max(by, 0)) if over else "", away_score=str(30 + max(-by, 0)) if over else "", neutral="0"))  # fmt: skip
    rest = answer.rest(rows)
    told = playoffs.play_offs(rest, times=1500)
    assert set(told) == set(playoffs.DIVISION)
    assert [round(sum(x[i] for x in told.values()), 6) for i in range(4)] == [14, 8, 2, 1]
    for name, sides in playoffs.DIVISIONS.items():
        assert sum(told[s][1] for s in sides) == pytest.approx(1), name
    assert all(made >= division >= seed and made >= title for made, division, seed, title in told.values())
    won = playoffs.records(rest)
    assert sum(int(x.split("-")[0]) for x in won.values()) == len(fixtures) - 40
    best, worst = (f(playoffs.DIVISION, key=lambda s: int(won[s].split("-")[0])) for f in (max, min))
    assert told[best][0] > 0.9 and told[worst][0] < 0.1
    # Where all is over but for one game between two sides, everybody else's place is as the rules give it.
    left = [r if n < len(rows) - 1 or r["home_score"] else r for n, r in enumerate(rows)]
    open_ = [n for n, r in enumerate(left) if not r["home_score"]]
    for n in open_[:-1]:
        left[n] = left[n] | dict(home_score="20", away_score="10")
    told = playoffs.play_offs(answer.rest(left), times=400)
    both = []
    for last in (1, -1):
        games = [(r["home"], r["away"], 1 if int(r["home_score"]) > int(r["away_score"]) else -1) for r in left if r["season"] == "2026" and r["home_score"]]
        both.append({s for x in playoffs.seeds([*games, (left[-1]["home"], left[-1]["away"], last)]).values() for s in x})
    for s, x in told.items():
        assert x[0] == 1 if s in both[0] & both[1] else x[0] == 0 if s not in both[0] | both[1] else 0 < x[0] < 1


@pytest.fixture(scope="module")
def over():
    """Two seasons up to the end of the second, with made-up scores, and the play-offs as the seeds lead to them."""
    fixtures, rng, rows = parsed(LINES[-1].split(" | ")[0]), random.Random(4), []
    good = {s: rng.gauss(0, 6) for s in playoffs.DIVISION}
    for year in (2025, 2026):
        for n, (a, b, _) in enumerate(fixtures):
            by = round(good[a] - good[b] + 2 + rng.gauss(0, 12)) or 3
            rows.append(dict(date=f"{year}-{9 + n // 84:02}-{n % 84 // 3 + 1:02}", season=str(year), home=a, away=b,
                             home_score=str(30 + max(by, 0)), away_score=str(30 + max(-by, 0)), neutral="0"))  # fmt: skip
    regular = rows[len(fixtures):]
    some = playoffs.seeds([(r["home"], r["away"], 1 if int(r["home_score"]) > int(r["away_score"]) else -1) for r in regular])
    game = lambda day, a, b: dict(date=day, season="2026", home=a, away=b, home_score="", away_score="", neutral="0")  # noqa: E731
    return rows, regular, some, [game("2027-01-16", x[k], x[7 - k]) for x in some.values() for k in (1, 2, 3)]


def test_the_bracket_keeps_what_is_played_and_plays_on_from_there(over):
    rows, regular, some, first = over
    held = answer.cup(rows)
    told = playoffs.bracket(held, regular, first, times=2000)
    assert [round(sum(x[i] for x in told.values()), 6) for i in range(2, 6)] == [8, 4, 2, 1]
    assert {s: x[:2] for s, x in told.items()} == {s: [c, k + 1] for c, x in some.items() for k, s in enumerate(x)}
    assert all(told[x[0]][2] == 1 for x in some.values()) and all(0 < told[s][2] < 1 for x in some.values() for s in x[1:])
    # The worst seed beats the second in one conference, and so meets the first.
    afc = some["AFC"]
    played = [r | dict(home_score="10", away_score="20") if r["home"] == afc[1] else r for r in first]
    told = playoffs.bracket(held, regular, played, times=2000)
    assert told[afc[1]][2:] == [0, 0, 0, 0] and told[afc[6]][2] == 1 and told[afc[6]][3] == pytest.approx(1 - told[afc[0]][3])
    with pytest.raises(ValueError, match="do not meet"):
        playoffs.bracket(held, regular, [*played, first[0] | dict(home=afc[0], away=afc[1])], times=200)  # The second is out.
    with pytest.raises(ValueError, match="do not meet"):
        out = next(s for s in playoffs.DIVISION if all(s not in x for x in some.values()))
        playoffs.bracket(held, regular, [first[0] | dict(home=out)], times=200)


def test_the_first_page_goes_on_from_the_table_to_the_bracket(over, tmp_path):
    from datetime import date

    from tools import board, leagues

    rows, _, some, first = over
    of = lambda r, n: leagues.Game(f"g{n}", "", r["date"], int(r["season"]), r["home"], r["away"], *(int(r[k]) if r[k] else "" for k in ("home_score", "away_score")))  # noqa: E731
    leagues.save(tmp_path, {"nfl": ([of(r, n) for n, r in enumerate([*rows, *first])], 0)}, date(2027, 1, 12))
    (held,) = board.board(tmp_path)
    assert "season" not in held and "playoffs" not in held and len(held["games"]) == 6 and len(held["bracket"]) == 14
    assert sum(t[6] for t in held["bracket"]) == pytest.approx(1, abs=0.001) and held["bracket"] == sorted(held["bracket"], key=lambda t: -t[6])
    assert {t[0]: t[2] for t in held["bracket"]} == {s: k + 1 for x in some.values() for k, s in enumerate(x)}
    assert [x[-1] for x in held["way"]["sides"]] == [round(t[6], 3) for t in held["bracket"][:3]] and len(held["way"]["days"]) > 3


def test_what_the_pages_say_of_past_play_offs_is_what_was_found():
    told = (ROOT / "research/playoffs/told.txt").read_text("utf-8")
    page, readme = ((ROOT / x).read_text("utf-8") for x in ("site/evidence.html", "research/playoffs/README.md"))
    made = told.split("makes the play-offs")[1].split("wins the division")[0]
    for low, high, said, came, many in re.findall(r"(\d+%) to (\d+%): told ([\d.]+%), happened ([\d.]+%) of (\d+)", made):
        assert f"| {low} to {high} | {many} | {said} | {came} |" in readme
    ours, alike, today = re.match(r": half Brier ([\d.]+), the same for all ([\d.]+), who is in today ([\d.]+)", made).groups()
    assert f"{ours} against {today}" in page and f"| {ours} | {alike} | {today} |" in readme
