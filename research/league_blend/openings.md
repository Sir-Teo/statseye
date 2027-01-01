# Predictions when both teams have short records

**Keep the additional margin weight only in the American football setting
of experimental Blend.** It lowered both probability losses in the NFL
with restarts and two-season histories. It lost three correct picks with
restarts and one with two-season histories. The continuous NFL evaluation
had no eligible short records. Neither baseball nor hockey passed.

## Decision rule

Use the existing [v8](confidence.md) Blend as the control. Test the following
rules independently for each sport, with no retuning on evaluation seasons.
All three apply when both teams have fewer than 20 earlier appearances in
the file and the existing margin estimate is available. This excludes an
unseen entrant against an established team. Use the larger appearance count
n and fade linearly to zero as n reaches 20. Never start the clock again at
a season boundary in a continuous file.

* Baseball moves decisive home win log odds toward the existing venue prior
  (0.16 for a home game, zero on neutral ground) with weight 0.70 × (1 − n/20).
* American football and ice hockey move decisive log odds toward the
  existing opponent-adjusted margin estimate with weight 0.60 × (1 − n/20).
  Apply the usual hockey rest adjustment afterwards. College football is a
  separate setting and stays unchanged.

Use only scores available on earlier dates. Check both probability losses
on the [standard eight-sport splits](sports.py) with season restarts and
continuous histories, plus the [two-season comparison](plan.md) on the
evaluation seasons, starting new blocks every two seasons and scoring
after at least 20 earlier league results including a win. The main
continuous histories include the preceding development seasons and may
have no eligible short records. Check that inactive forecasts agree exactly.

| Sport | Development | Main evaluation | Additional seasons |
|---|---|---|---|
| Baseball | MLB 2004–13 and 2020–22 | 2023–25 | 2014–19 |
| American football | NFL 1999–2014 | 2015–25 | None |
| Ice hockey | NHL 1980–91 | 1992–98 | 1970–79, 1999–2003 and 2005–15 |

Use the same main continuous starts as in the eight-sport check. The
additional baseball history starts in 2004 and the additional hockey
histories start at each block's first season. Keep blocks separate when
fitting and pool the additional hockey results by game when scoring.
NHL years denote season starts. Require lower half Brier and log loss
with restarts and two-season blocks in each evaluation sample. Require
no increase in either loss with continuous history. Review tied-credit
top picks, results by season and the two short league history groups.
Decide separately for each sport. Keep changes failing a check out of
the application. These historical games have appeared in prior studies.

Development used the opening results of each season, with checks by team
appearance count. We tried pulling decisive odds toward even chances, the
venue prior or the existing margin estimate, strengthening rating
differences, and several lengths of fade. Early baseball results looked
too influential. The margin estimate was more useful in the NFL and
NHL. The same venue adjustment gave conflicting results across basketball
periods. Neither it nor a common shift across all sports is warranted.

## NFL evaluation

| History | Games | Changed | Half Brier, v8 → v9 | Log loss, v8 → v9 | Correct picks, v8 → v9 |
|---|---:|---:|---:|---:|---:|
| Restart | 2,763 | 2,763 | 0.228489 → 0.228411 | 0.663760 → 0.663486 | 61.67% → 61.56% |
| Two seasons | 2,712 | 1,686 | 0.227078 → 0.227009 | 0.663733 → 0.663531 | 62.76% → 62.72% |
| Continuous | 2,895 | 0 | 0.224834 → 0.224834 | 0.658725 → 0.658725 | 63.87% → 63.87% |

The distinction between team history and league history matters here.
Even near the end of an NFL regular season each team has played fewer
than 20 games. A restart affects the entire season. The aggregate
improvement came from games after the league recorded 100 results.

| Restart sample | Games | Half Brier, v8 → v9 | Log loss, v8 → v9 | Change in correct picks |
|---|---:|---:|---:|---:|
| 2–19 prior results | 205 | 0.247380 → 0.247443 | 0.706476 → 0.706693 | +1 |
| 20–99 | 822 | 0.242224 → 0.242713 | 0.700366 → 0.701295 | +1 |
| 100+ | 1,736 | 0.219756 → 0.219392 | 0.641384 → 0.640481 | −5 |
| Both teams below five games | 730 | 0.250604 → 0.250989 | 0.717438 → 0.718296 | +3 |

The first three rows partition the sample. The last overlaps them.
Half Brier improved in six of eleven seasons and log loss in seven.
Resampling whole seasons 20,000 times gives paired 95% intervals for
v9 minus v8 of −0.000276 to +0.000117 for half Brier, −0.000676 to
+0.000136 for log loss and −0.448 to +0.214 percentage points for
correct picks. All include zero. Neither the magnitude nor the
direction of future gains is established.

As a separate diagnostic, the [433-season archive](archive.md) starts
a new NFL history for partial 2026 through December 10. In 192 games
half Brier rose from 0.232839 to 0.233038 and log loss from 0.686009
to 0.686227, with two fewer correct picks. Starting at 20 prior results
also lost ground on both scores and two picks in 163 games. These
games were outside the original decision sample. The better overall
pick count with restarts in the full archive comes from 15 additional
correct picks on the 3,857 development games.

Across the [eight sports](v9.csv), restart half Brier fell from 0.2496688
to 0.2496624, log loss from 0.7613476 to 0.7613250 and accuracy from
58.335% to 58.326% (three fewer picks in 33,720 games).
All 34,043 continuous forecasts were unchanged. College football has
its own [separate study](football.md).

## Rejected candidates

Changes below are trial minus v8, multiplied by a million for the two
losses. Positive values mean higher error. Picks show the change in
correct outcomes, with credit shared across tied favorites. Each row
weights all games equally, including the ones with unchanged forecasts.
The different histories reuse games.

| Sample | History | Games | Changed | Δ half Brier × 10⁶ | Δ log loss × 10⁶ | Δ picks |
|---|---|---:|---:|---:|---:|---:|
| MLB main | Restart | 7,270 | 860 | +46.7 | +95.3 | −3 |
| MLB main | Two seasons | 7,244 | 544 | +25.5 | +54.3 | +7 |
| MLB main | Continuous | 7,289 | 0 | 0 | 0 | 0 |
| NHL main | Restart | 6,982 | 1,695 | +3.5 | −12.1 | −1 |
| NHL main | Two seasons | 6,934 | 894 | −8.1 | −26.6 | +5 |
| NHL main | Continuous | 7,029 | 1 | −0.1 | −0.2 | 0 |
| MLB extra | Restart | 14,539 | 1,702 | −5.6 | −13.5 | +2 |
| MLB extra | Two seasons | 14,504 | 792 | +13.0 | +25.6 | +7 |
| MLB extra | Continuous | 14,577 | 0 | 0 | 0 | 0 |
| NHL extra | Restart | 25,700 | 6,138 | +31.4 | +80.4 | +10 |
| NHL extra | Two seasons | 25,507 | 3,079 | +17.0 | +42.1 | +7 |
| NHL extra | Continuous | 25,806 | 679 | −13.3 | −28.5 | +3 |

The venue adjustment improved baseball restart half Brier in all 13
development seasons but only one of the three main evaluation seasons.
The hockey adjustment improved restart half Brier in three of seven
main seasons. In the additional seasons it gained ten correct picks
with restarts while worsening both probability scores.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce) and the
[additional historical seasons](archive.md#reproduce-the-comparison).
From the repository root, run the following with compiled filters.

```sh
python -m research.league_blend.openings --development --check --workers 4
python -m research.league_blend.openings --check --workers 4
python -m research.league_blend.sports --version v8 --check --workers 4
python -m research.league_blend.sports --version v9 --by-league --check --workers 4
python -m research.league_blend.archive --version v9 --check --workers 4
```

The [replay](openings.py) fits both versions independently, checks the
American football implementation against a separate calculation from
the v8 probabilities and verifies that the rejected changes stay out
of the application. It checks Quick, Adaptive, draw probabilities and
games outside the rule. Each date is scored before any results on that
date enter either model. All results are retrospective.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
