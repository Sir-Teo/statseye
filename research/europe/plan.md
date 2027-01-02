# Plan: European cups told with the clubs' own leagues

Written on 2 January 2027, after the seasons of the develop half were scored and before those of the test
half were.

The site forecasts the Champions League and the Europa League from the games of that cup alone. Most clubs
play four to ten of these in a season and some forty in their league. The model can already learn from other
competitions, through the columns `competition`, `home_league` and `away_league`. Nothing in it is changed.

- **Games.** All cup games of openfootball that can be read: the seasons beginning in 2015, 2017, 2019, 2021,
  2023 and 2025. The even years from 2016 to 2024 were to develop on. History is the season itself and the two
  before, which for an odd year holds even ones. No setting was chosen on either.
- **Ways.** `own`, that cup alone, as the site has it. `home`, all three cups with each club's country and up
  to twelve leagues. `all` and `land` are between the two, to see where a gain comes from.
- **Primary measure.** Mean half Brier of `home` less `own`, with a 95% interval from drawing match weeks
  again 10,000 times. Games count that every way could tell.
- **Rule.** The site learns from the leagues too if the whole interval is below zero and mean log loss is
  lower. The same is asked of the Champions League alone, in the mean only.
- **Once.** The test half is scored once and its output is kept, whatever it says.

Club names were matched by hand and by rule before the test half was scored, with no look at results.
The leagues differ from year to year, as the source does: five until 2017, and up to twelve since.
