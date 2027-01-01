# Handball favorites with one to four earlier appearances

## Decision rule

Use the [handball benchmark](handball.md) against v19. Develop on the
Bundesliga seasons starting in 2010–12 and score 2013–15 with promotion
enabled. Start with two completed results including a win, use only
earlier dates and learn each complete date together. Restart each season
for one comparison and continue from 2010 for the other. Require lower
game-weighted half Brier and natural log loss in both comparisons, with
no change to any top pick. Keep Quick, Adaptive, draw probabilities,
debuts and rating updates unchanged. Report each season and the affected
games separately. These games overlap earlier studies. Do not tune on
the evaluation seasons.

## Calculation and development

Let n be the smaller number of earlier appearances by the two teams in
the current history. Let z be the existing log odds of the home side
winning conditional on a decisive result. Only for n from one through
four, add 0.20 × (1 − n/5) × z to z, capped at ±0.35. Redistribute the
existing decisive probability using the new odds. A team with no record
has a separate [debut comparison](../entrants/README.md). Continuous
histories count earlier seasons.

In development games where n was one to four, the favorite won 82 of
105 decisive games with restarts (78.1%) against a mean forecast of
65.8%. With continuous history it won 48 of 56 (85.7%) against 73.2%.
We compared changes to venue, margin, confidence, the weights of the
input models and several appearance cutoffs. Increasing confidence
hurt debut predictions in both histories. Gains for established sides
varied by season. Selection on the development games makes the apparent
gains optimistic.

Development half Brier fell from 0.204853 to 0.204481 across 902 games
with restarts and from 0.197534 to 0.197271 across 913 games with
continuous history.

## Evaluation

**Keep v19.** Increasing confidence raised half Brier in both histories.
It changed the probabilities in 114 games with restarts and only 23 with
continuous history. Every top pick stayed the same.

| History | Games | Affected | v19 half Brier | Trial half Brier | v19 log loss | Trial log loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Restart | 904 | 114 | 0.220545150 | 0.220545365 | 0.770743427 | 0.770711796 |
| Continuous | 920 | 23 | 0.209717656 | 0.209774625 | 0.731844768 | 0.731995003 |

With restarts, both losses fell in 2013 and 2015. The increase in 2014
just outweighed those gains on half Brier. With continuous history,
half Brier rose in all three seasons. Log loss improved in 2013 and
2014, but the seven affected games in 2015 erased those gains.

The middle 95% of 20,000 paired season resamples put the half Brier
change between −0.000339 and +0.000283 with restarts and between
+0.00003580 and +0.00010387 with continuous history. With only three
seasons these intervals describe sensitivity to the mix of seasons.

## Reproduce

Use the [local setup](sports.md#reproduce) to run the [replay](handball_confidence.py)
and verify the [scores by season and for affected games](handball_confidence.csv).

```sh
python -m research.league_blend.handball_confidence --development
python -m research.league_blend.handball_confidence --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
