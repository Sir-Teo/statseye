# Every horizon from one place

[The application](application.md) · [Tomorrow](tomorrow.md) · [Held to whole seasons](replays.md) · [Where a season ends](final.md) · [Held together](together.md) · [What it would take](takes.md) · [Questions in words](ask.md) · [Seasons](seasons.md) · [One interface for every forecast](unified.md) · [Module](../src/statseye/engine/season/horizons.py) · [Tests](../tests/test_engine_season_horizons.py)

A competition at a moment can be asked about the next action, a game, a day, a week, the season and the postseason. Those were answered in different places. This puts them behind one entry point and answers all of them from one simulated future. It also says, for every other horizon, why it cannot be answered here.

```python
from statseye.engine.season.horizons import future

f = future(app, cutoff="2026-01-15T17:00:00Z", draws=4_000, seed=42)
f.horizons()                              # what can be asked, from what, or why not
f.day("2026-01-15")                       # every game of a day: chances, margin, seasons
f.week("2026-01-15", 7)                   # each team over seven days
f.streak("1610612743", 5)                 # Denver loses each of its next five games
f.distribution(f.team("1610612743").wins)
f.probability(f.wins("0022500582", "1610612759") & f.team("1610612759").champion)
f.given(f.wins("0022500582", "1610612759")).standings()
f.ask("chance of champion(1610612743) if out(203999, 1610612743, 10)")  # refused, and why
f.next(game)                              # what may come next in a game under way
f.table()                                 # each team's final record and places, and what is proved
f.postseason()                            # each round: who reaches it, meets whom, and how
f.together()                              # whether all of it holds together as one world
f.takes("playoffs(DEN)", back=1)          # what would bring a chance back to a day before
```

Here `app` holds the NBA season of 2025–26 from the local archive, as `python -m statseye.engine.season app --nba 2026` builds it. The same forecast is printed by

```bash
python -m statseye.engine.season app --nba 2026 --view forecast --select '{"cutoff": "2026-01-15T17:00:00Z", "draws": 4000}' --with days=7
```

`app` is an `Application`, and `future` takes what `Application.select` takes: sport, competition, date, cutoff, scenario, turned possession, draws and seed. A `Forecast` is that one selection. Its `id` is the selection's, the one every page of the application shows, so the forecast and the pages can never tell two stories.

It is also served at `/api/forecast?s=SELECTION&day=DAY&days=N` and shown on the application's **Ahead** page. The tests hold the Python answer, the API's, the command's and another application's to be the same.

## The horizons

`f.horizons()` says each horizon in this order, as it stands for the competition and cutoff selected. These are for the NBA season of 2025–26 as known on 15 January 2026, the saved night of 12 April 2026 and the small invented league in the tests. All three say the same.

| Horizon | What it predicts | Here | What it rests on, or why not |
|---|---|---|---|
| action | What comes next in a game under way, and the chance after each | Conditional | How the provider plays any game on from where it stands, for each side, and whose ball it is. Where the source does not say whose, the plays before do. Nothing is learned from the game itself |
| period | A period's score, the lead at halftime | Unavailable | A game's law here is of how it ends. No period is told apart in it |
| game | Who wins a game, and by how much | Supported | The provider's chances for each game: winner and margin. Totals and exact scores are not in them |
| player | A player's minutes, points and the rest, ahead | Conditional where frozen forecasts are given, else unavailable | The forecasts the frozen `nba-linear-v1` model made of each game before its start, shown once issued and [apart from the seasons](players.md). No player is played in the seasons |
| day | Every game of a day | Supported | The provider's chances for each game |
| week | Each team's games over the next days: wins, sweeps and runs | Supported | The simulated seasons |
| season | Wins, places, seeds and the table at the end | Supported | The simulated seasons, played by the competition's own rules. [What is proved](final.md#what-is-proved) is worked out from every way the games left can go, with no chance in it |
| postseason | Who reaches each round, meets whom, and wins the title | Supported where there is a bracket | The simulated seasons, played on through the bracket. Invented soccer has none, and says so. [Each tie](final.md#the-postseason) and the games of it already played |
| honours | Awards and leaders | Unavailable | No player is played in these seasons, so nothing of a player's can be counted to the end of one |
| seasons | Several seasons ahead | Unavailable | A simulation ends with its season. Nothing carries a roster or a strength into the next |
| what if | A result put in, a game moved or called off, a team withdrawn, a player out, a possession that went another way | Conditional | What was put in changes only what it names. A player out changes a game only as the provider counts an absence. The chances of these places are of teams and count none, so a player out is refused with that reason |

Where no season could be simulated at the cutoff, every horizon that rests on one says unavailable, with the reason the projection gave.

## One future

Every answer about a day, a week, the season or the postseason is read from the same rows: the simulated seasons of the selection. Each selection [checks it](together.md), in every season. A game the home side wins in one row is a win in that row's table and bracket too. So a question that joins horizons, such as a team winning all of its games this week and also finishing first, is answered by counting the rows where both happen. Nothing is multiplied as if it were independent.

Each game of `f.day` has two chances.

- `chance` is the one every page shows, taken from the game's law.
- `seasons` is the share of simulated seasons in which the home side wins, with its sampling error.

The seasons are played by the same law, so the two differ by that error alone. The tests hold them within four standard errors. The same holds with [the doubt about each team kept](seasons.md#keeping-the-doubt-about-each-team): each season draws its own strengths, and `chance` is over all of them. The one exception is a game of a series that [may not be needed](seasons.md#keeping-the-doubt-about-each-team). A provider that draws strengths and gives no law over them, as `Strengths` with an `error`, has no `chance` here.

`margin` is the middle of the home side's margin and the range holding 80% of its chance, with no more than 10% outside it at either end.

`f.week` counts games already over as they went. Those to come are counted in the seasons, so `all` and `none` are the chances that the team wins every one of them and that it wins none of them. With draws, winning none is not the same as losing all of them, and the tests check the difference on invented soccer. A result put in by a scenario stays a game to come that one side wins in every season.

`f.next` follows a game under way with the chances that were known when it began, as the game page does. Its chances, each weighted by the chance of what came next, add back up to the chance as the game stands. That is the chance on the game page.

## The day forecast for, and what is known

A selection's `cutoff` is what the engine may know. Its `date` is the day looked at, and decides nothing that is worked out. `f.day(date)` and `f.week(date, n)` forecast any day from the same cutoff, so tomorrow, next Friday and the last day of the season all come from one simulated future with one simulation id.

On the **Ahead** page, the day controls change only the day forecast for. The cutoff, what was put in, the seed and the draws stay as they were, and a saved address keeps them. Everywhere else a day still means what was known when it was over, as replaying needs. Before this, Ahead moved the cutoff too. Asking the NBA season of 15 January 2026 about the 16th then refused, because four games of the 16th had started with nothing heard of them yet.

## What was put in, and the next action

`f.next` answers only for the game the selection describes.

- Where the selection turned one of the game's possessions, it goes on from that possession's other end. Every way of reaching that end is played on, weighted by its chance. The chance it gives is the day's chance for the game, exactly: 44.88% after possession 80 of the invented semifinal turned into an away three, and 48.20% after an away two. Before, it went on from the game as it happened and said 54.84% either way.
- Where what was put in decides the game, moves it, calls it off, withdraws one of its teams or takes one of its players out, it is refused. Nothing here plays a game on under those.
- Where what was put in does not hold, anywhere in the season, it is refused, as every other answer is.

## Games of later rounds

The table's games are kept game by game in every simulated season. Now the bracket keeps each game of each tie too. A listed game of a later round between two known teams is read from the same seasons as the title:

- `seasons.plays` is the share of seasons in which it is played. Its pair must meet, and their tie must not be over before it.
- `seasons.home` is how often the home side wins it when it is played.

So a semifinal under way counts in the week like any other game, and winning it is joined to reaching the final and winning the title. A game played only if needed is in `contingent`. It counts only where it is played, and `all` is the chance of winning every game that is played. A run is asked of games that will be played, so `f.streak` refuses one that may not be.

A game the seasons do not play is in `apart`, with `why`, and in no count. The page says how many games are not counted. It never shows them as none won or none left. Before, a semifinal under way showed as 0 wins expected and "None left", and so did every match of a tennis draw.

## A player out

Asking the NBA season what Denver's title chance would be with Nikola Jokić out for ten games used to come back as no change at all. The chances of these places are of teams. They cannot say what a game is without one player, and the provider refuses when asked. But the laws it had already worked out for a pairing were handed back without asking it, and those laws had nobody missing. Now it is asked first, and the question is refused, with the reason, everywhere it can be put: the scenario, the `if` of a question in words, and the forecast's horizons. A provider that does count absences answers it.

## How long it takes

Measured on the NBA season of 2025–26 as known on 15 January 2026 at 17:00 UTC, with 4,000 draws and seed 42: 9 games that day and 30 teams in the week. A second application given the same selection gave the identical forecast, byte for byte. The full test suite was running on the same machine at the time, so these are slower than an idle machine would be.

| Step | Start-up cache empty, as after any change to the code | Cache filled |
|---|---:|---:|
| Build the season from the archive | 21.1 s | 3.2 s |
| Project and simulate the selection | 7.9 s | 0.48 s |
| Every horizon, the day and the week, on top | 0.029 s | 0.009 s |

The start-up cache is the folder `--cache` names. These times are of [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team). The folder keeps the law of every pairing of it, so the simulation itself is quick once those are worked out. The forecast since then [has no such laws to keep](startup.md#what-is-kept).

## What is not claimed

- No provider is admitted, and no forecast of a game to come has been graded. That waits for the E1 review, no earlier than 12 April 2027. What these horizons said of [seasons long over](replays.md) is development evidence.
- Period, honours and several-season answers are not given. Nothing was fitted to fill them, and each says why. Players are shown only as the frozen per-game forecasts had them, [beside the seasons](players.md) and not in them. A learned model of game dynamics waits for the research to reopen.
- `margin` is the margin only. The basketball law here has no score for each side, so totals are not given.
- The chance after each next action rests on the provider's rates for each side. Nothing in the game itself has changed them.
