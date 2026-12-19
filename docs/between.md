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
4. Both are shown side by side, with the first result that would clearly tell them apart, and what each would then say whichever way it goes. They can settle on that one or on another, look again, or begin again.

## Whose is it

Three things are kept apart in all of it, and in the answer (`from`):

| | Whose |
|---|---|
| What these seasons have | StatsEye's forecast. Neither person changes it |
| What was worked out from somebody's chance | a suggestion. It is nobody's until it is taken |
| What somebody said, or took | theirs, marked with which of the two it was |

What each is told to hold is the very view they were shown. Where they gave several chances and are compared at another of them, that is said beside it. An explanation that is not there for their chance, or that was [refused](beliefs.md#every-view-adds-up), cannot be held. Where the forecast has been made again since somebody answered, that is said, and they are asked to look again.

## An example

The invented soccer league, 4,000 seasons. Brinmouth wins the title in 22.0% of them, and both people say 45%. The first takes "it is about what happens first": four wins of the next five are 79.0% likely and not 22.3%. The second takes "it would happen anyway": those four wins are no likelier, but without them the title is still 42.6% likely, and not 13.0%.

| Result | Known by | First | Second | Apart |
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

## What is told of the two

| `apart` | The chances they gave | A result that tells them apart |
|---|---|---|
| `same` | overlap | none of those looked at |
| `reasons` | overlap | there is one |
| `chances` | do not overlap | none of those looked at |
| `both` | do not overlap | there is one |

- The results looked at are the reasons the two rest on, and the team's next 1, 3, 5 and 10 games, the same for everybody.
- A result tells them apart where they are at least 5 points apart on it, and by more than three times the sampling error of that. Two people at 24% and 23% differ, but no result would come out much otherwise for one than for the other. The **first result** must set them 20 points apart. Where there is none, the one they are widest apart on is shown, and it is not called the first.
- Somebody may give several chances, such as 30% to 45%. The two are compared where they are nearest to each other (`chances.at`). With somebody who says 45% that is 45% for both, so which end of a range was worked from is never called a disagreement. Where what one of them holds does not stretch to there, that is said, and each is compared from what they were shown.
- Both are weighed over the same seasons: those that settle the thing and both reasons.
- The odds are for somebody who held the two views equally likely before. They are not to be multiplied over results that share games.

## What is kept

Nothing. Names and what is said in one's own words never leave the page. Chances and reasons go to the application to be worked out, and it writes none of it down. None of the answers is in the address. Closing the page or reading it again forgets all of it. There are no accounts, no profiles, nothing public and no ranking.

## What is not claimed

- That either is right. Two people far apart do not show that one of them knows something.
- That a suggestion is what somebody thought. It was worked out from one number, and others would fit.
- That what each would say after a result is what they, or StatsEye, will say. It follows from what they hold today, with nothing else having happened.
- That one result shows somebody to be wrong.
- That two who are not told apart agree in all things. Only some results are looked at, with this many seasons.
- That people understand it, or want it. That is to be [found out](pilot-two-people.md).
