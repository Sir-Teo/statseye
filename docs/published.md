# What was published

[Kept current](current.md) · [What a watch delivered](nightly.md) · [What was said, and when](history.md) · [The application](application.md) · [Module](../src/statseye/engine/season/published.py) · [Tests](../tests/test_engine_season_published.py)

A [watch](current.md) keeps tonight, tomorrow and the season current. This opens what it published, now or at any earlier time, exactly as it was kept. Apart from that, it can make the same prediction again from the same saved input, to check it.

```
python -m statseye.engine.season app --watch work/night
```

The application gains a part, **Published**. Its other pages are read from the watch's latest pin, copied when the application is started. The watch can go on meanwhile: its folder is only read.

```python
from statseye.engine.season import current, recorded
from statseye.engine.season.application import Application
from statseye.engine.season.published import latest

own = current.forecast("work/night")  # the forecast the watch was begun with
opener = lambda into: recorded.nba(into, forecast=own)
app = Application([opener(latest("work/night", "work/pin"))], watch="work/night", opener=opener)
s = app.select()
app.answer("published", s)["data"]                             # what stands now
app.answer("published", s, at="2026-12-19T23:00:00Z")["data"]  # what stood then
app.answer("published", s, at="20261219T225904512345Z")["data"]  # one prediction, by its name
app.answer("timeline", s)["data"]                              # every prediction there is to open, now
app.answer("again", s, which="tonight")["data"]                # the same, calculated again now
```

`latest` copies to a new folder only. One that is there already, empty or not, is refused and left as it is.

The server gives the same at `/api/published`, `/api/timeline` and `/api/again`, and the command with `app --watch FOLDER --view published --with at=TIME`.

## One prediction, held on to

`at` is a time, or the `name` of one prediction. A name is of that prediction alone: two can be there from the same time, and by the next check there is a newer one. Where the one named is not here, no longer reads back as it was published or was never proved to be published, that is said, and no other is shown for it.

The page goes by names. All that leads on from a prediction that is shown is of that very one, whatever the watch has published since: asking it, what moved, its unusual moves and the links to them, and making it again. Only **What stands now** under Published, and **The last published prediction** under Predictions, Ask and Insight, move on to a newer one. What is asked of the last one is then held to the one that answered, and the address says which.

A prediction is asked as it was published. What is put in on the page is no part of it, is left out of the question, and the page says so.

## As published

| Part | What it is |
|---|---|
| `prediction` | the last prediction there by the time asked: its name, when it was [surely there and how that is known](current.md#when-a-prediction-is-published), what was known when it was made, why it was made, its watermarks, seasons, seed and program |
| `answers` | whether each answer stood at that time, or was stale or unavailable, and why, in the watch's own words ([status](current.md#status)) |
| `tonight`, `tomorrow` | the two editions as they were kept, whole |
| `season` | every team's chances from this prediction. Where it has none, those of the last that had, marked `latest: false` |
| `players`, in `answers` | each day's games, projected or not, and when each is still due |
| `since` | what moved since the last prediction there a day before, or `back` days; for a younger watch, since its first |
| `times` | when each prediction published by that time was there |

Nothing here is calculated but the differences in `since`. An edition that no longer reads back as it was kept is not shown, and its answer says so. A prediction changed since it [was published](current.md#when-a-prediction-is-published) is not shown at all, and the reason is.

As of a time, all of this is what there was then. Read again after later predictions, it is the same, and nothing in it says that there are any. The list of every prediction there is by now is a question of its own, `timeline`, which says when it was read. It also lists the predictions that are lost, and those kept with nothing yet to prove they were published. The page steps from one prediction to another by it.

In `since`, a day is compared with the same day: tonight's games with what was said of them when they were tomorrow's. The season's chances come from two separate simulations, so a move is clear only where it is more than three times the error of both. A game known then by its schedule's name and since by its listing's is one game. `results` lists the games whose results were read in between.

## Calculated again

`again` makes one of the two days again: the same records, as of the same cutoff, with the same draws and seed. It uses the watch's own pin, where that is still kept, and otherwise the application's records, where they reach that far.

| It says | When |
|---|---|
| `whole` | it is the same edition, to the last byte of what it says |
| `same`, and not `whole` | everything it says is the same, and it was read from a later copy of the records. An edition notes where its copy stood, so its name differs |
| `differs` | which parts are not the same, and whether the program has changed since |
| `why` | it cannot be made again, or the published one no longer reads back |

It carries the time it was calculated. It is never kept, and the page shows it only when asked, under its own heading.

## Asked anything

A prediction keeps a few answers. Its simulated seasons hold many more, and any [question of a season](ask.md) can be asked of them:

```python
app.answer("ask", s, question="P(Corran wins the title | Corran finishes first)", at="now")
app.answer("ask", s, team="corran", target="wins", time="next 3", given="Corran beats Dunmere", at="2026-12-19T23:00:00Z")
app.answer("centre", s, question="matters", team="corran", at="now")  # one of the eight questions
```

`at` is a time, a prediction's name, or `now` for the last there is. The seasons are made again from the prediction's own saved input, with its draws and seed, and their ID is compared with the one it was published with. Only where the two are the same is anything answered from them. Otherwise the question is refused, with both IDs: an answer from other seasons would not be that prediction's.

Every answer gives the `prediction` it is of: its name, when it was there, its cutoff, its simulation, the program that made it and where its records were read from. Where the last one there by then had no season, the one before that had is asked, and `latest` is false. The [eight questions](centre.md) are asked of the same seasons, so both give the same figures.

Past games and players were no part of a prediction of the season, so they are not asked of one. The page has this under Ask, as "Asked of", and a button for it on each prediction under Published. Three predictions are kept open at once, each with its own copy of its saved input, which goes when the prediction is closed or the program ends.

Set against the prediction there a day before, it says [what moved, why, and whether that is unusual](insight.md). The page asks that by itself for the prediction shown.

## Tested

On [the invented night](current.md#a-whole-night-twice):

- Every prediction of the night opens as it was kept, both days of it, with the watch's own word on whether it stood.
- Every one was made again, both days. From its own pin it was the same edition whole. From a later copy it said the same of every game, team and chance.
- A prediction with no season shows the last season simulated, as that and as stale, and what moved is unavailable with the reason.
- The last prediction is compared with the one a day before, its tonight with that one's tomorrow. Of several there a day before, the latest that still reads back is the one compared with. Both results read in between are listed, the corrected one as it was told last.
- Made again with another horizon, it says which two parts differ, and what was published is still what is shown as published.
- What was published at noon reads the same after three more predictions, and lists no other.
- A copy into a folder that is there already, holding a file, empty or a link, is refused, and all in it stays. So is one that comes to be there while the copy is made. A pin taken away as it is copied gives the one before it.
- With a newer prediction published behind the page, every button, link and choice on it is still of the one shown. Of two there from one time, each opens by its own name.
- A time to come is refused. Before the first prediction, with no watch, and for another competition, it says what is missing.
- Opening and making again leave every file of the watch's folder as it was.
- The module, the server and the command give the same answers, and the page keeps the two apart in words.

## What is not claimed

- That what was published was right. Nothing here is graded.
- That anyone saw it. It is what was kept, and when it was there.
- That a prediction can always be made again. The watch keeps its latest two pins. An earlier prediction needs an application whose records reach as far as its cutoff.
- That the other pages follow the watch. They are as of the pin copied at the start, and say so in their title.
