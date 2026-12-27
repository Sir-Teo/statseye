# Scoring forecasts saved before play

This is a small, local check of how the product records future league fixtures. It runs separately from all historical studies and private trials. It does not use any live NBA data, market quotes, accounts or external messages.

## Plan for the first batch

Use the two locally cached [nflverse schedules](https://github.com/nflverse/nflverse-data) that agreed through 26 December 2026 during historical testing. Check the 2026 regular-season games by identity, date, opponents, neutral status and score. Require a match across both sources. Use completed results through 26 December only. Forecast all remaining 2026 regular-season games dated after 27 December 2026 on the shared schedule. Use the original NFL abbreviations. Keep the NFL season label across the calendar year. Mark the competition NFL and choose American football, automatic draws and no promotion.

One fixed batch will include Quick, Adaptive, Blend and the experimental debut model. All four use the same 230 finished games. There should be no debuts in this batch. This makes it useful for checking the forward workflow and the three original methods. It cannot evaluate the debut adjustment. Record the time on the issuing computer in UTC. Keep the original file and checksum before play. A local digest detects changes to a file but provides no independent evidence of the time it was saved.

## Once results arrive

Use a separate results CSV. Preserve fixture date, competition and both names in the original order. A game rescheduled to a different day remains unmatched in the primary report. Keep all postponements, unresolved games and conflicts visible. Record any schedule differences alongside the results. Do not overwrite or regenerate predictions. If multiple rounds contain the same fixture, take the earliest issued forecast. Count each match once. Keep practice and prospective runs separate.

The primary comparison is half Brier averaged over the same scored fixtures. Report Blend minus Quick and Adaptive, log loss with a 1e-9 scoring floor, fractional top-pick accuracy, the number scored and the number outstanding. Report progress before all games are final as interim. This is a small convenience sample. Keep the settings fixed and all outcomes visible. A favorable batch does not establish a general advantage.

For other competitions the debut comparison uses exactly zero earlier appearances against five or more, based on history at issue. Report all such games as well as the subset where the debut adjustment changed a probability. The analysis of actual future newcomers requires qualifying fixtures from a league with new competitors.

[Instructions for the app and CLI](../../docs/gui.md#track-forecasts) · [Historical Blend study](../league_blend/README.md)

## Reproducing the inputs

Run `python research/rounds/schedule.py ARCHIVE OUT` with the two archived nflverse CSVs in ARCHIVE and a fresh output directory. The script verifies both source hashes, filters the 2026 regular season, compares both records for every game and drops the nine games on the date of issue. It writes only the eight columns required for the study. Grade the original round with `statseye score-rounds results.csv nfl-round.json --json` once results are available. Rebuilding an input file later does not establish the original prediction time.

Schedule data from [nflverse](https://github.com/nflverse/nflverse-data), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Dates refer to the archived schedule, which can change.
