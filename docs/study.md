# Research held to an order

[Engine guide](unified.md) · [Check the whole engine](evaluation.md) · [Can the grading fail](benchmark.md) · [Decision record](../research/decisions.md) · [Module](../src/statseye/engine/study.py) · [Tests](../tests/test_engine_study.py)

Forecasting studies go wrong in a few known ways: a feature knows what came later, the question is changed after the answer is seen, a model is tried until it wins. Here what is asked is fixed first, then the forecasts, and only then are the outcomes looked up, once.

```bash
python -m statseye.engine.study demo /tmp/study
```

This goes the whole way on 600 invented games in a second, with no data and no network. `study show FOLDER` prints a register.

**A study of real games needs a published plan and a person's decision.** The decision names the study, and no outcome is opened without it. The outcomes of the NBA's 2026–27 season stay closed until April 12, 2027, the first day the E1 review allows, whatever is decided ([decision record](../research/decisions.md#december-21-2026--the-freeze-is-narrowed-to-e1)). That goes by the season's name and by when its games start. Nothing here fits a model, and nothing puts one to use.

## The order

| Step | What is fixed | Refused |
|---|---|---|
| `Dataset.build` | each feature of each game, with what it rests on | a cutoff at or after the start, a game not on the schedule by then or said to be under way |
| `seal` | the question, the endpoints, what counts as independent, the least evidence, the error allowed | a second plan of the same name, a dataset that knows the future or holds records that cannot be, real games with no published commit, a plan its own units can never satisfy |
| `enter` | a chance for every unit, from each side of the comparison, with the joint chances and intervals it will be judged on | a missing unit, an entry fitted past the first cutoff, anything after opening |
| `open` | the outcomes, and the result | a second look, a look before the last game, other records than the dataset was made from, real games as above |
| `admit` | a person's word that a candidate may be used | any gate that has not passed |

Each step is a line in `register.jsonl`, bound to the one before. That outcomes are opened is written before they are read. If the program is cut off there, the study is finished later from the records as they were at that moment, and from no others: a digest of all they say is on record, since two ledgers can stand at one watermark and differ.

## Where a feature comes from

```python
from statseye.engine.study import Dataset, Feature, Missing

def rest(reader, event):
    home, away = reader.sides(event)
    ...
    return days                                   # or Missing("it is their first game")

data = Dataset.build("rest", view, units, [Feature("rest", "days since the last game", ("schedule",), rest)],
                     archives=[manifest])
```

A feature sees the ledger as it stood at the game's cutoff, and only the kinds of record it names. Each value keeps how many records it rests on, when the last of them arrived and a digest of all they say.

**The times on record are the source's word, and are not trusted for this.** How a game went is kept from every feature until the game has begun by its schedule, the game to be forecast first of all. A record that says otherwise is listed in `data.impossible`, and no study is sealed on such a dataset. That holds for everything said of how the game itself went, whatever the feature asks for. It holds for a game that was never listed, since nobody can say that it had begun, and one that was taken off the schedule keeps the last start it was given. A game that is put off with no new time has no start: how it went is held back from every feature until it is given one again, and it is not called impossible. Whatever else is said of it, such as who will miss it, is still of a game to come if it was one before. A game to be forecast that has no start at its cutoff is refused, with its status as the reason.

**Where the sources differ on a game, nothing is taken from it.** If they do not give the same start, sides and state, the game is no unit of a study and the reason is told. For the features of other games it has not begun until the last of the starts that are given, or the source that has it begin early would open its result to them.

**A value belongs to its unit and to no batch.** The schedule is gone through change by change, whichever cutoffs are asked for, so a unit has the same values alone as among others.

**More sources are more evidence and not more games.** `reader.sides(event)` gives the two sides as all sources list them, and `reader.won(team)` each earlier game once, with whether it was won. Of a game whose sources differ on who won it gives a `Missing` with that reason, and `wins_before` is then missing for it too. The records of every source are counted in what the value rests on.

**A result is read one way, here and in a season.** `season.feeds.read_result` takes every form that the sources store, and features, outcomes and margins all come from it.

| What is stored | Who won | By how much |
|---|---|---|
| `teams` with each side's `pts`, or `score`, or `points` | who scored more, and none if level | the difference |
| Level, with a `winner` | the one named | 0 |
| Only a `winner`, or one beside scores that are missing or half given | the one named | not told, so no interval is judged on it |
| Scores missing and no `winner` | not known. It is not a draw | not told |
| Other sides, a score that is not a whole number of nothing or more (`true` is none), two scores for one side in two forms, or a `winner` who did not score more | refused, with the reason | not told |

Every score given is checked, also where the other side has none. Halves given in two forms make a whole score where they agree.

A result that names only its winner is read with the sides its game was listed with at that cutoff, and that listing is then part of what the value rests on. So the same games in two forms give the same values and the same outcomes, on different evidence.

**A game is graded only between the sides it was sealed with.** A result that gives only its winner does not say whom it beat, and a listing can change after a study is sealed. So when the outcomes are opened, every listing of the game must still name the two sides it was sealed with, in either order. Otherwise it is void: listed with other sides after it was sealed, its sources differ on who played it, or, for a bare winner, nobody lists whom it beat. A scored result names its sides itself and must name the same two. The outcome is always that of the first side as it was sealed, and the listings are those of the records when the outcomes were opened.

Anything else a feature reads of games to come, such as who is injured, it has to name in `ahead`.

A value that is missing has a reason. The dataset's ID covers the values, the code of each feature, every record in the ledger and the [archives](evaluation.md#pinned-archives) behind it. `data.again(view)` lists every value that would come out another way from the records now.

## The comparison

Each endpoint is the mean difference of two paired scores, Brier or log. Its interval takes a whole day, week or month as one observation, however many games are in it. Several endpoints share the allowed error between them. An endpoint holds if its whole interval is below zero, less any margin, and the candidate was better in enough of the weeks. The defaults are those of the E1 review: 16 weeks, 400 games, 60% of the weeks, and 97.5% intervals for two endpoints.

Games without an outcome are counted by reason. A result dated before its game began is no outcome, also if it was told again later. If too few are left the result is `insufficient`, which is neither success nor failure, and is not tried again.

## Admission

`admission(register, name, data)` lists what stands in the way. It judges a candidate only on what was entered with it before the outcomes were opened: its chances, and in `Support` its chances of two games together, its intervals for margins and what it found by drawing. The register grades them itself.


| Gate | Passes when |
|---|---|
| endpoints | every endpoint of the plan holds |
| calibration | the candidate's chances come true as often as they say |
| time | nothing in the plan's dataset came after its cutoff |
| fresh | no earlier study had opened any of these games |
| coherence | its joint chances, intervals and sampled chances pass the [benchmark's audit](benchmark.md). Without enough of them entered it has not passed |
| real | the games were played |

With all of them passed, a person can still say no. `admit` needs a `Decision` read from a file, and then records it. **No provider is changed.** That is a change to the code, made and reviewed as one.

## What is not claimed

- No real study has been sealed, entered or opened here, and no forecast of a real game has been graded.
- It prevents mistakes, not deceit. Someone with the files can write a new register, set the clock, or call invented what is not. A published commit is the evidence that a plan came first.
- A feature's code can still read a file or a global name. Its arguments and what it was made with are checked, and what it does inside is not.
- The interval takes weeks as independent. Teams play in many of them, so it can be too narrow.
