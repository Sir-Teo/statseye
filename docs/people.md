# Who played, and with whom

[Seasons](seasons.md) · [Before a game and over many](context.md) · [Several sports on one page](explorer.md) · [Module](../src/statseye/engine/season/people.py) · [Page](../src/statseye/engine/season/people.html) · [Tests](../tests/test_engine_season_people.py)

A `Book` holds what is on record of a season's players at one moment: their lines, the reports on whether they would play, and who was on the floor. It describes them and forecasts nothing.

```bash
python -m statseye.engine.season people --out people
```

This invents four teams and needs no data. With the local NBA archive:

```bash
python -m statseye.engine.season people --nba 2026 --as-of 2026-02-01T17:00:00Z --team Thunder --out /tmp/people
```

Keep what that writes out of the repository. It holds its sources' data.

## What it answers

| Question | In code | What it gives |
|---|---|---|
| What has a player done? | `book.history(id)` | every game of their team's, played or missed, with what was said before it |
| How often, and how evenly? | `book.profile(id)` | each count over possessions or time with its interval, a spread and recent form |
| How much have they played? | `book.workload(id, days=7)` | rest, games and time in a window, and games in a row |
| Were they there when expected? | `book.availability(id)` | the last word before each game against what happened |
| Who plays together? | `book.combinations(team, 5)` | every group by the time they shared, with the score in it |
| How did the team do with and without them? | `book.on_off(id)`, `book.with_without(id)` | both sides and the difference, with its interval |
| How do two players differ? | `book.compare(a, b, "pts")` | one rate less the other, with the games they share taken into account |

## Rules it keeps

- **Nothing later is read.** A line, a report or a lineup that became known after the season's cutoff is left out and counted. A player who later changes teams is still with the first one.
- **Said means said before.** A report that came out after a game began is shown apart and never counted as warning.
- **Not on record is not missed.** A game with no lines is `unknown`. Once nothing names a player with a team any more, its later games are not counted as missed: they may have left.
- **Lineups that contradict their own play list are left out whole** and listed with the reason.
- **Groups come in order of time shared.** The best margin among many short spells is mostly luck. None is shown below ten minutes.
- **Intervals go by game.** What two players do in the same game is not two separate pieces of evidence.

## Checked on real games

In the 2025–26 NBA regular season, 1,210 games had lineups that agreed with their own play lists, and 21 did not and were left out. Time on the floor worked out from the substitutions came within a minute of the archive's minutes in 26,224 of 26,226 player-games.

The play lists and the archive number players differently. They are matched by seven counts that only one player of a side has in a game, and a number that comes out as two people is not used.

## What is not claimed

These are descriptions. A team's score with a player on the floor is also the work of the four beside them and the five against them, and a coach chose when that was. No rating, forecast, injury risk or cause is given. Looking through many players and groups for the largest difference will find one whether or not it means anything.
