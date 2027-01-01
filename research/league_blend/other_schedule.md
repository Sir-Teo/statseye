# Opponent strength and recent surprises without sport labels

## Decision rule

Use the [winner benchmark for Other](stability.md) against
[v48](v48.csv). For Other, forecasts have been unchanged since
[v45](other_pace.md). Use automatic draws with promotion disabled.
Keep Quick, Adaptive, draw probabilities, training, first appearances,
neutral fixtures, explicit draw modes and named sports unchanged.

Require lower game-weighted half Brier and natural log loss on each
of the following samples. Share credit among tied favorites.

* Across [eight sports](sports.md#when-the-sport-is-unspecified),
  require both gains and at least as many correct picks with season
  restarts and with continuous history. Reproduce the [control by
  sport](v45-generic.csv). Score after at least two earlier games.
* In [simulated leagues](../adaptive/simulation.py), require both
  gains overall, in stable leagues and in the first five appearances
  after a known change. Require strictly more correct picks in each
  stable sample. Apply these checks separately to seeds 600–647 and
  1200–1391 pooled, 4800–5183, 6000–6383 and 384 additional leagues
  on 22200–22583. Report 600–647 and 1200–1391 separately. Begin at
  20 earlier results.

Always require an earlier decisive result. Forecast the whole date
before learning any results. The model receives no sport identities,
change labels or simulation seeds. Fit both forecasts on identical
earlier games. Resample whole sports or simulated leagues in pairs
20,000 times. Freeze one calculation through evaluation. The historical
games have appeared in earlier studies. All simulations use the same
generator.

## Calculation

Use every previous game of a team, including earlier seasons. Let N
be its game count, M its total signed margin and V its home games
minus away games. Neutral games count in N and M only. Let S be the
running league margin scale before the forecast date. Skip missing
scales and first appearances.

    total = 2.25 × M / S − 0.25 × V
    initial = total / (4 + N)
    rating = (total + sum of opponents' initial ratings) / (4 + N)

Count an opponent once per meeting. Add half the signed excess of
each team's [recent margin surprise](width.md) beyond ±1.8 to its
rating, using the existing decay and season reset. A single result
cannot exceed that threshold. Let Z be the v48 conditional home win
log odds, D the smaller number of days since either team last played
and n the earlier league game count.

    target = 0.25 + home rating − away rating
    weight = 100 / (400 + n) × min(1, D / 14) × min(1, smaller N / 5)
    shift = clip(weight × (target − Z), −0.25, +0.25)

If D is below seven days, further limit the absolute shift to half
the magnitude of Z. This protects close winner picks on busy schedules.
Add the shift to Z and split the non-draw probability in those odds.

## Development

Use only the seasons before the [evaluation cutoffs](sports.py)
and simulated leagues 0–47 and 12600–12791. We compared past
margins and win records, different degrees of carryover, penalties
of four to 40 games, extra weight on Quick or Adaptive and several
ways to respond to surprising results. We tried one and two
weeks for reaching full weight, and tested limits on changes of
favorite based on experience, time since previous games and
agreement of the two controls. The [development results](other_schedule_development.csv)
reflect this selection.

Longer records helped in stable simulations but raised losses after
a strength change. The existing surprise measure responds to
repeated errors. Using it alongside the longer record reduced
both losses in both samples. Across eight sports the fixed rule
gained two correct picks in 41,366 games with restarts and eight
in 41,821 with continuous history. Both scores improved in the
aggregate, although handball lost ground under both histories.
In development simulations the trial gained 66 correct picks in
stable leagues and lost one after changes.

## Evaluation

**Adopt v49 for experimental Blend with Other and automatic draws.**
Both losses improved in all 14 required comparisons. Across eight
sports the trial gained nine correct picks with season restarts
and broke even with continuous history. The two histories overlap.
The [full results](other_schedule.csv) include each sport and the
[generic snapshot](v49-generic.csv) records the adopted scores.

| Sample | Games | Half Brier, v48 → v49 | Log loss, v48 → v49 | Net correct |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.2505442 → 0.2504945 | 0.7644200 → 0.7642941 | +9 |
| Eight sports, continuous | 34,043 | 0.2464735 → 0.2464672 | 0.7536364 → 0.7536221 | 0 |
| 600–647 and 1200–1391, all | 80,640 | 0.2796537 → 0.2791817 | 0.9466836 → 0.9452964 | +76 |
| 600–647 and 1200–1391, after changes | 2,157 | 0.2728161 → 0.2723536 | 0.9271672 → 0.9254944 | −6 |
| 600–647 and 1200–1391, stable | 40,320 | 0.2836917 → 0.2831336 | 0.9582767 → 0.9566254 | +73 |
| 4800–5183, all | 129,024 | 0.2782708 → 0.2778212 | 0.9424321 → 0.9411294 | +147 |
| 4800–5183, after changes | 3,463 | 0.2692613 → 0.2687959 | 0.9156918 → 0.9142622 | 0 |
| 4800–5183, stable | 64,512 | 0.2831609 → 0.2826208 | 0.9567956 → 0.9551958 | +119 |
| 6000–6383, all | 129,024 | 0.2797927 → 0.2793234 | 0.9468110 → 0.9454450 | +192 |
| 6000–6383, after changes | 3,461 | 0.2652113 → 0.2646893 | 0.9045244 → 0.9030177 | +3 |
| 6000–6383, stable | 64,512 | 0.2842488 → 0.2836948 | 0.9598898 → 0.9582306 | +102 |
| 22200–22583, all | 129,024 | 0.2793636 → 0.2789021 | 0.9457747 → 0.9444380 | +101 |
| 22200–22583, after changes | 3,453 | 0.2707664 → 0.2703420 | 0.9206430 → 0.9194004 | +3 |
| 22200–22583, stable | 64,512 | 0.2841594 → 0.2836375 | 0.9599318 → 0.9583776 | +57 |

### Historical uncertainty

Half Brier improved in five of eight sports and log loss in four
under each history. With restarts, soccer gained ten correct picks
and handball lost one. Both losses rose in baseball and handball.
In hockey, half Brier fell and log loss rose slightly. With continuous
history, Australian football gained three correct picks and American
football lost three. Both losses rose in Australian football and
basketball. In handball only log loss rose. Neutral tennis matches
kept their original forecasts.

With restarts the paired 95% intervals for changes in half Brier
and log loss were −0.000133 to −0.000005 and −0.000346 to −0.000001.
With continuous history they were −0.000018 to +0.000002 and
−0.000045 to +0.000010. Accuracy intervals included zero in both
histories. Eight sports provide limited evidence about performance
in other competitions. Prefer a named sport when available.

### Simulated changes

In the 384 additional leagues, half Brier fell in 342 and log loss
in 340. The paired 95% interval for the half Brier change was
−0.000496 to −0.000427 overall and −0.000745 to −0.000109 after
changes. The simulation uses a balanced schedule and the same
assumptions across all seed groups.

The 1200–1391 set lost six correct picks after changes, despite
lower probability losses. The 427 games after changes on the original
development seeds 0–47 also deserve attention. There half Brier rose
from 0.274454 to 0.274971 and log loss rose from 0.932748 to 0.934383.
The evaluation CSV includes this development subgroup as a diagnostic.
It overlaps the larger development set and contributes no games to
the evaluation decision.

### Additional check on continuous histories

After fixing the decision, we also withheld sport labels in the
[213-season archive](README.md#reproduce-the-comparison) and scored
from 20 prior results. In 153,053 games, half Brier fell from
0.2470430 to 0.2470394, log loss from 0.7524430 to 0.7524325 and
correct picks increased by eight. Both losses fell in seven of 13
competitions and rose in six. All three paired 95% intervals
included zero. The matches overlap earlier comparisons, so the
eight extra picks should be reported separately.

## Reproduction

Use the [local archives and compiled filters](sports.md#reproduce).
The [study](other_schedule.py) checks the fixed calculation against
an independent production fit on each scored game, including Quick
and Adaptive. The two sports checks cover identical named-sport
forecasts and the new Other snapshot respectively. The archive
command checks the [previous continuous scores](other_steps.csv)
and prints paired changes by competition.

```sh
python -m research.league_blend.other_schedule --development --check --workers 6
python -m research.league_blend.other_schedule --check --workers 6
python -m research.league_blend.sports --version v49 --check --workers 5
python -m research.league_blend.sports --version v49 --generic --check --workers 5
python -m research.league_blend.other_schedule --archive --workers 5
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
