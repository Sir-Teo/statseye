# Seasons

A `Season` is a competition as it stood at one instant: what was settled, what was left to play and what was unclear.
Everything about the rest of the season is asked of one.

```python
from statseye.engine import Engine
from statseye.engine.season import Feed
from statseye.engine.season.nba import nba, stage

engine = Engine()
engine.register_season(nba(2027), [Feed(view, "nba-archive-v1", stage=stage)], identity=registry)
season = engine.season("nba", "2027", as_of="2026-12-13T17:00:00Z")
print(season.audit())
print(season.standings())
```

`view` is a pinned ledger view and `registry` an identity registry, pinned as it stands when the season is registered.

## What a competition is

A `Competition` declares one season of one competition as data: the teams and their groups, how many games each owes, whether a game may be drawn, what a result is worth, the ranking rules and the bracket.
Two seasons whose rules differ are two declarations with two versions.
`competition.capabilities()` says which parts are declared. A part that is not is refused by name.

## What a snapshot does with its sources

Feeds are read in order of preference.
Each game appears once, under the ID its preferred source gives it, and keeps that ID when its date changes.

| Status | Meaning |
|---|---|
| `settled` | It has a result, and every source that gives one agrees |
| `in_progress` | Under way at the cutoff |
| `upcoming` | Listed, with both sides known |
| `postponed` | Put off. It has no new date yet, and is still owed |
| `canceled` | Called off for good. No longer owed |
| `conditional` | A side is not known yet, or it is played only if needed |
| `unresolved` | The sources conflict, or do not say enough. Its notes say why |

Two sources' games are one only where the identity registry says so.
A listing with the sides the other way round is turned, and noted.
A source's team the registry cannot place leaves the sides unknown: a result from that source alone settles nothing. Results are read in every form the sources store, as [studies](study.md) read them, and one that cannot be read settles nothing either.
Two unlinked games of one pair within 18 hours may be one game, so both are unresolved.

`season.audit()` compares the fixtures with what each team owes and lists the gaps.
Games that count for nobody, such as the NBA cup final, are kept apart from the standings.
`audit.blocks` says why a projection would be refused. No fixture is made up to fill a gap.

## What was known when

Only what had arrived by the cutoff is read, so `season.id` does not change when more is learned later.
The ID covers every fixture, roster, rule and the cutoff. Watermarks and source pins are in `season.origin`, outside it.
A fact stored late about an earlier time does change a fresh reading. The earlier watermark gives the earlier answer again.

Each remaining fixture also says how it is known to have been scheduled by then.
`audit.prospective` is true only if every one was `recorded` or `reported` at the time.
The archive reader below gives `archive`, because its file was put together after the games:

```python
from statseye.engine.season.nba import archive

season = archive(".data/nba", 2026, as_of="2026-01-15T17:00:00Z")
season.audit().prospective   # False
```

## Standings

`season.standings()` orders the table by the competition's rules and keeps every step.
`standings.explain(team)` gives the criteria that decided a place, the figures they used and who stayed level.
A tie no criterion breaks is reported as a tie. Nothing here draws lots, and a team's name never matters.

The NBA criteria are those printed under the league's standings (paragraphs L.2.a to L.2.c), read on 2026-12-16.
The pages for 2021-22 to 2026-27 carry the same text, which shows today's rules and does not prove each past season's.
As a check, the places computed from results alone were compared with the postseasons of 2022 to 2026.
Every play-in and first-round pairing, and its host, matches in all five seasons. That covers places 1 to 10 in each conference.
Places 11 to 15 decide no game, so there is nothing local to check them against.

| Case | What happens |
|---|---|
| A tie for a division lead | Broken first, and used only to say who leads |
| Some of several tied teams separate | Those left start again from the first criterion |
| No games to compare by a criterion | It does not apply, and the next is tried |
| A margin is needed and a score is missing | The tie stands, marked unknown |

## Play out the rest

```bash
python examples/season_tour.py
```

The tour runs offline on four made-up teams. It goes from a date and a frozen schedule to one whole simulated season.

```python
future = season.simulate(draws=100_000, seed=42, provider=provider)
cle = future.team("CLE")

future.standings()
cle.wins.quantiles([0.05, 0.50, 0.95])
cle.seed_distribution()
future.probability((cle.wins >= 50) & cle.makes_playoffs)
future.given(cle.seed <= 4).probability(cle.champion)
future.matchup("CLE", "BOS", round="conference_finals")
future.path(draw=1042)
future.explain_seed("CLE", draw=1042)
future.leverage(cle.makes_playoffs, top=5)
```

Each draw is one whole season. A game is played once in it, and the records, table, bracket and champion all follow from that outcome.
Every answer reads the same draws, so two answers cannot contradict each other.
`exact=True` follows every way the season can go instead, for a season with few games left.

Simulated seasons live in memory. None is written to a ledger.

### Where the chances come from

A provider answers for any two teams on either floor, including pairs with no game between them on the schedule.

| Provider | What it holds | Margins |
|---|---|---|
| `Matrix` | Chances supplied for each pair, with draws if given | No |
| `Margins(provider, sd=)` | The same chances, with a normal margin of a stated spread | Yes |
| `Strengths` | Points each team is better than average, home advantage, and spread | Yes |
| `Goals` | How many times an average side's goals each team scores and concedes. Goals are Poisson counts, so games can end level | Yes |
| `Serves` | What each tennis player adds to a point served and a point returned, on one surface | No |
| `Strengths.learned(season, scale=, home=)` | The existing [rating filter](../src/statseye/strength.py), run over results settled by the cutoff with parameters you give. Nothing is fitted | Yes |

With an `error` for each team, `Strengths` draws each team's strength once per simulated season.
Each game then keeps the chance the rating filter itself gives it, and one team's games rise and fall together.
Strengths do not move during the rest of the season, unless a `pace` is given.

`Strengths.learned` and `Strengths.fitted` leave out a walkover, since nobody played, and their note counts how many.
Where a side retired or was defaulted, it has lost. A score that has it ahead or level is learned as the narrowest win for the other side. Any other score is learned as it stands, though the match was cut short.
Any other result without a score is refused.

[`--doubt`](#keeping-the-doubt-about-each-team) draws them too, and plays each game by possessions.

A winner without a margin supports records. A place that only a margin could decide is then left open.

### Keeping the doubt about each team

The rating filter says how good each team is, and also how unsure it is of that. The application keeps this doubt for the seasons of the NBA. Until December 24, 2026 it left it out and took each team to be exactly as good as rated. That forecast can still be asked for by name:

```bash
python -m statseye.engine.season app --nba 2026            # with the doubt kept
python -m statseye.engine.season app --nba 2026 --exact    # without it, as before
```

`issue` and `travel` take `--exact` too. An invented basketball league is told without the doubt, and with it where `app` or `issue` is given `--doubt`. In code, `places.doubting(places)` and `places.exactly(places)` give the same competitions made one way or the other.

- Each simulated season draws every team's strength once, from its rating and the filter's own error in it. A team that is better than was thought is better in all its games that season.
- Each game is then played by the same possessions as without the doubt. Nothing is fitted.
- A game's chance is over all the strengths there may be. That is how often the seasons have a game of the table, so [Ask](ask.md) tells it as `direct`, and [Held together](together.md) checks it.
- The ranges of a season come out wider, and a game's chance a little nearer to even.

**It is the default for the NBA by the [owner's decision](../research/decisions.md)**, on a [count of four past seasons](../research/doubted/README.md). Its ranges of wins held 81% where they said 85%, and those without the doubt held 67% where they said 87%. The chance of a single game was a hair worse, and that of the title no better. Those seasons had been looked at before, so this is development, and not a test.

**A folder goes on with the forecast it was begun with.** The folder of a [live service](nights.md) or of a [watch](current.md) names its forecast, and one begun before there was a choice has the one without the doubt. So what it published can be made again. To go over to the new one, begin a new folder. A new folder has the doubt kept, unless `live run` or `current` is given `--exact`. Figures of the NBA in these documents that were worked out before that day are of the forecast without the doubt.

A [snapshot](recorded.md) opened with `--recorded` publishes nothing, and is told with the doubt whatever the service has.

What it does not do:

- **A game under way is played as rated, with the doubt left out.** Before the start, the chance is over all the strengths. From the first action on, it is that of two sides exactly as rated, and it does not depend on the strengths a season drew. So the chance jumps as the game begins, at 0–0 and with nothing learned. Over 31 games of the invented league it jumped by .005 on average and .012 at most. Title chances jump too: with one semifinal game at its first action, one team went from .630 to .637 and another from .111 to .102, over 100,000 seasons. A page that explains what moved a chance counts this jump as part of the game under way, or as something else that changed.
- **A game of a series that may not be needed** has two figures that differ. Its chance is over all the strengths there may be as of now. The seasons that play it are those in which the series went so far, and that is news of the two teams: the better one is less far ahead in them. In an invented best of seven, with a doubt of 4 points about each team, the better team at home had .800 for games five and seven, and won .774 and .731 of them in the seasons that played them. The first four games, and every game without the doubt, agree.
- **The score so far does not change what is thought of the two teams** for their other games. That waits for the result, as it does without the doubt.
- **A strength does not move** during the rest of a season.
- **It is only for seasons whose ratings are learned from their results**, as in basketball here. If no competition opened has them, `--doubt` and `--exact` are refused. The others are told as they always were.
- **Neither `--doubt` nor `--exact` goes with `--watch`.** What a watch published is read with the forecast it was begun with.
- **`exact=True` is refused**, as strengths cannot be listed in full.

An [edition](tomorrow.md#kept-editions) made with the doubt says so in `forecast`. It is compared only with others made so, and [what was said before](history.md) is read the same way. One folder can hold both. So the first NBA edition made with it has none before it to be compared with. An edition made with `--doubt` before it was marked so does not say it, and is read as one made without.

### What is refused

| Gap | What to pass |
|---|---|
| A game under way | `live={fixture: chance}`, from where it stands. It is never replayed from tip-off |
| An unresolved fixture | `play=[fixture]`, to play it as if still to come |
| Games owed and listed nowhere | `partial=True`, to leave them out |
| More games listed than owed | Nothing. Correct the schedule |

Whatever is passed is kept in `future.provenance()["assumptions"]`.

### Formats that cannot be declared

Each of these is refused with a reason. None gives a wrong number.

| Format | What happens |
|---|---|
| A tie over two legs, decided on aggregate or away goals | A `Tie` is best of an odd number of games. Two games are refused |
| Points for losing after overtime, as in ice hockey | `points` are for a win, a draw and a loss, and no provider says whether a game went to overtime |
| The best third-placed teams go through | A bracket takes a place of one group. Nothing ranks the same place across groups |
| Soccer groups and then a knockout, with `Goals` | A level game in the knockout is refused, as nothing here plays extra time or kicks. `Matrix` plays it where `decided` says who goes through, and `Strengths` plays every game to a winner, the group games too |

### The same draw every time

A random number is addressed by the seed, competition, game or bracket slot, purpose and draw.
More draws, other batches, more workers or a different order of teams give the same seasons. `future.extend(draws)` adds to a sample.
`future.path(draw)` opens one season. Under a condition a season keeps its number, `path()` opens the first that meets it, and one that does not is refused.
`batch`, `workers` and how a sample was added to are not part of `future.id`. Everything that may change an answer is: every chance, margin and score of every law, the rules played by, and which seasons a condition kept.
`path.upto(n)` gives the season after `n` of its games. The same provider and seed finish it the same way.

### One question, one answer

Every release keeps this rule: the same sporting question, asked with the same information, assumptions and random seed, gets the same answer wherever it is asked.
The engine, `Engine.season`, a projection kept up to date, the questions about one team, the command line, the dashboard, the page of a season, and the report with its tables are all checked against a season simulated on its own.
So are the errors, the share of seasons a tie leaves open, and what is said where there is no answer.
[The tests](../tests/test_engine_season_parity.py) must pass before anything is released. A new place to ask a question is added to them.

### How sure an answer is

`future.estimate(event)` gives the probability with its sampling error and the share of seasons a tie leaves open.
`low` and `high` bound the answer over all seasons, whatever those ties would have given.
Sampling error says nothing about whether the provider's chances are right.

## Ranking and certainty

A simulated chance of 1 is not a proof. `season.certain("CLE", 6)` is.
It looks at every way the remaining games can go, uses no probability and counts ties against the claim.
It answers `clinched`, `eliminated` or `open`, with the fewest wins that make the place certain.
`open` includes cases that only a tie-break settles.

| Call | Answers |
|---|---|
| `season.combinations("CLE", 6, fixtures)` | Every way up to ten games can go, and whether the place is then certain |
| `season.guarantees("CLE", 6, fixtures)` | Each smallest set of results that makes it certain, the shortest first. `({},)` is certain already, and `()` is not possible from these games alone |

A table ordered by wins must have no draws, and every team must play as many games.
A table ordered by points is counted way by way, so it answers once at most 12 games are left, which covers a league's last day. The figures are then points.

## The postseason

The bracket is played from each draw's own table. Later games exist only once their teams are known.
Games already played are kept, and one that has no place in the bracket is an error.

A listed game of a series goes by its number in it: its place among the pair's listed games, by date.
A game called off has no number, and one without a date comes last. Games really played come before those still to come.
So a result put into game 3 is game 3's. Games 1 and 2 are still played, and a season whose series ends before game 3 does not use it.

| Refused | Why |
|---|---|
| A result in a game that may be before or after another of its series | The one listed first is postponed, or both have no date or the same one. `move` gives a postponed game a new date. Where one side wins both, either may be first |
| A result in a game its series is sure not to reach, or between two who cannot meet | No season has a place for it |
| Games of two teams who, in some season drawn, meet twice in one stage | Which tie each is of cannot be told. Give each tie its own `stage` |

Only listed games are counted. Where an earlier game of the series is missing from the list, the numbers are too low, and nothing shows it.

| Term | Meaning |
|---|---|
| `qualifies_directly` | Has a place in the field by its seed alone |
| `reaches("play_in")` | Plays in the play-in |
| `makes_playoffs` | Plays in the first round, by either way |
| `reaches(round)`, `champion` | Plays in that round, wins the last one |

Each is a share of all seasons whose bracket is resolved. A season is open when no rule separates teams that the bracket needs apart, or decides home court.
Home court in the NBA Finals on level records is an assumption, since the league's own text for it was not found. It is listed with the others.

## Soccer and tennis

A league with draws and a tennis knockout run on the same code. The rules are in the declaration.

```python
from statseye.engine.season import synthetic
from statseye.engine.season.soccer import archive

held = archive("soccer-match-event-dataset", as_of="2018-03-01T12:00:00Z")
league = synthetic.league().simulate(10_000)
league.team("pelham").finishes("relegated")
league.team("tallgrass").champion

draw = synthetic.draw()
draw.scenario(withdrawn=["seed-2"]).simulate(10_000)
```

**Premier League.** The table goes by points, then goal difference, then goals scored.
Once all 380 games are played, clubs still level are parted by points in their own two games, then by goals scored away in them. After that the league holds a play-off, so the tie is reported.
These are rules C.4 to C.7 and C.17 of the 2024/25 handbook, [as the league quotes them](https://www.premierleague.com/en/news/4183163), read on 2026-12-16. Other seasons' handbooks were not read.
The league uses the last two steps only where the title, relegation or another competition hangs on them. Here they order every place.

`places` names what finishing somewhere means. `champion` and `relegated` are declared. European places also depend on cups and other leagues, so add them yourself for one season.
A tie matters to a question only when it crosses the line the question is about.

The 2017-18 table, worked out from the 380 results of the public archive, is checked in the tests. Goal difference was the only tie-break that season needed.

**Tennis draws.** `tour_draw` takes a draw that has been made and checks its size, seeds and byes against sections 7.15 to 7.18 of the ATP's 2026 rulebook. It never draws one.

| Case | What happens |
|---|---|
| A bye | The player goes through with no match counted |
| `Result(1, how="walkover")` | The other goes on. No score. It counts as one match won |
| `Result(-1, 1, 0, how="retired")` | The side that retired has lost, whatever the score |
| A player replaced before the first round | The substitute is on that line of the draw |
| `scenario(withdrawn=[player])` | Whoever was to meet the player goes through, by a walkover |

`Match(home, away, rules).chance(state)` gives the exact chance of a match from any score, for every format the event rules can play. It treats each point on one player's serve as alike.

## Scenarios

There are three separate operations.

| Question | Call |
|---|---|
| What if it turns out that... | `future.given(event)` keeps the seasons in which it happened |
| What if we made it so... | `season.scenario(...)`, then `simulate` and `future.compare(other)` |
| Why did it change? | `explain_change(before, after, event)` |

```python
other = season.scenario(force={"0022500947": "CLE"})
hurt = season.scenario(unavailable=["player-123"], duration_games=20)
change = future.compare(hurt.simulate(100_000, seed=42, provider=provider))
change.probability(cle.champion)
```

With one seed, each season has a twin in the other future, and only what the change touches differs.
The error given is that of the difference itself. It holds also where a tie, a condition or fewer draws leaves the two sides with different seasons to answer from.
A winner put into a game under way keeps the margins its `live` chances allow, so pass `live` to the scenario as well. Without it the margin is one from before the game began, and the assumptions say so.
A player's absence needs `Strengths(players={player: points})`. The value is yours to supply, and a provider without one refuses.
`duration_games` counts the team's next games of the table, one under way first. It is refused where that order is not known: a postponed game without a new date, or one with no result on record. `move=` gives a postponed game a date.
Being out changes nothing in a game under way, since its `live` chance already stands for whoever is playing. The assumptions say so. A player put out twice is out once.
A settled result is changed only with `counterfactual=True`.

`given` refuses a condition no season meets. It says whether that was shown to be impossible or only never drawn.

`future.leverage(event)` ranks every game left by how far its result moves a chance, including games the team does not play in.
Each branch comes with its own chance, and the branches put together give the baseline back.
`intervene=True` puts each result in and replays the season.
The two agree when games tell nothing about each other. They differ when strengths are drawn, because a win is then also news about who is strong.

`explain_change` plays the earlier season again with the revisions, results, schedule, rosters, games that stand another way and provider put in one after another, in two orders.
What each is worth depends on the order, so it reports both and what is left over.

## Questions about one team

```python
from statseye.engine.season import brief

print(brief(future, "CLE", earlier=yesterday))
```

```bash
python -m statseye.engine.season demo --size league --ask redfield
```

A brief answers the questions below and marks each with its kind. One that cannot be answered says why.

| Question | Call | Kind |
|---|---|---|
| How likely is the title? | `future.estimate(cle.champion)` | probability |
| Which five games matter most to it? | `future.leverage(cle.champion, top=5)` | conditional |
| Whom should Cleveland want to win tonight? | `future.rooting("CLE")` | intervention |
| What is the easiest plausible way to the Finals? | `future.routes("CLE", "finals", by="through", plausible=0.005)` | probability |
| Who is likeliest to knock it out? | `future.exits("CLE")` | probability |
| How likely is one Finals pairing? | `future.matchup("CLE", "OKC", round="finals")` | probability |
| What changed since yesterday? | `explain_change(yesterday, future, cle.champion)` | attribution |
| Which results together would settle a place? | `season.guarantees("CLE", 6, fixtures)` | proof |

The kinds are not interchangeable:

- **probability**: how often it happens in the simulated seasons.
- **conditional**: how often, among seasons in which something else also happened. It includes what that tells about who is strong.
- **intervention**: how often, once a result is put in and the rest played again with the same luck.
- **attribution**: how much of a change each piece of news accounts for.
- **proof**: true in every way the season can go, with no probability in it.

`rooting` puts each result in, since wanting a result is about the result. It names every result that cannot be told from the best, and none where nothing stands out at three standard errors.
In a route, `offered` is how often the way is open, `through` how often the team comes through it, and `chance` the two together. A way seen in fewer than 100 seasons is left out, so long routes need many draws.

`future.scenario(force={id: "CLE"})` plays a changed season from the same random numbers.
`a.compare(b)` is always `b` less `a`, so `future.compare(scenario)` is what the scenario adds.

## The report

One command makes the whole report, offline and with no data:

```bash
python -m statseye.engine.season demo --out season-report
```

Open `season-report/index.html`. It holds its own data and asks the network for nothing.
The season is invented: thirty teams in the NBA's format, with every round played. `--size` takes `four`, `league` for twenty soccer clubs, or `draw` for a tennis knockout.

| File | Holds |
|---|---|
| `index.html` | What the projection rests on, the table, chances of every round, wins, places, games by how far they move a chance, a scenario, who meets whom, and whole simulated seasons |
| `season.json` | Everything the page shows, with provenance and IDs |
| `standings.csv`, `wins.csv`, `seeds.csv`, `matchups.csv`, `leverage.csv`, `scenario.csv` | The same numbers as tables |

Any chance on the page opens to show the count behind it and a simulated season in which it happened. That season lists its bracket, final table and tie-break steps.
The same command writes the same bytes again. Times and machine details are kept out of the files.

For real results, use the local NBA archive:

```bash
python -m statseye.engine.season nba 2026 --as-of 2025-12-15T17:00:00Z --as-of 2026-01-15T17:00:00Z --focus CLE --force 0022500947=CLE --out cleveland
```

Each `--as-of` becomes a date to choose on the page. `--force` puts a result in and compares.
A season that cannot be projected as it stands is refused, with what to pass. `--play FIXTURE` plays one whose result is not known.

The archive was put together later, so the page says that the remaining schedule may not have been known at the cutoff.
The rating filter's chances have not been tested on how seasons end. Treat them as a demonstration.

From Python:

```python
from statseye.engine.season.explore import explain, save

save(explain([december, january], scenario=other, focus="CLE"), "cleveland")
```

`python -m statseye.engine.season bench` times the invented season on your machine.

## Keep one up to date

```python
from statseye.engine.season import refresh

later, reuse = refresh(future, season_now, live={id: law})
reuse.seasons                  # how many had to be played again
```

`refresh` plays again only the seasons in which the news moved a result, and gives exactly what a new simulation would. [Projections kept up to date](timeline.md) does this through a night, keeps what each one said, and marks those a later correction changes.

[One application](application.md) has all the pages below behind one selection: `python -m statseye.engine.season app`.

[A night on one page](dashboard.md) replays a whole evening of games and shows what each did to the season. [A season on one page](chronicle.md) does the same for a whole season, day by day. [Several sports on one page](explorer.md) asks basketball, soccer, tennis and football the same questions. [Who played, and with whom](people.md) does it for the players. [A workspace](workspace.md) keeps scenarios by name, combines them and checks their runs. [Questions in words](ask.md) are answered by the same code. [A projector left running](service.md) recovers from crashes and says how it is, and [a rehearsal](rehearsal.md) puts it through everything that goes wrong. [Live nights](nights.md) runs it while the games are played. [Every sport, the same way](reliability.md) runs soccer and tennis through it too, killed and not, and [starting cold](startup.md) keeps work from one run to the next.

## Check a season of your own

```python
from statseye.engine.season.integrity import alike, problems

problems(season, provider, live={id: law}, recorded={id: actions})   # []
alike([provider, another], matchups)                                 # []
```

Run `problems` on a competition or provider you write, before you trust what it says. It plays the season a few hundred times and returns, in words, every place where one of these fails:

- no game has a chance of an ending its rules do not allow
- seasons drawn in parts, or added later, are the same seasons
- a path meets the condition it was picked under
- putting in one result leaves every other game's luck alone
- another chance for a game under way changes the ID
- the error of a difference agrees with one found by leaving out blocks of seasons
- a game under way goes on from exactly what was recorded

`alike` finds providers that share an ID and not their chances. An empty list says nothing about whether the chances are right.

## Speed

Measured on an Apple M6 with 16 GB, Python 3.12 and NumPy 2.5, for the NBA from 2026-01-15: 628 games left, then the whole postseason.

| Draws | Time | Peak memory |
|---:|---:|---:|
| 1,000 | 0.10 s | 94 MB |
| 10,000 | 0.61 s | 281 MB |
| 100,000 | 6.1 s | 336 MB |

Four and eight workers gave 5.2 s and 6.3 s at 100,000 draws, with 801 MB and 1.4 GB. One is the default.
