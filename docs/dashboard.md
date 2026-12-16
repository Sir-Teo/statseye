# A night on one page

[A projection kept up to date](timeline.md) · [A season on one page](chronicle.md) · [Seasons](seasons.md) · [Trajectories](trajectories.md) · [Nights](../src/statseye/engine/season/night.py) · [Document](../src/statseye/engine/season/dashboard.py) · [Page](../src/statseye/engine/season/dashboard.html) · [Tests](../tests/test_engine_season_dashboard.py) · [One answer](../tests/test_engine_season_parity.py)

A whole night of simultaneous games is replayed, and the season's chances move as each recorded action arrives.

```bash
python -m statseye.engine.season night --out night
```

This needs no data and no network. It invents eight games at once in a league of thirty, plays them, projects the season every two minutes and writes `night/dashboard.html` and `night/dashboard.json`. It took about three and a half minutes here, and `--size four` takes seven seconds with four teams and two games. Open the page and press Play.

A past night of the NBA comes from the local archive and the saved play lists:

```bash
python -m statseye.engine.season night --day 2026-04-12 --out /tmp/april
```

Keep what that writes out of the repository. It holds a source's data.

**The page is a replay and not a live service.** Nothing here asks a source for anything, and no feed is connected to it.

## What it shows

Everything follows the clock at the top. At 9:10 it shows what was known at 9:10, and nothing found out later has a part in it.

| View | Question | From |
|---|---|---|
| Overview | who is likely to finish where | the last projection, and the places at the last moment |
| Live games | what each possession did to the game and to a team's season | every arrival, and what the game is worth |
| Title timeline | when the chances changed, and which game moved them | every projection, and the news put in one game at a time |
| Scenario lab | what if these games go differently | the season played again with each set of results |
| Rooting guide | whom a team should want to win | each result put in |
| Path explorer | the likeliest and easiest ways to the title, and how a season ends | the simulated brackets |
| Teams and players | what the games before the night show | descriptions with intervals |
| How far to trust it | which answers rest on enough | sampling, ties and what is untested |
| Data health | what is missing, stale, disputed or corrected | flags, refusals and marks |

Every number with a line under it opens what it rests on: the share of seasons and its sampling error, the projection, simulation and season by ID, the games under way with where they stood, and for a game its last actions by the source's own key and revision, with when each happened and when it could be read.

## Two clocks

A projection is made every `--every` seconds. A few of them, the moments, are also asked what needs the season played again: what each game is worth, every set of results of the laboratory, the routes, and which game moved what since the moment before. Six are spread over the night, and one more is taken among the projections a correction proved wrong. A view that rests on a moment says which.

The title timeline explains the change between any two moments. Its error is that of those two, found season by season. The moments share their random numbers, so the errors of the steps between them do not add up to it.

A possession is grouped as it was known at the clock. An arrival that moves earlier ones to another possession, such as a basket taken back, does so from then on. The document keeps both: `unit` is what an arrival was known to belong to when it came, and `regroup` is what a later one changed. A scoreboard the source takes back says nothing from then on, and nor does the one before it.

What a possession did to a season is worked out between the two: how far it moved the game's chance, times the difference the game makes to the season. The games going on beside it are taken as they stood.

## The scenario laboratory

Up to six games. Each can be put in either way or left as it may go, so five games have 243 settings. Every setting is played on its own from the same random numbers, with just those results put in, as `future.scenario(force=…)` plays it. Only the seasons a result changes are played again, which gives the same answer sooner. No setting is worked out from the others. A game left open keeps all it had, its margin too, and a margin can settle a tie. Every answer is paired with the season as it stands, season by season, and the error shown is that of the difference.

Where a tie the rules do not settle here leaves every season without an answer, the laboratory says there is none. That is not a chance of 0 %. Where it leaves some, it says how many.

A game that nobody can turn any more is not offered. `--together` names the games. Otherwise they are those whose results move the title most.

## What is not claimed

- The chances of an invented night are the ones its games were played by. They are right by construction, and no real season is that kind.
- For a past night they are the repository's rating filter turned into possessions by a formula, `Attacks.rated`. Nobody has tested whether they come true, and the page grades nothing.
- The archive says when each play happened and not when it could be read. Arrival times of a past night are estimates, and what the source corrected during the night is not in the saved files. Its times do put some plays after others that its list has later, and a projection made in between is marked, since it rested on a list with one missing.
- What the page says of teams and players describes games already played. No chance on it reads that.
- "Enough seasons" is about sampling and ties alone.

## In code

```python
from statseye import Ledger
from statseye.engine.season import dashboard
from statseye.engine.season.night import invented

with Ledger("night.sqlite") as ledger:      # a new one, for this night alone
    night = invented(ledger)
    projector = night.projector(draws=10_000, seed=42)
    for at in night.times(every=120):
        projector.at(at)
    body = dashboard.gather(night, projector, focus="Garrow")
dashboard.save(body, "night")
```

`night.planned` says what was made to go wrong: a three taken back to two a quarter of an hour later, twelve minutes of silence, a late start, and a scoreboard that has the other side winning. The same records give the same document, under the same ID.

Three pieces of it are useful alone:

```python
projector.explanations("champion", since=start, until=moment, by="game")   # every team at once
held = ways(future)                                                        # each result put in, once
wanted(future, future.team("CLE").champion, held)                          # and any number of questions asked
```
