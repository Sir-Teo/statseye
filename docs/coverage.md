# Which seasons gone by are here

[A season gone by](travel.md) · [Which records are taken](sources.md) · [Which questions it answers reliably](trust.md) · [Every kind of prediction, over and over](replays.md) · [The leagues as they are declared](../src/statseye/engine/season/soccer.py) · [Tests](../tests/test_engine_season_leagues.py)

Ten seasons can be travelled, dealt and counted, of six before. All of them come from files that are kept here. Nothing was fetched for it.

| Sport | Season | From | Moments counted |
|---|---|---|---|
| Basketball | The NBA, 2022–23 to 2025–26 | the local archive | 32, 32, 33, 31 |
| Soccer | The Premier League, 2017–18 | the public match archive | 38 |
| Soccer | **La Liga, 2017–18** | the same | 38 |
| Soccer | **The Bundesliga, 2017–18** | the same | 36 |
| Soccer | **Serie A, 2017–18** | the same | 38 |
| Soccer | **Ligue 1, 2017–18** | the same | 39 |
| Tennis | The women's singles of the 2014 Australian Open | the public archive of points | 11 |

```bash
python -m statseye.engine.season travel --soccer .archives/soccer-match-event-dataset --league all
python -m statseye.engine.season travel --soccer .archives/soccer-match-event-dataset --league spain --league italy
python -m statseye.engine.season predict --auto
```

`--league` names the country a file of the archive is called after: england, spain, germany, italy, france, or all. Without it `--soccer` is the Premier League, as it was. `predict --auto` and `sources` [find all five by themselves](sources.md). `replays`, `trust`, `yardstick` and `reach` take `--league` the same way.

## How each league is declared

| | Clubs | Level on points | Relegated |
|---|---|---|---|
| Premier League | 20 | goal difference, goals scored, then the games between them at the end | 18th to 20th |
| La Liga | 20 | the games between them, then goal difference and goals scored | 18th to 20th |
| Bundesliga | 18 | goal difference, goals scored, then the games between them at the end | 17th and 18th |
| Serie A | 20 | the games between them, then goal difference and goals scored | 18th to 20th |
| Ligue 1 | 20 | goal difference, goals scored, then the games between them at the end | 19th and 20th |

Every league's final table of 2017–18 comes out as it ended: a test with the archive at hand checks the first three, the last three and who went down.

**The four new ones were not read from the leagues' own rules.** The order is written down as it is generally told of that season, and each competition says so in its notes. Three things are known to be left out:

- La Liga and Serie A put goal difference in the games between level clubs before goal difference in all games. Here it goes from the points of those games straight to all games.
- Those two use the games between level clubs only once they have met twice. A table of an earlier day here uses them as far as they were played. A season played to its end has all of them.
- The 16th of the Bundesliga and the 18th of Ligue 1 play a club of the second division for their place. That is not played, and neither counts as relegated.

## The words for how reliable an answer is

[The count](trust.md) that comes with the package now has all ten seasons. The six that were counted before are in it unchanged, to the last digit. Each league is a competition of its own and is counted by itself, so its words rest on its one season and mostly say "cannot be told yet".

All four new leagues were replayed whole, 151 moments at 4,000 seasons each, and everything that is to hold whatever came did.

Replaying them found a fault that the six seasons before had not shown. The chance that a team wins its next game and also ends its season some way was the chance of a win times the chance given a win. A simulated season whose table cannot be put in order is left out of what is asked of the table. So the three chances were of different seasons, and once in 36 moments of the Bundesliga the chance of both was above the chance of one of them, by a millionth. All three are now counted of the same seasons.

## What cannot be opened, and why

| | |
|---|---|
| The NBA of 2021–22 | each season is begun from the one before it, and the schedule of 2020–21 is not here |
| The World Cup of 2018 and the European Championship of 2016 | both are in the soccer archive. A tournament of groups and a knockout is not declared for real competitions here |
| Seventeen other Grand Slam draws of 2013 to 2015 | tried one by one. The file leaves out matches that ended early. One gap in a first round is taken as a bye. Each of these has a gap later on, where nobody on file beat a player who went no further, and such a draw is refused and not patched |
| Tennis after 2015 | the archive stops there |

So tennis stays at one draw. That is a limit of the file, and getting past it means guessing who won matches that are not on it.

## What is not claimed

- That the four new leagues are ranked by their rules to the letter. See above.
- That a league's word for how reliable an answer is rests on more than its own season.
- That five leagues of one year say how the forecast does in soccer at large. They are of one year, and of one formula that was never tested.
- That ten seasons are many. For anything that happens once a season, such as a title, ten is ten.
- That more could not be had. More seasons need more files, and fetching them is a decision of its own.
