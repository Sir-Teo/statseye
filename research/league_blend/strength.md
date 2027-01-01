# Team strength in handball and breaks in Australian football

## Evaluation plan

Use the [eight-sport comparison](sports.py) and the v5 forecasts as the
control. Fix the following two adjustments before scoring the evaluation
seasons. Each changes decisive odds after the original calibration and draw
calculations. Keep the same history, venue, draw rules and promotion settings
for both versions. Use only completed earlier dates. Withhold all of today's
results until the next date. Score from two earlier results including a win.

- Handball, Bundesliga. Develop on seasons starting in 2010–12 and evaluate
  2013–15. The probability gap between favourites and underdogs looked too
  small early in the development histories. Add 20% of the opponent-adjusted
  margin rating in log odds, clipped to ±0.35, then halve that adjustment
  every 500 earlier league results. Skip games without a margin estimate.
- Australian football, AFL. Develop on 2008–17 and evaluate 2018–24. Teams
  returning from a long break underperformed compared with their forecasts
  in 115 development games. If one team last played 12–18 days ago and its
  opponent 5–9 days ago, add 0.25 to the latter's log odds. Require both
  previous dates to fall within the season. A gap need not be a scheduled bye.

Compare game-weighted half Brier, natural log loss and fractional top picks
with season restarts and continuous history. Require both losses to fall
under each history, separately by sport. Review pick losses and report them
even when both losses fall. Report year and affected-game breakdowns. Keep
failed trials in research only. Do not reselect parameters on evaluation
games. These archives have appeared in other studies and have some missing
or struck-off results. Keep them as in the existing benchmark.

I explored stronger or weaker mixtures, calibration slopes, venue effects,
recent performance at different lags and schedule windows across several
sports on development seasons. The baseball lag checks showed no clear
repeated pattern, so there is no baseball trial. The two selected
adjustments reduced both development losses in each history. Model
selection can exaggerate these gains.

## Results

**Neither change passed.** The handball trial worsened continuous predictions.
The AFL trial reduced half Brier but increased log loss and cost picks in both
histories. Both adjustments stay out of the product.

| Sport and history | Games | Changed | Half Brier, v5 → trial | Log loss, v5 → trial | Δ picks |
|---|---:|---:|---:|---:|---:|
| Handball, restart | 904 | 904 | 0.220545 → 0.220241 | 0.770743 → 0.768021 | −3 |
| Handball, continuous | 920 | 914 | 0.209718 → 0.209780 | 0.731845 → 0.731965 | 0 |
| AFL, restart | 1,345 | 74 | 0.216761 → 0.216701 | 0.657018 → 0.657189 | −1 |
| AFL, continuous | 1,359 | 74 | 0.211550 → 0.211528 | 0.643699 → 0.643793 | −2 |

The handball trial reduced half Brier in two of three evaluation seasons with
restarts and one of three with continuous history. The AFL trial reduced
half Brier and log loss in five of seven seasons in each history. The
12 affected games in 2019 accounted for much of the log loss increase.
The samples are too small for reliable estimates of the effect of long breaks.

Use the [same local files](sports.md#reproduce) as the eight-sport comparison.
The replay reports the two histories separately, followed by changes per season.
The final adjustment does not affect any subsequent learning, so one fit per
history supplies both sets of odds.

```sh
python -m research.league_blend.strength --development
python -m research.league_blend.strength
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
