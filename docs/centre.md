# One place to ask

[Horizons](horizons.md) · [Final table](final.md) · [Paths](paths.md) · [History](history.md) · [Kept current](current.md) · [Module](../src/statseye/engine/season/centre.py) · [Tests](../tests/test_engine_season_centre.py)

The centre takes eight questions about a season, each in the same form. Each question is answered by the view the application already serves for it. The centre is a view too, served at `/api/centre` and shown on the application's Ask page under "Eight questions". So the module, the API, the page and the command give the same answer to the same question about the same selection.

```
python -m statseye.engine.season app --sport soccer --view centre --select '{"date": "2027-03-01"}'
python -m statseye.engine.season app --sport soccer --view centre --select '{"date": "2027-03-01"}' --with question=score
python -m statseye.engine.season app --nba 2026 --view centre --select '{"cutoff": "2026-03-01T17:00:00Z"}' --with question=what-if --with team=CLE
```

```python
from statseye.engine.season.centre import ask, catalogue

catalogue(app, selection)                          # every question, and whether it is answered
ask(app, selection, "what-if", team="corran")      # its next game lost, and won
app.answer("centre", selection, question="first")  # the same, as the pages ask it
```

## The questions

| Question | Asked as | Kind | From | Takes |
|---|---|---|---|---|
| Who wins tomorrow? | `winner` | probability | the edition: every game of the day | `day` |
| What score is most likely? | `score` | probability | each game's chances | `day`, `game`, `top` |
| Who finishes first? | `first` | probability | the final table | |
| What if a team loses its next game? | `what-if` | intervention | the outcome of that game, put in | `team`; `what`, `game` |
| Which game left matters most? | `matters` | conditional | the simulated seasons, split by each game's result | `team`; `what`, `top` |
| How can a team get there? | `path` | intervention | the path search | `team`; `what`, `level` |
| Why did its chances change? | `why` | attribution | the trace of every result and change since the season opened | `team`; `what`, `back`, `top` |
| What did we believe a week ago? | `then` | reconstruction | the records as known then, played again; and apart from it, the edition that was there by then | `days`, `team`, `what` |

Most of them can also be said in the [language of questions](ask.md), where each joins with any other:

| Question | In the language |
|---|---|
| `winner` | `chance of beats(corran, next)`, or `beats(corran, dunmere, 2026-11-07)` |
| `first` | `chance of first(team) for each team` |
| `what-if` | `chance of champion(corran) if game-07-2 = brinmouth` |
| `matters` | `stakes of champion(corran) top 3` |
| `path` | `path to champion(corran) at 60%` |

The seasons keep who won each game and not its score, so `score` joins with nothing. `why` and `then` compare two times, and each time has its own seasons.

With `at`, a time or `now`, all eight are asked of the [prediction published](published.md#asked-anything) by then.

A team is asked by a name the competition gives it, such as `corran` or `CLE`. `what` is what a team's chance is of: `champion` by default, or a place or round the competition names. A question given anything it does not take is refused, with what it does take. So is one not given what it needs, or not on the list.

## Every answer

| Field | What it says |
|---|---|
| `kind` | the reasoning: a probability, a conditional, an intervention, an attribution or a reconstruction |
| `status` | `supported`, `conditional`, or `unavailable`, with `why` where it is not supported |
| `answer` | what answers the question; nothing where it is unavailable |
| `nearest` | where it is unavailable, what can be said instead, such as the likeliest margins where no score is told |
| `from` | the view, the selection, its cutoff, draws and seed, and the simulation drawn from, refused or not |

`catalogue` lists every question for a selection, each with its status and why:

- A question that needs nothing is listed as it is answered with its defaults. These read the selection's one simulation, so listing them costs little more. Exact scores are unavailable where the competition's chances tell only the winner and margin, and the winner is unavailable on a day with no game.
- Where nothing can be forecast at all, as in a competition whose rules have not been read, every question is listed as unavailable, with the reason.
- `then` is listed by whether the time a week before is on record. The season may still have been refused then, which asking it says.
- A question of a team is listed from the horizons of the selection's forecasts. A refused season makes it unavailable, as does a season with no game left for those about games left. An intervention rests on the what-if horizon's terms as well as its own, so a path is listed as conditional. Asked of a team, it may still be unavailable for that team alone, such as one with no game left or one no result raises.

## What was said then

`then` gives two answers apart. `rebuilt` is the season as it was known at the time, played again now. `kept` is what was said at the time, by when an edition was there, not by what it is as of:

| `kept` | When |
|---|---|
| `supported` | the receipt of its issue, written as it was issued, says it was there by then |
| `conditional` | its store says it was kept by then, and no receipt does |
| `unavailable` | none was there by then. The latest as of then is named all the same, with when it was kept and whether it is `rebuilt`: it is a reconstruction, not what was said |

An edition kept two minutes after the time asked of was not there by then, so an earlier one that was is what was believed. One a replay issued is always a reconstruction. The page says the same in words, above the answer.

## Two seasons, asked everything

Each invented season was asked all eight questions at 2,000 draws and seed 42: basketball on 28 October 2026, and soccer on 1 March 2027. The team asked about was Alder Bay.

| Question | Basketball | Soccer |
|---|---|---|
| `winner` | supported: Alder Bay over Corran, 0.539 | supported: Brinmouth 0.511, draw 0.264, Stonebrook 0.226 |
| `score` | unavailable: only winner and margin are told. The likeliest margins are given instead | supported: 1–0 at 0.139, 1–1 at 0.123 |
| `first` | supported: Alder Bay 0.367, Corran 0.238, Dunmere 0.203. They add up to 1.001: in a season where only a tie-break would settle first place, each team tied counts | supported, as the league names first place, `champion`: Redfield 0.315, Fenlake 0.306, Brinmouth 0.174 |
| `what-if` | conditional: losing its next game, 0.217; winning it, 0.230 | conditional: 0 either way |
| `matters` | supported: the game that moves it most moves it by 0.019 | supported: no game moves it |
| `path` | conditional: two results raise it, but not to 0.6 | unavailable: no result raises it by more than chance alone |
| `why` | supported: 9 steps since the season opened | supported: none moved it from 0 |
| `then` | supported: rebuilt as of 22 October; nothing kept from then | supported: rebuilt as of 23 February; nothing kept from then |

Every question but `why` took 0.15 seconds or less once the season was simulated. `why` took 1.2 and 2.8 seconds, since it simulates the season as it stood on each day since it opened.

## The NBA archive

The local archive's 2025–26 season was asked all eight at noon Eastern on 1 March 2026, at 2,000 draws, about Cleveland as `CLE`. That was with [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). The season took 7.8 seconds to simulate.

| Question | Status | Seconds |
|---|---|---|
| `winner` | supported: the 4 games of 2 March | 0.03 |
| `score` | unavailable: only winner and margin are told. Margins instead | 0.02 |
| `first` | supported, in each of the two conferences | 0.29 |
| `what-if` | conditional: its next game, lost and won | 0.24 |
| `matters` | supported | 0.01 |
| `path` | conditional: six results put together fall short of 0.5 | 0.18 |
| `why` | supported: 17 steps | 27 |
| `then` | supported: rebuilt as of 22 February; nothing kept from then | 9.9 |

Asked by date instead, the cutoff fell after that night's games had begun, with nothing yet heard of them. No season could be simulated, and every question said so, naming the games.

## Tested

- The catalogue lists every question with its kind, status and view. Exact scores are unavailable in basketball and supported in soccer. A path is listed on the same terms as what-if.
- The catalogue says what asking gives, during a season, at its opening, after its last game and in soccer. A question that needs nothing is answered as listed, and why. One listed as unavailable is unavailable when asked.
- `winner` gives every game of the edition's day, with what the edition accounts for and the favourite by the larger chance. A day with no game is unavailable.
- `score` gives the likeliest exact scores, each the sum of its chance in the game's own law, of two as likely the lower first. Basketball gives margins as the nearest answer.
- `first` adds up to one in every group, or a little more. A season in which only a tie-break would settle first place counts for each team tied, so the excess is at most one less than the number of teams times `unresolved`, the share of seasons a tie leaves some place open. Soccer is answered by its `champion`.
- `what-if` puts in the team's next game, the earliest with both sides known, and agrees with the outcome view. A game the team does not play is refused.
- `matters` gives the games that move the chance most, the most first. Each game's results, weighted by their chances, add back up to the chance as it stands.
- `path` agrees with the path search where it finds a way, and gives the search's reason where it finds none. Both name the simulation.
- `why` gives the steps that moved the chance most, the largest first.
- `then` rebuilds the season as of the time asked, the same as asking that selection directly. What was said then is unavailable where no edition is kept, or only one kept six days after; conditional by its store's word; and supported by a receipt of an issue made on schedule. A minute before the later of two issues was there, it is the earlier. The module, the API, the command and the page say the same.
- The same question through the module, `app.answer("centre", ...)`, the served API (`/api/centre?question=...`) and the command gives the same answer, and asked twice gives it twice.
- Where nothing can be forecast, every one of the eight questions is listed as unavailable and, asked, says so with the same reason, by the module and the API.
- All eight were asked of basketball, soccer, tennis and football at their opening, their end and by default. Each was answered, or unavailable with a reason. A team not in the competition was refused.
- The Ask page asks for the catalogue, and for one question when one is chosen, as the page's own test requires of every view. Seen in a browser on invented soccer: the table of questions, the likeliest scores, and Redfield's next game put in, with what it rests on.

Making this found a fault in the edition view. With no edition kept before it, the first edition kept through the command said why in its own words. Read back, the store's comparison gave other words, so the next edition was refused as not as kept. It now keeps the comparison's words, and a test covers it.

## What is not claimed

- That any answer is accurate. Nothing is graded, and no model was fit, tuned or compared. The chances are those the selection's forecasts give.
- That `matters` finds the game that matters most. Of many games the first is partly the luckiest, and `clear` says whether it stands out from sampling error. Nor that it says what a result causes. Where strengths are drawn for each season, as for [the NBA](seasons.md#keeping-the-doubt-about-each-team), a result is also news of who is strong, so `what-if`, which puts it in, gives other figures for the same game. The answer says so.
- That `then`'s rebuilt answer is what was said at the time. It is the records as known then, played again now by the same code, draws and seed. What was said is only `kept`, and only a receipt proves it was there: a store's own word on when it kept an edition is `conditional`.
- That a team is found by its common name. It is asked by a name the competition gives it: `CLE`, not `Cleveland`.
- That player questions are answered here. Player projections are in the editions and the watch, where frozen forecasts are given.
- That the centre has been asked of the live service. It has been asked of invented seasons and of the local NBA archive.
- That the catalogue knows a team's answer before it is asked. For a team it says whether the question can be asked at all.
