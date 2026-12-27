"""Experimental league forecasts and a separate, on-demand comparison."""

from collections import Counter

from .. import any_sport
from ..adaptive import projections
from . import history


def forecast(
    rows: list[dict],
    about: str = "",
    tell: history.Tell = history._quiet,
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
) -> dict:
    tell("Learning from completed games")
    games, paired = projections(
        rows, about, promotion=promotion, sport=sport, draws=draws, compare=sport is not None
    )
    counts = [0, 0, 0]
    for row in rows:
        if about and row.get("competition") != about:
            continue
        if (margin := any_sport.score(row)) is not None:
            counts[history._outcome(margin)] += 1
    result = dict(games=games, prior=sum(counts), winner_order=history.winner_order(*counts))
    if sport is not None:
        result["round_games"] = paired
        result["round_settings"] = dict(sport=sport, draws=draws, promotion=promotion)
    return result


def compare(
    rows: list[dict],
    about: str = "",
    tell: history.Tell = history._quiet,
    *,
    promotion: bool = False,
    sport: str | None = None,
    draws: str = "auto",
) -> dict:
    """Score both forecasts on the same games, counting appearances before each day."""
    seen = Counter()
    quick = history.replay(rows, about, tell, appearances=seen)
    adaptive = history.replay(
        rows, about, adaptive=True, promotion=promotion, sport=sport, draws=draws
    )
    groups = {}
    for old, new in zip(quick, adaptive, strict=True):
        if old[:4] != new[:4] or old.outcome != new.outcome:
            raise ValueError("The two replays disagree on the game, history or outcome")
        labels = ["all"]
        if old.prior < 100:
            labels.append("early")
        few, many = sorted((seen[old.home], seen[old.away]))
        if many >= 5:
            labels.append("debut" if not few else "limited" if few < 5 else "established")
        baseline = history._error(old.prediction, old.outcome)
        score = history._error(new.prediction, new.outcome)
        for label in labels:
            group = groups.setdefault(label, dict(n=0, quick=0.0, adaptive=0.0))
            group["n"] += 1
            group["quick"] += baseline
            group["adaptive"] += score
    for group in groups.values():
        group["quick"] /= group["n"]
        group["adaptive"] /= group["n"]
    return groups
