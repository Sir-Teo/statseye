# Research held to an order

[Engine guide](unified.md) · [Check the whole engine](evaluation.md) · [Can the grading fail](benchmark.md) · [Decision record](../research/decisions.md) · [Module](../src/statseye/engine/study.py) · [Tests](../tests/test_engine_study.py)

Forecasting studies go wrong in a few known ways: a feature knows what came later, the question is changed after the answer is seen, a model is tried until it wins. Here what is asked is fixed first, then the forecasts, and only then are the outcomes looked up, once.

```bash
python -m statseye.engine.study demo /tmp/study
```

This goes the whole way on 600 invented games in a second, with no data and no network. `study show FOLDER` prints a register.

**Studies of real games are closed.** No outcome of one is opened before April 12, 2027, the first day the E1 review allows, and then only with a person's decision that names the study. Nothing here fits a model, and nothing puts one to use.

## The order

| Step | What is fixed | Refused |
|---|---|---|
| `Dataset.build` | each feature of each game, with what it rests on | a cutoff at or after the start, a game not on the schedule by then |
| `seal` | the question, the endpoints, what counts as independent, the least evidence, the error allowed | a second plan of the same name, a dataset that knows the future, real games with no published commit, a plan its own units can never satisfy |
| `enter` | a chance for every unit, from each side of the comparison | a missing unit, an entry fitted past the first cutoff, anything after opening |
| `open` | the outcomes, and the result | a second look, a look before the last game, real games as above |
| `admit` | a person's word that a candidate may be used | any gate that has not passed |

Each step is a line in `register.jsonl`, bound to the one before. That outcomes are opened is written before they are read. If the program is cut off there, the study is finished later from the records as they were at that moment.

## Where a feature comes from

```python
from statseye.engine.study import Dataset, Feature, Missing

def rest(reader, event):
    (game,) = reader.facts("schedule", event=event)
    ...
    return days                                   # or Missing("it is their first game")

data = Dataset.build("rest", view, units, [Feature("rest", "days since the last game", ("schedule",), rest)],
                     archives=[manifest])
```

A feature sees the ledger as it stood at the game's cutoff, and only the kinds of record it names. Each value keeps how many records it rests on, when the last of them arrived and a digest of them. One with no value has a reason. The dataset's ID covers the values, the code of each feature, the ledger's watermark and the [archives](evaluation.md#pinned-archives) behind it. `data.again(view)` lists every value that would come out another way from the records now.

## The comparison

Each endpoint is the mean difference of two paired scores, Brier or log. Its interval takes a whole day, week or month as one observation, however many games are in it. Several endpoints share the allowed error between them. An endpoint holds if its whole interval is below zero, less any margin, and the candidate was better in enough of the weeks. The defaults are those of the E1 review: 16 weeks, 400 games, 60% of the weeks, and 97.5% intervals for two endpoints.

Games without an outcome are counted by reason. If too few are left the result is `insufficient`, which is neither success nor failure, and is not tried again.

## Admission

`admission(register, name, data, case=case)` lists what stands in the way:

| Gate | Passes when |
|---|---|
| endpoints | every endpoint of the plan holds |
| calibration | the candidate's chances come true as often as they say |
| time | nothing in the plan's dataset came after its cutoff |
| fresh | no earlier study had opened any of these games |
| coherence | its joint chances, intervals and sampled chances pass the [benchmark's audit](benchmark.md). Without them it has not passed |
| real | the games were played |

With all of them passed, a person can still say no. `admit` needs a `Decision` read from a file, and then records it. **No provider is changed.** That is a change to the code, made and reviewed as one.

## What is not claimed

- No real study has been sealed, entered or opened here, and no forecast of a real game has been graded.
- It prevents mistakes, not deceit. Someone with the files can write a new register, set the clock, or call invented what is not. A published commit is the evidence that a plan came first.
- A feature's code can still read a file or a global name. Its arguments and what it was made with are checked, and what it does inside is not.
- The interval takes weeks as independent. Teams play in many of them, so it can be too narrow.
