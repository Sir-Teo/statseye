# Ice hockey draws and odd goal totals

## Decision rule

Compare with v50 using the [NHL draw benchmark](hockey_pace.md).
Use regular seasons starting in 1950–69, 1980–91 and 2005–09 for
development. Freeze one rule before scoring 1992–98 and separately
the pooled transfer sample of 1970–79 and 1999–2003. Require lower
game-weighted half Brier, natural log loss and squared draw error in
each sample with season restarts and with continuous history. Require
identical forecasts in 2010–15 and report 1917–49 as a stress test.
Start continuous histories in 1980 for 1992–98 and in 2005 for
2010–15. Otherwise begin at the first season of each block.

Use automatic draws. Score after at least two results including a win
and withhold every result on the forecast date. Keep Quick, Adaptive,
learning, winner odds, joint favorites, first appearances, explicit draw
settings, other sports and all forecasts through the first draw date
unchanged. Earlier studies used these games. Keep the calculation fixed
after looking at evaluation scores.

## Calculation

A draw requires an even total. If an extra goal settles a tied game,
the resulting total is odd. We test whether a higher than expected
fraction of odd totals among decisive games predicts fewer draws.
There are no overtime labels. Other scoring patterns could change
the same fraction.

Use [v42's scoring history](hockey_pace.md#calculation), counting the
current season in full and the last observed season at half weight.
Use games with both scores available. Skip the adjustment if either
season contains a fractional score. Let N be the number of games,
S their combined goals, W the number of decisive games and O the
number of those with odd totals. R is the geometric mean of both
teams' scoring rates relative to the league, with 20 games at the
league average added per team. G is the conditional home minus away
win probability and D the v50 draw chance.

    rate = min(1/3, 0.16 × √(6 × (N + 10) / (S + 60)))
    excess = (O − W × 0.5 / (1 − rate)) / (W + 200)
    target = max(0, rate − 0.75 × excess) × (1 − 0.30 × G²) / √R
    move = 0.10 × (target − D)

If half of all games have odd totals, the implied fraction among
decisive results is 0.5 / (1 − rate). This is a starting assumption.
The extra 200 games shrink deviations toward zero. Limit the move to
±0.025 and any increase to half the distance to one third. Scale
the two win chances in proportion. Require a positive scoring history,
at least one scored win, D below one third and win chances differing
by more than 1e−15.

## Development

We explored variation in combined goals and margins, team scoring,
odd totals in all games and odd totals among decisive games. We
compared rates from 14% to 17% at six goals, penalties from 0.25
to 0.75, shrinkage of 100, 200 or 400 games and moves of 10% or
20%. We chose the existing 16% rate with a 0.75 penalty and the
smaller move. Both historical periods with draws improved on all
three scores under both histories across the three shrinkage
choices. We used the middle value. The 2005–09 forecasts stayed
unchanged. Selection makes these gains optimistic.

The [development scores](hockey_parity_development.csv) show the
largest gain in 1950–69 with restarts, where half Brier fell from
0.295411 to 0.295348. In 1980–91 it fell from 0.283207 to 0.283196
with restarts and from 0.280845 to 0.280833 with continuous history.

## Decision

**Keep v50.** The trial passed 11 of the 12 required loss comparisons.
With restarts in 1992–98, log loss increased by 0.000009 per game.
Both transfer periods and the earlier stress test improved on all
three scores under both histories. Every favorite stayed the same.
All 6,838 restart forecasts and 6,870 continuous forecasts in 2010–15
stayed identical. The [evaluation scores](hockey_parity.csv) also give
the number of affected games and draws by period.

| NHL seasons | History | Games | Half Brier, v50 → trial | Log loss, v50 → trial | Squared draw error, v50 → trial |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.289648 → 0.289646 | 0.959889 → 0.959898 | 0.113544 → 0.113542 |
| 1992–98 | Continuous | 7,029 | 0.287795 → 0.287788 | 0.955215 → 0.955194 | 0.113889 → 0.113882 |
| Transfer | Restart | 12,738 | 0.281544 → 0.281515 | 0.944141 → 0.943957 | 0.124371 → 0.124325 |
| Transfer | Continuous | 12,801 | 0.278322 → 0.278303 | 0.935079 → 0.934984 | 0.124382 → 0.124358 |
| 1917–49 | Restart | 4,974 | 0.284455 → 0.284444 | 0.948478 → 0.948410 | 0.120892 → 0.120870 |
| 1917–49 | Continuous | 5,055 | 0.282344 → 0.282244 | 0.942557 → 0.941992 | 0.121168 → 0.121037 |

### Why the restart comparison failed

In 1992–98 with restarts, the trial expected 967.2 draws against
913 observed. The control already expected 962.6. On the 902 draws
whose forecasts changed, the mean draw probability rose from 13.97%
to 14.03%, saving 4.478 units of summed log loss. The cost on decisive
outcomes was 4.541. This left a net increase of 0.063. With continuous
history, expected draws rose from 938.0 to 944.3 against 923 observed.
There the improvement on draws outweighed the cost on decisive games.

The [paired replay](hockey_split.py) also bounds how much less mean
restart log loss a fixed weighted average of v50 and this trial could
achieve. Let p and q be the probabilities assigned to the observed
outcome by v50 and the trial. For trial weight w between zero and one,
write s = (p − q) / p. The change in log loss is −log(1 − ws). Both
probabilities exceed the scoring floor. The second derivative is at
least (s / max(1, 1 − s))². If C is the mean of those lower bounds,
the change in mean log loss is at least

    w × mean(s) + ½ × C × w²

The initial slope was −0.0000015821. Minimizing this quadratic shows
that **any reduction in mean restart log loss from such an average is
below 0.000000061** on these games. This diagnostic uses evaluation
results. We left the trial unchanged.

### Paired uncertainty

The intervals use 20,000 paired resamples of whole seasons. Differences
are trial minus v50. The 1992–98 intervals include zero for both metrics.
The two histories overlap.

| Sample | History | Seasons with lower half Brier | 95% interval for half Brier change | 95% interval for log loss change |
|---|---|---:|---:|---:|
| 1992–98 | Restart | 4 of 7 | −0.000024 to +0.000027 | −0.000103 to +0.000159 |
| 1992–98 | Continuous | 5 of 7 | −0.000031 to +0.000022 | −0.000141 to +0.000134 |
| Transfer | Restart | 13 of 15 | −0.000046 to −0.000015 | −0.000312 to −0.000080 |
| Transfer | Continuous | 11 of 15 | −0.000038 to −0.000002 | −0.000232 to +0.000020 |

## Reproduction

Use the [local inputs](sports.md#reproduce). The [trial](hockey_parity.py)
checks the v50 control against the [last adopted NHL scores](hockey_pace.csv),
the evaluation table and the single failed comparison.

```sh
python -m research.league_blend.hockey_parity --development --workers 5
python -m research.league_blend.hockey_parity --check --workers 5
```
