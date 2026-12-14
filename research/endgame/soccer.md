# W308 · Second-half soccer scores

Use the five W205 leagues and the same 5,255 test fixtures in 2023–24
through 2025–26, with the earlier four seasons for warm-up. State is
per league, oriented to home and away, and updated only after two days.
Repeat with four days and mutate future outcomes. At halftime compare

- Unconditional historical second-half score table.
- Finish with halftime margin capped at ±3, 100 pooled prior games
  and no home-away reflection.
- Independent Poisson scores from the pregame W205 team-specific
  second-half forecasts.
- The same forecasts adjusted by the ratio of actual to expected earlier
  second-half scoring, by halftime lead capped at ±3 and venue. Add
  100 goals to numerator and denominator per cell. Also try a pooled
  correction per venue with the same penalty and no lead information.

Score the full second-half table by log loss and evaluate regulation
result log loss and goal-total RPS. Compare the lead correction to
Poisson and pooled correction, and the empirical conditional table
to independent Poisson and unconditional history. Report game and week
simultaneous intervals, seasons and leagues. Require improvement on
both controls on exact log loss across delays and each league's point
estimate before recommending a change. No price or order claims.
