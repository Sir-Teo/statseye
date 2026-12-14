# W166 · Protect regulars explicitly

W163 lowered average squared error but increased the error for
25+ minute roles even at equal forecast times. Investigate only
at T−15, using the same pregame threshold, candidate list and
covered target. Compare three rules against W163. (1) Restore
the original W12 conditional minutes for regulars without a second
adjustment. (2) Lock them and require other candidates to absorb the
difference, clipping to feasible totals if needed. (3) Use a soft
transition by multiplying W163 flexibility by 1/(1+exp((m−25)/4)).
Report any shortfalls. Reuse the week bootstrap for three squared
error tests and separately for three conditional count score tests.
Require improvements for regulars and remaining players, both
seasons, partial season and simultaneous upper bound below zero
before replacing W163 across the board. Report regular and remaining
players separately against no allocation. This subgroup was selected
after inspecting these data. No live changes.
