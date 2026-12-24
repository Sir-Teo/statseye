# A question without a name

[A season gone by](travel.md) · [Predict, and again a week on](weekon.md) · [How you have done so far](record.md) · [How far ahead it sees](reach.md) · [Which questions it answers reliably](trust.md) · [How it is worked out](../src/statseye/engine/season/blind.py) · [Tests](../tests/test_engine_season_blind.py)

Somebody who knows how a season went cannot show how well they see ahead in it. So here you are not told which season it is, who it is about or what day it was. You are dealt a question and give a chance. Then you are told one more thing and can move it, and so on. At the end you are told who it was if you like, then what the forecast said, and then what came of it. After that there is another one, if you want it.

```bash
python -m statseye.engine.season travel --nba 2023 2024 2025 2026 --keep .archives/rounds
```

Then open the tab "Blind round". `--soccer` and `--tennis` add [other sports](travel.md).

## What you are told, and when

| | One game | Where a season ends |
|---|---|---|
| 1 | Who is at home, how many days it is until the game, and how many each side plays before it | How many games the team has left. In a knockout, how many are still in |
| 2 | What each has won and lost, and its place | The same, with the whole table and no names in it |
| 3 | The last five games of each: by how much, where, and how much the others had won | The same |
| 4 | How much each wins by, at home and away, and how good those were whom it met | The same |
| 5 | | The games to come: how many, how many at home, and against whom |
| then | Who it is and when it was, if you want to know | |
| then | What [the forecast](reach.md) of that day said | |
| last | What came of it, and the score of every chance you gave | |

You give a chance after each, or pass. "That is my last word" goes straight on to the end. What a sport does not have is left out. An answer stands once it is given, and there is no way back. It is played alone.

A question about a game is whether one side wins it. A question about a season is what is still open for that team on that day: as many games as it is on the way to, its place or better, the postseason, or something that is decided by a place close to its own.

## Nobody picks what is dealt

A number is drawn for each question. It decides which season, then which day, then which team or game, and it looks only at what was known on that day. The number is written down with the question, so anybody can deal the same one again and see that nobody chose it. Whether something came about has no part in it. What the end of a season is looked at for is whether the records have an end to the question at all, for every team alike.

One game is dealt once, and so is one team's season. Days that you have been past in an open round come last.

## What is hidden

Until you are told the names, nothing that is sent to the page has a name, a date, a season or an identifier in it. The rest of the application shows nothing while a question is on, since it could say who it is about. The forecast's own identifier is told with the names.

The numbers themselves can give it away. A team that has won 33 of 36 is not hard to guess. So before you are told anything that came later, you are asked whether you knew who it was. Where only one season of a sport is open, the page says that you know which one it is.

## What counts

The score of a chance is its squared distance from what came: 0 is best, 1 is worst, and 50% always gets 0.25.

Under the question is how you do over all of them: your score after each thing you were told, and how much nearer each thing brought you, over the questions that have an answer before it and after it. It says that something brought you nearer, or further away, only over 30 questions or more and where the difference is three standard errors from nothing. Below that is how often things came about when you said so much, with one chance for each question: the last you gave without the names.

Left out, and counted as left out, are answers

- where you knew who it was or had a guess, and after the names also where you remember how it went;
- of a day you had been past in an open round, or whose forecast you had seen there;
- of a question you left before you said whether you knew;
- of a game that was called off;
- of a season that is not open here, or that other files have otherwise.

What you were told of a team here, knowing who it was, counts as known in [your other rounds](record.md) of that season: what came of the question, and the forecast of that day. Where a season ended for one team also says something of where it ended for the others, so that counts for every team. Go on without the names and nothing is spoiled.

## What is not claimed

- That the names are safe. They are not sent, but somebody who follows a sport will recognise some teams by their numbers, and only they can say so. Nobody checks what they say.
- That this measures how good you are at the sport. It is of games and seasons drawn from a few archives.
- That the questions are separate trials. Two teams of one season, or two games of one night, share what happened to both. The limits that are shown are those of separate ones.
- That what is told helps in the order it is told in. What the third thing is worth is what it is worth after the first two.
- That the forecast is as sure as it should be. Over four NBA seasons it was [far too sure](reach.md) of where a team would end while many games were left. That was [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). The ranges of wins of the one since then are wider. Over the same seasons they [held 81% where they said 85%](../research/doubted/README.md), so it is a little too sure still. Where [what was counted](trust.md) gives reason to be wary of a question, the page says so under its forecast.
- That the forecast is right where it differs from you. Its score stands beside yours for each question, and the two are never added up and compared.
- That the forecast was issued then. It is worked out again now from what was known on that day. When each result of an archive could be read is an estimate.

A folder of rounds that has such questions in it can be opened by this version and later ones, and not by earlier ones.
