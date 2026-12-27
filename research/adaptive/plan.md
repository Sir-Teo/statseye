# Development check for an optional league predictor

Scope is scores from a scheduled head-to-head league. The existing scores-only
Live model and the candidate receive the same completed dates and season labels.
Use the history check's normal start, after at least 20 results including a win.
Withhold the entire date, even for double headers. Reset both models at the start
of each two-season file. No betting data, prospective feeds or NBA data.

Use openfootball top divisions already covered by the owned-file study, with its
parser and source hashes. Years below are season start years, in disjoint pairs.

- Develop on England and Germany 2018–19 through 2023–24.
- Check once after freezing the model on England and Germany 2010–11 through
  2017–18, France 2014–15 through 2023–24 and the Netherlands 2018–19 through
  2023–24. Report any source failures. Keep a partial season if it was shortened.
- Check known changes separately with 48 invented leagues, seeds 600 to 647.
  Use seeds 0 through 47 for development. Each has 16 teams and three seasons
  with four entrants after each season. Vary their strength across seeds. Half
  the leagues have abrupt midseason changes for four teams, half are stable.

Primary measure is mean half multiclass Brier across games. Also report mean
natural log loss with probabilities floored at 1e-9, and paired variation by
two-season file. Compare all games, 20–99 previous results, zero and 1–4 previous
appearances against a side with at least five, and both sides with at least five.
Counts use the whole file through the prior date. Check each returning team's
first five games of season two as a proxy for change. Check the first five after
a known shock in simulation and all games of stable simulations. Groups overlap.

This is a local engineering comparison on historical sources already used in the
project. It cannot establish reliability or authorize changes to any frozen study.
Keep the mode opt-in, report setbacks and leave existing forecasts as they are.

## Before checking the held-out files

Development showed opposite newcomer effects for the two kinds of league.
Use the promotion option for all four real top divisions. They all have
promotion and relegation. Also report the effect of leaving this option off.
Use ordinary entry for all simulations, where new teams replace random teams.
Report 2–19 prior results separately as exploratory, starting after a win.
The main comparison still starts at 20. Use a separate Live instance for the
short check, so starting before 20 cannot alter the main benchmark.
