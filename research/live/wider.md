# Plan: other minutes and other sports

Written on 2 January 2027, after the develop half was scored and before the test half was. It follows the
[first study](plan.md), which was about half-time of soccer alone.

On the develop half the plain version, `from_here`, was overconfident late in games, and lost to the rule
below in the last half hour of soccer. `chances` in [`statseye.midgame`](../../src/statseye/midgame.py)
counts goals one by one and leaves more room for luck. Its two powers, 0.9 and 0.7, were chosen there from a
handful of values.

- **Games.** Soccer, ice hockey and handball leagues of [`research.small.data`](../small/data.py), in its
  halves, and the NFL: 2016 to 2019 to develop, 2022 to 2025 to test. At least 60 games. Each league's first
  30 only teach. A soccer league counts where nine games in ten tell the minute of every goal.
- **Stages.** Soccer after 15, 30, 45, 60 and 75 minutes. Hockey after each of two periods. Handball at
  half-time. The NFL after each of three quarters.
- **To beat.** How games with about the same lead at the same stage ended, counted on the develop half.
- **Primary measure.** For each sport, mean half Brier of `chances` less that rule over all stages of the test
  half, with a 98.75% interval from drawing blocks of 16 games again 10,000 times.
- **Rule.** The app calls a sport checked if the whole interval is below zero and mean log loss is lower too.
  It uses `chances` and not `from_here` if that is so for soccer and `chances` has the lower mean half Brier
  there. Otherwise it stays as it is.
- **Once.** The test half is scored once and its output is kept, whatever it says.

Some soccer games of this test half were scored at half-time in the first study. Nothing was chosen by them,
but their half-time is no news. The NFL has been used in other studies here, never with scores on the way.

```bash
python -m research.small.data fetch
# play_by_play_YEAR.csv.gz of nflverse-data, release pbp, to .data/nflpbp/YEAR.csv.gz
python -m research.live.wider develop
python -m research.live.wider test
```
