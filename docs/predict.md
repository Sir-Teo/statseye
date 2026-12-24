# One place to predict from

[The application](application.md) · [Which records it takes by itself](sources.md) · [A season gone by](travel.md) · [A question without a name](blind.md) · [How you have done so far](record.md) · [Which questions it answers reliably](trust.md) · [Asking in words](ask.md) · [Module](../src/statseye/engine/season/predict.py) · [Tests](../tests/test_engine_season_predict.py)

Tomorrow's games, a game that is on, how a season ends and seasons gone by are predicted from one page. You say how likely something is. Only then are you told what the forecast says of it, and once it is over, how near you were.

```bash
python -m statseye.engine.season predict --nba 2027 --past-nba 2023 2024 2025 2026 --keep .archives/mine
```

It opens in a browser on this computer, on a port of its own (8780), and asks no network for anything. Without any data, `predict --past-sport soccer --sport basketball` has an invented league with two games on and an invented season gone by.

| What is on now comes from | |
|---|---|
| `--nba YEAR` | the local archive of the season that is being played |
| `--recorded SNAPSHOT` | [what the service recorded](recorded.md) |
| `--watch FOLDER` | the latest pin that [a watch published](published.md) |
| `--sport NAME` | something made up, in basketball, soccer or tennis |
| `--auto` | [whatever is kept here that heard the latest](sources.md), with every season gone by that is here. The page says which records it took and how old they are |

## What is on the page

| | |
|---|---|
| What do you expect? | anything that can be said in words, such as "Denver beats Boston" or "Corran wins the title", with a chance and, if you like, a reason |
| On now | each game that is on, with its score |
| Next games | a day at a time, up to seven days that have games |
| How the season ends | for any team: how far it gets, how many games it wins, and its place. The numbers in these come from that day's table |
| Seasons gone by | the way to [a round behind a clock](travel.md), to [a question without a name](blind.md) or to [a team on a day, and again a week on](weekon.md) |
| What you said | all of it, the latest first, with what came |
| How you have done | by what it was of |

Beside everything stands [how far the forecast can be relied on](trust.md) for a question like it. That tells no chance, so it is there from the start.

Fill in as many as you like and keep them in one go. All of it was then said before any of it was told. "Just tell me" shows the forecast of one thing without a chance of yours.

The same from the command line, which prints the page and stops:

```bash
python -m statseye.engine.season predict --sport basketball --keep .archives/try --call "Alder Bay beats Corran" 60% --call "Dunmere wins the title" 25%
```

`--show` tells a forecast without a chance, `--list` only prints, and `--json` gives what the page is drawn from. `--now MOMENT` reads the records only up to a day, to try it out on one that has passed.

## What a chance is taken of

Only of what nobody here can know yet.

- The records have to have it open. A game that is over, a round that a team is in or out of, and a game that was called off are refused, with why.
- **The clock on the wall counts too.** Where the records are a day old, a game that has begun since is open by them and over in the world. No chance of it is taken. How a season ends is open until the last game listed has begun.
- A game that is on needs something heard of it in the last 15 minutes. An archive has none, and says so.
- **Records are as old as what they last heard.** A copy made a minute ago of a source that stopped days ago carries a new time and old news. So the page counts two things apart: games that have begun since the records were made, and games that should have begun by them with no word. Where there are any of the second, it does not say "no game is on". It says that this is not known. The last moment anything was heard of any game is told beside it.
- A game that was put off, with no new day yet, has neither begun nor gone missing. No chance of it is taken until it has a day.
- Of something made up there is nothing to know, so there only its own clock counts.

An archive can end with a night of which some results are not in it yet. Nothing can be forecast from there. The page then opens at the last noon by which nothing was missing, says which day that is, and how many games have begun since.

What can be said: who wins a game, who gets how far, who wins the title, how many games somebody wins at least, and in which place or better they finish. The results alone settle each of these. Anything else is [asked](ask.md) and not predicted.

## What counts

The first chance you gave of a thing counts. It does not where

- its own forecast had been told before it, on whichever day,
- a forecast of that day had been told by another page, since any of them may tell it. For a game that is on this goes by the minute,
- something else of the same team's season had been told that day, where it is about how that season ends. That includes what the page tells by itself: once you asked of a team, opening the page on a later day shows that team's forecast of that day, and from then on it has been told. Another team's is as open as before,
- later results had been looked at, here or in [a round](travel.md) of the same season, or
- the game had begun, by what is known of its start now.

The page is always of now, whatever moment was selected elsewhere. It tells what came of things until now, and that is the moment it is written down at.

So everything can be looked at freely. What you say after looking is kept, with the reason why it does not count. A chance given again is kept too. A game is one thing, whichever side you said it of.

Once the results are in, each chance is scored by how far off it was, squared, as in [a round](challenges.md): 0 is best, and always saying 50% gets 0.25.

**Four rows stand side by side and are never added up**: games before they began, games that were on, how a season ends, and seasons gone by. They are not alike. How a season ends has no mean score, since many things hang on one end and they are not many trials.

## Two sides of one program

What is on and what has gone by are two applications in one program. The seasons gone by are under `/past/`, with their own clock and their own rules, and nothing of them is worked out twice. A season is either on or gone by. To give one as both is refused, since the one would tell the end of the other.

While a question without a name is on, this page says only that. Everything else of the seasons gone by would be a hint.

## What is kept

Every step is a line in `calls.jsonl`, beside the `rounds.jsonl` of the seasons gone by, with the moment the records stood at and the time of day. No line is ever changed. Which pages were looked at is written down as well, once for each day, since that says what a later chance is worth. Several programs can keep to one folder. Without `--keep` it is gone when the program stops.

Each forecast the page tells again by itself, at a later moment than it was last told at, is a line too (`told`). A look says which page it was and the moment that page showed. Lines kept before this was so carry no `format`. A chance in them about how a team's season ends, given on a later day than something else of that team was asked, is marked: the page would have told that day's forecast if it was open, and nothing says whether it was. Such a chance is kept, left out of every score, and counted by itself.

The simulation has the ID that the [application](application.md) gives it for the same moment, and every figure is the one that Ask gives.

## One game, one chance

Who wins a game of the table is told by the chance the game is played with in every simulated season. Where each season draws its own strengths, as for [the NBA](seasons.md#keeping-the-doubt-about-each-team), it is the chance over all of them, and the page says so. It is not counted out of the seasons. So it is the same figure on this page, where [anything is asked](ask.md), in [predictions](predictions.md) and in [a round](travel.md), however many seasons were drawn, and it is the figure [a forecast of a game is held to](reach.md). The count of seasons is given beside it where anything is asked.

This holds where one winner is asked of and nothing else: nothing given, nothing put in, nothing asked together. Those are counted over the seasons as before, and so is a game of a later round, which may not be played, and any game where the strengths are drawn anew for each season by a provider that gives no chance over all of them.

## Faults that came to light

After the first review of this page:

- The page told the forecast of today for whatever was asked of on an earlier day, and did not keep that it had. A chance given afterwards of the same team's season counted as said without knowing. Every forecast it tells is kept now.
- The page shows results until now, and was written down at the moment that was selected, which can be earlier. So later results could be seen and a chance given after them still count. It is written down at the moment it showed.
- A new copy of a source that had stopped said "no game is on" with three games past their start and nothing heard of them. That is not known, and is said so.
- A game's chance was a count of simulated seasons here and the direct figure where forecasts are graded. At 4,000 seasons they were up to 1.75 points apart, by sampling alone. It is one figure now.

Before that:

- The word for how reliable an answer is went by how far ahead the next game of two teams was, also where a later day was said. `beats(A, B, "2027-03-01")` now goes by that day.
- A round gone by counted as seen only once its question was settled. So one could begin on a later day, look at its table, begin again on an earlier one, and have that count as said without knowing. It now counts from when it is begun. What was kept before is read by the new rule, so such an answer is no longer counted.

## What is not claimed

- That you or the forecast is better. The page gives no score of the forecast and sets none beside yours. [What its forecasts were worth](trust.md) was counted in seasons gone by.
- That you had not seen a forecast. What another program, another folder or another site told you is not known here.
- That the time is right. It is this computer's clock.
- That the records are fresh where nothing looks missing. On a day without games a source that stopped reads the same as one that runs. The last moment anything was heard is told, and the rest is yours to judge.
- That an older chance marked as unsure was helped. It may not have been. Nothing kept then says.
- That a score says much. Below 30 answers it is mostly luck, and games of one night hang together.
- That it is live by itself. It reads records that something else made. Nothing here polls a source, and it starts no service.
- Anything for [the study of eight pairs](pilot-two-people.md). What is said here is one person's, and is kept apart from it.
