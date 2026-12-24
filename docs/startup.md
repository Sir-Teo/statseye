# Starting cold

[Every page as one application](application.md) · [Live nights](nights.md) · [Cache](../src/statseye/engine/season/cache.py) · [Tests](../tests/test_engine_season_cache.py) · [The lead, exactly](../tests/test_engine_trajectory.py)

A new process works out again everything the last one did. Two pieces of that work take most of the time: how each game could end (its law), and who played in the season. Both can now be kept in a folder from one run to the next, and the law is quicker to work out.

```bash
python -m statseye.engine.season app --nba 2026 --cache ~/.cache/statseye
python -m statseye.engine.season live run S --follower F --cache ~/.cache/statseye
```

Without `--cache` nothing is kept, as before.

## The law of a game, quicker

A game's law follows the lead second by second to the end of each period, with who has the ball. No try at scoring is shorter than the shortest try time, so the seconds of one such stretch add nothing to one another. They are now taken together, and the last seconds, from which a try could outlast the period, one by one. Every chance is added in the same order as before, so the law is the same to the last bit. A test works each law out both ways, for random teams, try times, clocks and openings, and requires them to be equal.

| | Before | After |
|---|---:|---:|
| The lead over a whole period, 720 seconds | 7.4 to 7.5 ms | 5.1 to 5.6 ms |
| Over 300 seconds | 2.6 to 2.8 ms | 1.4 to 1.5 ms |
| A whole game's law | 10.0 to 10.7 ms | 7.2 to 7.8 ms |

Forty made-up pairings of teams, all timed in one new process, twice for each version. The work is arithmetic on arrays, which taking seconds together does not lessen, so a whole law is less than one and a half times as quick.

## What is kept

| Kind | Found by | Holds |
|---|---|---|
| `law` | the policy, its rules, its try times and both sides' chances | how the game can end, by margin |
| `people` | the season, and the SHA-256 of every file of that season and every play list read | who played, with whom, and how much |

The NBA's forecast that [keeps the doubt about each team](seasons.md#keeping-the-doubt-about-each-team) keeps no `law` there, since it works out one table for all pairings, anew in each process. As known on 15 January 2026, simulating the season of 2025–26 once left 872 laws in the folder with `--exact`, and none without it. The season's players are kept either way.

Every entry is also found by a digest of the engine's code, every Python file of it by its bytes. A change to any of them misses rather than returns something made another way. Each entry carries the SHA-256 of its bytes. One that is not what it says is removed and worked out again, and so is one that cannot be read. A folder that cannot be written holds nothing up: the work is done and not kept.

The entries, counted by the bytes their files take, never come to more than 512 MB. Room is made before an entry is written, the entries used longest ago going first, and an entry larger than the whole folder is not kept. That holds for one program. Several programs sharing a folder each keep to it as far as they have looked, and between looks it may hold what the others wrote since.

What is kept is Python's pickle, which runs code when it is read. Keep the folder where only you can write.

## How long it takes

The saved NBA night of 12 April 2026 from the files here, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), each in a new process, one after another: the night opened, its first page, a finished game, what it was worth, and a second game and its worth. Twice each, but the folder filling once, on 17 December 2026, with the follower and the live service running beside it.

| | v2.21 | Now, no folder | Now, folder filling | Now, folder filled |
|---|---:|---:|---:|---:|
| To open | 24.6 s, 14.2 s | 16.8 s, 14.1 s | 18.0 s | 3.1 to 3.5 s |
| First page | 11.6 s, 8.5 s | 6.5 s, 5.9 s | 6.6 s | 0.4 s |
| A finished game | 0.2 s, 0.1 s | 0.1 s | 0.1 s | 0.4 s |
| What it was worth | 12.5 s, 12.1 s | 9.2 s, 9.3 s | 9.6 s | 3.8 to 4.4 s |
| A second game and its worth | 0.2 s | 0.1 s | 0.1 s | 0.1 to 0.2 s |
| All of it | 49.2 s, 35.2 s | 33.0 s, 29.7 s | 34.5 s | 8.1 to 8.9 s |

Every one of the eight runs gave the same answers, to the byte. The folder then held 2,580 laws (50 MB) and the season's players (106 MB). Opening and the first page are quicker because the players and the laws are read from the folder, instead of being worked out from 1,229 play lists and the teams' chances. A finished game took 0.3 s more with the folder filled, and why is not known. What a game was worth still plays every result of its day again, which the folder does not keep.

The two v2.21 runs differ by 14 seconds with nothing changed, so these say how much, not exactly how much.

## Recomputation from one result to the next

A running process already keeps every law it worked out, so without the doubt about each team a new result costs the laws of the teams whose ratings it changed. Ratings are learned from every result, so most change a little with each, and their laws are worked out again. The folder carries this from one process to the next. It does not make a season's simulation itself incremental: every projection still plays every remaining game in every season, from the seed.

## What is not claimed

- Times are of one machine, with other programs running on it. They say what this machine did, not what another will.
- The answers are the same with and without a folder, and before and after the change to the law. That was checked for the runs above and by the tests. It is not a proof for every season.
- A folder is for one person on one computer. Nothing here shares it or keeps it safe from another user.
