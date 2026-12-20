# A result that went another way, and the season with it

[A season gone by](travel.md) · [Scenarios with names](workspace.md) · [Several changes at once](studio.md) · [Module](../src/statseye/engine/season/otherwise.py) · [Leaving games out](../src/statseye/engine/season/change.py) · [Tests](../tests/test_engine_season_otherwise.py)

Turn round a game that is over, and the season with that goes on beside the season that was. It stays with your round as the clock moves, and both are told at the same moments.

```bash
python -m statseye.engine.season travel --nba 2026 --keep .archives/rounds
```

Give your answer, then look under "What if it had gone another way?". From code, or over HTTP as `/api/otherwise`, it is one view of a selection:

```python
s = app.select({"cutoff": "2026-04-13T16:00:00Z",
                "scenario": {"force": {"0022500724": {"winner": "1610612744", "rewrite": True}}}})
app.answer("otherwise", s, team="GSW", what="reaches first_round")
```

## Two answers, and they differ

| | What is taken as it was | What it says |
|---|---|---|
| Played on from the next noon | everything up to the change | what that result was worth when it was known |
| With everything after it as it was | every other result up to now | what that one result did to the table and the bracket |

Neither is what would have happened. The first leaves open what later was settled. The second takes it that all else would have gone the same.

In between, both seasons are told at up to eight moments, counted back from now a week or some weeks apart. The same draws are used on both sides, so what is different comes from the change. A result is put in from the noon it was known and not before.

## When others would have met

A team that takes another's place meets other teams. The playoff games that were played then have no place in that history.

- What two teams did counts wherever the same two meet.
- Where they would not have met, their games are left out, named, and those rounds are played by whoever is in them.
- Whether something is settled goes by what is left. A game between teams that may not have met settles nothing.

Records that do not fit the rules by themselves are still refused. Only a result that somebody changed makes room for this.

## How good the teams are

Their ratings stay as learned from what happened. "Learn the ratings from it too" works them out again from the changed results, with everything that was left out gone. A rating goes by how much a game was won by, so it takes a score, and none is made up. Where the chances are given and not learned, as in the invented leagues of soccer and tennis, it says so.

## With the clock

- A change is kept with the round. Moving on keeps it. Going back to before that game hides it, since it would tell how the game went. Beginning again starts with none.
- Only a game that is over by the clock can be turned round. A game to come can be put in on the page as before, and is let go when the clock moves.
- The answers you gave, what came of them and every score are the same with a change and without one.

## What is not claimed

- That it would have gone that way. Nobody can look it up, so nothing here is graded and it counts for nothing in your record.
- That only the game changed. A win moves confidence, minutes, trades and who is rested. None of that is in it.
- That the schedule stays right. Cup games and dates that hang on earlier results are as they were.
- That a small difference is one. Where it is within what chance alone makes of the draws, it says so.
