"""Replay one draw from the demo's Half a season file for the project site."""

from statseye.gui import answer
from statseye.gui.read import read
from statseye.gui.samples import csv_of
from statseye.table import play_out

DATE, HOME, AWAY = "2025-10-21", "Juniper Hill", "Amberley Vale"
PLAYED = 10_000


def _titles(season: answer.Rest, ratings: answer.Rest) -> int:
    """Keep the same random draws for each score and choice of ratings."""
    end = play_out(
        season.past,
        season.coming,
        ratings.found,
        points=(3, 1, 0),
        wider=ratings.wider,
        times=PLAYED,
        seed=1,
    )
    return int((end.places[:, end.teams.index(HOME)] == 1).sum())


def record() -> dict:
    """Count home titles with the original ratings and with each changed score learned too."""
    rows = read(csv_of("season").encode(), "season.csv").rows
    games = [r for r in rows if (r["date"], r["home"], r["away"]) == (DATE, HOME, AWAY)]
    if len(games) != 1 or (games[0]["home_score"], games[0]["away_score"]) != ("0", "0"):
        raise ValueError(f"Expected one 0-0 draw between {HOME} and {AWAY} on {DATE}")

    original = answer.rest(rows)
    titles = _titles(original, original)
    outcomes = {"0-0": dict(same=titles, refit=titles)}
    for score in ("1-0", "0-1"):
        games[0]["home_score"], games[0]["away_score"] = score.split("-")
        changed = answer.rest(rows)
        outcomes[score] = dict(same=_titles(changed, original), refit=_titles(changed, changed))

    return dict(
        home=HOME,
        away=AWAY,
        date=DATE,
        played=PLAYED,
        remaining=len(original.coming),
        outcomes=outcomes,
    )
