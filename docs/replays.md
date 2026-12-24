# Whole seasons, over and over

[The same questions of every sport](yardstick.md) · [A season gone by](travel.md) · [How far ahead it sees](reach.md) · [Which questions it answers reliably](trust.md) · [Every horizon](horizons.md) · [Held together](together.md) · [Whether the grading can fail](benchmark.md) · [Decision record](../research/decisions.md) · [Module](../src/statseye/engine/season/replays.py) · [Tests](../tests/test_engine_season_replays.py)

[The yardstick](yardstick.md) asks the three kinds of question that every sport has. The engine answers many more: by how much a game is won, what comes next in one that is on, a table, a bracket, two things together, what follows from a result. This replays whole seasons and holds each kind of them to what came. Run it after every change, and it says which answers are no longer the same.

```bash
python -m statseye.engine.season replays --nba 2026 --soccer .archives/soccer-match-event-dataset --tennis .archives/tennis_pointbypoint --into .archives/replays
```

`--nba 2023 2024 2025 2026` replays four seasons one after another. Each season goes into a folder of its own, named by its year and its files, with what was found of it in `season.json`. The report has every season that the same code, number of seasons drawn and seed has been run for, in this run or an earlier one, so one does not write over another. The order makes no difference to any forecast, and neither does running a season alone.

`--plays` takes the folders that have the NBA's play lists. `--sport basketball` and `--sport soccer` are made-up seasons and need no data. It asks no network for anything, and returns 0 only if everything held that is to hold.

## What is asked

The [moments](yardstick.md#what-is-asked) are the yardstick's: every seventh day of a season and every day of a tournament, with the records held to the clock. At each of them:

| Horizon | Kind | Question | Beside it |
|---|---|---|---|
| A game that is on | `play` | Who wins it, after the first, second and third quarter? | `alike`, `before`, `even` |
| | `next` | What does the side with the ball do next there? | `alike`, `even` |
| A game | `game` | How does it end? | `alike`, `even` |
| | `later` | How does one end that is on the schedule for after the next moment? | `alike`, `even` |
| | `margin` | By how much does the home side win? | `alike` |
| | `total` | How much do both score? | `alike` |
| A week | `week` | Does a team win more than half of its games? | `alike`, `even` |
| | `sweep` | All of them? | `alike`, `even` |
| | `wins` | How many? | `alike` |
| The season | `season` | Does it end in each of the table's places with a name? | `alike`, `even` |
| | `record` | How many games has it won at the end? | `alike` |
| | `place` | In which place is it? | `alike` |
| | `both` | Does it win its next game and do each of those things too? | `alike`, `apart` |
| The postseason | `round` | Does it get to each round, and win the title? | `alike`, `even` |
| | `meets` | Who meets whom in each round? | `alike` |
| What if | `given` | Each of those things, told how its next game went | `before` |
| | `put` | Each of those things, with the results until the next moment put in | `before` |

`alike` and `even` are [those of the yardstick](yardstick.md#the-score). `before` is the same forecast without what it was told: as it stood when the game began, or before the result. `apart` is two chances multiplied, as if neither had to do with the other. So the last three say whether the play, the result and the two things being taken from the same seasons were worth anything.

A `game` is asked about once, from the moment before it. A `later` one is asked about at every moment before that, for as long as the schedule of the day has it, so one game is in it many times and no error is given. Nobody is put into a game who was not known to be in it yet. [How far ahead it sees](reach.md) counts both by the days there were to go.

**Scores.** For a few ways it is the yardstick's: the squared differences, halved. An amount is scored by how far the chances were from it, in its own unit (the ranked probability score). Somebody who names one margin and misses by 7 gets 7. Who meets whom is scored for each tie. 0 is best everywhere, and kinds are not to be compared with each other.

For an amount, the middle of its chances is told too: a range that has at least 80% of them, and how often what came was in it.

The kinds, what stands beside them and the scores were fixed before any of it was set beside a result.

**What is not scored is listed, with the reason.** A horizon that the engine offers and this knows nothing of makes the run fail, so nothing new is passed over in silence.

## What must hold whatever comes

At every moment:

- **A copy without what came later gives the same simulation.** Everything that was received after the moment is taken out of a copy of the records, and the copy is asked the same.
- **The answers hold together as one world**: [every check there is](together.md).
- **A day's games have the chances that were scored.**

Then [the audit](benchmark.md) looks over all of it: that chances add up, that nothing rests on what came after it, that no result is another event's, that ranges hold what they say, that drawn chances are as near as they claim. Where there is too little to judge by, it says so and gives no pass. That a forecast was far from what came is no fault of the code and does not fail a run. Anything else that the audit finds does.

## Run again

Each moment has a file of its own, under the code and the files it was made from, and says both in full, with the season, the seed, how many seasons were drawn and the ID of the simulation. A run that was stopped goes on where it was, and one of the same code and files makes nothing. Files of the same moment are the same to the byte, however many processes made them.

After a change the code is another, so everything is made again and set beside the last run: for each kind, how many answers moved, by how much at most, and what that did to the score. A change that was to change nothing can be seen to have changed nothing.

That is said only where both were asked the same at the same moments. Every moment that either of them was asked of is looked at. One that only one of them has is named, and so is one that could not be made, and all that was asked there counts as new or gone. A question that is put otherwise than before counts as neither the same nor moved. The two scores are over the things that both answered and that are settled, with the number of them, so a longer run is not set beside a shorter one.

```bash
python -m statseye.engine.season replays --nba 2026 --into .archives/replays --every 30
```

looks every 30 minutes whether the code or the files have changed, until it is stopped. Each look is a process of its own, so it is the code as it then is. Nothing starts this by itself.

## What came of it

On December 19, 2026, 4,000 seasons at each moment, seed 42. Lower is better. The NBA's are of [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). The kinds that [the yardstick](yardstick.md#what-came-of-it) has too came out the same here.

| | | Scored | Forecast | Beside it | Nearer by |
|---|---|---|---|---|---|
| **NBA** | `play` | 3,180 | 0.1523 | `alike` 0.1682<br>`before` 0.2015<br>`even` 0.2500 | 0.0159 (error 0.0029)<br>0.0492 (error 0.0039)<br>0.0977 (error 0.0069) |
|  | `next` | 3,180 | 0.2689 | `alike` 0.2680<br>`even` 0.3492 | −0.0009 (error 0.0004, which may be chance)<br>0.0803 (error 0.0031) |
|  | `margin` | 1,060 | 8.1512 | `alike` 9.3209 | 1.1698 (error 0.1985) |
|  | `sweep` | 617 | 0.0993 | `alike` 0.1143<br>`even` 0.1147 | 0.0150 (error 0.0055, which may be chance)<br>0.0154 (error 0.0054, which may be chance) |
|  | `wins` | 617 | 0.4454 | `alike` 0.5533 | 0.1079 (error 0.0207) |
|  | `record` | 690 | 2.7266 | `alike` 4.7844 | 2.0577 |
|  | `place` | 690 | 0.9216 | `alike` 0.8901 | −0.0315 |
|  | `both` | 3,800 | 0.0816 | `alike` 0.0890<br>`apart` 0.0816 | 0.0074<br>0.0000 |
|  | `meets` | 129 | 0.4366 | `alike` 0.4395 | 0.0028 |
|  | `given` | 3,800 | 0.0923 | `before` 0.0924 | 0.0002 |
|  | `put` | 3,872 | 0.0915 | `before` 0.0932 | 0.0017 |
| **Premier League** | `margin` | 354 | 0.9278 | `alike` 1.0480 | 0.1202 (error 0.0216) |
|  | `total` | 354 | 0.9148 | `alike` 0.9207 | 0.0059 (error 0.0129, which may be chance) |
|  | `sweep` | 141 | 0.1202 | `alike` 0.1280<br>`even` 0.1288 | 0.0078 (error 0.0109, which may be chance)<br>0.0086 (error 0.0124, which may be chance) |
|  | `wins` | 141 | 0.3308 | `alike` 0.3756 | 0.0448 (error 0.0176, which may be chance) |
|  | `record` | 760 | 1.3397 | `alike` 2.0991 | 0.7594 |
|  | `place` | 760 | 1.5657 | `alike` 1.5491 | −0.0165 |
|  | `both` | 1,320 | 0.0376 | `alike` 0.0509<br>`apart` 0.0383 | 0.0133<br>0.0007 |
|  | `given` | 1,320 | 0.0639 | `before` 0.0663 | 0.0024 |
|  | `put` | 1,762 | 0.0623 | `before` 0.0648 | 0.0026 |
| **Australian Open** | `both` | 642 | 0.1081 | `alike` 0.1218<br>`apart` 0.1186 | 0.0137<br>0.0105 |
|  | `meets` | 29 | 0.4416 | `alike` 0.4181 | −0.0235 |
|  | `given` | 642 | 0.0622 | `before` 0.1081 | 0.0459 |
|  | `put` | 1,086 | 0.0810 | `before` 0.1095 | 0.0286 |

What hangs on how a season ended is one season or one tournament, so it has no error. How often the ranges held what came:

| | | The forecast's ranges had | and held | `alike` had | and held |
|---|---|---|---|---|---|
| **NBA** | `margin` | 81% | 84% | 81% | 80% |
|  | `wins` | 95% | 95% | 93% | 89% |
|  | `record` | 87% | 63% | 86% | 41% |
|  | `place` | 93% | 77% | 91% | 92% |
| **Premier League** | `margin` | 88% | 85% | 88% | 79% |
|  | `total` | 88% | 88% | 88% | 88% |
|  | `wins` | 97% | 98% | 99% | 97% |
|  | `record` | 89% | 82% | 89% | 65% |
|  | `place` | 90% | 84% | 89% | 96% |

Everything that must hold held at all 80 moments. The audit found nothing wrong, and says `insufficient` of each, since there was too little to judge everything by. In the NBA and in the tennis that goes for the chances and the ranges themselves: a season has too few weeks that stand apart. All of it took six minutes with four processes, on a laptop that was doing other things too.

What can be seen:

- **A game that is on.** The play up to there was worth much: knowing it, the forecast is nearer than it was before the game, and nearer than with both sides alike.
- **What comes next is told no better than for an average side.** The chances are each side's rates for the season, and nothing in the game itself changes them.
- **Two things together.** In the league with draws and in the draw of tennis, taking them from the same seasons was nearer than multiplying. In the NBA it made no difference.
- **Being told a result** was worth much in the draw of tennis, where a match that is lost is the end, and little in the leagues, where one game of many moves a season by little.
- **How much a team will win is told far better than by taking all to be alike, and where it ends is not.** With everybody alike, the order at the end is the order now and a wide margin around it, which is not a bad guess.
- **The ranges for a whole season are too narrow.** The NBA's had 87% of the chances for a team's wins, and held 63% of what came. The Premier League's were a little narrow. The ranges for the margin of one game held about what they said. It fits what the yardstick found, and what every forecast counted here said of itself: each team's strength is taken to be known exactly and to stay as it is. It is one season, so it proves nothing, and nothing was changed for it then. Since December 24, 2026 the NBA's forecast [keeps the doubt about each team](seasons.md#keeping-the-doubt-about-each-team), after a [count of its own](../research/doubted/README.md).

## What it has found in the code

The records of real games do not say whose ball it is. What [may come next](horizons.md) did not read it from the plays as the seasons do, so in every real game it said that either side was as likely to have the ball, and its chance was off by up to 1.6 points from the one that the seasons were played with. The steps on a game's page had the same fault. The check that the answers hold together said so for every game that was on. Both now read it from the plays, and there is a test with records that do not say.

It also caught a change that was thought to change nothing. A condition on when a game under way is asked about was taken out as needless. The next run said that 22 of the NBA's 3,180 such questions were now of another play, such as one between two free throws, with every other answer the same. The condition is back, with a test.

## What is not claimed

- **That this shows how a forecast will do on games to come.** These seasons are over, and were put together afterwards from files. The numbers of the NBA's rating filter were settled in work that had looked at this season too. It is development evidence. No model was fitted or chosen by it, and none may be [before the E1 review](../research/decisions.md).
- **That an answer is right because it has not moved.** The comparison with the last run says what changed and not which was better.
- **Anything of what did not happen.** Of what is put in, only results that came about are scored. Another result, a game moved or called off, a team withdrawn, a player out: nothing says what would have come of it.
- **Anything of players.** How they do is forecast by a model that is frozen for a trial that is still on.
- **That the copy covers everything.** It covers the records. The tennis archive's matches of the year before are read beside them, by their dates.
- **That a game was followed as it was seen then.** A play that was corrected later counts as it was corrected, and the times of plays in the archive are estimated from the clock of the game.
- **That 17 kinds are 17 findings.** They are asked of the same games. What hangs on how a season ended is one trial, whatever the number of teams and weeks, so no error is given for it.

## Checking a saved run

The forecast ID covers what was issued at the cutoff. A separate scoring ID binds the issued ID to later evidence and the audit checks. This keeps later outcomes out of the forecast ID. A current record with a missing or changed scoring ID is refused. For older records only the issued ID and structural checks are available. These include unique conditional question IDs and exact agreement between next-action questions and their label keys. Legacy checks cannot detect every change to a label value.

On resume each file's name must match the cutoff inside it, including when only a sample is requested. The reach report accepts each sport, competition and season combination once.
