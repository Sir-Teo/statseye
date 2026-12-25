# A more accurate general forecast: how it is developed

December 25, 2026 · [Everything tried](log.md)

**This is development on seasons already seen. Nothing here proves a gain.** That would be for a test on leagues never opened. **It is over: nothing was taken, see [the log](log.md).** What follows is as it was written before the second set was read.

## What was known before

The forecast from scores alone sits near its best: some 60 changes tried on the [93 seasons](../owned/README.md) gave at most .0005 in log loss, the best single ones .0002 to .0005. Four were left, in the order of what they promised:

| | Change | Seen on the 93 seasons |
|---|---|---|
| A | **Fall back**: a gap in strength told for a game far ahead shrinks with the days until then. The filter lets strengths fall back only at a new season | games left, told early: −.0005. Points at the end, early: −.00025 of .0545 |
| B | **A small Elo beside the filter**, its chances mixed in with a weight of 10 to 15% | the next game: −.0002 |
| C | **New sides begin weaker** | the next game: under −.0001 |
| D | **A quick part of strength** that fades in weeks | the next game: −.0002, but it failed twice before |

They were chosen after looking, so their gains there are too large. That is why other leagues decide here.

## Two sets of seasons

- **To choose on:** the 93 seasons. Any number of a change is chosen with one sport left out at a time, and counted on that sport.
- **To confirm on, whole leagues or years that the 60 changes never touched:** soccer (3. Liga, Segunda Division, Serie B, Ligue 2, La Liga, Serie A, Championship), Australian football (VFL and AFL 1948 to 2007), ice hockey (NHL 1951 to 1966), baseball (American and National League 1982 to 1996, each by itself), American football (NFL 2001 to 2014), basketball (NBA 1980 to 2004, ABA, WNBA 2005 to 2013), volleyball (Bundesliga, men and women). All were read by earlier studies here, so they are seen, but not for any of A to D. Looked at once for each change that got through the first set, with its numbers as chosen there.

Every file is what a user would have: the season and the two before it. It is asked at a tenth, a quarter, half, three quarters and nine tenths of the season, and before each game. Nothing later is in what is learned.

## Measures

1. **The one that decides: log loss of who wins a single game.** Half of it is the game told with all results before its day, half is all games left told at each of the five looks. Mean over games, looks, seasons of a league, leagues of a sport, sports. A game that ends level where none is expected counts half for each side. Handball, with two seasons, is told and not counted.
2. **The points at the end:** the ranked score as a share of all points to be won. Beside it how sure the chances for first, last and the top quarter are, and whether the 80% ranges hold.

## What is taken

Set before the second set was read. A change is taken only if, on the second set:

- measure 1 is lower, with the whole 95% interval below nothing (seasons drawn again within leagues);
- more sports are better than worse, and none is worse by more than .0005;
- the points at the end are not worse by more than .0003 in any sport, nor worse on average;
- the 80% ranges hold no more than 1 point less than before, on average.

A change that touches only games far ahead, or only the next one, is held to the same rule. If two get through, the second is taken only if it still helps on top of the first. At most two are taken. If none gets through, nothing is built.
