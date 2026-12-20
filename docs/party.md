# Several people on one round

[A season gone by](travel.md) · [A few predictions each week](challenges.md) · [Comparing them](../src/statseye/engine/season/party.py) · [Tests](../tests/test_engine_season_party.py)

Two to six people can play a round of [a season gone by](travel.md) together, at one screen. Everybody has the same day before them, the same table, the same schedule and the same questions. Each of them answers without knowing what the others said.

Choose "Several of us play" when you pick the team, and give everybody a name. Each of you says for themselves whether they remember how that season went.

## Taking turns

1. The page asks who is next. Whoever it is presses their name, and the others look away.
2. They give their chances, or say that they would rather not.
3. The page says that they have answered, and no more.
4. Once everybody has, all the answers and the forecast are shown together. The clock can go on.

The application keeps it so, and not the page: until the last of you has answered, no view and no refusal has anything of what somebody said (`Round.sealed`). An answer that is given stands. It cannot be changed before the others have answered, and another one after that counts as given with knowledge. Each day is closed on its own. If one of you has not answered a day, what the others said of it stays closed for good, however far the clock goes on and however often the rounds are opened again. To say that you would rather not is an answer. If the round is ended before everybody has answered, it is never shown.

What was said in another round is told only to the same people, only as far as this round has come, and only once all of you have answered here. Anybody else is told nothing of it.

The steps are in `rounds.jsonl` in the folder given with `--keep`, as they were typed and under your names. Whoever opens that file can read them. Nothing is sent anywhere.

## What each of you knew

Having been further on, or having seen the forecast of that day, goes by name. If Ana has played that month before, her answers are marked and Ben's are not. Somebody who plays alone gives no name, and may be any of you, so what was seen in such a round counts for everybody.

Use the same name each time. It finds [how you have done so far](record.md) over all the rounds you played with others.

## Side by side

For each prediction the page shows what everybody said, what they went by, what the forecast of that day was and what happened. Each of you can say whether it went the way you had reasoned. It also says where you were furthest apart on one day, whatever came of it.

## Who was nearer?

The score is the [same as for one person](challenges.md#the-score). It is compared only over the things that all of you gave a chance for, as one number, on the same day and before you could know better. If one of you passes on the hard ones, they count for nobody.

That somebody was nearer than somebody else is said only over 30 such things or more, and where the difference is three of its own standard errors. With six people there are fifteen pairs to look at. If all of you are equally good, the page says it of some pair at most about one time in twenty. Until then it says that it is too few, or no more than luck.

**The mean of what you all said** is scored as well. It is never worse than you are on average: that is arithmetic, and it holds for any group and any outcome. It can be worse than the best of you.

## What is not claimed

- That whoever is ahead is better at it. Several predictions a week are about one team and one season, so they are fewer separate trials than the page counts.
- That the answers are independent in every way. Nobody is told what the others said about this day, but you have seen the same forecast for the last one and have talked since.
- That nobody looked. The page asks the others to look away, and can do no more.

Playing from two computers is not built.
