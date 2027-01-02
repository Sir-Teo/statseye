"""Hold the scores of the app's leagues against a second source, openfootball (CC0), and name those that differ.

Run it with ``python -m tools.compare``. What it names and is wrong belongs in ``tools.leagues.WRONG``. It can say
nothing of the 3. Liga, the Frauen-Bundesliga, the regional leagues, the DFB-Pokal and the DEL, which are not there."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime
from urllib.error import HTTPError

from research.freeze.matchday import _get

from .leagues import FOOTBALL, Game, _league

CODES = {"bl1": "de.1", "bl2": "de.2", "pl": "en.1", "ere": "nl.1"}


def paired(ours: Iterable[Game], theirs: Iterable[tuple]) -> list[tuple[Game, tuple[int, int]]]:
    """Our games of one season with the score of the other source: ``theirs`` has the day, the sides and the score.

    The two spell the clubs differently, so a name goes with the one that it shares the most days with."""
    ours, theirs = [g for g in ours if g.home_score != ""], list(theirs)
    days, shared = defaultdict(list), Counter()
    for t in theirs:
        days[t[0]].append(t)
    for g in ours:
        for _, home, away, _ in days[g.date]:
            shared[g.home, home] += 1 / len(days[g.date])
            shared[g.away, away] += 1 / len(days[g.date])
    names: dict[str, str] = {}
    for (a, b), _ in shared.most_common():
        if a not in names and b not in names.values():
            names[a] = b
    scores = {(home, away): score for _, home, away, score in theirs}
    return [(g, scores[k]) for g in ours if (k := (names.get(g.home), names.get(g.away))) in scores]


def main() -> None:
    today = datetime.now(UTC).date()
    for league, code in CODES.items():
        for year, pairs in _seasons(league, code, today):
            wrong = [(g, s) for g, s in pairs if (g.home_score, g.away_score) != s]
            print(f"{league} {year}: {len(pairs)} games compared, {len(wrong)} differ")
            for g, s in wrong:
                print(f"  {g.date} {g.home} - {g.away}: {g.home_score}:{g.away_score}, there {s[0]}:{s[1]}")


def _seasons(league: str, code: str, today: date):
    games = _league(league, today)
    for year in sorted({g.season for g in games}):
        try:
            found = json.loads(_get(FOOTBALL.format(f"{year}-{(year + 1) % 100:02}", code)))["matches"]
        except HTTPError as error:
            if error.code != 404:
                raise
            continue
        full = [(m["date"], m["team1"], m["team2"], m.get("score")) for m in found]
        full = [(*m[:3], tuple(m[3]["ft"] if isinstance(m[3], dict) else m[3])) for m in full if m[3]]
        yield year, paired((g for g in games if g.season == year), full)


if __name__ == "__main__":
    main()
