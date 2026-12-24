# Strengths that are not sure, and that move (v3.0, in development)

[Which questions it answers reliably](trust.md) · [How far ahead it sees](reach.md) · [Every kind of prediction, over and over](replays.md) · [The decision record](../research/decisions.md) · [The code](../src/statseye/engine/season/dynamics.py) · [Tests](../tests/test_engine_season_dynamics.py)

The [v3.0.2 rehearsal](season-rehearsal.md) exercises the evaluation procedure with invented seasons only. The prospective NBA study remains on hold.

> **Added on December 20, 2026, after a review. The plan below stands as it was committed in `d120abd`, and is not carried out any further.**
>
> - **It is on hold.** [The decision record](../research/decisions.md) suspends new candidate studies while E1 accumulates. The count of the four past seasons went over that line: v3.0 had been asked for, and the decision record was not changed first. Any further research on it needs an explicit decision, written down by itself. E1's review is not before April 12, 2027, and does not reopen research by itself. Neither does pushing this branch.
> - **It is not a prospective study.** The plan was committed locally before the count. That shows no published time, and the seasons had been looked at.
> - **The test it describes has no code.** What is here takes two seasons or more and lets each choose the other's pace. It has no day of publication, no pace that is locked, and no rule for games not listed yet. It now refuses every NBA season but the four that were looked at, so that 2026–27 cannot be spent by it.
> - **One thing it says is wrong.** "A team's next game is played with the strength that was drawn, so the chance of the next game is the same at every pace" holds only for a game that is the next one of both its sides. Where one side has played since, it has moved. `Strengths.chance` now refuses with a pace, and the chance is counted from the simulated seasons.
> - **One thing it leaves out.** On some days the schedule does not have every game yet. See [where games were not listed yet](dynamics-development.md#where-games-were-not-listed-yet). A test would have to say beforehand what it does with those.

> **On December 24, 2026 the owner lifted the hold for one thing:** an option, off by default, that keeps the doubt about each team and plays games by possessions, counted on the four seasons already looked at. See [the decision record](../research/decisions.md). The test on 2026–27 described below stays on hold, and that season is not read.
>
> **The same day the owner made that option the app's forecast of the NBA**, after [the count](../research/doubted/README.md). So where this page says "the frozen forecast", it means the one the app had until then. That one is `places.learned`, and `--exact` tells it. The command below takes only replays made with that one. `replays` makes them with the new one now, and those are refused. See [keeping the doubt about each team](seasons.md#keeping-the-doubt-about-each-team).

**This page is the plan. It was written and committed before anything was counted.** What was counted afterwards is in [what past seasons show](dynamics-development.md), which names the commit of this plan.

No view tells the forecasts of this page, `moving` and `learned` among them. The frozen one was the one every page, command and report used when it was written.

## Why

The frozen forecast of the NBA takes each team to be exactly as good as its results so far say, and to stay so until the season ends. [Over four seasons](trust.md) its ranges for how many games a team wins held less often than it said: with 41 to 60 games left it said 85% and 58% held. A review of the same seasons found the squared sum of a team's errors to be about 2.4 times what its game chances allow, with 21 to 40 games left.

Both are what one expects where a team's strength is not known for sure and does not stay put. The rating filter the forecast reads its strengths from already reckons with both: it keeps a doubt about each team, and adds a little to it after each game. The simulation of the rest of the season uses neither.

## What is tried

The same ratings, from the same filter with the same numbers, played out otherwise. Nothing of the filter is changed.

| Name | What it does | Fitted |
|---|---|---|
| **frozen** | The forecast as it is: every strength exactly as rated, staying there | nothing |
| **doubt** | Each simulated season draws every team's strength once, from the filter's doubt about it | nothing |
| **moving** | It is drawn, and then moves from each of the team's games to its next, by the step the filter itself adds: √0.004 of its scale, which is 0.82 points | nothing |
| **learned** | It is drawn, and moves at one of six paces: 0, ½, 1, 1½, 2 or 2½ times the filter's. Which one is chosen by the other seasons | one number |

A step is as likely up as down, and no simulated result moves it. A team's next game is played with the strength that was drawn, so the chance of the next game is the same at every pace. In the knockout rounds a strength stays where the table's last game left it.

That is all of it. There is no other candidate, no other parameter, and no other grid.

## What is counted

**One thing first: how many games a team has won when the regular season ends.**

- **The measure.** How far the spread of wins was from the number that came: the ranked score, in games, as [the frozen forecast is counted](reach.md). Lower is nearer.
- **Each season counts once.** The ranges of a season are averaged, and then the seasons are.
- **Three comparisons**, each with the frozen forecast: doubt, moving and learned. That is the whole family. Nothing else is called a result.
- **How "learned" is judged.** In each season by the pace that had the lowest score in the other seasons, each of them counted once. Of two paces that are as near, the slower. The season it is judged in has no say in it.

Told beside it, and not as results: how often the 80% range held and how much it was said to hold, how wide it was, each pace in each season, and the same by how many games were left.

**When.** At the moments the kept replays were made, and no others: the forecast of each team with regular-season games left, at each of those moments. 4,000 simulated seasons and seed 42, as the replays.

**What is left out, and decided now.**

- A moment at which the frozen forecast was refused or gave no range.
- A team with no regular-season game left at that moment.
- A range whose season is not over.
- A moment that one way of forecasting refuses is refused for all of them, and the count stops and says so. No moment is dropped for one way and kept for another.

## What counting past seasons can show, and what not

The four seasons that are kept, 2022–23 to 2025–26, were all looked at before this plan was written. The plan was written because of what they showed. **So every count of them is development**, and is labelled so wherever it is printed. It can show that the code does what it says, and whether the idea is worth a test. It cannot confirm anything.

Choosing the pace by the other seasons keeps a season from choosing its own pace. It does not make the seasons unseen: the idea itself came from them.

## The test that would count

It is not run here, and nothing of it is fetched.

1. This plan, the code that counts and the rules above are committed. By [the decision record](../research/decisions.md), they are also **pushed** before any new outcome is read for it. That needs a decision that is not made here.
2. The test is the NBA season of 2026–27, on games that start after the day the plan is published: the ranges of wins given at the moments the replay of that season makes, after that day.
3. The pace is the one the four seasons before it choose, fixed on the day of publication and recorded with the commit.
4. One count, when the regular season is over. No looking in between, no second pace, no other season put in its place.
5. Whatever it shows, no forecast is changed by it without a decision of its own. E1, its journals, its cohorts and its models are not touched by any of this, and E1's review is not before April 12, 2027.

## How to count the development

```bash
python -m statseye.engine.season dynamics --nba 2023 2024 2025 2026 \
    --plays .data/realtime/plays .archives/nba-plays-2025-26 \
    --from .archives/replays-v2.51 --code cdc6ebd2038c --into .archives/dynamics-v3.0
```

## What is not claimed

- That strengths that move are a better forecast. Nothing is counted yet as this is written, and what will be counted here is development.
- That the filter's pace is right, or that one pace fits a whole season. Teams change at trades, injuries and returns, and a step that is the same after every game knows none of that.
- That a wider range is a better one. A range can hold more often only because it is wider. That is why the measure is of the whole spread, and the width is told beside it.
- Anything about who wins a game. The next game's chance is unchanged by construction. The chance of a later game is counted from the simulated seasons, and `Strengths.chance` gives the chance of a team's next game only.
- Anything about soccer or tennis. Their forecasts are other formulas, and nothing moves in them.
- Anything about prices, or about the frozen E1 trial.
