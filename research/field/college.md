# W330–333 · Does the final two-minute signal transfer?

New source selected after the NFL results. Inspected the schema and
sample rows of 2023 only. Freeze before retrieving the test years.
Use sportsdataverse ESPN college football schedules and play rows
2017–2026, through December 10, 2026 UTC. Warm up on 2017–23.
Keep scheduled completed games with exactly matched ID, participants
and final score. Report exclusions, first-state coverage and score
conflicts. Retain source order using the play ordinal, never sort by
remaining time. Use prior row's scoreboard for the starting margin.
Require a valid starting team, down 1–4, distance, yard line and
regulation fourth-quarter clock above zero. Use previous completed row
timeout differential with zero fallback. No play outcome filters.
Compare the first eligible observation in the last 120 seconds per game.
Diagnostic windows 300 and 900 seconds. No market or fill claim.

Lock the NFL weights before August 1, 2024 using exactly the W324
training snapshots, transforms and penalty. For the transfer test use
two prior points for non-neutral home venues and zero for neutral
sites, no college team histories and no college spread. Compare
the frozen NFL score-only model with context and full field models.
Repeat with all three fits trained annually on locally released games
using the same features and the same venue-only prior. As an added
control fit a local model with the same rolling team ratings and
delay as NFL. Keep the published home_wp_before on a matched subset
as a diagnostic with uncertain training and possible market inputs.

Primary comparison is frozen NFL field against frozen NFL score.
Also compare to NFL context, local score, local context and local
field against local score, local ratings against local field, and
NFL field against local field. Require lower Brier and log losses on
each held-out season and upper simultaneous game and week intervals
below zero overall to establish transfer. Report one-score games
separately. Do not pool or select horizons. Repeat with 60-hour delay
for local rating updates, and mutate unreleased results. A passing
comparison establishes a sports forecast improvement only.
