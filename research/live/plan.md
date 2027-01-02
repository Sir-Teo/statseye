# Plan: who wins from here

Written on 2 January 2027, after the develop half was scored and before the test half was.

- **Model.** [`statseye.midgame.from_here`](../../src/statseye/midgame.py), as committed with this plan. It has no
  setting that was tuned. At half-time half of the game is taken to be over.
- **Games.** Soccer leagues of [`research.small.data`](../small/data.py) with at least 60 games that have
  both a half-time and a final score. Each league's first 30 games only teach.
- **To beat.** How often a game ended each way after the same half-time lead, counted on the develop half.
- **Primary measure.** Mean half Brier of the model less that rule on the test half, with a 95% interval
  from drawing whole leagues again 10,000 times.
- **Rule.** The app gets a live mode if the whole interval is below zero and mean log loss is lower too.
- **Once.** The test half is scored once and its output is kept, whatever it says.

Half-time of soccer is all that this can show. Other sports and other minutes are shown in the app as
untested.

The module was called `statseye.live` when this was committed and scored. That name was taken, so it was
moved to `statseye.midgame` with nothing else changed.
