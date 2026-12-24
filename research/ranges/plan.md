# Proposed: do season ranges and strength in play hold on real games?

**Status: a proposal. Nothing here was run, and nothing may be until the owner writes the decision in
[decisions.md](../decisions.md).** Both methods were made on invented leagues alone.

## What is asked

1. **Ranges.** Do 80% ranges for the points a team ends a season with hold nearer to 80% with the doubt that
   `statseye.doubt.learn` finds than with the doubt as the filter tells it?
2. **In play.** Is the result told better at halftime by `FinishLive(before=Contests(...))` than by the same
   table without `before`?

## Data

- Ranges: whole seasons of at least six leagues in at least three sports, one of them with draws. Each league
  needs three earlier seasons to find the settings from. The leagues and seasons are listed here, and committed,
  before any file is fetched.
- In play: at least two of those leagues, where halftime scores are published.
- Seasons that were read before in this repository count as development and are reported apart. In the NBA that
  is every season to 2026. The verdict rests on the others.

## How

- Forecasts are made after a quarter and after half of each season's games, with settings found from what was
  out by then. `play_out` runs with 10,000 seasons and seed 1, and nothing in it is tuned.
- A range holds if the points at the end lie in it, ends included. As points are whole, its own stated share is
  counted beside it, and "nearer" is the distance from that share.
- The other forecast in each comparison differs in the one thing asked about.

## What decides

| Question | Main number | It passes if |
|---|---|---|
| Ranges | Stated share less share held, as told less put right, mean over leagues | The interval, drawing whole league seasons again, is above zero, and no sport is worse by over 3 points |
| In play | Log loss of the result, with less without strength, mean over leagues | The interval, drawing weeks again, is below zero, and no league is clearly worse |

There are two questions, so each interval is a 97.5% one. The ranked probability score of the final points and
the loss of the title chance are reported whatever they say, and decide nothing. On invented leagues the title
chance was no better.

## What follows

A pass lets the documents say so. It changes no default: that needs a decision of its own. A fail is reported in
the same place, and the option stays marked as untested or is taken away. E1, its journals and its timing are not
touched.
