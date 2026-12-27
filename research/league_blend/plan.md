# Evaluation plan for the league blend

Keep Quick replay and Adaptive unchanged as controls. Introduce an optional score-only
forecast for one competition. It should combine the two forecasts using earlier errors,
calibrate decisive wins by sport and league, estimate an initial draw chance, learn
from comparable new sides, and respond to sustained changes in recent margins.
Use the competition's explicit sport and promotion settings. Derive no rule from the
presence or absence of draws later in the file. Fit only on dates that have ended.

## Evidence

The earlier comparison of 213 seasons informed this design, in particular the
overconfidence in hockey and baseball. All of these historical results are
retrospective. They cannot provide an untouched test. Keep the 2026–27 NBA and E1
records out. The comparisons below apply to scheduled match outcomes only.

- Use every season of the earlier comparison, including the five more recent
  historical NBA seasons. Fit each method from the same earlier calendar dates.
  The primary comparison uses continuous histories from 20 results including a win,
  with resets at gaps and source changes. Also report the earlier two-season blocks,
  and independent restarts each season at 2–19 and 20–99 earlier results.
  Verify initial controls and counts against the prior run.
- Report half Brier as the primary measure, natural log loss with a 1e-9 scoring floor
  and accuracy sharing ties among top choices. Weight games equally. Resample whole
  leagues together to show uncertainty in paired differences. These intervals describe
  the available leagues. Count zero probabilities on realized draws.
- Separate debuts and 1–4 appearances against a side with five or more prior matches.
  Also report established opponents, returning teams and the first draw. Investigate
  the contribution of each change by disabling one at a time.
- Rerun the original 96 simulated leagues. Reserve seeds 1200–1391 from the same
  generator as an additional check after fixing the implementation. Evaluate the
  first five matches after known shifts alongside stable leagues. No model receives
  the shift or entrant labels. These are tests under assumptions, not real seasons.
- Keep the additional soccer event archive and both winner-only tennis checks
  separate. Do not add overlapping views to the main sample. Retain all results
  even if the change or a component underperforms.

## Development before the final run

The first broad pass informed two changes. The draw correction worked well in
short histories but gave up accuracy on longer hockey histories. Its weight
now halves after 32 draws. An extra initial penalty for new sides compounded
the existing experience effects. The additional cohort correction now starts
at zero and only learns residual differences. The final version also softens
the early shrinkage in higher-signal sports, gives Adaptive more influence for
teams with one to four appearances, and learns how much to react to recent
surprises. These are design choices informed by development, including the
historical data. No new simulation seeds were scored before this version.

An out-of-order fixture test also led to isolating the Quick filter on forecast
dates. Run every reported historical comparison again with this fix.
