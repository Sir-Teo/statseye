# Estimating handball draws from the final win odds

## Decision rule

Follow the [previous handball draw study](handball_draws.md). Use
Bundesliga seasons starting in 2010–12 for development and 2013–15
for evaluation against v44. These seasons have been used before.
Use scores only, automatic draws and promotion. Forecast a whole date
before learning any of its results. Score after at least two earlier
results including a win. Test season restarts and continuous history
from 2010 separately.

Require strictly lower game-weighted half Brier, natural log loss and
mean squared draw error in both histories. Keep all favorites including
ties, conditional winner odds, Quick, Adaptive and rating updates intact.
Preserve first appearances, neutral games, dates through the first draw,
explicit draw modes and other sports. Report individual seasons and
changed fixtures. Fix the calculation before scoring 2013–15.

## Calculation and development

With restarts, v44 expected 58.5 draws in 902 games and 78 occurred.
With continuous history the figures were 67.6 and 79 in 913 games.
Simply adding a fraction of the previous average draw error raised
half Brier with continuous history. Instead, estimate how often equally
matched teams draw and scale that estimate for the current fixture.

For each game with v44 home and away probabilities H and A, use weight
1 − 0.65 × ((H − A)/(H + A))². This uses the existing draw curve with
the final win odds. Sum the weights W of all earlier scorable games
and count their draws T. The estimated draw probability for a game of
weight w is w × (T + 44)/(W + 400). For eligible games with a draw
probability below one third and win probabilities differing by more
than 1e−15, move a quarter of the way toward that estimate. Limit
the change to 2.5 percentage points and half the distance to zero or
one third in the direction of travel. Scale both wins proportionally.

The observed T/W was 10.8% with restarts and 11.3% with continuous
history. We used 11% with the weight of 400 even games to limit early
fluctuations. We explored starting rates of 8–12%, weights of 32–800
and several curvatures. All six pooled [development scores](handball_balance_development.csv)
improved with the chosen rule. Omitting 2010 from scoring reversed
all three gains with continuous history.

## Evaluation

**Keep v44.** Each season improved on all three scores with restarts
and worsened on all three with continuous history. In both cases 97
games ended level. With restarts, the expected draw count rose from
74.5 to 76.0. With continuous history it fell from 85.9 to 85.0.
Every favorite stayed the same.

| History | Games | Changed | Half Brier, v44 → trial | Log loss, v44 → trial | Draw error, v44 → trial |
|---|---:|---:|---:|---:|---:|
| Restart | 904 | 860 | 0.220545 → 0.220378 | 0.770743 → 0.768976 | 0.095468 → 0.095226 |
| Continuous | 920 | 914 | 0.209718 → 0.209819 | 0.731845 → 0.732765 | 0.092088 → 0.092192 |

With restarts the 41 forecasts through the first draw dates were
unchanged. With continuous history a draw was already on record.
The [breakdown](handball_balance.csv) shows that the draw term and
the win probability gap both contributed to the higher continuous
half Brier. The [initial slopes](paired.py) toward the trial were
positive for half Brier (+0.000095), log loss (+0.000890) and draw
error (+0.000096). By convexity, reducing the trial's share in a
fixed probability average with v44 cannot give a gain on those games.

In 20,000 paired whole-season resamples, the 95% intervals for the
half Brier change were −0.000187 to −0.000143 with restarts and
+0.000055 to +0.000131 with continuous history. Each comparison
covers only three seasons of one league.

## Can an average of the forecasts pass?

**No fixed probability average of v44 and the 12 alternatives below
passes these benchmarks on these games.** We extended the
[earlier comparison](handball_expectations.md#can-a-fixed-average-pass).
The [replay](handball_mixtures.py) verified the same control probabilities,
seasons and results game by game. v44 changed only soccer.

* The two draw trials have positive initial slopes for continuous
  draw error. The [earlier pooling rule](handball_draws.md) gives
  +0.000006102 and this rule gives +0.000095760. All other alternatives
  keep v44's draw estimate. The derivative toward a probability average
  is the weighted sum of these derivatives. With nonnegative weights,
  any positive share for either draw trial therefore raises continuous
  draw error by convexity.
* Without those two trials, the eight winner trials and the decisive
  win odds from Quick and Adaptive all give positive initial slopes
  for continuous half Brier plus 0.06 times restart half Brier.
  As in the earlier check, lowering both would lower this sum,
  which is impossible with fixed weights.

The [table](handball_mixtures.csv) contains all slopes and scores.
This calculation assumes the same weights for every match and both
histories, summing to one including v44. It says nothing about weights
learned separately for different games or about future seasons.

## Reproduction

Use the [local inputs](sports.md#reproduce). The [trial](handball_balance.py)
uses the [draw replay](rare_draws.py) and checks the historical control.

```sh
python -m research.league_blend.handball_balance --development
python -m research.league_blend.handball_balance --check
python -m research.league_blend.handball_mixtures --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
