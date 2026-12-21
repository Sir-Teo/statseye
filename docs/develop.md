# How your judgment is changing

[A season gone by](travel.md) · [How you have done](record.md) · [A week on](weekon.md) · [A question without a name](blind.md) · [The code](../src/statseye/engine/season/develop.py) · [Tests](../tests/test_engine_season_develop.py)

[The record](record.md) says how somebody has done over everything they answered. This page says whether it is getting better. It puts their own answers in the order they gave them and sets the later ones beside the earlier.

It is the part called **Your judgment** of a season that is travelled, and the view `develop`:

```python
app.answer("develop", app.select())
```

## What goes into it

Only what was somebody's own, from every way of playing a season gone by:

| From | What counts |
|---|---|
| A round behind a clock | the first answer to each thing, given with neither the forecast nor anything later known, once all it is about is over. One game counts once, however often it was asked about |
| A question without a name | the last chance given without knowing whose it was, where it was said so |
| A team on a day, and a week on | the three answers of the first day, where nothing was remembered, and only once what came of them has been told |

So an answer that the record leaves out is left out here, for the same reason. A question that was picked for how it came out is practice and is in neither.

The order is the order on the wall: when it was said, and not the day of the season it was said of.

## What is told

**A chance of a game and a chance of how a season ends are told apart**, and never added up. For each:

- how near the chances were (the squared distance, where 0 is best and always saying 50% gets 0.25),
- what chances like these score if each of them is right,
- how far from 50% they were on average, which is how sure somebody was,
- by how much they were above what came, which is whether too much was asked,
- and how many seasons they are of.

They are told for the earlier half, the later half, all of them, and in stretches of ten.

**Ranges** have a scale of their own: how many held, of how many, and how wide they were. A range somebody is 80% sure of should hold about that often.

**What was said again a week on**: how often an answer was changed, and how often the change brought it nearer to what came.

**By what the chances rest on**, where somebody said: how they have played lately, who is at home, a feeling, and so on. One answer can rest on several, so these are not parts of a whole. A score is given from ten answers on.

## When it says better or worse

Rarely, on purpose.

| It says | When |
|---|---|
| **Too few yet** | fewer than 20 chances of that kind. The halves are not set side by side at all |
| **Open** | the difference between the halves is within three times what chance alone leaves open, or there are fewer than 30 on each side |
| **Better** or **worse** | 30 or more on each side, and a difference of more than three times what chance leaves open |

Ten answers that were mostly wrong followed by ten that were mostly right can differ by more than three times what chance leaves open, and it stays open: with ten on each side nothing is said. That is tested.

An odd answer in the middle belongs to neither half.

## What is not claimed

- That a difference called clear is as clear as it says. Each answer is taken as a trial of its own. Answers of one season are not: its teams end where they do together. So the error given is too small where many answers are of one season, and how many seasons they are of is told beside it.
- That getting nearer means having learned. Later questions may have been easier, of later days of a season, or of other sports. The stretches are not matched for any of that.
- That the two halves are the right cut. They are one cut, fixed before any answer was looked at. A cut chosen after looking would find something in anybody's answers.
- Anything about a forecast. Nothing of one is in here, and nobody is set beside one. [The round](travel.md) and [the week on](weekon.md) do that, each for its own answers.
- Anything about people in general. It is one person's answers, kept on their own machine.
- That what is played with somebody else is in it by default. Without a name it is of what was played alone. With a name it is that person's rounds behind a clock. Questions that were dealt and weeks gone on are played alone.
