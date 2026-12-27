# Adaptive league forecasts

**Keep this experimental and opt-in.** The largest observed benefit was with
short histories. Improvement across all historical matches was small. Debuts
were worse in historical football, and the evidence for faster recovery after
a sudden strength change is mixed.

[How to use it](../../docs/gui.md#adaptive-league) · [Plan](plan.md) ·
[Model](../../src/statseye/adaptive.py) · [Example](../../examples/adaptive.csv)

## What was checked

Each two-season file starts both models from scratch. Before each date, predict
every game from earlier dates, then learn that date's results. Count a match
once per applicable group. Compare with StatsEye's scores-only Quick replay
(`adapt.Live`). This comparison says nothing about the separate fixture model
using line-ups, odds or extra statistics.

The primary measure is half the sum of squared errors for the probabilities
of a home win, draw and away win. Log loss is the negative natural logarithm
of the probability assigned to the outcome, floored at 1e-9 before taking the
log. Lower is better for both. Changes are adaptive minus original. The paired
standard error (SE) groups differences by two-season file or simulation seed.
It is descriptive, especially where several files come from one league.

The [plan](plan.md) and split were committed locally at `3aef80b`.
Development used the English and German top divisions from 2018–19 through
2023–24 and simulation seeds 0–47. A first version that started all newcomers
level lost 0.000622 half Brier per game on the 3,979 development matches.
A separate promotion setting, narrower range of team spreads and more carry
between seasons improved the development difference to −0.000445. Development
comparisons informed the model and do not count as validation.

Local commit `6750b64` fixed the model, options and comparison scripts before
the validation runs. Later export and interface changes leave these estimates
unchanged. The historical files were held back from this development cycle.
Previous StatsEye work has used these sources. This is a retrospective check,
with no independently timestamped preregistration or live test.

## Football validation

Sixteen non-overlapping pairs of seasons from four top divisions, England
and Germany 2010–11 through 2017–18, France 2014–15 through 2023–24 and the
Netherlands 2018–19 through 2023–24. All 32 files matched the
[existing source hashes](../owned/sources.sha256). Each league has promotion
and relegation, so the promotion option was used throughout. There were 12
pairs with lower half Brier and four with higher half Brier.

| Prior results or appearances | Matches | Original half Brier | Adaptive | Change ± SE | Original log loss | Adaptive |
|---|---:|---:|---:|---:|---:|---:|
| All from 20 | 10,529 | 0.298093 | 0.297709 | −0.000384 ± 0.000205 | 0.999461 | 0.998153 |
| 20–99 league results | 1,279 | 0.312870 | 0.310916 | −0.001954 ± 0.001206 | 1.044520 | 1.037931 |
| Debut vs 5+ | 39 | 0.272922 | 0.278381 | +0.005459 ± 0.005668 | 0.923372 | 0.938036 |
| 1–4 vs 5+ | 152 | 0.326637 | 0.323956 | −0.002681 ± 0.004736 | 1.087644 | 1.078163 |
| Both 5+ | 9,912 | 0.296362 | 0.295952 | −0.000410 ± 0.000184 | 0.994191 | 0.993006 |
| First five for a returning side in season two | 760 | 0.302880 | 0.301842 | −0.001039 ± 0.001081 | 1.012954 | 1.009415 |
| 2–19 league results, separate exploratory check | 252 | 0.328250 | 0.321355 | −0.006895 ± 0.003055 | 1.445315 | 1.419562 |

With promotion switched off, overall half Brier was 0.297956 and log loss
0.998869. The debut group scored 0.303929 and 1.015725. The promotion option
helped on those games but still trailed Quick replay. At 1–4 prior appearances
ordinary entry did slightly better than promotion, at 0.322114 and 1.071649.
The group sizes and errors do not support a general claim about new teams.
Changes across seasons are only a proxy for changes in ability.

## Simulated validation

Seeds 600–647 generate 48 leagues with three seasons each. Newcomers can be
weaker, similar or stronger. They replace random teams, so promotion is off.
Half the leagues are stable. In the other half four teams suddenly gain or
lose one match-noise standard deviation of strength in season two. These are
invented data using rounded Gaussian margins, a setting favorable to a Gaussian
model. The synthetic results cannot establish an effect in another sport.

| Prior results or appearances | Matches | Original half Brier | Adaptive | Change ± SE | Original log loss | Adaptive |
|---|---:|---:|---:|---:|---:|---:|
| All from 20 | 16,128 | 0.280079 | 0.278717 | −0.001362 ± 0.000264 | 0.950597 | 0.944953 |
| 20–99 league results | 3,840 | 0.295156 | 0.291880 | −0.003276 ± 0.000655 | 1.001452 | 0.987078 |
| Debut vs 5+ | 314 | 0.311814 | 0.297772 | −0.014043 ± 0.005183 | 1.043416 | 0.997972 |
| 1–4 vs 5+ | 1,242 | 0.282376 | 0.279902 | −0.002475 ± 0.001728 | 0.954842 | 0.947263 |
| Both 5+ | 13,622 | 0.277326 | 0.276546 | −0.000780 ± 0.000289 | 0.941358 | 0.937583 |
| First five after a jump | 431 | 0.285032 | 0.284388 | −0.000644 ± 0.001873 | 0.967967 | 0.968194 |
| Stable leagues | 8,064 | 0.283524 | 0.282447 | −0.001077 ± 0.000330 | 0.959122 | 0.954747 |
| 2–19 league results, separate exploratory check | 768 | 0.319972 | 0.313573 | −0.006399 ± 0.002032 | 1.225214 | 1.199199 |

Both models assign a draw probability of zero until a draw has occurred.
This can produce large log losses early on. The 2–19 checks start with two
results including a win. They use their own model instances so they cannot
alter the main comparison.

## Model choices

Six diagonal Gaussian filters combine three initial spreads of ability with
two speeds of change. They estimate home advantage and residual noise from
scores. Each side's uncertainty grows between appearances. A season change
or prolonged absence also pulls its strength toward average. Weights use the
relative predictive densities of earlier margins, with capped standardized
residuals and a half-life of 150 games. Large errors have bounded influence
once the score scale is known. The final forecast averages probabilities.

After five appearances per known team on average, new teams share an effect
learned from late entrants. With promotion enabled, previously unseen sides
joining in roughly the first two rounds of a new season start one initial
team spread below average, with uncertainty split between the team and the
shared effect. This is a modeling assumption. Returning teams retain part of
their own estimate. Appearances alone do not confer a strength bonus.

## Reproduce

From a checkout with the fit dependencies, use public-domain
[openfootball results](https://github.com/openfootball/football.json) through
the [existing parser](../owned/data.py). The fetch step verifies hashes,
caches the individual files under `.data/own-count` and stops if one differs.
Omit `--fetch` to work offline once cached. No NBA data or live feeds are used.

```sh
python -m research.adaptive.historical --fetch
python -m research.adaptive.simulation
python -m research.adaptive.early
python -m research.adaptive.historical --validation --fetch
python -m research.adaptive.historical --validation --ordinary
python -m research.adaptive.simulation --start 600
python -m research.adaptive.early --validation
```
