# Plan: who goes through after a level cup game

Written on 2 January 2027, after the develop half was scored and before the test half was.

The cup of the app decides a level game by lot. Half an hour more is in fact played before any penalties, and the
better side should gain from it. `extra` carries the forecast on from a level score with the live mode as it is,
with a third of 90 minutes left, and takes a lot only where that is level too. Nothing in it was chosen on
these games. On the first run the time left was wrongly a quarter, not a third. That was put right as an
error, before this plan.

- **Ties.** Those of the [German Cup](plan.md) that were longer than 90 minutes and whose winner is known.
  Develop: the seasons beginning in 2018, 2020, 2022 and 2024 (43 ties). Test: 2019, 2021, 2023 and 2025.
- **Measure.** Mean log loss of `extra` less that of a lot, which is 0.6931.
- **Rule.** `extra` is used in the app's cup if its log loss is lower. Some fifty ties cannot settle how large a
  gain is, and its interval is told.
- **Once.** The test half is scored once and its output kept.
