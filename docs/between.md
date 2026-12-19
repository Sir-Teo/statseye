# Two people, one chance

[What you believe](beliefs.md) · [Trying it with people](pilot-two-people.md) · [Everything predicted](predictions.md) · [The application](application.md) · [Module](../src/statseye/engine/season/between.py) · [Tests](../tests/test_engine_season_between.py)

Two people both say 45%. They may not agree: one may think a good run is coming, and the other that it will not take one. This finds out whether they do, and the first result to come that would show it.

It is under **Predictions**, "The two of you", on one screen that is handed over. The same is served at `/api/between` and from a program:

```python
app.answer("between", s, thing="Brinmouth wins the title",
           one='{"chance": "45%", "holds": "soon"}',
           two='{"chance": "45%", "holds": "yours", "because": "Brinmouth wins its next game", "sure": "90%"}')
```

## How it goes

1. The first says what it is about, their chance of it, and in their own words what would change their mind. Only then is StatsEye's own figure shown.
2. What [would have to be true](beliefs.md) for their chance is set out as suggestions, each marked as StatsEye's. Each can be taken ("I think so too"), changed ("Change it") or turned down ("I do not think so"). They can give a reason of their own instead, or stay with the chance alone ("Only my chance").
3. The screen is cleared and handed over. The second does the same, and sees nothing of the first. Then it waits until both are there to look.
4. Both are shown side by side, with the first result that would clearly tell them apart, and what each would then say whichever way it goes. They can settle on that one or on another, look again, or begin again. Whoever looks again can leave at any point with the answer they had ("Keep my original answer", or "Keep my last answer" once they have taken another since).

Once anybody has answered, what it is about stays as it is for both. Asking about something else means beginning again, and then each of them answers afresh.

## Whose is it

Three things are kept apart in all of it, and in the answer (`from`):

| | Whose |
|---|---|
| What these seasons have | StatsEye's forecast. Neither person changes it |
| What was worked out from somebody's chance | a suggestion. It is nobody's until it is taken |
| What somebody said, or took | theirs, marked with which of the two it was |

In every table, a number that somebody said or took is marked "as they said" or "as they took it". All others are worked out from those by StatsEye, and nobody has said them.

## What somebody took stays as they took it

An answer is of one question, over one set of seasons, with certain numbers in it. All of that goes with it (`thing`, `simulation`, `accepted`), and the engine holds each to what stands there now:

- **Another question.** An answer is never moved from one to another. It is refused, and says whose it was and of what.
- **Other seasons.** Where the forecast has been made again since somebody answered, that is said, and they are asked to look again.
- **Other numbers.** `accepted` is the name that [`believe`](beliefs.md) gives to each view in `stands`. It is made from the question and the games that settle it, the simulation, every chance they gave and the one it was worked from, the reason, how sure they are, and each number they were shown. Were any of these another, so would the name be.

Whoever took an explanation is compared at the chance they took it for, since every number in it is of that one. This holds where ties leave other seasons open for the two, and where the other person's chance is one that they allow too.

An explanation that is not there for their chance, or that was [refused](beliefs.md#every-view-adds-up), cannot be held.

## Where a range was given

Somebody may give several chances, such as 30% to 45%.

- **If they stayed with the chance alone**, they took no number of any result to come, and gave every chance from the least to the most. They are compared where they are nearest to the other, so which end of a range was worked from is never called a disagreement.
- **If they took an explanation**, they stay where they took it. Say that one person is at 45%, and the other gave 30% to 45% and took "four wins of five" at 42.0%, which goes with 30%. At 45% the same explanation would put those four wins at 79.0%. That is another claim, and they never made it. So the two are compared at 45% and 30%, and the page says that it cannot be told how much of it is their reasons and how much their chances (`unsettled`).

For both to be at one chance, somebody has to take it anew. What that would come to is told beside the comparison (`chances.together`), and changes nothing in it. With "look at it there, alone" they see it all again at that chance, and can take it, change it or turn it down. What they took before stays in sight, and "Keep my original answer" goes back to it. Where an explanation does not stretch to a chance that both allow, that is said instead (`chances.why`).

## An example

The invented soccer league, 4,000 seasons. Brinmouth wins the title in 22.0% of them, and both people say 45%. The first takes "it is about what happens first": four wins of the next five are 79.0% likely and not 22.3%. The second takes "it would happen anyway": those four wins are no likelier, but without them the title is still 42.6% likely, and not 13.0%.

| Result | Last scheduled game | First | Second | Apart |
|---|---|---|---|---|
| wins its next game | 19 May | 81.9% | 64.6% | 17.3 points, give or take 3.0 |
| wins all of its next 3 | 2 June | 49.6% | 19.4% | 30.2, give or take 4.1 |
| wins at least 4 of its next 5 | 16 June | 79.0% | 22.3% | 56.7, give or take 6.7 |

The chance is the same and the reasons are not. The first result to show it is the next three games:

| The title | Now | If all three are won | If not |
|---|---|---|---|
| First | 45.0% | 55.6% | 34.5% |
| Second | 45.0% | 57.8% | 41.9% |
| These seasons | 22.0% | 48.4% | 16.2% |

Three wins speak 2.6 to 1 for the first, and anything less 1.6 to 1 for the second.

The date is when the last of the games starts. The result is known later than that, and a run can be settled before its last game. So look again once the result is confirmed.

## What is told of the two

| `apart` | The chances they gave | A result that tells them apart |
|---|---|---|
| `same` | overlap | none of those looked at |
| `reasons` | overlap | there is one |
| `chances` | do not overlap | none of those looked at |
| `both` | do not overlap | there is one |
| `unsettled` | overlap, and the two are not compared at the same one | there may be one |

- The results looked at are the reasons the two rest on, and the team's next 1, 3, 5 and 10 games, the same for everybody.
- A result tells them apart where they are at least 5 points apart on it (`enough`), and by more than three times the sampling error of that. The **first result** must set them 20 points apart (`far`). Where there is none, the one they are widest apart on is shown, and it is not called the first. A difference of exactly 5 or 20 points counts, wherever on the scale it is and whoever is first.
- The 5 and the 20 points are rules for what to show while this is tried with people. They are not findings. For the first result the estimate is 20 points or more, and it is clear of no difference at all. That does not show the true difference to be above 20.
- Both are weighed over the same seasons: those that settle the thing and both reasons.
- The odds are for somebody who held the two views equally likely before. They are not to be multiplied over results that share games.

## What is kept, and where

| | Where it goes | For how long |
|---|---|---|
| Names, and what is said in one's own words | nowhere: they stay on the page | until the page is closed or read again, or they begin again |
| Chances, reasons, and how sure | to the application, to be worked out | it may hold its last answers in memory until it is stopped |
| Any of it | on no disk, and in no address | – |

There are no accounts, no profiles, nothing public and no ranking. Stopping the application and starting it anew leaves nothing of the pair before.

## What is not claimed

- That either is right. Two people far apart do not show that one of them knows something.
- That a suggestion is what somebody thought. It was worked out from one number, and others would fit.
- That what each would say after a result is what they, or StatsEye, will say. It follows from what they hold today, with nothing else having happened.
- That one result shows somebody to be wrong.
- That two who are not told apart agree. Only some results are looked at, with this many seasons and from 5 points on. On something rare, less than 5 points can still speak strongly for one of them: 4% against 1% is 4 to 1 if it comes.
- That people understand it, or want it. That is to be [found out](pilot-two-people.md).
