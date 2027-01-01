# Draws from final win odds without a sport label

## Decision rule

Use the [previous cross-sport draw benchmark](pooling.md) for Other
with automatic draws and promotion off. The current control is v13,
unchanged for this setting through v33. Keep Quick, Adaptive, all model
updates, explicit draw settings, first appearances and named sports
unchanged. Preserve conditional winner odds, every favorite including
ties, and positive probability for each outcome. Use only earlier dates.
The models never receive sport, simulation seed or strength change labels.

- Require lower game-weighted half Brier, natural log loss and squared
  draw error in both [eight-sport histories](sports.md) after two
  earlier results including at least one win. Reproduce the [v13
  control](v13-generic.csv) by sport.
- Require no increase in either probability loss across the continuous
  [213-season archive](README.md#reproduce-the-comparison). Report the
  two-season blocks and the 2–19 and 20–99 opening windows separately.
  Start at 20 previous results for the archive except openings, which
  start at two. Require at least one earlier win.
- Require both losses to fall on simulated leagues 600–647 and separately
  on 1200–1391. Require reductions overall, in stable leagues and in the
  first five games after a known change for those two groups pooled and
  for each of 7200–7583, 8400–8783, 9600–9983, 11000–11383, 13000–13383
  and 384 new leagues on 14400–14783. Use the [existing generator](../adaptive/simulation.py)
  and start after 20 earlier games including a win.

The historical samples overlap. Keep the whole rule fixed through
evaluation. Do not adopt individual parts on the basis of these results.

## Development and fixed calculation

We used seasons before the [evaluation cutoffs](sports.py) and simulations
0–47 and 12600–12791. We explored pooled rates, changes in the weight
of the league's own record, matchup balance and the influence of recent
surprises. The [earlier trial](pooling.md) raised both losses in the
continuous archive, especially in two English soccer divisions. We
tested whether using the final win odds and reducing both adjustments
as evidence accumulates could give a better estimate. Selection among
these rules makes the development scores optimistic.

Let D be the current draw estimate, n the number of previous games,
t the number of draws, r the smallest winning margin divided by the
root mean square decisive margin, and u(x) the value of x restricted to
[0, 1]. Require both sides to have earlier games and D below one third.

Before a draw, use the previous trial's short-history discount. Multiply
D by 1 − 0.5 × u(1 − n/20) × (1 − u((r − 0.20)/0.15) × u((1 − r)/0.15)).
This discount expires at 20 games and leaves intermediate ratios alone.

After a draw, let w be the final home win probability conditional on a
decisive game. Its variance w(1 − w) is largest at 0.25 when the teams
are evenly matched. Use it as a target. Let T be the smaller of one and
the absolute [trend in recent margins](width.md).

```text
weight = u(10t/n) × u((r − 0.35)/0.10) × 500/(500 + n)
new draw = D + weight × (0.25 × clip(w(1 − w) − D, −0.10, +0.10) − 0.10 × D × T)
```

Keep the same proportions for the two winners. These adjustments cannot
raise the estimate above one third or cut it to zero.

## Results

**Keep v13 for Other.** The trial improved all three probability scores
with season restarts and worsened all three with continuous history on
the eight-sport sample. In the continuous 213-season archive, log loss
fell very slightly but half Brier rose. Every favorite stayed the same.

| Sample | Games | Half Brier, v13 → trial | Log loss, v13 → trial | Draw error, v13 → trial |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.250565327 → 0.250552461 | 0.764480432 → 0.764445786 | 0.048573837 → 0.048561701 |
| Eight sports, continuous | 34,043 | 0.246480140 → 0.246480856 | 0.753666198 → 0.753667689 | 0.048431839 → 0.048432256 |
| Archive, 2–19 earlier games | 3,562 | 0.273823620 → 0.273791166 | 0.857646745 → 0.856927722 | 0.071489355 → 0.071443965 |
| Archive, 20–99 earlier games | 16,822 | 0.265606414 → 0.265585785 | 0.830820819 → 0.830723214 | 0.081438411 → 0.081410161 |
| Archive, two-season blocks | 150,712 | 0.248327376 → 0.248323008 | 0.755778497 → 0.755763022 | 0.051550594 → 0.051544831 |
| Archive, continuous | 153,053 | 0.247058991 → 0.247059644 | 0.752497445 → 0.752497421 | 0.051697931 → 0.051697886 |

The restart gains varied by sport. Soccer improved on both probability
losses while hockey, handball and Australian football worsened on both.
In 905 games with 2–19 earlier results in the eight-sport replay, all
three errors increased. The discount before the first tie also made
the first draws harder to predict. Among the 20 actual first draws with
restarts, log loss rose from 4.163 to 4.195. For the 45 first draws in
the archive opening windows, it rose from 3.476 to 3.490.

In 20,000 paired resamples, the 95% intervals for the half Brier change
were −0.000057 to +0.000011 and zero to +0.0000024 across sports with
restarts and continuous history. Across 13 archive competitions with
continuous history the interval was −0.000007 to +0.000010. These
small differences leave considerable uncertainty about future games.

### Why continuous history failed

Only soccer forecasts changed on the eight-sport continuous comparison.
Across those games the trial further reduced the expected number of
draws when the earlier estimate was already low. It helped in England,
but the losses in Germany outweighed that improvement.

| Top division, changed games only | Games | Draws | Expected, v13 → trial | Change in total half Brier | Change in total log loss |
|---|---:|---:|---:|---:|---:|
| England | 2,274 | 524 | 518.88 → 516.89 | −0.00752 | −0.04750 |
| Germany | 1,831 | 454 | 438.07 → 435.92 | +0.03189 | +0.09826 |
| Combined | 4,105 | 978 | 956.94 → 952.81 | +0.02437 | +0.05076 |

We checked whether a smaller fixed share of the trial probabilities
could help. The [initial derivatives](paired.py) of total half Brier,
log loss and squared draw error at v13 were +0.01965, +0.03298 and
+0.00853 respectively. These losses are convex on the line between the
forecasts. Any positive share of this trial would have raised all three
losses on this sample.

The broader archive includes different seasons and uses a 20-game minimum.
Both probability losses fell in four competitions, rose in three and
stayed flat in six. England's third and fourth divisions and France's
top division accounted for the increases. The trial added 0.09993 to
total half Brier across the archive while reducing total log loss by
0.00367. In the 25,621 forecasts that changed, it reduced the expected
number of draws from 6,377 to 6,306 against 6,471 observed. Here the
initial half Brier derivative was negative (−0.25116 in total), so
a small share would reduce that loss. It would still fail the
eight-sport continuous requirement. We kept the original weight.

### Simulated leagues

Every required simulation comparison passed. Among the 384 new leagues
half Brier improved in 328 and log loss in 305. The 95% interval for
the average half Brier change was −0.000183 to −0.000149 across leagues.
The last two rows are subsets of the first. All simulations use the
same assumptions and cannot resolve the historical regressions.

| Seeds 14400–14783 | Games | Half Brier, v13 → trial | Log loss, v13 → trial |
|---|---:|---:|---:|
| All | 129,024 | 0.280339 → 0.280174 | 0.948672 → 0.948134 |
| Stable | 64,512 | 0.284692 → 0.284565 | 0.961358 → 0.960961 |
| First five after a change | 3,446 | 0.269184 → 0.268833 | 0.915802 → 0.914776 |

## Reproduction

Use the [local league inputs](README.md#reproduce-the-comparison) and
[eight-sport setup](sports.md#reproduce). The [trial](other_odds.py)
checks the [full scores](other_odds.csv), reproduces previous controls
and verifies all decisions. The second command reports changes in total
losses and initial derivatives by competition for continuous histories.

```sh
python -m research.league_blend.other_odds --check --workers 8
python -c 'from research.league_blend.other_odds import diagnose; diagnose()'
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
