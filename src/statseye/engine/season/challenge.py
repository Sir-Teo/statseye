"""A few predictions at a time, the reasons for them, and what came of each.

    from statseye.engine.season.challenge import asks, score, stands

    asks(season, "1610612744", "reaches first_round", opening=True)
    stands(ask, season)                     # "yes", "no", "void" or "open"
    score({"chance": 0.7}, came=True)       # {"low": 0.09, "high": 0.09}

Each is something that will turn out to be so or not, of games named by their
IDs or of where a team ends. What is asked is picked by ``RULES``, which look at
the table and the schedule of the moment and at nothing later. So nobody chose a
game for how it went.

Whether it came about is read from the results alone (see ``settle``). Only what
somebody answered is scored. The forecast's chance is told beside it, and no
score of the forecast is worked out: that is for a study with its terms set
down beforehand.
"""

from collections.abc import Iterable, Mapping
from math import fsum

from .settle import NO, OPEN, YES, ahead, came_about, listed, standing

DAYS = 7
"""How far ahead the games that are asked about start, in days."""
VOID = "void"
"""A game of it was called off, and the rest do not settle it."""
BASES = {
    "strength": "how good they are",
    "form": "how they have played lately",
    "venue": "who is at home",
    "people": "who is out or back",
    "schedule": "the games to come",
    "feeling": "a feeling",
}
"""What an answer can be said to rest on, in a word."""
HELD = ("yes", "partly", "no")
"""Whether it went the way somebody had reasoned."""
RULES = {
    "own": "more than half of their games this week",
    "even": "of this week's other games, the one whose sides are nearest in the table",
    "apart": "of this week's other games, the one whose sides are furthest apart in the table",
    "rival": "the team nearest to them in the table, of those it is open for",
    "game": "a game of theirs that was picked when the round began, however far off",
}


def share(row) -> float:
    """A team's share of the games it has played, a draw as half of one, and a half before any."""
    played = row.won + row.drew + row.lost
    return (row.won + row.drew / 2) / played if played else 0.5


def asks(season, team: str, what: str, *, opening: bool = False) -> list[dict]:
    """What to predict beside the question, by ``RULES``. Where two fit a rule alike it is the
    one that starts first, and then the one listed first. The rival's is asked once, at the
    opening, and is of the nearest team for which it is still open. Nothing is asked that is settled."""
    rules, found = season.competition, []
    order = {t: n for n, t in enumerate(rules.ids)}
    shares = {t: share(row) for t, row in season.table().items()}
    own = ahead(season, team, DAYS)
    if own:
        found.append({"rule": "own", "kind": "games", "team": team, "games": [f.id for f in own],
                      "least": len(own) // 2 + 1})  # fmt: skip
    seen, left = set(), []
    for t in rules.ids:
        for f in ahead(season, t, DAYS):
            if f.id not in seen and set(f.sides) <= set(order):
                seen.add(f.id)
                left.append(f)
    if rules.ranking is None:
        left = []  # A draw has no table for its players to be near or far apart in.
    gap = lambda f: abs(shares[f.home] - shares[f.away])  # noqa: E731
    for rule, rank in (("even", gap), ("apart", lambda f: -gap(f))):
        held = [f for f in left if f.id not in {g for a in found for g in a["games"]}]
        if held:
            f = min(held, key=lambda f: (round(rank(f), 12), f.starts, order[f.home]))
            side = f.away if rule == "apart" and shares[f.away] > shares[f.home] else f.home
            found.append({"rule": rule, "kind": "games", "team": side, "games": [f.id], "least": 1})
    if opening:
        level = rules.ranking.level if rules.ranking is not None else None
        near = next((m for m in rules.groups(level).values() if team in m), rules.ids)
        if rules.bracket is not None and rules.ranking is None:  # A draw has no table.
            near = []
        near = sorted((t for t in near if t != team),
                      key=lambda t: (round(abs(shares[t] - shares[team]), 12), order[t]))  # fmt: skip
        # Late in a season the nearest may be out already, or through.
        rival = next((t for t in near if came_about(season, t, what) == OPEN), None)
        if rival is not None:
            found.append({"rule": "rival", "kind": "season", "team": rival, "what": what,
                          "games": []})  # fmt: skip
    return found


def stands(ask: Mapping, season) -> str:
    """Whether what was asked has come about: yes, no, void, or open yet."""
    if ask["kind"] == "season":
        return came_about(season, ask["team"], ask["what"])
    off = [f for id in ask["games"] if (f := listed(season, id)) and f.status == "canceled"]
    found = standing(ask, season)
    if not off or found == YES:
        return found
    # What was called off could have gone either way.
    played = {**ask, "games": [id for id in ask["games"] if listed(season, id) not in off],
              "least": ask["least"] - len(off)}  # fmt: skip
    return NO if played["least"] > 0 and standing(played, season) == NO else (
        OPEN if standing(ask | {"games": played["games"]}, season) == OPEN else VOID)  # fmt: skip


def score(said: Mapping, came: bool) -> dict:
    """How far an answer was from what came: its difference from 0 or 1, squared. 0 is best, 1 is
    worst, and somebody who always says 50% gets 0.25. A range gets what its two ends would."""
    ends = [said["chance"]] if said.get("chance") is not None else [said["low"], said["high"]]
    found = sorted((p - came) ** 2 for p in ends)
    return {"low": found[0], "high": found[-1]}


def tally(rows: Iterable[Mapping]) -> dict:
    """What some answers come to. Each row has an ``ask``, the first ``said`` of it, and ``stands``.

    Only the first answer to each counts, and only one given while it was open and with neither the
    forecast nor anything later known. ``games`` is how many games lie behind them. Two answers that share
    one are not two separate trials, and nor are two about one season.
    """
    rows = [r for r in rows if r["said"] and not r["said"]["passed"] and r["stands"] in (YES, NO)]
    aided = [r for r in rows if not (r["said"]["before_forecast"] and r["said"]["before_results"])]
    fair = [r for r in rows if r not in aided]
    scores = [score(r["said"], r["stands"] == YES) for r in fair]
    return {
        "settled": len(rows), "counted": len(fair), "aided": len(aided),
        "games": len({id for r in fair for id in r["ask"]["games"]}),
        "season": sum(r["ask"]["kind"] == "season" for r in fair),
        "came": sum(r["stands"] == YES for r in fair),
        "score": {k: fsum(s[k] for s in scores) / len(scores) for k in ("low", "high")}
        if scores else None,
    }  # fmt: skip


__all__ = ["BASES", "DAYS", "HELD", "RULES", "VOID", "asks", "score", "share", "stands", "tally"]
