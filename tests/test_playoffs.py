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


def test_what_the_pages_say_of_past_play_offs_is_what_was_found():
    told = (ROOT / "research/playoffs/told.txt").read_text("utf-8")
    page, readme = ((ROOT / x).read_text("utf-8") for x in ("site/evidence.html", "research/playoffs/README.md"))
    made = told.split("makes the play-offs")[1].split("wins the division")[0]
    for low, high, said, came, many in re.findall(r"(\d+%) to (\d+%): told ([\d.]+%), happened ([\d.]+%) of (\d+)", made):
        assert f"| {low} to {high} | {many} | {said} | {came} |" in readme
    ours, alike, today = re.match(r": half Brier ([\d.]+), the same for all ([\d.]+), who is in today ([\d.]+)", made).groups()
    assert f"{ours} against {today}" in page and f"| {ours} | {alike} | {today} |" in readme
