# How you have done so far

[A season gone by](travel.md) · [A few predictions each week](challenges.md) · [A question without a name](blind.md) · [One place to predict from](predict.md) · [How it is worked out](../src/statseye/engine/season/record.py) · [Tests](../tests/test_engine_season_record.py) · [How your judgment is changing](develop.md)

One answer shows nothing. If you say 70%, you are to be wrong three times in ten. So this looks at all your answers together, over every round in the folder given with `--keep`, and only against your own words: had each thing come about with the very chance you gave it, how many would have?

It stands under the days to choose from, between two rounds.

## What counts

- **The first answer to each thing**, given before the forecast was shown and before you had been further on. A forecast of the same day that you saw in an earlier round counts as seen. So does what you were told of that team with [a question without a name](blind.md), once you knew who it was about.
- **Once all that it is about is over.** Two defeats settle "two of their next three" before the last game is played, and two wins do too, but for some questions a "no" is there weeks before a "yes" could be. To count each as soon as it is settled would count the disappointments first.
- **One game once.** A game that two rounds asked about is one trial.

- **What was open when it was answered.** Older rounds can have a chance given of something that was settled by that day. It is in no score, and in none of the tables.
- **What can be told.** Answers of a round whose season is not open here are left out, since [another season](travel.md#which-season-a-round-is-of) would grade them by its own results. So are those of a day that somebody else in the round has not answered.

- **No case that was picked for how it came out.** [Cases to try](travel.md#cases-to-try) are half misses of the forecast. Answers to them are listed under "Cases you tried", with a score of their own that says nothing of how good your chances are. They are in no other table. A round that was kept before rounds said where their question came from is a case where it is one of the cases that are here. Where nothing tells, its answers count as before, and how many such there are is said.

How many answers are left out, and why, is told each time. While the clock stands at an earlier day, rounds that went past it are left out as well, since they would tell what is to come.

## When you said so much

Your answers by the chance you gave, and how many of each came about. "Chance alone leaves" is worked out exactly from the chances you gave: were they right, the number would fall inside it 19 times in 20. With seven answers of about 30% that is 0 to 5. So seven answers say next to nothing, and the page shows that and does not hide it.

## Does something keep going wrong?

| What is looked at | Over |
|---|---|
| All of them: how often you were on the right side | 30 answers or more |
| The same, when you were at least 90% sure | 10 or more |
| The team you follow has the week you were asked about | 10 or more |
| The better team wins, in the lopsided games | 10 or more |
| The side at home wins | 10 or more |
| How often you were right going by each of the six things an answer can rest on | 10 or more each |

Whoever looks at eleven things will find one that looks odd by luck. So the doubt is shared out over all that are looked at: with nothing wrong at all, the page says of something that it keeps going wrong at most one time in twenty. This also means that a small habit takes many answers to show. "Nothing stands out" is not "nothing is there".

## How far news moves you

This is of what you answered more than once, such as the question of the season itself, week after week. Once it is settled, the last step is from your last chance to what came.

Somebody who takes each piece of news for what it is worth moves, on average and in squares, by exactly as much as the doubt goes down. This holds for whatever they believe. Moving further is what making too much of news looks like, and less is what making too little of it looks like. It is said only where the two are three standard errors apart, over ten things or more. You will have seen a forecast between two answers, so it is of you with the forecast.

## The rest

- **The score** is the mean of the squared differences, beside what chances like yours would score if each of them were right. The gap between the two is what being off costs. Always saying 50% scores 0.25.
- **Ranges** are told apart: how wide, and how many they allow for before any luck. They enter no table, since no number in a range is yours.
- **As you reasoned?** How often you were right for the reason you gave, right for another, and wrong with a good one.
- **Where you were furthest off**: the five worst, with what you wrote then.

## What is not claimed

- That this measures how good you are at the sport. It is of a few games that rules picked, in seasons that are over, some of which you may remember.
- That your answers are separate trials. Several a week are about one team, and whatever that team's season turned on is in all of them. The limits are those of separate ones, so they are too narrow where that matters.
- That something which stands out is why you were wrong.
- Anything about the forecast. It is not scored here and you are not compared with it.
