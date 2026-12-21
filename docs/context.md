# What surrounds a game, and what players have done

[Engine guide](unified.md) · [Seasons](seasons.md) · [Context](../src/statseye/engine/context.py) · [Panels](../src/statseye/engine/panel.py) · [Context tests](../tests/test_engine_context.py) · [Panel tests](../tests/test_engine_panel.py)

## Before a game

`season.context(fixture)` gives both sides of a game to come: their rest, travel, form and opponents so far, and who is on record, reported on and how much they have played.

```python
from statseye.engine.context import Place
from statseye.engine.season import nba

season = nba.archive(folder, 2026, as_of="2026-01-15T22:00:00Z")
told = season.context(
    fixture,
    lines=nba.player_lines(folder, 2026),
    reports=nba.injury_reports(folder, 2026),
    places={"1610612739": Place("cleveland", 41.4965, -81.6882)},
)
told.side("home").rest_hours.value
told.side("home").travel_km.why      # "no place is given for 0022500579"
told.edge("rest_days")               # home less away, where both are known
```

Every field is a `Said`. It has a `value`, or `why` there is none. With a value come its `basis`, its `sources` and `known_at`, the time the last of what it needs arrived.
A missing field is never zero. A player nobody reported on is not taken to be available.

| Field | Meaning | Missing when |
|---|---|---|
| `last_played`, `rest_hours`, `rest_days` | The game before this one. Days are whole days between, in the competition's own time zone | It is the first game, or one of the team's games has no date |
| `games_window`, `away_run` | Games in the last `days` days, and games away in a row | A game has no date |
| `travel_km` | Straight from the last game's place to this one's | A place or its coordinates were not given |
| `won_share`, `margin_each` | Settled results so far, a draw as half | Nothing is settled, or a score is unknown |
| `opponents_won_share` | How the opponents met so far did against everyone else | No opponent has another settled game |
| Person: `role`, `member_since` | From the identity registry | No membership is on record |
| Person: `status` | The last word of each source on this game | Nobody has reported, or two sources differ |
| Person: `seconds_last`, `seconds_window`, `seconds_each`, `games_played`, `starts` | Time played before this game | A game has no lines, or the player has lines for another team or joined part way |

- **Nothing later is read.** Lines and reports that arrived after the season's cutoff are left out and counted in `withheld`. The registry must have been read no later than the season. `told.id` names everything said and does not move with what came later.
- **A game that has begun is refused.** Freeze the season before it.
- **Planned games count as planned.** Where the game before has not been played, `rest_hours` says so in its `note`.
- **Surface and places** come from the caller. The NBA archive has no coordinates, so none are made up.
- **The NBA archive** gives a time for each injury report. Its box scores are taken as known twelve hours after tip-off.

No forecast reads any of this. Whether it would improve one is a research question. It is open for seasons up to 2025–26 and [closed for the NBA's 2026–27 season](../research/decisions.md) until the E1 review.

## Over many games

A `Panel` holds one line for each participant in each game, and answers questions about them.

```python
from statseye.engine.panel import Panel

panel = Panel.of({"2026": nba.player_lines(folder, 2026)})
panel = panel.where(lambda e: e.event.startswith("002"))      # the regular season

print(panel.rate("pts", per="poss", scale=100, by=("participant",)))
# 22.66 21.94 to 23.38  n=26649, 582 participants

jo = panel.where(participant="1628378")
jo.quantiles("pts", [0.1, 0.5, 0.9])
jo.distribution("pts")
long, short = (lambda e: e.counts["seconds"] >= 1800), (lambda e: e.counts["seconds"] < 1800)
panel.compare(long, short, "pts", per="poss", scale=100, by=("team",))
```

`rolling("pts", window=10, per="poss", before=True)` gives the last ten games before each one, so a value never holds the game it stands beside. It needs `starts`, when each game began.

- **Rates** divide all of a count by all of an exposure. A long game counts for more than a short one. A game that lacks either count is `missing`, and time not played is counted under `idle`.
- **Possessions of a team** come from the game's own actions: `panel.sides(units(...), ...)` gives a line for each side with its `opportunities`. In tennis those are service games.
- **How sure.** Games of one team or one player resemble each other. `by` says what repeats, and the interval is worked out from how much whole clusters differ. The default is team and season together, which needs more than one season. The same figure as above is 22.42 to 22.91 by team and 22.57 to 22.76 by game.
- **Few clusters.** Below ten, `thin` is true and the interval's level is only rough. With one there is no interval, and `why` says so. Two seasons give a very wide one.
- **Comparisons** allow for a cluster that has games in both groups.

These describe games already played. Nothing is adjusted for opponents or for who was chosen to play. A difference between two groups is not its cause.
