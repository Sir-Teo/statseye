# A season on one page

[A night on one page](dashboard.md) · [A projection kept up to date](timeline.md) · [Seasons](seasons.md) · [Replay](../src/statseye/engine/season/chronicle.py) · [Page](../src/statseye/engine/season/chronicle.html) · [Tests](../tests/test_engine_season_chronicle.py)

A whole season is replayed from its first day. Each day is projected from what was known that day, and every change is put down to the results that made it.

```bash
python -m statseye.engine.season year --out year
```

This needs no data and no network. It invents a season of four teams, plays it to its title, and writes `year/season.html` and `year/season.json` in a few seconds. `--size nba` invents one of thirty. Open the page and press Play, or move the day.

A past season of the NBA comes from the local archive and the saved play lists:

```bash
python -m statseye.engine.season year --season 2026 --out /tmp/season
```

It took 13 minutes here and 3 GB of memory, with 4,000 simulated seasons a day for 237 days, and the page is 9 MB. `--until 2025-12-01` stops sooner. Keep what that writes out of the repository. It holds a source's data.

**The page is a replay and grades nothing.** It shows what would have been projected, and never says how good that was.

## What it shows

| View | Question |
|---|---|
| Projected table | where everyone is heading, and the chance of each place |
| Title race | how the chances moved, and which results moved them |
| The week's games | which games and which possessions mattered most |
| Others' results | who gained from whose defeat |
| Playoff routes | how far a team goes, whom it would meet, how its season ends |
| What if | the next games put in either way, and the week's results turned round |
| Trace a chance | from a probability to the simulated seasons, the matchups, the games, the possessions and the recorded actions |
| What was known | the news of the day, what was missing, what was corrected, and how far to trust it |

A day shows what was known at noon of that day by the competition's clock. What was found out later is shown in one place, under "Found out since", or beside a warning that it was not known then. Stopping the replay at any day gives the same answers for every day before it, and a test holds it to that.

## Why a chance changed

Between two days the results are put in one at a time, in the order they were told. `Records.results` reads them from the ledger, so one that was corrected before anybody looked is there as it was first told, and each correction is a piece of its own. What a game did is then the same whether the season is looked at once a day or once a minute. A game whose end is taken back, by its play list, a scoreboard or the schedule, has no result until it is told again. One that no source lists any more is out of the season from that moment, and back in it when it is listed again. Both are steps of their own, with their times, also when nobody looked in between. Where a source gives a result, what its play list came to some minutes before counts only if it was the same. Each result has two parts.

- **By the table.** The season is played again with that result in it and every other game as likely as before.
- **By strength learned.** The strengths are read again with the result known, and the season is played once more.

The season is played again from the same random numbers, so the parts add up to the whole change, from any day to any other. Whatever else changed, such as a new date, comes last and is named. In another order the parts could differ a little. A test plays a sample of them from nothing and finds the same numbers.

A result is also put in the other way, with the same score to the other side. That gives "had it gone differently", and what a game was worth. It is by the table alone.

A possession is worth how far it moved its own game's chance, times what that game's result was worth. That leaves out what the possession said of the two sides. A possession that ran out of time has the end of the period to its name.

## What is asked when

The chances, wins and seeds are asked every day. The places, routes, opponents and next games need the season played again many times. They are asked every seven days and on the last, and each view says from which day its answer is. `--look 1` asks every day and takes much longer.

## What is not claimed

- The chances are the repository's rating filter, `Strengths.learned`, with the parameters it has had all along. It begins with the season before and knows of no injury, trade or rest. Nobody has tested whether these chances come true.
- The chance inside a game is of another kind: the same ratings turned into possessions by a formula, with no doubt about them. So it can begin a game a few points from the season's own chance. The page says so.
- A past season's files were saved later. A result is taken as known twelve hours after the game began. Dates are those the games had in the end. No correction can be shown, since only the last word was kept.
- A game without a saved play list is traced to its result and no further. The page says how many there are. `--plays` takes several folders, the first first, so lists saved later can be kept apart from older ones.
- Where a play list and the result on record disagree on the score, the page says so. The projections go by the result.

## In code

```python
from statseye import Ledger
from statseye.engine.season import chronicle

with Ledger("year.sqlite") as ledger:       # a new one, for this season alone
    year = chronicle.invented(ledger)
    projector = year.projector(draws=4_000, seed=42)
    body = chronicle.gather(year, projector, focus="Corran")
chronicle.save(body, "year")
```

`year.planned` says what was made to go wrong: a result with its sides the wrong way round, put right four days later, a score two points out for a day, a result not heard of for two days, and a game put off. While the result is missing nothing is projected, and the page shows a gap. The same records give the same document, under the same ID.

In the document, `steps` holds each piece of news with a row for every team it moved: the team's place in `teams`, then in millionths the part by the table, the part by strength, the other way, and the two sampling errors.

One piece of it is useful alone:

```python
from statseye.engine.season.questions import opponents

opponents(future, "CLE")["conference_finals"].by[0]   # whom, how often, and how often it comes through
```
