# Trying it with people

[Two people, one chance](between.md) · [What you believe](beliefs.md)

A guide for sitting down with pairs of basketball fans. It opens with a question, and not with a number:

> What chance do you give this team of reaching the first round? A range is fine. Which result, if any, would change your mind?

Do not say 50%, and do not say that they agree. If they turn out to differ, let them find it.

It is a first look at whether people can use this. Eight pairs cannot show that people in general want it, or that anybody forecasts well. The page stays as it is until all eight are done.

## Before anyone sees a forecast

Copy what the [live service](recorded.md) has recorded, and open the application on the copy. The folder is named for the day it was made:

```
python -m statseye.engine.season snapshot .archives/live-nba .archives/follow-nba .archives/pilot-20261220
python -m statseye.engine.season app --recorded .archives/pilot-20261220
```

The copy does not change the service or ask anything of the network. The folder it goes into has to be new or empty, so no copy is ever written over. Keep every one. Write the simulation shown under "What it rests on" at the top of each sheet, and when the copy was made.

- **One copy for all eight pairs** is best, since all of them then see the same forecast. It knows nothing of what comes after it. So hold every session before the next game of either team begins, or a pair may choose a result that is in already. Where one does, write that down: it had nothing to come back for.
- **Where the sessions take several days**, make one copy on each of them. With two days of four pairs, take 1, 3, 5 and 7 on one and 2, 4, 6 and 8 on the other, so that each day has all four orders. Tell the days apart in what you report.
- **Make a copy in the morning, once the results of the night before are in and before the first game of the day.** For up to four hours after a game should have begun, a copy that has heard nothing of it plays it as still to come, and the comparison does not say so. After that it makes no forecast until the result is in.

The version for the pilot is tagged `pilot-two-people`. While the application is still that version, this prints nothing:

```
git diff --stat pilot-two-people -- src/statseye/engine
```

- **Two teams**, each with many seasons both ways, so that neither is close to 0 or 100%. Every pair gets both.
- **One wording**, read out the same to everybody: "reaches the first round, also by way of the play-in".
- **Numbers for names.** Give each pair a number beforehand. Use no real names, on the page or on paper.
- Go through it once alone, with a third team.

## The order

Which team comes first, and which way round, are balanced apart from each other, so that neither can be mistaken for the other.

| Pairs | First round | Second round |
|---|---|---|
| 1, 2 | Team A, forecast first | Team B, explanation first |
| 3, 4 | Team A, explanation first | Team B, forecast first |
| 5, 6 | Team B, forecast first | Team A, explanation first |
| 7, 8 | Team B, explanation first | Team A, forecast first |

**Forecast first:** once both have given their own chance, show StatsEye's plain figure for that team under "What is predicted", and then "The two of you". **Explanation first:** go straight to "The two of you". Both see StatsEye's figure in the end. What differs is when.

## With each pair

1. **Apart, before any number is shown.** Ask each in private, for both teams, for the chance and the result that would change their mind. Write it all down before the first round, so that nothing they see in it touches what they say of the second team. If they change it later, write that down beside it.
2. **On the page, one at a time.** The other one looks away. Each takes, changes or turns down what is suggested. Do not help or explain. Note where they stop. If they now give another chance than the one on paper, write down both.
3. **Before they compare.** The page waits at "Both of you are done". Ask each, apart, the questions below. Do not prompt.
4. **Together.** Press "Show us both" and start a clock. Ask: "Can you pick one result to come back to, or is there a reason you would not?" Stop at 90 seconds.
5. **At the end.** Ask apart from everything else whether they would want to look again once that result is in. Do not offer to remind them.

Between pairs press "Begin again", and stop the application and start it anew if nothing of the last pair should be left in its memory.

## The sheet, one for each pair and round

Pair ___ Round ___ Team ___ Order ___ Simulation ___ Observer ___

| Asked in private | First | Second |
|---|---|---|
| Their chance, or range, before anything of StatsEye's is shown | | |
| Other forecasts they saw on the page | | |
| The chance they gave on the page | | |
| The result they wanted to talk about | | |
| Which number came from you? | | |
| Which number did StatsEye suggest? | | |
| What did you accept about the results to come, if anything? | | |
| Could they turn down or correct what was suggested? | | |

Hold each answer against what they did on the page. Somebody who stayed with the chance alone is right to say that they accepted nothing about the results. What somebody turned down is never counted as theirs.

| Together | |
|---|---|
| Seconds, of 90 | |
| How it ended | a result · we agree · neither story fits · not settled |
| Would watch a game for it | |
| Said, unasked, that they had expected to agree, or to differ | |
| Where the page misled them | |
| In their own words, with their leave | |
| Wants to look again | |
| Asked for another look on another day, unasked | yes · no · no chance to yet |
| Asked something else about the season, unasked | what they asked · seen on the page before: yes · no · not known |

**We agree** and **neither story fits** are good outcomes too. But it has to be the pair that says so. A page on which nothing tells them apart does not show that they agree: ask both what they mean.

If the page says that they are not compared at the same chance, one of them can press "look at it there, alone". That is a new answer, and they may turn it down: "Keep my original answer" takes them back with nothing changed. Write down which of the two they kept.

## What counts

Write this down before the first pair. A pair passes if both finish both rounds, and in both rounds

- each tells the number they gave from the one that was suggested,
- each says rightly what they accepted, if anything, and
- together they come to a result, to agreeing, or to neither story fitting, within 90 seconds.

**Six of eight pairs** is the mark. It is about whether people can use this, and nothing else. Below it, what to change comes first, and nothing is built to keep people's forecasts.

- Where something breaks, that round has failed. Write down what broke.
- A question that was not asked is written down as missing, and not as right or wrong.
- Coming back is told apart from the mark. Until somebody has had a way to come back, and a day to do it, there is no rate to speak of.
- A new question is told apart from coming back. "Can Denver win it all?" is one, whether or not they ask to use StatsEye for it. One contact can be both.
- Look at the two orders apart, and at the two teams. If seeing the plain figure first pulls people's later chances towards it, that matters more than which order they liked.

What would say the most is somebody, unasked, telling you that they thought they agreed, see now why they do not, and want to watch the next game to find out.

## When somebody comes back

Ask what brought them before showing anything new. Then keep two things apart:

- **What was believed then.** Open the copy of their session, and use their sheet with their leave. The application keeps no answers, so what they said is on the sheet only.
- **What is known now.** Open a copy made that morning beside it, with `--port 8766`, and say when each was made. The first is never shown as today's forecast.

Do not suggest another prediction. Write down if they want to make one.

## What to tell them

- StatsEye's figure is a forecast from simulated seasons. It can be wrong, and so can they.
- A suggestion is worked out from their number. It is not what they think until they say so.
- Names and what they write in their own words stay on the page, and are gone when it is closed. Chances and reasons go to the application on this computer. It writes none of them down, and may hold them in memory until it is stopped.
- Nobody wins. One result does not show who was right.
