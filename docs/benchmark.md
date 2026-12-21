# Can the grading fail

[Check the whole engine](evaluation.md) · [Seasons](seasons.md) · [Seasons gone by, every sport alike](yardstick.md) · [Over and over](replays.md) · [Decision record](../research/decisions.md) · [Benchmark](../src/statseye/engine/benchmark.py) · [Tests](../tests/test_engine_benchmark.py)

```bash
python -m statseye.engine.benchmark
python -m statseye.engine.benchmark --protocols
```

The first corrupts invented forecasts on purpose and sees that the audit objects. It takes about half a minute, with no data and no network. The second prints how real forecasts of each level would be graded.

**No real forecast is graded here, and no two models are compared.** Using a design takes a published plan and a decision of its own, and for the NBA's 2026–27 season also the E1 review, which is not before 12 April 2027. A good result says the audit works. It says nothing of how well the engine predicts.

## One form for every level

A `Case` holds the forecasts of one level, from a single action to a whole tournament, in one form: each chance with what it rested on, when, and what came of it; each interval; and each chance found by drawing beside the exact one. `audit(case)` asks six things of any of them:

- is there an outcome for each, or a stated reason why there is none, and enough of each kind to judge by
- do chances come true as often as they say, and do those of one question add up
- is each result the right event's, with the right sides, counted once
- was everything received before the forecast, and the forecast made before the event
- do things that hang together come about together, and is one event counted once as evidence
- do intervals hold what they say, and do sampled chances state an error they could have and miss by as much as that

It gives a list of findings, and `verdict(findings)` sums them up. `passed` means everything was judged and nothing was found. `insufficient` means nothing was found and something could not be judged, with fewer than 30 independent observations or sampled chances of some kind. `failed` is the rest. Taking away every outcome once passed, because there was nothing left to be wrong.

## Faults put in on purpose

Sound forecasts come from invented worlds whose true chances are known, and must pass. Then each of 29 faults is put in at each of the 8 levels, and the check meant for it must be the one that objects.

| Kind | Faults |
|---|---|
| Evidence | Outcomes left out; no outcome of anything, each with a reason; only ten events to judge by |
| Probabilities | Too sure; too unsure; knows the result; do not add up; over one |
| Identities | Another event's result; another event's result under this one's name; sides the other way round; counted twice; one event under two names |
| Timestamps | Rests on what came after it; made after it began; result known before it began; one clock five hours ahead |
| Dependencies | Two things taken to be apart; two things bound the wrong way; both more likely than either; one event counted as many |
| Uncertainty | Intervals too narrow; intervals too wide; sampling error too small; sampling error too large; sampling error left at nothing, below nothing or not a number; an interval with its ends the wrong way round |

The run of record finds all 232 and raises no false alarm. Over 40 sets of invented worlds, that one among them, it missed 5 of 9,280, each time two things taken to be apart, and raised no false alarm in 320 sound cases. A fault of record keeping is put in two records of a thousand, and at least one. The others come in degrees, and the run says how small a one it still sees at each level.

Two faults leave every record consistent, so no audit can find them:

- **Every clock wrong alike.** Only a clock from outside shows it.
- **Knowing nothing but the averages.** Such chances do come true as often as they say. Only a score against another forecast shows it.

## Designs for real forecasts

| Level | Forecast | Issued | Scores | Set beside | One observation is | Design |
|---|---|---|---|---|---|---|
| Action | The chance of each kind of next action, by side | After the action before it was received, from actions received by then | Log loss, Brier score over the kinds | How often each kind follows in the seasons before, by side with the ball | A game | `7b3338619744` |
| Possession | The chance of each number of points from a possession | When the possession before it ended, from actions received by then | Ranked probability score, log loss | Each side's own rate so far, drawn toward the league's | A game | `e09844aba106` |
| Period | The distribution of the margin of a period still to come | At the end of the period before, or before the game for the first | Ranked probability score, Brier score of leading at its end | The same periods of past games with as large a pregame favourite | A game | `84c0540790b1` |
| Game | The chance of each result, and the distribution of the margin | At fixed leads before the start and fixed moments of play that were seen in time | Log loss, Brier score, ranked probability score of the margin | The recorded market price at the same moment, and the rating baseline | A week of one competition | `23441aff8b53` |
| Season | The distribution of each team's wins and place | On dates fixed beforehand, from a season frozen then | Ranked probability score of wins, Brier score of qualifying | The same simulation with every team alike, and the rating baseline | A season of one competition, since all its teams share their games | `c014d709051b` |
| Tournament | The chance of each side reaching each round and winning | When the bracket is known, and again before each round | Brier score over the sides, log loss of the winner | The better seed, and the recorded market price where one was kept | A tournament | `d06e23377365` |
| Scenario | A chance given that some result comes about | Before that result, with the condition written down | Brier score, log loss | The chance without the condition | The larger event the condition belongs to | `f77ca6ed8de9` |
| Transfer | Any of the above, in a competition or sport not used to make the rule | After the rule, its settings and the list of new competitions are fixed | The same scores, and their spread over competitions | The same rule made on the new competition alone, and its plain rates | A competition, never a game of it | `716b78c42814` |

At every level:

- Publish the plan, the endpoints, how many are tested, the timing and this code before any outcome is retrieved, and put the published commit in each result.
- Grade the forecast as it was recorded then. One made or repaired later is development.
- Count every event that was due a forecast. Say how many had none, and why.
- Compare two forecasts on the same events only, by the difference within each cluster.
- Set how many clusters are enough from the smallest difference worth acting on, beforehand.
- Run the audit first. A finding of it stops the grading until it is explained.

What a good score would still not show:

- **Action:** that a game played out of such actions ends as real ones do
- **Possession:** anything of a possession's length, which needs its own question
- **Period:** how periods of one game go together, which is asked by leading early and winning
- **Game:** that a price could have been traded at, or a return
- **Season:** much, for years: a league gives one observation a season
- **Tournament:** that the chance of any one champion was right
- **Scenario:** the effect of making something happen. Records show what followed a result and not what would have followed had it been put there
- **Transfer:** that it holds in the next competition, when only a few were tried

A design's ID covers every word of it, so a change made after outcomes are seen would show.
