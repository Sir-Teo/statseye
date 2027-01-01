# How much weight should baseball wins receive?

## Decision rule

Test a single change against [v36](baseball_schedule.md). Develop on
MLB 2004–13 and 2020–22. Freeze the calculation before comparing
2014–19 and 2023–25. Restart each season and also carry continuous
history from 2004 or 2020. Withhold entire dates, including both games
of a doubleheader. Start after two earlier results including a win.
These seasons have informed previous work, including the decision to
look at games after a [swing in form](swing.md).

Keep the v36 requirements. Game-weighted half Brier and natural log
loss must fall in each period with each history. Preserve every
favorite, including ties, draw probabilities, debuts, Quick, Adaptive,
training and all other sports. **Also require both losses to fall
on games after swings pooled over the two periods under each history.**
A swing is a reporting label. The model never receives it.

## Fixed calculation

Start with v35's decisive home win log odds. As in v36, form two
estimates using season records, the previous season at one third
weight, 60 extra games with zero values, venue adjustments and one
pass over earlier opponents. One estimate uses wins minus losses and
the other uses the signed margin scaled by the league's earlier root
mean square margin. In each estimate subtract 0.08 for home games and
add 0.08 for away games. Add the average rating of past opponents
using the same weights and denominator as the team's score. Double
the home minus away difference and add 0.16 for today's venue. Skip
all venue terms for neutral games.

In v36, the two estimates receive equal weight. The forecast moves
one eighth of the way toward their mean. The trial instead moves
three sixteenths of the way toward a **two-to-one mix favoring wins**.
Equivalently, before clipping, keep the margin contribution and
double the move toward the win estimate. Use a single cap of 0.20
and half the original absolute log odds. Retain v35's safeguards for
joint favorites, unavailable records and unavailable margin scale.

## Development

We compared wins, margins and the two component forecasts. We also
tried excluding head-to-head results from opponent ratings and several
weights on wins. Accounting for opponent strength helped the combined
estimate after swings in both periods with both histories. The effect
of adding margins varied. The selected rule improved both losses
overall and after swings in all four comparisons. Pooled development
gains in both histories remained positive after omitting any one
season, both overall and after swings. Selection favors these results.

## Evaluation

**Keep v36.** The trial raised both losses in both MLB periods with
each history. Both losses also rose after swings in every comparison.
Every favorite stayed the same. The differences were small, and all
paired 95% intervals for changes in both losses included zero. The
[results](baseball_weights.csv) use 20,000 resamples of whole seasons,
keeping each game's two forecasts together.

| MLB games | History | Games | Half Brier, v36 → trial | Log loss, v36 → trial | Seasons with lower half Brier |
|---|---|---:|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 0.2444721 → 0.2444804 | 0.6826629 → 0.6826808 | 2 of 6 |
| 2014–19 | Continuous | 14,577 | 0.2435769 → 0.2435854 | 0.6807709 → 0.6807894 | 3 of 6 |
| 2023–25 | Restart | 7,270 | 0.2446533 → 0.2446558 | 0.6823350 → 0.6823398 | 1 of 3 |
| 2023–25 | Continuous | 7,289 | 0.2434804 → 0.2434809 | 0.6798702 → 0.6798723 | 1 of 3 |
| After swings, both periods | Restart | 7,107 | 0.2453250 → 0.2453426 | 0.6850961 → 0.6851312 | 3 of 9 |
| After swings, both periods | Continuous | 7,107 | 0.2446528 → 0.2446746 | 0.6835916 → 0.6836343 | 4 of 9 |

The two histories score overlapping games. After swings, the paired
95% intervals for the change in half Brier were −0.000009 to +0.000043
with restarts and −0.000007 to +0.000049 with continuous history.
The historical comparison supports rejecting this rule under the
stated benchmark. Future performance remains uncertain.

## What drove the v35 to v36 change after swings?

This breakdown concerns **the existing v36 adjustment**, before doubling
the weight on wins. First move one eighth of the way from v35 toward
a target based on wins alone, without opponent strength. Next replace
half the win signal with margins and account for opponent strength.
Average the change in loss from each of these two steps over both orders
of adding them. This splits their interaction equally. All versions use
the same caps, draws and safeguards. The three contributions sum to the
v36 loss minus the v35 loss before rounding.

The table shows changes in mean half Brier in **millionths**. For
example, +16.98 represents a loss increase of 0.00001698.

| MLB games after swings | History | Games | Wins first | Adding margins | Adjusting for opponents | Total |
|---|---|---:|---:|---:|---:|---:|
| 2014–19 | Restart | 4,742 | +34.86 | −34.32 | +0.32 | +0.86 |
| 2014–19 | Continuous | 4,742 | +50.73 | −33.51 | −0.25 | +16.98 |
| 2023–25 | Restart | 2,365 | +15.81 | −18.37 | +1.83 | −0.73 |
| 2023–25 | Continuous | 2,365 | +12.99 | −20.79 | +0.00 | −7.80 |

In 2014–19, the initial move toward the win record raised loss.
Margins offset nearly all of that increase with restarts and roughly
two thirds with continuous history. The opponent adjustment contributed
less than one millionth in either history. In 2023–25 the margin gain
outweighed the initial loss in both histories. Log loss showed the
same direction for the wins and margins steps. The breakdown depends
on starting with wins and describes these particular forecasts.

## Would a smaller increase in win weight pass?

No. Scale the extra move toward wins by a fraction from zero to one.
Zero gives v36 and one gives the trial. Keep the caps in place. On the
7,107 games after swings, the mean log loss increase is at least
0.00003095 times that fraction with restarts and 0.00003792 times it
with continuous history. The lower bounds also stay positive for each
period after swings and for the full 2014–19 sample. For the full
2023–25 sample alone, the bounds are inconclusive.

For each game, log loss is convex in decisive log odds when draw
probability stays fixed. Its tangent at v36 bounds the loss from
below. The slope is the conditional home win probability minus the
home win indicator for a decisive result, and zero for a draw.
The replay checks that neither the favorite safeguard nor the scoring
floor interrupts this calculation.

Each clipped change in log odds is linear between the weights at which
it enters or leaves a cap. The sum of the tangent changes is therefore
linear on each of those intervals. Dividing by the positive weight gives
a function that is monotone or constant on each interval. Its minimum
can be found at the clipping points and the full trial weight. The
first interval starts at zero change, so its ratio is constant. This
is a bound for these games and this direction of adjustment only.

## Reproduction

Follow the [MLB input instructions](records.md#reproduction), then run
the [replay](baseball_weights.py) from the project root.

```sh
python -m research.league_blend.baseball_weights --development
python -m research.league_blend.baseball_weights --check
```

The replay checks that the separate estimates reproduce v36 on each
game, compares both controls with the [previous scores](baseball_schedule.csv)
and checks the full [result table](baseball_weights.csv).

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
