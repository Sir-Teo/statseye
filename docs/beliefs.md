# What you believe, worked back from

[Everything predicted](predictions.md) · [Questions in words](ask.md) · [What moved and what matters](insight.md) · [Two people, one chance](between.md) · [What was published](published.md) · [The application](application.md) · [Module](../src/statseye/engine/season/beliefs.py) · [The rules alone](../src/statseye/engine/season/fates.py) · [Tests](../tests/test_engine_season_beliefs.py)

The engine says 22% and somebody says 45%. Whose number is better cannot be known today. What can be known is what else has to be true for 45% to be right, what else they are then saying, and which game to come would show it.

```python
app.answer("believe", s, thing="Brinmouth wins the title", chance="45%")
app.answer("believe", s, thing="Brinmouth wins the title", chance="at least 45%",
           because="Brinmouth wins its next game", sure="90%")
app.answer("believe", s, thing="Brinmouth wins the title", chance="45%", at="now")  # of what was published
```

The same is served at `/api/believe`, printed by `app --view believe --with "thing=…" --with chance=45%`, and shown under **Predictions**, "What you believe". Every chance on that page has a button, "I think otherwise", that leads there. With `at` it is of a [prediction that was published](published.md#asked-anything), from its own seasons.

## What can be said

`thing` and `because` are anything Ask takes, in words or in the [language](ask.md). Several lines are all of them together.

A chance is `45%`, `0.45`, `40% to 60%`, `at least 45%`, `under 10%`, `more likely than not`, or `a coin flip`. A bare `45` is refused and told how to say it. Of several chances the nearest to the engine's is worked back from, since it needs the least to be true. Where somebody says how sure they are of a reason, it is the nearest to what that reason comes to. With `near` it is the nearest to a chance that is given, such as another person's. `taken` says which. Somebody whose chances include the engine's, or come within three times its sampling error, has nothing to explain, and is told that.

## An example

This is the invented soccer league, 4,000 seasons, which anyone can run again. Brinmouth wins the title in 22.0% of them, give or take 1.3. Somebody says 45%.

**Could the next game account for it?** No. Brinmouth wins the title in 29.1% of the seasons in which it wins that game. To be certain of the win is still to be 15.9 points short.

**What could, by itself?** The next 1, 3 and 5 games are looked at, and all 8 that are left. Of each, the run that asks the least of the one who believes it:

| What happens | The seasons have | With it | Without it | It would have to be | By itself |
|---|---|---|---|---|---|
| wins the next game | 60.8% | 29.1% | 11.0% | – | no |
| wins all of the next 3 | 18.1% | 48.4% | 16.2% | 89.4% (80.3 to 100) | too close to say |
| wins at least 4 of the next 5 | 22.3% | 53.5% | 13.0% | 79.0% (73.0 to 85.9) | yes |
| wins at least 6 of the 8 left | 15.1% | 74.0% | 12.8% | 52.7% (49.7 to 56.0) | yes |

**How else could it be held?** Of the runs looked at, the first that clearly could do it is four of the next five. Three views all come to 45%:

| | These seasons | Nothing said of why | It is likelier | Even without it |
|---|---|---|---|---|
| Four of the next five | 22.3% | 31.7% | 79.0% | 22.3% |
| The title with it | 53.5% | 77.0% | 53.5% | 53.5% |
| The title without it | 13.0% | 30.2% | 13.0% | 42.6% |
| So the title in all | 22.0% | 45.0% | 45.0% | 45.0% |

**Where would one find out?** The second and the third are 17 points apart on the next game and 30 on the next three. If Brinmouth wins all three, that speaks 2.6 to 1 for "it is likelier". If not, 1.6 to 1 for "even without it".

**What else is being said?** In each view Tallgrass, the favourite, falls from 25.9% to about 18.5%. Where the run is likelier, Brinmouth wins 1.1 more games before the table ends. In the other two it wins 0.4 or 0.5 more.

## How it is worked out

For a reason that is `q` likely, with the thing `a` likely when it comes about and `b` when it does not, the chance of the thing is `q·a + (1 − q)·b`. All of it rests on that sum and on the seasons already played. Nothing is simulated again, and nothing is fitted.

Five views may be told. Each weighs the same seasons anew, by which of four kinds they are: the reason comes about or not, and the thing does or not.

- **Nothing said of why** (`least`). Seasons with the thing count for more, and the rest for less, until the chance is the one said. Of all the ways to have that chance it stays closest to the seasons.
- **It is likelier** (`soon`). Only how likely the reason is changes. What follows with it and without it stays.
- **Even without it** (`despite`). The reason is as likely as it was, and so is what follows from it. All of the difference is in how things go otherwise. For a reason that pushes the other way, it is how things go with it.
- **Likelier once it happens** (`once`). The reason is as likely as it was. All of the difference is in how often the thing follows. It is told where the one before cannot be.
- **As you say** (`yours`). Where `sure` is given, both chances are as they were said, with the two tied to each other as strongly as in the seasons. That too is the closest there is.

The views show how a number could be held. None is anybody's until they say so, and others would fit it as well. Two people can each take, change or turn down what is suggested, and [set the two side by side](between.md). So that it can be told later what somebody took, `stands` has a name for each view, and for the chance alone. It is made from the question, the seasons and every number in the view, and is another name where any of these is another.

## Every view adds up

No view is told unless its own seasons, added up by the weights they were given, have the thing as often as was said. The last row of the table shows it. Where it says what stays as it was, or how sure somebody is, that is added up too.

A view can fail to add up where it needs seasons that are not there. In the invented basketball league Corran wins the title in 15.3% of the seasons, and somebody says 30%. The title is won in the final, so no season has it without the final, and “even without it” would have to put 14.7 points where there are no seasons. It is refused, and the other explanation is told in its place under its own name:

| | These seasons | It is likelier | Likelier once it happens |
|---|---|---|---|
| Corran reaches the final | 40.3% | 79.3% | 40.3% |
| The title with it | 37.8% | 37.8% | 74.4% |
| The title without it | 0% | 0% | 0% |
| So the title in all | 15.3% | 30.0% | 30.0% |

Two chances that somebody says are held to the same. Corran at 45% and Brinmouth at 70% come to 115% for one title, so that is refused, and neither is changed to fit the other. Corran at 45% and Brinmouth at 55% is taken, with nothing left for anybody else.

A refusal says which of these it is (`no`):

- `rules`: the table's places and the bracket leave no way for it. That is proved by going through [every way there is](../src/statseye/engine/season/fates.py) for a team, or for two at once, and is true whoever is how good.
- `seasons`: none of these seasons has it. That does not show that it cannot be.
- `few`: it would rest on as little as 100 seasons.
- `room`: with the reason as likely as it was, no chance from 0 to 100% of what follows would do.

## What is said only where it is clear

- **Whether a reason could do it.** Yes or no only where the most it can do is more than three times its sampling error beyond the chance that was said or short of it. Between the two it is too close to say. A reason without a clear bearing on the thing is told as that, and is not worked back from.
- **How likely it would have to be** comes with every chance that sampling error allows, at 95%. Near the most a reason can do that range is wide, and it is not the same on both sides.
- **What the views are built on** is the first reason, of those looked at, that clearly could do it without one having to be more than 90% sure, or else the first that is too close to say. Runs of the next 1, 3, 5, 10 and 20 games are looked at, and all that are left. One of another length may do too, and sooner: give it as the reason to see.
- **A reason with how sure somebody is of it** is held against every chance they gave. Only where it comes to less than the least of them or more than the most is anything left to explain.
- **The first result that would tell two views apart** must set them at least 20 points apart, and by more than three times the error. Where none does, it says that these seasons cannot tell them apart.
- Every figure of a view has an error for the weights as well as for the count, since both come from the same seasons. Every figure of the engine's own is Ask's, and a test asks each one again.
- **What stands side by side is of the same seasons.** A tie can leave a season without a champion, and then it says nothing of a view about the title. What the engine has beside a view is of the seasons the view is of, so that each can be taken from the other. Where Ask has the same thing of more seasons, that is kept apart (`asked`).

Refused, with why: a chance of 0% or 100%, which leaves nothing to weigh (follow it instead); a thing that fewer than 100 of the seasons have, or fewer than 100 lack; a view that would rest on as little as 100 seasons. A chance that conflicts with the rest is never moved to one that fits.

Three kinds of "no" are kept apart. That a reason cannot do it alone holds with what follows from it left as these seasons have it. That no season has a thing does not show it to be impossible, and says so. That the standings rule it out, however the games left go, is said only where that is [proved](final.md).

## How well the rules hold

The run told for each length is picked from several by what the same seasons say of them, and what is picked so may look better than it is. Looking at more lengths would add to that. On the invented leagues, 60 samples of 1,000 seasons were each held against 20,000. The most a run could do came out too high or too low by 0.12 to 0.25 of its own error on average. The 95% range of how likely it would have to be held the larger sample's figure in 89% to 96% of the samples. That is close to what is claimed and not all of it.

The errors of views are held in a test to drawing the seasons again 600 times, and one table is worked out by hand.

## What is not claimed

- That a belief is right or wrong, or that the engine is. A large difference is not a sign that somebody knows something.
- That a reason found here is the one somebody has. It is a suggestion worked out from their number.
- That what follows with a run is what the run would cause. These are the seasons in which it happened. Where strength is uncertain they are also those in which the team was stronger. To put results in and play on, use Simulate.
- That one result settles it. The odds are for somebody who held two views equally likely before, and only between those two. Results listed together overlap, so their odds are not to be multiplied.
- Anything of injuries, trades or form that is not in the seasons. "Somebody will come back" is no event here. The wins it would bring are.
- That no shorter run would do. Only some lengths are looked at.
- That what is out of reach of these seasons is impossible. It is absent from this many draws of this forecast.

Nothing that is said here is kept, beyond the address of the page. There are no forecasts by people, no scores and no following.
