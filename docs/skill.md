# One strength filter for any sport

`statseye.skill` forecasts the margin between two sides and learns from results as they come out. It needs NumPy and nothing else. It was [tested on held-out games of four sports](../research/climb/README.md): better than the earlier model in each, and still behind the closing price in each.

```sh
python examples/skill_tour.py    # invented teams, no data
statseye sport                   # a sport that finds its own settings
```

For races, golf and whatever else has many at once, see [contests of many](race.md). To see your own file in a browser, see [the page](gui.md).

## A forecast

```python
from statseye.presets import preset, untuned
from statseye.skill import Contest, Skill

model = Skill(untuned(scale=12))             # a sport nobody tuned: how far margins spread
game = Contest("g1", at=0.0, season="2026", home={"team:Reds": 1}, away={"team:Blues": 1})

told = model.forecast(game)
told.home, told.draw, told.away              # who wins
told.above(6.5)                              # by more than 6.5
told.range(0.8)                              # the middle 80% of margins
told.doubt                                   # points of doubt about the sides themselves
told.why()                                   # what each part adds, which sums to told.mean

model.learn(game, margin=12, line=4.5)       # after it is out; the line is optional
```

`preset("nba")`, `"nfl"`, `"soccer"` and `"tennis"` have the tuned settings. Tennis also reads `surface:` and `pool:` (country) parts and the factors `busy`, `new`, `hurt`, `rest`, `youth` and `older`, which [the study](../research/climb/data.py) shows how to work out. `preset("soccer-lineups")` is for when the elevens are out: give each starter as `"player:<id>": 1 / 11`, and `worth` as the log of the starters' mean market value, home less away. For anything else, `untuned(scale, draws=0.25, home=False)` takes plain facts of the sport.

**You own the clock.** Learn from a result only once it was out, and ask in time order. A question teaches the model nothing, but moves it on to the time and season asked of, and that stays: see [What if](#what-if).

**Points are told too small.** Past margins are bent before strengths are learned from them, so that a rout counts for less, and this is not put back. So `told.mean`, `told.why()`, `strengths()` and `home` say too few points. Who wins hardly suffers, as the luck of a game is found together with it, and neither does which part matters most. On invented leagues, where the truth is known, the true gap was so many times the one told:

| League | `fit(past)` | `untuned`, as above | No bend |
|---|---:|---:|---:|
| Even sides (5 points apart, luck 11) | 1.17 to 1.19 | 1.18 to 1.21 | 1.01 to 1.03 |
| Sides 9 points apart, luck 12 | 1.11 | 1.21 to 1.24 | 1.01 to 1.02 |
| Sides 12 points apart, luck 12 | 1.06 to 1.07 | 1.21 to 1.25 | 1.01 |

Each row is two runs, of three and four leagues. With past closing lines, which are not bent, it was 1.03. Taking out a star player moved the forecast too little as well: the true change was 1.23 times the one told with the bend of the NBA preset and 1.30 times with the usual one. Chances to beat a margin suffer a little: that the favourite of an even league wins by more than 10 was told 33.3% and came 36.5% in one run, and 32.8% and 34.6% in the other. Nothing was changed, as this needs a count on real games first.

## If you have no odds

Say so. The usual settings lean on past closing lines given to `learn`, and do badly without them.

```python
Skill(untuned(scale=12, odds=False))    # a sport nobody tuned
Skill(preset("nba", odds=False))        # a tuned one
```

Log loss of who won on held-out games, with no odds given in either column:

| | Games | Usual settings | `odds=False` | Closing price |
|---|---:|---:|---:|---:|
| NBA | 4,954 | .6239 | **.6161** | .6036 |
| NFL | 3,770 | .6376 | **.6314** | .6234 |
| Soccer | 12,457 | .9790 | **.9647** | .9504 |
| Tennis, WTA | 3,800 | .6433 | **.6159** | .5793 |
| Ice hockey, `untuned` | 19,735 | .6868 | **.6758** | |
| Baseball, `untuned` | 64,895 | .6908 | **.6853** | |

The soccer figure is from before it learned draws as results come, which is told below. In baseball the usual start was worse than knowing nothing (.6901). The presets `mlb` and `nhl` were tuned without odds and are the same either way. With `nfl-passer`, use `statseye.football.Form(odds=False)` as well. Without odds the line-ups of `soccer-lineups` were not shown to help.

## Let a sport find its own settings

With past games of your own, nobody has to tune anything:

```python
from statseye.adapt import Played, fit

past = [Played(contest, margin=3, ready=when_it_was_out), ...]   # any order
found = fit(past)                       # home=False where nobody is at home
found.settings                          # to keep
model = found.model()                   # has learned from every game given
```

**To go on forecasting as results come, use `Live`.** It calls `fit` again each time a quarter more results are out. If the first draw comes between these fits, it also refits before the next forecast. With `about`, only a draw in the named competition triggers the extra fit.

```python
from statseye.adapt import Live

live = Live(past)                       # home and about as in fit
live.forecast(game)
live.learn(Played(game, margin=3, ready=when_it_was_out))   # in the order they came out
live.settings                           # as last found
```

The original study tested the regular schedule before the extra fit for a first draw was added. Over the next 1,000 games, regular fits lowered the loss compared with fitting once in twelve groups of histories from small-college basketball to the FA Cup. None had been used to design it, and none was worse.

| Games at the start | 50 | 200 | 1,000 | 2,500 |
|---|---:|---:|---:|---:|
| Change in log loss | **−.0262** | **−.0109** | **−.0022** | **−.0004** |

`fit` then looked for nothing under 100 games, which is part of the first number. It now does from 20 on. All the looking again took one to three and a half seconds in total with the compiled loop below, over those 1,000 games. Most forecasts take no longer than before, and the one that sets it off waits for it. Once a game has ended level, forecasts tell of a draw too, so read `chances` by its length or use `told.draw`.

`fit` reads the start from the scores, forecasts each game from what was out before it, and looks for settings that would have done better, along the ways in which known sports differ. **Twenty games are enough to begin**, 1,000 take about half a second, and 6,000 two to eight seconds. `found.after` is the loss on games that chose the settings, so expect new games to gain less.

**With a C compiler on the computer, `fit` can be several times faster.** Build its inner loop once:

```bash
python -m statseye._fast
```

A thousand games then take about .02 seconds where a league has up to 60 sides, not .5, and .4 where it has hundreds, not .8. The settings found are the same to within rounding. Nothing is built unless you ask, and without it numpy does the work. From 400 games and 64 sides on it also counts four steps of the search at once, on as many cores, which halves the time again and finds the same: .16 seconds for 1,000 college basketball games, .30 with box scores. In a process started to share work it keeps to one core. Build again after an update that changes the loop. What both sides score takes more replays, so `statseye sport` gains most: finding all it needs from 2,000 games of 30 sides took 6.2 seconds with numpy and .4 with the loop, and from 10,000 games 33 and 1.8. Games of one side against one other go this way, and `fit(past, about=...)` with several competitions, below.

Log loss of who won on later games, with no odds. The search had not met these sports. The three steps told below the table were partly designed on them, and were tested elsewhere:

| Games to learn from | 100 | 400 | 1,000 | 6,000 |
|---|---:|---:|---:|---:|
| Australian football | .6377 → **.6335** | .6435 → **.6396** | .6455 → **.6423** | .6488 → **.6443** |
| Women's college basketball | .5895 → **.5894** | .5751 → **.5353** | .5598 → **.5069** | .5273 → **.4656** |
| Women's football between nations | .8699 → **.7633** | .8593 → **.7130** | .8709 → **.7257** | .8588 → **.6759** |
| Men's one-day cricket | .6359 → **.6239** | .6430 → **.6213** | .6584 → **.6349** |  |
| Women's T20 cricket | .6124 → **.5396** | .6080 → **.4949** | .5936 → **.4744** |  |

The first number is the untuned start and the second is what `fit` found. On the same windows it was better than an Elo tuned on the same games in all five sports, though in one-day cricket not clearly so from 1,000 games on ([the study](../research/climb/README.md)). None of these histories has odds, so nothing is said here of beating a market.

It was then asked, with nothing changed for them, on handball, German ice hockey, rugby between nations, rugby sevens, and college ice hockey, field hockey and women's football. Beside an Elo tuned on the same games its loss was lower by .033 [.027, .040] on average, over 105,000 forecasts. It was worse in one of the eight groups, college ice hockey, as a single score there was typed wrong. That fault is mended, and it is now better in all eight.

**One score typed wrong does not spoil a sport.** A margin over 20 times the usual one is not counted when `fit(past)` works out how wide margins are. Before, such a slip cost .086 on average, and now .0004. That is about who wins. How much is scored has a rule of its own, [below](#how-many-points). Still look your scores over: a wrong winner, or a margin that could be true, is believed.

**Look for sides under two names, above all if you join sources.** A club that one file calls Millonarios and another Millonarios FC starts from nothing the second time.

```python
from statseye.check import doubts, rename

for d in doubts(past):
    print(d.what, d.about, d.why)       # name ('team:Millonarios', 'team:Millonarios FC') alike, 160 and 10 games, ...
past = rename(past, {"team:Millonarios FC": "team:Millonarios"})
```

It lists names that read alike and never met or played on one day, and margins that cannot be true. Nothing is changed until you say so. Where a football season came from another source than the past, joining every pair it gave lowered the loss by .0069 [.0038, .0099] on average over seven countries: 261 of 327 clubs were joined rightly and none wrongly. Among a thousand colleges with names much alike, 88% of its pairs were right, so read the list. It cannot know that UConn is Connecticut, and with a dozen names or fewer it may miss a pair, as it cannot tell which words are common. Put the coming games in too if you have them, as only names and days are read for this. Games told twice, hosts and guests swapped and dates some weeks out cost next to nothing, and are not looked for.

**Where a contest can end level, the width of a draw is learned as results come.** It used to be set once, and told too few draws. On English football from 1888 to 1998, Test cricket and the County Championship, none used before, learning it lowered the loss by .0055 [.0027, .0082] on average and made no sport worse. `fit(past)` does this by itself. `preset("soccer", odds=False)` does too, which was better by .0043 [.0027, .0059] on 15,320 games of three leagues before 2019 that it had not met. `preset("soccer")`, which reads past odds, does not: there the gain was not clear. For settings of your own, give them `ends=statseye.adapt.ENDS`; without it nothing changes. `model.level` is half the width in points as learned so far.

**Where nothing ends level, how bold to be goes on being learned.** How far a gap in strength goes towards a chance was set once, from the past. `fit(past)` now lets each new result move it a little. On college basketball below the first level, small-college basketball, the EuroLeague and EuroCup, college football since 2021 and women's tennis to 2006, none used before, this lowered the loss by .0012 [.0008, .0016] on average. It was .0032 in small-college basketball and nothing in tennis, and no sport was wholly worse. It takes no more time. For settings of your own, give them `ends=statseye.adapt.BOLD`.

**A side that turns up later need not be an average one.** `fit(past)` finds how strong such sides were when they came: promoted clubs, small colleges, new national sides. On European club cups, seven first divisions, ten national cups and Indian state cricket, none used before, this lowered the loss by .0051 [.0039, .0063] on average, and by .0160 in the national cups. For settings of your own it is `new` of a `Kind`.

**A side never seen is known a little by whom it meets.** Sides mostly meet others near their own level, so `fit(past)` lets a new one start with a share of the level of its first opponent, and finds the share. On six kinds of history not used before this lowered the loss by .0002 [.0001, .0003] on average. It was clear in the FA Cup, .0007, and in college volleyball, .0005, and nothing in leagues of alike sides. For settings of your own it is `meet` of a `Kind`.

**Say who starts, if you know.** Names are enough. The filter counts in how many games it saw each person before, and learns from results what it is worth that one side's people were seen more often than the other's.

```python
game = Contest("g1", at, "2026", {"team:Reds": 1}, {"team:Blues": 1},
               people=(["Ann Lee", "Bo Diaz", ...], ["Cy Roy", "Di Ngo", ...]))   # home, away
```

Name them in past games as well, one name to one person. `fit(past)` does the rest and looks no longer for it. On eleven groups not used to find this, the loss was lower by .0030 [.0025, .0036] on average and none was wholly worse:

| College basketball | WNBA | Domestic cricket | NBA | Cricket, lesser nations | Baseball | Football, ice hockey |
|---:|---:|---:|---:|---:|---:|---:|
| **−.008** | **−.0046** | **−.0041** | **−.0037** | **−.0026** | **−.0005 to −.0007** | not clear |

The gain was as large from 2,500 past games as from 400. A game without names is forecast without them, so ask again when the line-ups are out.

**Where partners change, as in doubles, name the two of each pair in the same way.** `fit(past)` sees that a side is nothing but its people, as every pair seen again had the same two. Each player then has a strength of their own, and a new pair of two who have played before is no stranger. On men's tennis doubles and on badminton, never used before, this lowered the loss of who wins by .0085 [.0067, .0102] against only counting how often each had played, and by .0181 [.0152, .0209] against no names. How much is scored is told a little worse after 100 matches and better after 1,000. `found.settings.each` says that it is so, and `strengths()` of the filter then ranks players. Name them in every match, past and to come. In a file for `statseye sport`, write a side as `Ann Lee / Bo Diaz`.

**Say what they did, too, if you have it.** Give any numbers, under any names, for each person in a past game:

```python
past = [Played(game, margin=7, ready=when_it_was_out,
               did={"Ann Lee": {"points": 21, "minutes": 33}, "Cy Roy": {"points": 9, "minutes": 28}, ...}), ...]
found = fit(past)
found.settings.did      # what is usual of each number, and how many games it takes to tell who is good
```

The filter keeps each one's average and learns what the averages of those who start are worth. It works out by itself how far to trust a number: points tell after a game or two, runs allowed only after dozens. Give a number only to those it is about, such as strikeouts thrown to pitchers and shots faced to goalkeepers, and there is no need to say who is which. On twelve groups of games not used to design it, this lowered the loss by another .0017 [.0013, .0022] on average, and none was wholly worse:

| WNBA | NBA | NFL, quarterbacks | One-day cricket, lesser nations | Baseball | Ice hockey | College basketball | Football |
|---:|---:|---:|---:|---:|---:|---:|---:|
| **−.007** | **−.0035** | **−.002** | **−.0016** | **−.0015** | **−.0013** | **−.001** | not clear |

Names and numbers together gave .0086 in the NBA, .0099 in the WNBA and .0078 in the NFL. After a new game, pass the same to `Live.learn` or as `did=` to `model.learn`. With `about`, below, the numbers from the competition you ask about are used. The presets below were tuned with facts of their own for baseball, hockey and quarterbacks; use those where one fits your sport.

**How often a side itself was seen is counted too**, with nothing to give. The better go on in a cup and in a tournament, so it matters most there: .0083 in women's tennis and .0049 in the FA Cup. On twelve groups not used to find it the loss was lower by .0017 [.0012, .0021] on average, mostly where the past is short, and none was wholly worse. In a league where all play equally often it says nothing. It is left out where you give other competitions with `about`, as below. For settings of your own these are `people` and `sides`, each a worth in scales and how unsure it is; without them nothing changes.

**A cup is best learned from everything its sides play.** Name each game's competition, give `fit` all of them, and say which one you ask about:

```python
past = [Played(Contest("g1", at, "2026", {"team:Leinster": 1}, {"team:Toulouse": 1}, where="Champions Cup"), 7, out), ...]
found = fit(past, about="Champions Cup")
found.settings.apart    # 0 if the other competitions did not help and are left out
```

On rugby union, cricket and football never used before, this lowered the loss by .0104 [.0081, .0125] on average, the most of anything here. It was .045 in the Austrian cup, .022 in the South American cups and .016 in rugby's European cups. In leagues it changed nothing that can be told from luck. It works out by itself how much another competition's result is worth, and gives each its own home edge and width of a draw. It takes the others in only if past games of yours would have been clearly better for it. If sides come from several leagues, add a part such as `"league:Top 14": 1` to each, which tells how far leagues are apart. A side outside them needs one too, such as `"league:none": 1`. Fourteen thousand games of 520 clubs take about 24 seconds, and 5 with the compiled loop above; 2,800 games of 300 clubs take 11, and .6 with it.

**So are its people.** Name who starts in the other competitions too, and `about` knows a newcomer to one league by the games played in others. No side has to play in both: a new T20 league can be given all the older ones. On six groups not used to find this, naming them lowered the loss by .0079 [.0039, .0125] on average, by .027 in qualifying for Europe's cups and by .009 in seven short cricket leagues. It helps most in the first hundred games and nothing clear from 2,500 on. One person needs one name everywhere, and two sides must not share one: many sources number their teams from 1 in each league.

Do not put several competitions into `fit(past)` without `about`: in design that was mostly worse than leaving the others out, and in all 14 leagues, as cups that never end level taught it that leagues do not either.

**Give it whatever else you count.** Shots, rebounds, runs, a half-time score: put them in as home less away, and `fit(past)` finds which of them show how strong a side is.

```python
past = [Played(contest, margin=1, ready=when_it_was_out, measures={"shots": 7, "corners": -2}), ...]
found = fit(past)
found.settings.box      # what each is worth, or None if they did not clearly help
model = found.model()
model.learn(game, margin=2, measures={"shots": 4, "corners": 1})    # after each new game, the same names
```

They are learned from only when the game is over. Nothing is used unless past games would have been told clearly better, which takes a few hundred games. On seven kinds of history not used to find this, the loss was lower by .0026 [.0016, .0038] on average and no sport was wholly worse. **Most of that is T20 cricket**, .016 in India's own cup, where a file tells who won and not by how much. Australian football gained .0014 and college football .0008. In the NBA it was never switched on, and in baseball and tennis it did nothing that can be told from luck. On ten more histories, tried after it shipped, the loss was lower by .0022 [.0018, .0027] and none was wholly worse: volleyball gained .007 to .010, one-day cricket .003, and baseball and tennis .0004 at most. On sixteen groups seen before, men's and women's T20 between nations gained some .02, football .005 to .006, college volleyball .006 and college basketball .003. The WNBA lost .001, so there leave `measures` out. Finding the settings takes twice as long, .05 seconds for 1,000 games of a small league with the compiled loop. With `about`, other numbers are not used yet.

Where the numbers did not come with a game, it is learned from its margin alone.

**Give it past closing lines, if you have them.** Nothing else teaches it as much. A line is the margin that was expected for the home side, 4.5 where it was the favourite by that. The filter learns from it once that game is over, and never needs the one of the game you ask about.

```python
from statistics import NormalDist

chance = (1 / 1.60) / (1 / 1.60 + 1 / 2.45)         # from decimal odds, without the bookmaker's share
line = 12 * NormalDist().inv_cdf(chance)            # 12 is the usual margin. Use 1 where only who won is told
past = [Played(game, margin=7, ready=when_it_was_out, line=line), ...]
found = fit(past)
```

On nine histories not used to design it, past lines lowered the loss by .029 in men's tennis, .020 in college football, .009 in the NBA, .006 in the NFL and baseball, and .005 in ice hockey. It is most where the past is short. Where half of your games or more have a line, `fit` also judges its settings by these lines, as they tell better than one result who was the likelier to win. That brings forecasts a little nearer to the closing price, by .0012 [.0011, .0014]. They stay behind it. Bookmakers write a favourite as -4.5, so turn the sign; `statseye.check.doubts` tells you if the lines are the wrong way round.

**Say what a game is played on, where that suits some sides more than others.** One word for each game is enough, in any sport. Each side then has a strength anywhere and a little more or less of it on each ground. Results on clay teach something of grass, but less than of clay.

```python
game = Contest("1", at, "2026", {"team:Ann Lee": 1}, {"team:Cy Roy": 1}, neutral=True, on=("clay",))
```

`fit` finds how much it matters, and `settings.kinds["on"]` holds it. By surface it lowered the loss in tennis by .0005 to .0008 without lines and by .0010 to .0034 with them, on years not used to design it. More past games give more. Test cricket in Asia or elsewhere gained most, on few matches. Give the one thing that matters most: a second beside it, indoors or not, did worse in tennis. Roofs in the NFL, friendlies in football and day games in baseball were not worth telling, and cost .0003 on average.

**Say where a contest is longer than most.** The better side wins best of five more often than best of three. Pass `long=True` for those games, in the past and to come, and `fit` finds how much wider the gap is, as `settings.long`. In men's tennis from 2011 to 2024 it found about 1.16 times, and the loss fell by .0011 [.0007, .0015] with past lines. Without lines the gain is not settled, .0003 [−.0001, .0007].

**Give it what is known before a game.** A ranking, days of rest, what the eleven who start would cost: any number, home less away. Take the log of a ratio where it runs over many sizes, as ranks do.

```python
facts = {"rank": log(rank_away / rank_home), "rest": days_home - days_away}
game = Contest("1", at, "2026", {"team:Reds": 1}, {"team:Blues": 1}, factors=facts)   # past games, and the one you ask about
```

`fit` uses a number only if it would have told past games clearly better, and `settings.factors` names those it uses. What each is worth is then learned with every result. It is most where little is known: after 100 past matches the ranks lowered the loss by .017 to .020 in tennis, and from 1,000 on by nothing that is sure. The value of the starting eleven lowered it by .0013 in fourteen football leagues, at every size. Days of rest told nothing that is sure in the NBA, and five numbers drawn by lot were never used. **Give nothing that is known only afterwards.** `doubts` tells of numbers that contradict each other in a few games, as in one tennis file where two columns were swapped for a week, and of files that give a whole event one date.

If your sides have other parts, or you want to set how facts are used yourself, give a `start` with them: `fit(past, start)` looks for each of its numbers by itself, and keeps your start under 1,000 games. For a file of scores, use `statseye sport games.csv`, which takes a `competition` column as well, pairs of columns such as `home_shots` and `away_shots`, a column `line` or the odds in `home_odds` and `away_odds`, a column `on`, a column `long`, and pairs such as `home_known_rank` and `away_known_rank`. Sides written as `Ann Lee / Bo Diaz` are pairs.

Leave both scores blank to forecast a match from [earlier calendar dates](gui.md#which-results-count) only. Even with start times, no result from that day counts. A match needs two earlier results, including one win, in the chosen competition. Naming two sides with `statseye sport games.csv Reds Blues` asks about a new game the day after the last score.

### Who played, in a file

A pair of columns `home_players` and `away_players` may tell who started, parted by `;`, in any sport of sides:

```csv
date,home,away,home_score,away_score,home_players,away_players
2026-12-20,Reds,Blues,81,74,Ann Lee;Bo Diaz;Cy Roy,Di Ngo;Ed Fox;Flo Bay
2026-12-27,Blues,Reds,,,Di Ngo;Ed Fox;Gus Orr,Ann Lee;Bo Diaz;Cy Roy
```

```sh
statseye sport games.csv                                                  # the games to come, with their line-ups
statseye sport games.csv Reds Blues "" "" "Ann Lee;Bo Diaz" "Di Ngo;Ed Fox"   # one of your own
```

It counts how often each side's people were seen before, and learns from results what that is worth. **It is used only where it helped.** The past games of the file, after the first 30%, are forecast with names and without, each from those before it. Names are used if they lowered the log loss by more than 1 in all. The command says which it is.

**A game with no line-up is told from the sides alone**, to the last bit as if the columns were not there. The same goes for `statseye season` and [your own season](own.md), which never use them. No line-up is guessed.

On 79 files of leagues whose names were never used before, this lowered the loss of who wins by .0014 [.0008, .0020] on average over four sports: by .0018 in college basketball, .0016 in Australian football and .0015 in baseball. In soccer it was .0005 [−.0012, .0023], which is no more than chance. Earlier studies had read the scores of these leagues, so they are not fresh. [The study](../research/who/log.md) has the rest. Nothing is said of beating a price. Three things to know of these numbers:

- In Australian football the whole gain is before 1973. From 1973 to 1995 it is nothing.
- In college basketball most of the gain is there without knowing who starts today: it tells how experienced a squad is. In baseball it is all about who starts that day.
- With names shuffled among all sides, the study used them in 3% of the files, at a cost of .00002. Where names helped by close to 1 in all, a small change in the file, even the order of games on one day, can open or shut this.

What to look after:

- **Write who started, not who came on.** A list of all who took part tells something of how the game went, and that would seem to help more than it can.
- **One name to one person**, also over the years, and written the same way each time. Capitals, blanks and the two ways a computer holds an accent make no difference, but `A. Lee` is another person than `Ann Lee`. Two people of one name are read as one.
- **Names never seen before are told**, for games to come. Where more than half of a line-up is new, the game is told from the sides alone.
- **Part names with `;`.** Where most cells have commas, line breaks, `/`, `|` or `&` and no `;`, who played is not used, and the command says so. A single `Lee, Ann` takes a `;` after it.
- **It takes some history.** At least 50 games with both line-ups are needed after the first 30%. With one season it is mostly left out.
- **A game is left without names** if only one side has them, if a name is on both sides, or if a side has fewer than half as many as is usual. The command counts such games, and the same goes for a line-up given by hand.
- **A number beside a name, as in `Ann Lee:36` or `Ann Lee:36:12`, is read past**, as it did not help beside the names. Who has a 0 there did not play. Without the colon, as in `Ann Lee 36`, it is part of the name, and the command says so where it changes from game to game.
- **It does not say who is good**, or who would be missed most. A strength for each player did not hold.
- Where one competition of several is asked about, or sides are written as pairs, the columns are left out.
- Columns with nothing but one number in each cell are a count of players, and are read like any other number.

It takes about a tenth longer. On one core without the compiled loop, 400 games of basketball took 1.3 seconds in all, 2,000 took 8 and 10,000 took 36. With 22 names a side it was 1.5, 10 and 49 seconds for 400, 2,000 and 9,500 games of Australian football. With the compiled loop, the largest took 7.

## Sides are made of parts

A side is a set of named weights, so the same model does teams, line-ups, a quarterback, or a player on clay. A contest can add numeric `factors`, such as rest.

```python
home = {"team:Reds": 1, "player:star": 36 / 48, "player:sixth": 20 / 48}
```

Each kind of part (`team`, `player`) needs a `Kind` in the settings: how far apart they are, how fast they move, and how much carries over between seasons. `statseye.squad.Squad` works out who is expected to play, and for how long, from past line-ups and who is ruled out.

**Write a season in one way.** A season begins with a label that was not met before, and then part of every strength is forgotten. Competitions whose labels take turns, such as `2025` and `2025-26`, no longer forget at every turn, but two styles still count as two seasons a year. Give all of them the same label if they share sides.

**Sides that never meet cannot be compared.** Two leagues without a game between them are each centred on their own middle, so a forecast between them takes both for equals, and tells its doubt far too small. `statseye.check.doubts` tells of such groups from four sides up. Fewer are taken for newcomers, so three that meet only each other are not told of. Name the league of each side, as above, and add games that join them, or leave such forecasts out.

## Forecast again when news comes

A forecast is cheap, so ask again when a line-up or an injury report comes out. Late news was worth more in the NBA than any tuning: on 824 development games the same settings had a log loss of .5580 with reports up to 10 minutes before the start, and .5659 with reports up to 30. Pass each player's chance to take part to `Squad.expected`, and the new shares as the parts of the side. See [the study](../research/climb/README.md) for what is settled and what is not.

## Start from an early price

If the contest already has a price, start from it. `refresh` moves an early price by what news since then is worth. The model is asked twice, without the news and with it.

```python
from statseye.refresh import SOCCER, refresh

early  = (0.30, 0.27, 0.43)      # away, draw, home
rating = (0.28, 0.27, 0.45)      # preset("soccer")
before = (0.28, 0.27, 0.45)      # preset("soccer-lineups"), nobody named
after  = (0.35, 0.28, 0.37)      # the same, with the elevens
refresh(early, rating, before, after, shares=SOCCER)
```

On 15,021 held-out soccer matches this beat both the early price and the model, and stayed behind the closing price. `NBA` does the same for injury reports: `before` with the reports of 20 hours before the start, `after` with those of 10 minutes before. On 355 held-out games it came much closer to the closing price than the opening price did. `Shares` for another sport have to be fitted.

## A player's own record

Where one player decides much, such as a starting pitcher, that player's own work says more than the score. `Record` turns it into two facts of the next contest.

```python
from statseye.presets import untuned
from statseye.record import Record, pitching
from statseye.skill import Contest, Skill

model = Skill(untuned(4.4, factors={"record": 1.0, "unknown": 0.1}))
record = Record(half=1000, prior=500)
record.add("p1", at, much=25, good=pitching(strikeouts=8, walks=1, hit=0, homers=0))
Contest("g", at, "2027", {"team:NYY": 1}, {"team:BOS": 1},
        factors=record.factors("p1", "p2", at, usual=5))
```

With tuned settings, this lowered the loss on 25,163 baseball games never read before, in each of 11 seasons. The numbers above are plain round ones and were not tested. For baseball use the tested ones below. The same idea for goalkeepers made hockey worse, so test it before using it in another sport.

## Baseball

`statseye.baseball.Form` keeps the records of starting pitchers, bullpens and batters, with the tested settings.

```python
from statseye.baseball import Batted, Form, Threw, batting, pitching
from statseye.presets import preset
from statseye.skill import Contest, Skill

model, form = Skill(preset("mlb")), Form()
facts = form.factors(at, "NYA", "BOS", ("p1", "p2"), (nine_home, nine_away))
game = Contest("g", at, "2027", {"team:NYA": 1}, {"team:BOS": 1}, factors=facts)
model.forecast(game).home

# Once the game is out
model.learn(game, margin=3)
form.add(at, "NYA", "BOS",
         [Threw("p1", home=True, started=True, faced=25, good=pitching(8, 1, 0, 0)), ...],
         [Batted("b1", came=4, good=batting(1, 1, 0, 0, free=1)), ...])
```

Leave the nines out while they are not known. The pitchers matter most. Give it a season of games before you rely on it. It was tuned on who won in 2014 to 2024 and on the closing prices of 2025, which come from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0). On 34,431 games of 1961 to 1979, never read before, its loss was .6755, and .6902 for knowing nothing.

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".

## Hockey

`statseye.hockey.Form` keeps the record of every skater.

```python
from statseye.hockey import Form, Skated
from statseye.presets import preset
from statseye.skill import Contest, Skill

model, form = Skill(preset("nhl")), Form()
facts = form.factors(at, (dressed_home, dressed_away), tired=(False, True))
game = Contest("g", at, "2026-27", {"team:BOS": 1}, {"team:NYR": 1}, factors=facts)
model.forecast(game).home

# Once the game is out. A shootout is a margin of 0
model.learn(game, margin=2, measures={"shots": 7})
form.add(at, [Skated("s1", shots=3, goals=1, assists=0, blocks=1, penalties=2), ...])
```

It was tuned on seasons up to 2018-19 and lowered the loss on 9,094 later games. If you also teach it past closing prices, no gain from the skaters has been shown.

## Quarterbacks

`statseye.football.Form` keeps each quarterback's expected points per play.

```python
from statseye.football import Form
from statseye.presets import preset
from statseye.skill import Contest, Skill

model, form = Skill(preset("nfl-passer")), Form()
game = Contest("g", at, "2026", {"team:KC": 1, "qb:q1": 1}, {"team:LV": 1, "qb:q2": 1},
               factors=form.factors(at, ("q1", "q2")))
model.forecast(game).home

# Once the game is out
model.learn(game, margin=7, line=6.5)
form.add(at, [("q1", 41, 9.2), ("q2", 36, -4.0)])   # plays, and expected points added
```

It lowered the loss on 3,770 games against the same search without it, and stayed behind the closing price.

## Past meetings and late form

A rating treats every past game alike. `Recall` adds how two sides have done against each other and what each has done lately, measured against the forecasts that were made. It helps in tennis, a sport of one against one. It found nothing of use in the NBA, NFL or soccer.

```python
from statseye.recall import DAY, Recall

past = Recall()
past.add("ana", "bea", chance=0.40, came=1, at=0, ready=DAY, price=0.45)
past.factors("ana", "bea", at=7 * DAY, cut=7 * DAY)["met"]   # 0.3
```

Give the result as factors of a contest, and name each in `Settings.factors` with the spread its worth may have.

For a history of many years, `Skill(settings, forget=400)` sets aside parts that nobody has met for 400 days. They keep their strength and may return. It is about twice as fast on 18 years of tennis, and changed the loss by .00003.

## What if

```python
model.forecast(game.without("player:star"))                               # teammates take the time
model.forecast(game.without("player:star", instead={"player:sixth": 1}))  # one of them does
```

A question teaches the model nothing, and asking twice gives the same answer. But it moves the clock on. Strengths drift up to the time asked of, and with a season label not met before they fall back towards the middle, as at any start of a season. That stays: a favourite told .85 was told .77 after one question labelled with the next season. Ask of a later time or season on a copy:

```python
from copy import deepcopy

deepcopy(model).forecast(next_season_opener)
```

## How many points

In any sport that keeps score, from its past scores alone:

```python
from statseye.adapt import Played
from statseye.scores import Scored, fit

past = [Scored(Played(contest, home - away, ready), home + away), ...]     # line=47.5 for a past closing total
model = fit(past).model()                                                 # has learned from every game given
told = model.forecast(contest)
told.winner.home, told.total.above(47.5), told.total.range(0.8), told.score
model.learn(Scored(Played(contest, 3, ready), 51))
```

It finds how fast totals move, how they spread and how much more is scored where the sides are uneven, and learns which places push totals up. Give who starts (`Contest(people=...)`) and what each did (`Played(did=...)`), as for who wins, and it learns from what the starters did before. That helps in basketball and baseball. Give what else was counted in past games, both sides together (`Scored(..., counted={"shots": 31})`), and from 500 games on it learns from that too where it clearly helps: in college basketball, cricket and Australian football it did, in football and baseball it did not, and with 5,000 games little is left of the gain. Some sides always score more than their numbers say, or less, and that is learned too and left out. A side whose last games had more points than expected has a few more in its next, for about a week. How many is found for each sport. In basketball it helps, in most others it is next to nothing.

The forecast of who wins that comes with a total knows of it too: where more is expected to be scored, margins are wider and fewer games end level. A sport whose past margins speak against that leaves it out. In cricket margins are told a little worse by it. Who wins is also learned from what the margin is of all that was scored, where that told past games better: in volleyball a side that wins as many sets in fewer points is the better one. On beach volleyball, never used before, the loss of who wins was .0075 lower for it after 1,000 games. In most sports it is left out. On twenty histories, from the NBA to handball, it told over from under better than the average so far in every one. The gain grows with the past: after 1,000 games it takes off 21% of the squared error in women's college basketball, 13% in the NBA, 4% in the NFL and about 1% in baseball and the NHL, where totals are nearly all luck. Past closing totals help in the NBA, the NFL and baseball. **It does not beat the closing total**: that is clearly better in those three, and no different that can be told in the NHL. `statseye sport games.csv` does all this from a file.

**A total typed wrong by far is left out of how much is scored.** A home score of 8000 for 80 used to spoil it: with 300 games the total was told 271 and not 157, with 1,000 its 80% range was 74 to 213 and not 144 to 173. Now both are told within half a point of what they are without the slip. A game counts as a slip if its total stands far above all others, and its margin or its total is over 20 times the usual one. Every number for a history with no such game stays the same, and the game still teaches who wins.

**A true score is hardly ever taken for a slip.** On 49 million questions about clean games of 19 invented sports 2 games were left out, both routs of over 130 goals, and none of 39,773 real ones in 15 football leagues and one of Australian football. Where the usual total is 1 or more, one of 36 or less never is. The rule fails first where even sides also meet far weaker ones: on 18 further invented sports 311 games were left out in 16 million questions, and 225 of them were cup ties of 47 goals and more. That did no harm to totals. In 20 such leagues of 300 games the log loss of over or under was lower without those games in 19, by .13 on average.

**How often a slip is found** depends on the sport and on how many past games there are. One side's score times 100, in the same 19 sports:

| Past games | The three sports where sides are farthest apart for what they score | Football | Basketball |
|---:|---:|---:|---:|
| 25 | 38 to 48% | 62% | 100% |
| 50 | 57 to 68% | 86% | 100% |
| 100 | 62 to 79% | 93% | 100% |
| 300 | 64 to 80% | 98% | 100% |

Times 10 it is never found in basketball with 50 past games or fewer. With 100 it was in 89% of cases there, 49% in college basketball and 55% in handball, and with 300 in 94% or more in all three. In football it was in 2% at most, as such a score could be true. Smaller slips are believed, and so are scores typed too low. `statseye.check.doubts` tells of every margin over 20 times the usual one, so it shows many slips that this rule lets pass, but not the smaller ones.

`told.total.parts` sum to the total. Where the model would tell less than a twentieth of the usual total, it tells that, and a part `floor` says what was added. `told.score` always sums to the total, so where a margin is told larger than the total one side comes out below zero. Read that as none. It happened in 170 of 600 games of a very lopsided league with few goals, and in none of 600 of an ordinary football league.

With settings tuned by hand, for football and the NFL:

```python
from statseye_lab.totals import Totals, preset

model = Totals(**preset("soccer"))           # or "nfl", or Totals(typical=225, scale=18)
told = model.forecast("g1", at=0.0, season="2026", home="Reds", away="Blues")
told.mean, told.above(2.5), told.range(0.8)
model.learn("g1", at=0.0, season="2026", home="Reds", away="Blues", total=3, line=2.6)
```

`told.score` is what each side is expected to score, not the likeliest score. For that, make one table of every score:

```python
from statseye.exact import learn

found = fit(past)
model, lands = found.model(), learn(found)                       # where scores land in this sport
score = lands.of(model.forecast(contest))
score.most(3)                                                    # [((2, 1), .09), ((1, 0), .07), ...]
score.chance(lambda home, away: (home > 0) & (away > 0))         # both score
score.chance(lambda home, away: (home > away) & (home + away > 47))   # wins, and many are scored
```

Every chance comes from the same table, so they agree with each other, and who wins keeps the chances it had. From past games it learns that scores do not land evenly: 7 and 10 in American football, wins by one after extra time. It changes nothing where they do. On sixteen histories never asked for this, the log loss of the exact score was .107 lower than from the margin and the total multiplied, and beating a margin was told a little better too. It also learns how far each side scores by itself, one point at a time, as in football. What it starts from was then made better by another .024 on eleven histories never used for it. **In football it is ahead of a Dixon and Coles model given the same expected scores, or level with it.** Volleyball and cricket are refused, as margins there are not of the same points as totals.

**It does not know which final scores a sport allows.** Where a match is over once one side has three sets, finals such as 2-1 and 2-0 cannot happen, and some chance is left on them: 3% to 8% between middling sides of six invented leagues, and 4% to 23% between the best and the worst. Divide by what is left:

```python
import numpy as np

ends = lambda home, away: (np.maximum(home, away) == 3) & (np.minimum(home, away) < 3)
score.chance(lambda home, away: ends(home, away) & (home + away == 5)) / score.chance(ends)   # all five sets are played
```

In the engine, `Contests(..., rules=FirstTo(sport, 3))` [does this](unified.md#any-sport-from-its-scores).

## A whole season

```python
from statseye.engine.season.providers import Strengths

provider = Strengths.skilled(model, sides)      # sides: the parts of every team
season.simulate(10_000, seed=1, provider=provider).championship_odds()

Strengths.fitted(season, untuned(scale=12, odds=False))    # or from the season's scores alone
```

Leave a player out of `sides` and the change reaches the title. Each simulated season draws the strengths once, from what is not known of them. Doubts shared by two teams are not carried over, and sports with draws are refused here. The default season forecast does not use this filter.

**The filter tells its doubt about a strength too small.** Who wins the next game does not suffer, but whatever rests on many games does. Ask past games how much too small, and hand it on:

```python
from statseye.adapt import fit
from statseye.doubt import learn

found = fit(past)
provider = Strengths.skilled(found.model(), sides, wider=learn(past, found.settings))
```

It stops the filter now and then in the past and looks at how far the games of one side then go wrong together. On invented leagues of 20 teams, where the truth is known, ranges said to hold 80% of the strengths and of the wins still to come did hold:

| Past games, and those to come | Strengths, as told | with `wider` | Wins to come, as told | with `wider` |
|---|---|---|---|---|
| 850 and 150 | 49% | 69% | 81% | 86% |
| 3,300 and 700 | 41% | 72% | 63% | 79% |
| the same, and strengths move from day to day | 33% | 71% | 54% | 69% |

Each row is 24 leagues. They were drawn after the method was written, but for one rule: that it never tells less doubt than the filter was added after an earlier 24, where few games had narrowed good ranges by chance. The strengths are still told too surely. In the last row more is missing, as each season draws one strength for each team and leaves it there. Give `pace` for that. With the true settings, which nobody has, nothing is lost by it. It is an option and changes no forecast by itself. **On real games it was not shown to help:** see the end of the next section.

### Any league, from a file

`statseye season games.csv 3-1-0` plays out the games that have no score yet, in any sport of two sides, with level games where the sport has them. It tells everybody's points at the end with their range, and the chances to be first and last.

The command learns from results through the last date listed for the chosen season and competition. It flags unscored games on or before the last result date and plays them out using those results. To look back at an earlier day, open the [season explorer](own.md#what-was-known-when).

```python
from statseye.table import play_out

end = play_out(past, coming, found, points=(3, 1, 0))
end.points("Reds", 0.8), end.first["Reds"], end.top(4)["Reds"]
```

Strengths are drawn once a season, with the doubt put right as above, and then drift as the filter says they do. The table goes by points, then by the sum of the margins, then by lot. Other rules, groups and play-offs are for [the season engine](seasons.md).

The command looks the file over first, as `statseye sport` does, and tells of a margin that cannot be true or one side under two names. It also tells when some sides never meet the others in the season, neither in its past games nor in those to come. All are still in one table. For a table each, name the group of every game in a column `competition` and ask for one: `statseye season games.csv 3-1-0 South`.

On invented leagues of 16 teams, 24 of each kind, ranges said to hold 80% of the final points did hold:

| League | Played so far | Doubt as told | Put right |
|---|---|---|---|
| Few points and level games | a quarter | 72% | 81% |
| Many points | a quarter | 77% | 84% |
| Many points | half | 85% | 89% |
| Many points, strengths that move | a quarter | 77% | 82% |

Points are whole, so a range that is right holds a little more than it says. The chance told to who came first was no better for it: the loss fell in two kinds and rose in two, by less than .09.

On 50 real seasons of eight leagues in four sports, with the plan written first, the ranges as told stated 84% and held 83%, and put right they held 85%. They were no nearer to what they state, so putting them right is not shown to help. See the [results](../research/ranges/README.md).

## Against a ledger

`duel-backtest --skill` scores it beside the existing models on the same questions, and leaves their numbers as they were. It starts from the untuned settings and team names alone. On the stored NBA season 2025–26 with `--scale 13 --home 2`, that scored .5970, ahead of the rating baseline (.5981) and behind the older filter (.5964). The study's models also had tuned settings, line-ups or quarterbacks, earlier seasons and past closing lines.

From code, `statseye.skill_online.SkillModel` also takes `parts`, `factors` and `measures`.
