# Possessions, drives, sequences and service games

[Engine guide](unified.md) · [Meanings](../src/statseye/engine/semantics.py) · [Units](../src/statseye/engine/units.py) · [Tests](../tests/test_engine_units.py)

A game is a hierarchy. Each level is worked out from the same versioned actions as the score, so a correction changes both together.

| Sport | Levels below the game | Counted in |
|---|---|---|
| Basketball | Period, possession | Seconds |
| Football | Half, drive | Seconds |
| Soccer | Period, sequence | Seconds |
| Tennis | Set, game, point | Points |

```python
told = engine.event("nba", event_id).units(as_of=timestamp)

told.level("possession")[0].ended      # scored, missed, turnover, foul, jump ball, period end
told.rates()["home"]["points per 100"]
told.check()                           # empty when every level adds up
told.faults                            # where the source does not show how the ball changed sides
```

`units(rules, actions, cutoff=...)` does the same without an engine.

## What an action means

`readings(rules, actions)` reads each action in terms every sport shares. The action and its own detail stay beside the reading.

| Field | Meaning |
|---|---|
| `exposure` | Play since the action before: seconds, or points in tennis |
| `attempt`, `converted` | A try at scoring, and whether it succeeded |
| `control`, `after` | Who had the ball, and who has it next. `loose` when nobody does |
| `outcome` | `scored`, `missed`, `lost`, `won` or `stopped` |
| `continues` | Belongs to the opportunity before it, such as a free throw after a basket |
| `by_rule` | `after` follows from the rules and was not reported |

What an action does not show is None. Readings are never stored, and no forecast uses them.

## How units end

- **Basketball.** A basket, the last free throw made, a rebound by the other side, a turnover, or a foul by the side with the ball. An offensive rebound keeps the possession. Technical free throws leave it alone, and their points count in the possession they interrupt. Flagrant and take fouls give the ball back.
- **Football.** A change of possession, a score, a kick, or the half. A quarter's end does not stop a drive. A try belongs to the drive before it.
- **Soccer.** A shot, a stoppage, a foul, or the other side's first pass, free kick or shot. A duel does not show who has the ball.
- **Tennis.** The rules say where each game and set ends. A service game is `held`, `broken` or a `tiebreak`.

The last unit of a game in progress stays open, even after a basket, because a free throw can still belong to it.

`acted` is False when the source lists nothing a side did with the ball, such as the last seconds of a quarter. `rates` counts those in basketball, as the league does, and leaves them out elsewhere.

## Checked on real games

| Archive | Games | Games that do not add up | Compared with the source |
|---|---:|---:|---|
| NBA, 2025-26 and 2026-27 | 1,584 | 0 | 115 changes of possession among about 318,000 possessions have no explanation in the play list. Each side's count equals the league's own in 2,706 of 3,161 team-games compared, and is within one in 3,129 |
| NFL, 2016 and 2025 | 552 | 0 | The number of drives matches the source's own in 481 games and is one lower in 68. The source also numbers a kick run back to the end of a half |
| World Cup 2018 and Euro 2016 | 115 | 0 | No other count to compare with |
| ATP main draw, first 1,500 rows | 1,464 | 0 | 78% of service games outside tiebreaks were held |

These describe games already played. They are not ratings of teams or players.
