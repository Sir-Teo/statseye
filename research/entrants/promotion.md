# How much to discount a promoted team on its first appearance

## Decision rule

Repeat the [original Debut comparison](plan.md) on the same 433 historical
league-seasons. Compare the current Debut and its proposed revision using
the same [v6 Blend](../league_blend/opponents.md) inputs. Begin scoring with
20 previous results including a win. Use only earlier completed dates,
keeping every game on the same date behind the same cutoff. Include debuts
against opponents with at least five prior appearances. Promotion is enabled
in soccer and handball. Preserve the original sample split, its exclusions
for overlapping soccer seasons and its archived data checks.

For soccer only, start the additional odds estimate for promoted teams
with five wins and seven losses instead of four and eight. Blend already
uses a below-average prior at a promotion boundary. A new name in a division
can also be a team coming down from a stronger division. Retain a modest
discount, leaving it to observed peers and the opponent's record to set
the rest. Make no change to the promotion classification, peer cohorts,
30-game opponent record, draw probabilities, blend weight, other sports or
other matches.

Development compared starting records, venue effects, choices of cohort
and opponent weights and alternative mixtures on the original promotion
leagues and simulation seeds 0–47. Five and seven reduced both losses
without reducing picks across the original 111 eligible soccer debuts.
Six and six reduced the losses more but lost one pick. Handball has only
12 development examples and no additional sample. Its development losses
rose with either change. Keep it unchanged.

For the fixed rule require lower game-weighted half Brier and natural log
loss against the previous Debut in the combined 220 additional seasons,
in their soccer subset and across the original 213 seasons. Require no
loss of fractional top picks in either historical block. Also report
comparisons with Blend, Quick and Adaptive, the 16 soccer divisions
absent from development, the 29 North American debuts, and paired 95%
intervals resampling whole competitions 20,000 times.

Stress-test on 192 new seeds 3600–3791 from the same generator with soccer
and promotion enabled to exercise the change. Show weaker, average and
stronger groups and resample whole seeds. These simulated results test
assumptions. The original synthetic comparison, with promotion disabled,
cannot exercise a change to the promoted prior. Keep the original study
reproducible separately.

The published even-prior comparison on the additional archives motivated
this trial. The archives have also been used in other studies. All results
are retrospective and cannot establish prospective performance. Do not
retune after scoring the additional sample.

## Results

**The revised Debut passed the comparison with its predecessor.** Across the
217 additional first appearances it reduced half Brier by 0.001789 and log
loss by 0.004041, with one more correct pick. It still picked three fewer
winners than Blend and four fewer than Quick. Keep it experimental. The
change affects Debut only, so the four-model comparison still has the same
Quick, Adaptive and Blend forecasts.

| Historical sample | Games | Quick half Brier | Adaptive | Blend | Debut, previous → revised | Debut log loss, previous → revised | Debut picks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original | 144 | 0.281750 | 0.290631 | 0.281627 | 0.278377 → 0.276732 | 0.927033 → 0.922719 | 79 → 79 |
| **Additional** | **217** | **0.312486** | **0.316799** | **0.311291** | **0.310794 → 0.309005** | **1.012388 → 1.008347** | **102 → 103** |
| Additional soccer | 188 | 0.318764 | 0.321044 | 0.316592 | 0.317956 → 0.315891 | 1.052841 → 1.048177 | 88 → 89 |
| Of which 16 new divisions | 152 | 0.318781 | 0.322328 | 0.317604 | 0.317561 → 0.315781 | 1.051825 → 1.048275 | 71 → 72 |
| Additional North America | 29 | 0.271783 | 0.289278 | 0.276930 | 0.264365 → 0.264365 | 0.750139 → 0.750139 | 14 → 14 |
| Combined | 361 | 0.300225 | 0.306360 | 0.299458 | 0.297863 → 0.296132 | 0.978341 → 0.974190 | 181 → 182 |

The soccer and North American samples partition the additional games. In
additional soccer, Blend's log loss was lower at 1.045005 and it picked
two more winners than revised Debut. The revised estimate reduced half
Brier against its predecessor in 14 of the 22 additional divisions, including
10 of the 16 divisions absent from the development archive. Across all
historical games, 299 debuts received a different probability. The scores
here use the latest Blend in both Debut variants. The [earlier comparison](README.md)
used its original release and therefore has different baselines.

The paired 95% interval for change in half Brier on the additional games was
−0.003946 to +0.000386 against previous Debut and −0.007561 to +0.002906
against Blend. Against previous Debut, the intervals for log loss (−0.010524
to +0.002490) and pick accuracy (−1.10 to +1.99 percentage points) also
included zero. These intervals describe sensitivity to the leagues included.
They do not account for selecting the model or the reuse of historical data.

### Simulated leagues

| Newcomer strength | Debuts | Previous → revised half Brier | Previous → revised log loss | Δ picks |
|---|---:|---:|---:|---:|
| Weaker | 404 | 0.288277 → 0.289086 | 0.971884 → 0.974908 | +5 |
| Average | 406 | 0.325156 → 0.321457 | 1.077717 → 1.066255 | +10 |
| Stronger | 422 | 0.326307 → 0.318004 | 1.075507 → 1.051965 | +6 |
| **All** | **1,232** | **0.313457 → 0.309659** | **1.042255 → 1.031406** | **+21** |

The effect depends on how newcomers compare with established teams.
**When newcomers really were weaker, both losses rose.** In the balanced
mix of simulated leagues the interval for the change in half Brier was
−0.004880 to −0.002731. The generator's mix is an assumption. Only earlier
match results reach the model.

## Check with Soccer v14

With [v14 draw estimates](../league_blend/balance.md) the same promotion
decision passed again. On the 217 extension games, half Brier fell from
0.3108881 to 0.3090885 and log loss from 1.0128920 to 1.0088507 against
the earlier promotion prior. Debut gained one correct pick against that
prior and lost three against Blend. On the 188 soccer extension games
alone, Debut had lower half Brier than Blend but higher log loss.

The [v15 check](../league_blend/draw_edge.md) also passed. On the same
217 games, the promotion change lowered half Brier from 0.3108803 to
0.3090837 and log loss from 1.0128739 to 1.0088327. Pick totals matched
the v14 comparison.

## Reproduce

Use the [original local archive setup](README.md#reproduce), with the NBA
folder under `.data/nba`, the NFL schedule at `.data/nfl.csv` and soccer
sources under `.data`. The original replay and report reproduce the
published scores separately. Run the [promotion replay](promotion.py) with

```sh
python -m research.entrants.promotion --version v13 --check --workers 4
python -m research.entrants.promotion --version v14 --check --workers 4
python -m research.entrants.promotion --version v15 --check --workers 4
```

It verifies history and seed coverage, eligibility, normalization, retained
draw probabilities and the [original Quick and Adaptive means](controls.csv)
within 1e-10. It prints aggregates only and checks the decision rule above.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The
information used here was obtained free of charge from and is copyrighted
by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
The [registry](../owned/plan.md#licences) lists the other sources and terms.
