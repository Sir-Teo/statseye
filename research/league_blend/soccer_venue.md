# Soccer winner probabilities and the previous venue

## Decision rule

Compare a fixed adjustment against [v40](soccer_pace.md) using the
[soccer winner benchmark](soccer_history.md). Develop on the top
English and German divisions in seasons starting in 2010–18. Evaluate
on 2019–24 starts there and test transfer on all available historical
seasons in the other 20 divisions. These archives have informed
earlier work. Keep the rule fixed once evaluation begins.

Require lower half Brier and natural log loss in the primary sample,
transfer sample and pooled 2–99 range of earlier league results, under
both season restarts and continuous history. Require at least as many
correct picks across all 22 divisions under each history, sharing
credit among joint favorites. Report 2–19 and 20–99 separately.
Use promotion and automatic draws. Begin scoring after two earlier
league results including a win. Forecast the whole date before learning
any results from it. Preserve Quick, Adaptive, draw probabilities,
rating updates, first appearances, neutral games and other sports.

## Calculation

Consider a non-neutral soccer fixture where both teams have played this
season. Record each team's most recent venue this season as +1 at home,
−1 away and zero on neutral ground. Average the venue codes if the team
played more than once on its last date. Use n for the smaller of the two
teams' match counts this season. After computing v40's draw probability,
add the following to the log odds of a home win given a decisive result.

```text
shift = 0.10 × (previous venue of host − previous venue of visitor) / (1 + n²)
```

If the host played away and the visitor played at home, the change
is −0.10 after one game each and −0.04 after two. Reverse the signs
if both teams repeat their previous venue roles. Equal venue codes
leave the forecast unchanged. Split the non-draw probability using
the new odds. Leave the training predictions intact.

## Development

Reducing the [draw adjustment](soccer_pace.md) for short team histories
increased half Brier overall on both development replays. We also
examined winner probabilities by experience. When the shorter record
this season was one match and both teams switched venue roles, home
teams won 58 of 120 decisive games. Their mean conditional probability
was about 60% in both histories. That small sample may reflect the
schedule or chance.

We compared experience over the whole file and within each season,
reducing home advantage across the board, reducing confidence in
favorites and using the last venues. The venue rule lowered pooled
half Brier in eight of nine development seasons in each history.
The two histories cover many of the same games. Selection on these
results makes the development gains optimistic.

| Sample | History | Games | Half Brier, v40 → trial | Log loss, v40 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Development | Restart | 6,047 | 0.2985044 → 0.2984358 | 1.0002974 → 1.0001052 | 16 | +2 |
| Development | Continuous | 6,159 | 0.2928173 → 0.2927388 | 0.9839393 → 0.9837312 | 10 | +2 |

## Decision

**Keep v40.** The trial gained 12 correct picks with restarts and
seven with continuous history across 22 divisions. In the 20 transfer
divisions with continuous history, it raised both losses and lost one
correct pick. The two histories overlap. See [all 58 comparisons](soccer_venue.csv).

| Sample | History | Games | Half Brier, v40 → trial | Log loss, v40 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.3003875 → 0.3003417 | 1.0048568 → 1.0047391 | 15 | +1 |
| Other 20 divisions | Restart | 36,929 | 0.3081706 → 0.3081649 | 1.0270048 → 1.0269908 | 109 | +11 |
| All 22 divisions | Restart | 40,963 | 0.3074042 → 0.3073945 | 1.0248237 → 1.0247995 | 124 | +12 |
| England and Germany | Continuous | 4,116 | 0.2935486 → 0.2935014 | 0.9856843 → 0.9855814 | 10 | +8 |
| Other 20 divisions | Continuous | 37,413 | 0.3049166 → 0.3049216 | 1.0176235 → 1.0176364 | 79 | −1 |
| All 22 divisions | Continuous | 41,529 | 0.3037899 → 0.3037897 | 1.0144580 → 1.0144594 | 89 | +7 |

Half Brier fell in 11 of the 20 transfer divisions with restarts and
ten with continuous history. Across 20,000 paired resamples of those
divisions, the middle 95% intervals for the change in half Brier
were −0.000034 to +0.000017 and −0.000019 to +0.000026, respectively.
Both include zero.

### Earlier league results

With 2–19 earlier results, both losses fell under both histories.
The improvement was enough to offset [v40's increase in overall
probability error](soccer_pace.md#where-the-change-hurt) in that range.
The trial left draw probabilities unchanged. With 20–99 results and
continuous history, it gained two correct picks but increased both losses.

| Sample | History | Games | Half Brier, v40 → trial | Log loss, v40 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2–19 earlier | Restart | 1,852 | 0.3211404 → 0.3209611 | 1.0630608 → 1.0626039 | 76 | +5 |
| 20–99 earlier | Restart | 9,476 | 0.3146789 → 0.3146723 | 1.0456186 → 1.0456024 | 41 | +5 |
| 2–99 earlier | Restart | 11,328 | 0.3157353 → 0.3157004 | 1.0484702 → 1.0483820 | 117 | +10 |
| 100+ earlier | Restart | 29,635 | 0.3042196 → 0.3042195 | 1.0157848 → 1.0157850 | 7 | +2 |
| 2–19 earlier | Continuous | 315 | 0.3203882 → 0.3201088 | 1.0616754 → 1.0607891 | 11 | +4 |
| 20–99 earlier | Continuous | 1,610 | 0.3209788 → 0.3210243 | 1.0628068 → 1.0629338 | 7 | +2 |
| 2–99 earlier | Continuous | 1,925 | 0.3208822 → 0.3208745 | 1.0626217 → 1.0625829 | 18 | +6 |
| 100+ earlier | Continuous | 39,604 | 0.3029591 → 0.3029593 | 1.0121169 → 1.0121203 | 71 | +1 |

### Why continuous transfer differed

The largest reduction in home advantage affected 830 transfer games.
Both teams had switched venue roles and at least one had played
only once that season. In the 618 decisive games, home teams won
351 (56.8%). With restarts the mean conditional home win probability
fell from 58.6% to 56.2%. With continuous history it fell from 57.4%
to 55.2%, moving farther from the observed rate.

After evaluation, we grouped the 27,870 transfer games with changed
probabilities by whether both team names appeared in the preceding
season in that division’s file. These labels are descriptive only.
A change of name or source can look like an absence. The table sums
the change in loss across games, so the rows add to the overall change
before dividing by the 37,413 continuous forecasts.

| Previous season in file | Changed forecasts | Total half Brier change | Total log loss change | Net correct |
|---|---:|---:|---:|---:|
| No previous season | 5,247 | −0.0160 | −0.0742 | +6 |
| At least one team absent | 8,955 | −0.0287 | −0.1675 | 0 |
| Both present | 13,668 | +0.2325 | +0.7242 | −7 |

The increase came from games between returning teams. In the primary
divisions, both losses fell for those matches. These results do not
establish a general rule for returning teams.

## Reproduce

Use the [local archives](README.md). The [paired replay](soccer_venue.py)
checks each division and history range against [v40](soccer_pace.csv)
and verifies that Quick, Adaptive and draw forecasts stay identical.
The check requires the same failed continuous transfer comparison.

```sh
python -m research.league_blend.soccer_venue --development
python -m research.league_blend.soccer_venue --check
```
