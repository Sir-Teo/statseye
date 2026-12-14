# W284–286 · First rotation change without knowing who leaves

Follow-up after W279 conditional results. T−15 forecast for each team
with at least one candidate. Use the first within-quarter regulation
change and include simultaneous moves. A batch contributes equal target
mass to each departing and arriving player and the outer product for
pair scoring. The pairing cannot be identified from batch timing.
Keep an outside category on each side, including outside to outside.
No active identities, on-court lineup or departure from this game may
enter the model. Exclude invalid rotations only from labels and history.

* Train season by season starting with the season ending 2024, the first
  with W218 projected starting probabilities. In each target season
  score all valid team games with 12-hour assumed releases. Histories
  can update as games are released, using W279 decay and truncation.
  Add a 48-hour extra delay to new history features as a sensitivity.
* Compare a role-only conditional logit with same-team historical
  first-change frequency added. Estimate the outgoing and incoming
  choices separately, multiply, remove named self-pairs and normalize.
  Add directed all-game and opening pair histories using two log-count
  features in a further conditional logit with those scores as offsets.
  Ridge 10 throughout. Freeze fits before that season.
* Compare joint log loss against history and role and report each
  marginal, top pick membership in the observed group, outside rate,
  and joint log loss on unambiguous changes only. Require simultaneous
  paired 95% game and week upper bounds below zero against both controls
  in each season for joint replication. Assess marginals separately.
  Perturb future samples and test the against-clock input boundary.
  This is a pregame evaluation of the first move, not a trading strategy.
