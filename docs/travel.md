# A season gone by, from a day in it

[The application](application.md) · [What you believe](beliefs.md) · [A whole season](chronicle.md) · [A few predictions each week](challenges.md) · [Predict, and again a week on](weekon.md) · [Another history](otherwise.md) · [How you have done so far](record.md) · [A question without a name](blind.md) · [Several people](party.md) · [One place to predict from](predict.md) · [Every sport alike](yardstick.md) · [Over and over](replays.md) · [How far ahead it sees](reach.md) · [Module](../src/statseye/engine/season/travel.py) · [Tests](../tests/test_engine_season_travel.py)

It is noon on February 1, 2026. Golden State are eighth in the West at 27–23, with three games this week. Will they play in the first round? Say what you think, and what would change your mind. Then move the clock.

```bash
python -m statseye.engine.season travel --nba 2026 --keep .archives/rounds
```

It opens in a browser on this computer, on a port of its own (8770). It asks no network for anything. `--nba 2023 2024 2025 2026` opens four seasons side by side. The day you choose says which of them a round is of.

Two more seasons can be lived through in the same way, beside it or alone: `--soccer FOLDER` opens the Premier League of 2017–18, or with `--league` [any of five leagues of that year](coverage.md), and `--tennis FOLDER` the women's singles of the 2014 Australian Open, from [public archives](yardstick.md#the-seasons). A draw has no table and is over in two weeks, so it goes day by day, its players are suggested by how many sets they have lost, and only those who are still in it can be chosen. `--sport basketball` or `--sport soccer` opens a season that is made up, which needs no data. `--recorded SNAPSHOT` opens [what the service recorded](recorded.md), with the times and the corrections as they came.

## The clock

There is one clock, and it belongs to the application and not to the page. The records refuse to be read later than it (`Timed`), so this does not rest on any view remembering to ask.

| | What is held to the clock |
|---|---|
| Any view, page, link or question | refused if it asks for a later time. The refusal says where the clock stands and not when the season ended |
| The last day that can be chosen | is the clock's own |
| Games of a later round | listed once they have begun, as the archive has them |
| Games that were only set during the season | kept back until they begin: see below |
| Who has a name | told once a game with that person in it is over. Names come from saved play lists, so having one would say who was still to play |
| What was planned for a season that is made up | not told. It says which results will be corrected |
| The list of data, and what is kept by name | not shown. Neither goes by the clock |

This is checked by making a copy of the records with everything later taken out, and asking both the same: every view gives the same answer, at several moments, for a made-up basketball league, a made-up soccer league and the real NBA season. For the NBA the copy is made of the archive's own files.

## A round

1. **A day.** Any day of the season, or one of those listed, which are evenly spaced along the schedule.
2. **A team and a question.** Three teams are suggested by rules that look at that day's table and schedule and at nothing else: one near the middle of the table, the one with the most games that week, and one at the end of the table, where a week may change little. Where a game is known to be put off, a team it concerns comes first.
   Beside how far a team gets, two questions have a number in them, and that day's table gives it: whether the team wins as many games as it is on the way to, and whether it ends in its place of that day or better. So the number says nothing of what came.

   One game of theirs can go with it, any that is on the schedule that day, however far off.
3. **Do you remember how it went?** If you do, another day is offered. You can go on, and it is noted.
4. **Your chance, and what would change it.** A number or a range. No forecast is shown before that, anywhere in the application, unless you say that you would rather not answer. That is noted too.
5. **The forecast**, of the season as it was known that day, played out 4,000 times.
6. **Something to watch**, such as winning all of the next three. It is kept as those games. Asked a week later, "the next three" would be three others. Where a second source comes to list a game, it gets another name. It is found by every name it has been listed under, so it stays the same game.
7. **A few more each week**, if you like: some of that week's games and a rival, each with what it rests on, and [what came of them](challenges.md).
8. **The clock goes on**: to after the team's next game, by a day, by seven days, or to a day. You hear what happened, and are asked again before the new forecast is shown.

A game that is over can be [turned round](otherwise.md). The season with that goes on beside this one.

On the last day nothing new is asked, and where all of it is settled nobody has to answer before the forecast is shown. No chance is taken of a question that is settled: one is refused, and what is still open can be answered without it.

It can go back to any moment it stood at, begin again from the first day, or end. Another round is there for whoever wants one, and nothing asks for it.

## Cases to try

```bash
python -m statseye.engine.season travel --nba 2023 2024 2025 2026 --cases .archives/reach/cases.json
```

`--cases` takes a list of days, each with a team and a question. [How far ahead it sees](reach.md) writes one: forecasts that were far from what came, with as many others from as far ahead that were not. The page lists them in an order that says nothing and does not tell which is which. "Begin there" goes to the day and puts the team, the question and the game in. You answer first, as in any round, and then see the forecast of that day and what came.

**A case is practice.** Half of the cases are misses of the forecast, and of all forecasts few are. Whoever plays them is measured against days that were picked for how they came out. So a round on a case's day, with its team and its question, is kept as one, whether it was begun from the list or by hand. It stays one through another go, going back, another program and several people at one table. Its answers are told [by themselves](record.md) and are no part of how you have done. To measure yourself, begin on one of the days that are evenly spaced along the schedule, or take [a question without a name](blind.md): nobody looked at what came of those.

A case says what it was picked from: the code, the inputs, the number of seasons, the seed and the simulation. The forecast you are shown says whether it is that simulation or one made again with other numbers.

## What is kept

Every step is a line in `rounds.jsonl` in the folder given with `--keep`, and no line is ever changed. Without a folder it is gone when the application stops. A round is what its lines come to, so it goes on where it was left.

- An answer stays as it was given, with the moment it was of, wherever the clock goes after.
- It says whether the forecast had been shown by then, and whether you had been further on in that season, in this round or another. A round counts for that from when it is begun, since its first page has the table of that day. Only an answer with neither is one that was made without knowing.
- **Gone back, the page has nothing from later**: no answer, reason, mark, check or day's result. The steps keep all of it, and it is told again once the clock is there.
- Beginning again is a round of its own. The one before it stays, and what was said in it is told as far as the new one has come, to the same people and after they have answered.
- Another round on the same day is counted apart from one on a later day. A round counts once something was answered in it.
- **Every day something was said on is checked** when a round is taken up again, against the files that are here: every game that was listed, how each one that was over had ended, and which were called off or put off. One day that reads otherwise and the round is kept and nothing more is told of it. It used to be the first day and the last alone, and a result that was told wrongly for a while and then put right leaves both of those as they were. Rounds kept before games called off were part of the check are checked as they were made.

## Which season a round is of

The first line of a round says the competition, the season and whether it came from an archive or as it was recorded. Every line that moves the clock keeps a short digest of what was known that day. So a round goes on, is told of and is scored only where its own season is open, by files that say the same of the days it stood at. They are looked at no later than that, since what came after is still to be found out.

Open another season on the same folder and the round stays as it is. The page says that it is there, of which season, and that nothing of it is told. The record counts its answers as left out. It goes on when its season is opened again.

That somebody has been further on in a season counts whichever way its records came. Who won is the same in the archive and in the recording.

Rounds from before December 20, 2026 do not say their season. One is taken up where exactly one season here has every day it stood at, every team and every game it names, and where it was begun after that season was over or the season is made up. Otherwise it is kept, counted as something that was seen, and not guessed at.

Two windows on one folder cannot write over each other. The one that is behind is refused, and says to open the rounds again.

## Another result

Below the forecast any of the team's games can be put in the other way, as [everywhere](workspace.md). That is a season beside the one that happened. No answer can be given of it, the clock does not move in it, and "Back to what happened" leads to the same simulation as before, with the same ID.

## An example

Golden State from February 1 to February 8, 2026, 4,000 seasons, seed 42, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells:

| | |
|---|---|
| February 1: plays in the first round | 82.2% (3,288 of 4,000) |
| Wins all of its next three | 14.35% (574) |
| The question, if it does not | 81.0% (2,774 of 3,426) |
| What happened | lost 94–113, won 101–97, lost 99–105 |
| When the sweep was off | after the first of the three, known on February 4 |
| February 8: plays in the first round | 74.2% (2,969 of 4,000) |

Between 81.0% and 74.2% is how each game went, what other teams did, and what all of it says of how strong everybody is. The page says so and puts it down to no one of them.

## What the archive leaves out

- **When a result could be read.** It counts as known twelve hours after the game began.
- **When a date was set.** The dates are those the games were played on in the end. A game that was moved stands on its later date from the first, and the files do not say which were. So the archive has no week with a game put off, and none is made up for it.
- **When the last games were set.** Since 2023–24 two games of each team are only set in December, by how the cup's groups end. The files list them from October and do not say when they were set. They are kept back until they begin, and until then the page warns that the schedule is not complete, that the forecast leaves 60 places out, and that every record in it is short. From the day they have begun the forecast is the one the [application](application.md) gives, to its ID.
- **Corrections.** The files hold what was told last.

A snapshot of the recorded service (`--recorded`) has all four from the day it began, and says which day that is. A game whose result had not arrived by the clock is not known to be over. No forecast is made around such a game, and the page says of how many games that is so.

## What is not claimed

- That the forecast shown is what StatsEye would have said on the day. It did not exist. It is worked out now, from what is taken to have been known then.
- That it is any good. Nothing here grades it, or you.
- That a season one has lived through can be predicted afresh. Somebody who says that they remember nothing may still know who won. What is answered here is practice, and is kept apart from what is asked of people about [games still to come](pilot-two-people.md).
- That the suggested teams or days are a fair sample of anything.
