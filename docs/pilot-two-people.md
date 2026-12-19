# Trying it with people

[Two people, one chance](between.md) · [What you believe](beliefs.md)

A guide for sitting down with pairs of basketball fans. The opening line:

> You both think Denver has a 50% playoff chance. Let's find out whether you actually agree.

It is a first look at whether people can use this. Eight pairs cannot show that people in general want it, or that anybody forecasts well.

## Before

Copy what the [live service](recorded.md) has recorded once, and open the application on the copy. Use the same copy for every pair, so that all of them see the same forecast:

```
python -m statseye.engine.season snapshot .archives/live-nba .archives/follow-nba .archives/pilot
python -m statseye.engine.season app --recorded .archives/pilot
```

The copy does not change the service or ask anything of the network. The folder it goes into has to be new or empty.

Then Predictions, "The two of you". Try it once alone, with a team you will not use. Choose two teams, one for each round. Have paper ready: the page keeps nothing.

## With each pair

Each pair does two rounds, with a different team in each. In a **forecast first** round they see StatsEye's plain figure under "What is predicted" before anything else. In an **explanation first** round they go straight to "The two of you".

| Pairs | First round | Second round |
|---|---|---|
| 1 to 4 | forecast first | explanation first, other team |
| 5 to 8 | explanation first, other team | forecast first |

1. **Apart.** Ask each in private how likely it is that the team makes the playoffs, and what would change their mind. Write down their own words only if they agree to it.
2. **On the page, one at a time.** The other one looks away. Each takes, changes or turns down what is suggested. Do not help or explain. Note where they stop.
3. **Before they compare.** The page waits at "Both of you are done". Ask each, apart, the three questions below. Do not prompt.
4. **Together.** Start a clock. Can they settle on one result to go by within 90 seconds?
5. **At the end.** Ask whether they would want to look again once that result is in. Ask this apart from everything else, and do not offer to remind them.

The three questions:

- Which number came from you?
- Which one did StatsEye suggest?
- If the team falls short, what did you actually commit to?

## What to write down

| | How |
|---|---|
| Could say the two explanations back in their own words | yes or no, and the seconds it took, of 90 |
| Told their own number from StatsEye's | how many of the three questions were right, unprompted |
| Found something they had not known they disagree on | yes or no, and what |
| Settled on one result within 90 seconds | yes or no, and which |
| Named a game they now want to watch | yes or no, and which |
| Wants to look again | yes or no, apart from the rest |
| Came back, on a second occasion, without being asked | later |

These are good outcomes too, and are counted as such:

- **Neither story fits.** They turn both down and stay with the chance alone, or give a reason of their own.
- **We agree.** The page finds nothing that tells them apart, or they find that out by talking.

## What to look for

Write the mark down before the first pair: **six of the eight pairs** get through both rounds, tell their own number from the suggested one, and settle on a result or on one of the two outcomes above. Below that, what to change comes first, and nothing is built to keep people's forecasts. At or above it, the next thing to see is whether they come back.

Look at the two orders apart. If a plain figure first pulls people's own chances towards it, that matters more than which order they liked.

## What to tell them

- StatsEye's figure is a forecast from simulated seasons. It can be wrong, and so can they.
- A suggestion is worked out from their number. It is not what they think until they say so.
- Nothing they type is kept.
- Nobody wins. One result does not show who was right.
