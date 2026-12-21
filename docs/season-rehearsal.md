# Rehearse a season evaluation offline

The v3.0.2 command exercises the scoring procedure on four invented basketball teams. It has no real-data input, network access or choice of candidate. The [decision record](../research/decisions.md) keeps the NBA's 2026–27 season closed to it. Publishing this code starts no study.

Run from the repository root with NumPy installed. Use a new directory for each rehearsal.

```sh
export PYTHONPATH=src
run=$(mktemp -d)
python -m statseye.engine.season rehearse --into "$run" --at 2026-10-25T16:00:00Z
python -m statseye.engine.season rehearse --into "$run" --at 2026-11-15T17:00:00Z
python -m statseye.engine.season rehearse --into "$run" --at 2026-11-24T16:00:00Z --score
```

The first call creates a plan and issues one forecast. The second verifies it and issues the remaining weeks. The last call verifies every file before reading the final standings. It writes the paired scores to `report.json`. A second score request is refused. Keep the folder for inspection. Another empty folder gives a reproducible run with the same code.

## Fixed rules

- The simulated publication instant is October 18, 2026 at noon in New York. Each Sunday at local noon strictly after publication through November 15 is a decision. Daylight saving time ends during the fixture.
- The invented league has 12 regular games per team and fixture seed 3. Both forecasts use 4,000 draws and seed 42 from the same snapshot. The existing possession forecast is paired with a margin forecast with uncertain strengths and a movement step fixed at half the filter pace. The rehearsal never chooses a pace from outcomes.
- A team needs all 12 regular games accounted for after cancellations and at least one remaining game at the cutoff. Owed fixtures and exclusions are recorded for each week. Missing fixtures are left out for both forecasts. An unresolved, active or overfilled schedule stops the issue. A refused forecast stops the pair.
- The simulated result lock is November 24 at 16:00 UTC. No issue may be created at or after the lock. A missing, duplicate, changed or unexpected issue prevents scoring. The plan records the source code digest, parameters and calendar. Each issue records the season snapshot ID and both win distributions. Scoring checks those files against a fresh reconstruction at each original cutoff.
- The report gives the mean ranked score in wins for each forecast and the moving score minus the frozen score. A negative difference favors moving on this fixture. It also gives interval mass, coverage and width. The supplied run has 12 pairs and four exclusions in the last week. The same teams recur in several weeks, so the rows are dependent.

The clock is supplied by the caller. The fixture generator creates the full invented history locally, and forecast reads are bounded at each cutoff. This checks software behavior only. It cannot prove publication time, prevent someone from advancing a simulated clock, or establish predictive skill.

[Historical development results](dynamics-development.md) · [Implementation](../src/statseye/engine/season/rehearsal.py) · [Tests](../tests/test_engine_season_rehearsal.py)
