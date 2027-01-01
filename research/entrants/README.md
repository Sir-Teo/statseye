# Estimating a team's first appearance

[Evaluation plan](plan.md) · [Model](../../src/statseye/entrants.py) · [Blend study](../league_blend/README.md)

Debut is an optional comparison for a team with no results in this history playing an opponent with at least five earlier games. A debut here means the first observed appearance. Promotion, expansion, relocation, a name change or a gap in the records can all produce one. A league with no earlier results has no evidence to identify which team is stronger.

## Recommendation

[Revising the soccer promotion prior](promotion.md) improved both losses
relative to the previous Debut and picked one more winner across the 217
additional games. Blend still picked three more winners. For soccer with
promotion enabled, the peer estimate now starts with five wins and seven
losses for a qualifying promotion. Other settings are unchanged.

In a [separate tennis trial](../league_blend/tour_debuts.md), reducing
Blend’s confidence in strong favorites helped Blend across the two
tours but raised both Debut losses over 156 first appearances with
continuous history. The proposed adjustment was rejected.

## Original evaluation

**Keep Debut experimental.** On the 217 eligible games in the additional archives, it reduced average half Brier error by 0.000501 and log loss from 1.013399 to 1.012801. It changed the favorite in 22 games and made four fewer correct top picks, falling from 106 to 102. The paired 95% interval for the error difference spans both gains and losses. Additional soccer accounted for 188 of the games and worsened on all three measures. Only three North American leagues contributed eligible debuts.

| Sample | Debuts | Quick | Adaptive | Blend | Debut | 95% interval for Debut minus Blend |
|---|---:|---:|---:|---:|---:|---:|
| Development, 213 seasons | 144 | 0.281750 | 0.290631 | 0.282075 | 0.278803 | −0.013550 to +0.005428 |
| Additional 220 seasons | 217 | 0.312486 | 0.316799 | 0.311489 | 0.310988 | −0.005757 to +0.004617 |
| Additional soccer | 188 | 0.318764 | 0.321044 | 0.316820 | 0.318180 | −0.003822 to +0.005955 |
| Additional North America | 29 | 0.271783 | 0.289278 | 0.276930 | 0.264365 | −0.017173 to +0.062984 |
| All 433 seasons | 361 | 0.300225 | 0.306360 | 0.299756 | 0.298150 | −0.006997 to +0.003120 |
| Separate simulation | 1,216 | 0.307626 | 0.295560 | 0.299263 | 0.298016 | −0.003397 to +0.000871 |

These are game-weighted half Brier errors. Soccer and North America partition the additional sample. In the 16 soccer divisions absent from development, average error barely moved, from 0.317982 to 0.317934 over 152 debuts. The original sample informed model selection, so the combined results include development gains. Across all 245,707 scored historical games, just 361 forecasts changed and 36 changed favorites. Overall error moved from 0.252574 to 0.252572. None of the histories had a qualifying debut before 20 prior league results. This comparison provides no evidence about earlier starts.

**What mattered.** The 217-game comparison scored 0.313189 when ignoring earlier entrants, 0.310718 when ignoring the opponent’s recent results, 0.307890 with even starting odds for promoted entrants and 0.314540 using the new estimate alone. Of these games, 46 had no earlier peer wins or losses. All component comparisons with the fixed model had paired intervals spanning zero. In particular, the assumption that promoted teams start weaker merits a separate test. The tested settings remain fixed.

**Simulated leagues.** Compared with Blend, Debut increased error by 0.002261 for weaker newcomers (398 games), reduced it by 0.000789 for average newcomers (414 games) and reduced it by 0.005172 for stronger newcomers (404 games). Adaptive had the lowest overall error in this exercise. The mix of entrants in an actual competition could lead to quite different results.

## How the original forecast worked

Blend still forecasts each game. For a qualifying matchup, Debut gives half of the weight on a decisive result to Blend and half to a venue-neutral estimate. The latter compares the win odds of earlier newcomers with the win odds of the experienced opponent. Draw probability stays exactly as in Blend. A second appearance or a debut against an opponent with fewer than five previous games gets the original Blend forecast.

- A comparable entrant joined after established teams had at least five appearances on average. Use earlier teams from the same league and the same promotion category. Count wins and losses in their first 12 appearances against opponents with five or more prior games. All appearances consume slots, including draws and games against less experienced teams.
- Start this record with six wins and six losses. When promotion is enabled and a late entrant joins near the start of a season, use four wins and eight losses instead. The opening lasts roughly two rounds, using only the number of teams already seen.
- Count wins and losses from the opponent’s last 30 appearances, with five prior wins and five prior losses. Both windows include all games played on the boundary date. Divide newcomer win odds by opponent win odds and convert to a probability. This second estimate omits venue, so it also reduces Blend’s home advantage on eligible games.

For a batch of fixtures, obtain the model's predictions at a single cutoff. Compute a summary only if a qualifying game occurs. Discard the batch after training on a new date.

```python
from statseye.entrants import DebutForecasts

debut = DebutForecasts(model)
for game in fixtures:
    parts = model.components(game)
    print(parts[2], debut(game, parts))
```

## Coverage and timing

The continuous historical comparison covers 246,598 results from 433 distinct league-seasons in 30 competitions. Of these, 245,707 games had at least 20 earlier results including a win. The 213-season study supported development. The additional 220 seasons were reserved for checking this rule. The project had already evaluated other models on all of these archives. These results are retrospective. No protected trial data or 2026–27 NBA rows were used.

- **Original** includes 153,418 results from the [Blend study](../league_blend/README.md).
- **Additional North America** covers 58,221 regular-season results in the NBA including BAA, ABA, NHL and NFL. It includes a partial NFL season through December 10, 2026. Histories restart across gaps, changes of source and study boundaries.
- **Additional soccer** covers 34,959 results in 98 European division-seasons. For the 22 seasons shared with the original study, earlier dates may supply training results to later games within the same source, but shared seasons never enter the additional scores. Six division names are matched to earlier codes and season starting years. The English Championship uses the source code E1. The separate subset of 16 competitions covers divisions absent from the original study.
- **Simulation** uses seeds 2400 through 2591 from the [earlier generator](../adaptive/simulation.py). Each synthetic competition has three 120-game seasons. The model never sees labels for entrant ability or shocks to team strength.

All fixtures on one date share a cutoff. The model learns from a date only after forecasting that date. Results, season, venue, team identities, promotion settings and sport provide all the inputs. We enable promotion for soccer and handball and use automatic draws. The primary score is half the sum of squared errors for home, draw and away probabilities. Lower half Brier and lower natural log loss are better. Log loss floors the probability of the actual result at 1e-9. Tied favorites share credit for a correct top pick.

Intervals use 20,000 paired draws of whole competitions, grouping all seasons of the same competition together. Simulation intervals resample seeds. Each draw weights games equally. The 95% ranges describe sensitivity to which competitions are included. Several subgroups are small, and they overlap. Neither these intervals nor the simulations establish future performance.

## Reproduce

From a checkout with the locked development environment and compiled filters, supply the local files from these registries.

1. Use the [league archive and license notices](../owned/plan.md) for `.data/own-count`. Point `NBA` to the folder of project-pinned [schedule and team logs](https://basketball-data.billmill.org/) ending 2022 through 2026. Point `NFL` to the [nflverse](https://github.com/nflverse/nflverse-data) schedule matching the `nfl.csv` entry in [trials.sha256](../trials.sha256).
2. Under `SOCCER`, place the 35 [Football-Data](https://www.football-data.co.uk/downloadm.php) files listed in [soccer.sha256](../soccer.sha256) below `universal/soccer/`, and the five workbooks listed in [football.json](../trust/football.json) at `trust/football/2022.xlsx` through `trust/football/2026.xlsx`. Five divisions appear in both formats. Read the CSVs for those divisions.

```sh
export PYTHONPATH=.:src OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m statseye._fast
.venv/bin/python -m research.entrants.replay \
  --nba "$NBA" --nfl "$NFL" --soccer "$SOCCER" \
  --out .data/entrants/private.jsonl
.venv/bin/python -m research.entrants.report \
  .data/entrants/private.jsonl .data/entrants/results
```

Keep the per-game records local. The report checks the three prior models on all scored games and separately on debuts against [reference means](controls.csv) to within 1e-10. It writes aggregate CSV files for season coverage, overall history, debuts, league breakdowns and paired intervals. In the results, `no_peers` retains the prior but ignores other entrants’ results, `no_opponent` ignores the opponent’s recent record, `even_prior` starts at even odds for promoted teams, and `alone` uses the venue-neutral win estimate alone. Each variant retains Blend’s draw probability.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The source terms in the [registry](../owned/plan.md#licences) also apply to the remaining inputs. This replay reads local archives and distributes no source data.
