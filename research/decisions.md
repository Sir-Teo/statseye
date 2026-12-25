# StatsEye decision record

December 14, 2026 · [Live protocol](race/plan.md) · [Monitoring snapshot](monitoring-20261214.json) · [Inventory](inventory.json) · [Earlier development report](development-history.md)

**Keep the recorded market price as the benchmark. No model has established a consistent advantage after costs.** Freeze model and policy changes. Maintain the feeds, protect the observations and wait for the two existing E1 endpoints. Use the price-free predictions for scenarios and outages. All execution tests stay on paper.

## Two questions for the live comparison

Both use the last eligible forecast in the three minutes up to 30 minutes before tip. Pair predictions with a valid quote on the same snapshot and score the difference in Brier loss, informed minus price. A negative difference favors the challenger.

1. Does moving the normalized home-win price 10% toward the independent sports forecast improve game probabilities?
2. Does the frozen player adjustment improve the normalized threshold price for one near-even line per player, game and stat, conditional on positive minutes?

The [existing review code](race/evaluate.py) starts with the first complete UTC week on December 14. Its earliest review is **April 12, 2027**, allowing a week for labels. Require at least 16 populated weeks and 400 different matched games for each endpoint. Both 97.5% paired intervals must have upper limits below zero. Both must improve at least 60% of their weeks. Use the first eligible review cohort. No repeated significance calls, retraining on the review cohort, backfilling misses or automatic promotion. Even passing both tests would leave execution unproven.

### Six launch games, outside the review window

| T−30 measure | Sample | Price | Model |
|---|---:|---:|---:|
| Collector control, home-win log loss | 6 games | 0.626314 | 0.655348 |
| E1 informed, home-win Brier | 6 games | 0.214631 | 0.217582 |
| E1 informed, player Brier | 349 lines in 6 games | 0.236437 | 0.236321 |

Smaller is better. The control and E1 informed branch are different forecasts. The two slight differences in opposite directions give no reason to change the deployment. See the [timestamped snapshot with code hashes](monitoring-20261214.json). Check missing forecasts, unresolved identities, expired prices, DNPs and week coverage before interpreting a score.

## How much has been tried

At [checkpoint 7b3a18e](https://github.com/Sir-Teo/statseye/tree/7b3a18ec268693ba599cded5f1b21f0a017cb0ef/research), research contained **70 subdirectories, 342 Markdown files, 72 plan-named documents and 499 JSON files**. The [folder inventory](inventory.json) expands W1 through W590 in Markdown, including ranges and cross-references. These 590 identifiers include collectors, audits, replications and model variants. Many hypotheses share games. The archive lacks a complete denominator for every parameter choice or informal comparison. Counting labels as independent trials would misstate the evidence.

Local hashes can detect changes against this checkpoint. They cannot prove the historical ordering of plans and results. Earlier work remains exploratory, including studies with within-family corrections. Four to eight week clusters provide little information about extreme interval tails. More bootstrap draws or more correlated player lines do not add independent weeks. The first publication of E1 followed its launch. Preserve that distinction even though the six launch games are excluded from review.

## What the development results support

| Area | Useful finding | Decision |
|---|---|---|
| [Pregame outcomes and props](engine.md) | The model lost to quote probabilities on 2,270 matched player questions, 0.25596 vs 0.24725 Brier. | Retain the price reference and independent fallback. |
| [Halftime](intermission/README.md) and [third-quarter updates](restart/README.md) | Current counts drive most of the improvement over stale sports predictions. Neighboring quotes can improve hidden-line predictions on wide spreads. | No live change. Check active, tight prices separately. |
| [Execution](capacity/README.md) and [receipts](retention/README.md) | Historical bars omit book observations. Size and delay change what could be filled. | No return claim from a midpoint, next quote or simulated match. |
| [Opponent dependence](opponents/README.md) | Some joint-score improvements transferred across tennis seasons and soccer. | Useful for joint forecasts. No evidence of a general pricing advantage. |

No new candidate studies while E1 accumulates. Keep frozen pilot journals intact and let bounded pilots expire. Do not extend exploratory pilots to chase positive subgroups. If research resumes, commit and push the plan, endpoints, multiplicity family, timing, evaluation code and exclusion rules before retrieving new outcomes. Record the published commit in each result. A change after inspecting results belongs to development.

## December 20, 2026 · Synthetic evaluation rehearsal

The only exception is engineering and testing the v3.0.2 evaluator on the invented four-team league. It may exercise a predetermined pace, weekly forecasts, incomplete schedules, result locks and paired scoring. The dates and results belong to the fixture. No real season is eligible.

Publishing this code does not start a study. The existing E1 endpoints, journals, timing and review criteria stay frozen. A matched comparison, access to real outcomes for a new study, a prospective run or a change to the forecast shown to users each requires a separate decision. No prospective window is reserved by this rehearsal.

## December 21, 2026 · One strength filter for every sport (W591 to W674)

The owner reopened game-outcome research on December 21 for this study only, asking for better prediction accuracy and a foundation that serves any sport. A single joint filter, tuned on development games and scored once on held-out ones, beat W21 adaptive in the NBA, NFL, soccer and tennis. Every adjusted interval was below zero. It remained behind the closing price in all four, so the first decision above stands. See the [results](climb/README.md).

The plan was written first but not committed and pushed first, which departs from the rule above. Treat the result as strong development evidence with a local seal. A prospective run would settle it, and needs its own decision.

A second round (W592) was scored once on other held-out games. It improved tennis, and its NBA and NFL additions did not repeat, so only the tennis change was taken. Settings are on a plateau: more search on the same inputs is not worth its risk of overfitting. New inputs would be a new study.

That study (W593) followed on the owner's approval to download data. Soccer line-ups and market values gave a confirmed gain on reused held-out games and ship as an option. Tennis rankings did not clear zero after a timing leak in the first count was found and repaired. NFL injuries missed the bar set beforehand. No past games were left on hand for a clean test.

Public archives had more (W594). The shipped soccer settings held on 10,463 games of six leagues they were never fitted to. Tennis with results from every level, tuned on 2011–16, beat the shipped tennis settings on 37,865 sealed matches of 2017–25. Its settings stay in research, as they were fitted with non-commercial files. Whether to ship them is the owner's decision.

NBA and NFL additions about missing players and box scores (W595) were not clear on held-out games and do not ship. Mixing the filter into the closing price (W596) gave nothing on 37,865 sealed tennis matches, nor in the other sports: the price already holds what the filter knows. The first decision above stands with stronger evidence. More search on public results, line-ups, injuries and box scores is not worth its cost.

News nearer the start is worth more than any of it (W597). The shipped NBA settings, read with the injury report of 15 minutes before the start, gained .0079 on 824 development games and came closer to the closing line on 355 held-out ones, where the gain in accuracy is not settled. Moving the cutoff of a forecast shown to users is a decision of its own.

An early soccer price moved by what the filter makes of the line-ups beat both the early price and the filter on 15,021 held-out matches (W598). It ships as the option `statseye.refresh`. It remains behind the closing price.

The same method with late injury reports brought opening NBA prices much closer to the closing ones on 355 held-out games (W599), and ships as an option too. Its gain in log loss is clear only on development seasons. With no tuning the filter captured 83% in hockey and 75% in baseball (W600), the second not clear of zero.

Starting pitchers lowered the loss on 25,163 baseball games never read before, in each of 11 seasons (W602), and their settings stay in research, as MLB allows only non-commercial use of its data. The general `statseye.record` ships.

Baseball was fitted again on Retrosheet, whose data may be used for anything with its notice, and with the nine batters and the bullpen as well (W603). It lowered the loss on 2026 and on 1996 to 2009, both never read before, and ships as `preset("mlb")` with `statseye.baseball`.

Hockey was tuned on eight older seasons with shots and the skaters who dress, and lowered the loss on 9,094 later games (W604). It ships as `preset("nhl")` with `statseye.hockey`. Where past closing prices are learned from too, no gain is shown. A home prior is not to be searched: the baseball one was, was too high, and is now a plain value.

The quarterback's own record lowered the NFL loss on 3,770 games, reused, against an equal search (W605). It ships as the option `preset("nfl-passer")` with `statseye.football`. `nfl` is unchanged.

On 12,072 baseball games with prices the filter was level with the opening price, behind the closing one by .0017, and had no weight beside it (W606). The 98% told for one season in W603 flattered it: over five seasons it is 88%. Nothing from W606 ships.

Soccer players' own records gained .00095 on the tuning leagues, below the .001 asked for (W607). They were not taken to held-out games and do not ship.

In baseball, matchups of arm and bat, rest, bullpen work, runs allowed and fielding added .0001 at most on 2015 to 2024 (W608), and do not ship. MLB 1981 to 1994 was still unread then; W612 scored it.

Pooling Pinnacle's price and the handicap and goals markets with the average soccer price made it slightly worse on the tuning leagues, early and at the close (W609). The average price stays the benchmark.

Moving an opening tennis price towards the filter made it worse in both halves of the tuning matches (W610). It is not offered for tennis.

Against 5,153 later hockey games with prices, the shipped filter moved the opening price by −.0022 [−.0046, +.0002], which narrowly misses, and knew nothing beside the closing price (W611). Nothing ships.

Settings chosen by openly licensed closing prices as well as results lowered the loss on 28,369 unread baseball games by .00045 [.00015, .00077], and ship as `preset("mlb")` (W612). In hockey the same made it worse, and does not ship.

A longer search with the same judge took another .00029 [.00015, .00042] off on 34,431 unread games of 1961 to 1979, and its settings ship in place of W612's. Finer facts were not shown to add to it and do not ship (W613).

Without past odds the usual settings were poor in every sport, and for baseball `untuned` was worse than knowing nothing. Settings tuned for no odds lowered the loss by .006 to .027 in all eight held-out tests and ship as `odds=False` (W614). The default stays `odds=True`.

Facts that past prices had read (box scores and missing minutes in the NBA, market value in soccer, points won in tennis) were asked again for use without odds. They gained .002 to .003 on development games and nothing on 55,276 held-out ones, and do not ship (W615).

A filter that finds its own settings from a sport's past games was better on average over six sports, by .0019 [.0010, .0027], and in five of them. It was worse in the NBA by .0040, after fitting on 1.3 seasons, and the rule set beforehand allowed no such sport. It did not ship in that form (W616).

With its freedom tied to the number of games, and none under 1,000, it was scored on six histories not used before, five of them new to the project. All six were better, by .0011 in the WNBA to .0502 in college football, and it ships as `statseye.adapt.fit` (W617). It is a new entry point: no preset, default or forecast shown to users changes.

With no start given, `fit` now moves only along four directions in which known sports differ, and begins at 100 games. On five histories not used before it was better than W617 by .0334 on average, clearly in four sports and level in Australian football. (First given as .0339 and every sport: W624 found a flaw in the count.) Australian football is worse by .0014 from 1,000 games on, which is recorded and accepted (W618). Three of the ten sports behind the directions come from SportsDataverse, whose licence leaves the providers' own terms apart. Directions without them lose .0014 on average and still beat W617 everywhere.

College football's closing prices hold too: neither the filter nor a better reading of the closing spread beat the money line over 2015 to 2019 (W619). Its lines are for private research and no setting leans on them.

More freedom after a sport is placed, a season's own strength, and a side's own home edge gave a few ten-thousandths at most on sports already used. None was tested further or ships (W620).

Beside college football's opening lines, scores alone tell which way a line will go in 59% of the games where the two are three points apart. The opening moved by it is no better a forecast of who won. The formal pass on distance to the closing line rests on slips in the data and is not claimed (W621).

In the NFL, with nothing tuned, the line went the filter's way in 67% of such games and in each of eleven seasons, and the opening moved by it was nearer the close. It was again no better a forecast of who won. Most of it hangs on the last week's results, and the files do not say whether openings came before or after those (W622).

Looked at afterwards, the NFL's openings held much of last week's results, beyond what the same measure finds of next week's. So they did not all come before those games. Whether they make too little of them, or some came early, is open (W623).

`surprise` counted a win inside the width of a draw as level. It now asks whether nothing was between the sides. Of the published counts only W618's changed, and its decision stands. `fit` also tells too few draws. Finding their width from the draws was better by .0021 on average on four unused histories, but wholly worse in the NFL before 1974, so by the rule set beforehand it does not ship (W624).

Learned by the filter as results come, the width of a draw follows a sport that changes. On four histories not used before, two of football and two of cricket, this was better by .0055 [.0027, .0082] on average and worse in none, and `fit` with no start now does it (W625). No forecast shown to users changes.

`preset("soccer", odds=False)` learns draws too. With nothing tuned it was better by .0043 [.0027, .0059] on 15,320 games of England, Germany and Spain before 2019. `preset("soccer")`, with past odds, gained .0007 on leagues used before, which was not clear, and stays as it was (W626). Nothing in the app reads the first of the two.

Where nothing ends level, learning the spread alone as results come gave .0003 [−.0005, .0010] on four histories not used before, against .0009 in design. It was not clearly better and `fit` does not do it (W627).

`fit` took a side that turns up later for an average one. Finding how strong such sides are was better by .0051 [.0039, .0063] on four kinds of history not used before and worse in none, and ships in `fit` with no start (W628). No preset changes.

A newcomer's own level to fall back to, its own doubt, and rest read from the dates gave little or nothing over 32 kinds of history already used. Rest helps in basketball and hockey, where it can be given as a factor. None was tested further or ships (W629).

The filter marks a side down for a rout it was expected to win. Bending the expected gap as the margin is bent gave −.00002 over the same 32 kinds, and nothing in the lopsided ones where it should matter most. The filter stays as it is (W630).

By minute prices for 1,229 NBA games, the market has moved before an injury report is printed in the last 90 minutes, and .017 points for each point of news are left two minutes after. Official reports in that time are no way past the closing price. The live collector's game prices are renewed only about every 15 minutes, so its ledger cannot time a reaction, and a comparison with its price flatters a forecast (W631).

`fit` finds the same settings two to three times sooner where only teams and scores are given, by working out once what does not hang on the settings (W632).

A side never seen now starts with a share of the level of whom it first meets, found by `fit`. It was better by .0002 [.0001, .0003] on six kinds of history not used before, clear in the FA Cup and in college volleyball, and worse in none (W633). No preset changes.

Counting a win for more than its margin, and doubting more after a shock, were both worse than the filter as it is on the histories used so far (W634).

`fit(past, about="FA Cup")` learns one competition from all its sides' games. A first version was better by .0172 on eight groups, but worse in county cricket, and was held back by its own rule (W635). Asked to take other competitions in only where past games show more than a hint of help, it was better by .0104 [.0082, .0126] on rugby union, cricket and football never used, by .016 to .045 in cups, and worse in none (W636). No preset changes, and no app forecast. Goalkeepers raised it on 12,674 hockey games, though the search had liked them, and do not ship.

What ships was then asked on eight groups from sports it had never met, handball, ice hockey, field hockey, college football and rugby between nations among them (W637). It was better than a tuned Elo by .033 on average, and worse in one, where a single score in the archive was typed wrong. A score like that no longer sets the scale of a sport (W638, tested apart). A clean history gives the very same settings.

`statseye.check.doubts` tells of margins that cannot be true and of sides that may stand under two names (W639). Where a season came from another source than the past, joining all it said was better by .0069 on average, with no club joined wrongly. It only tells: what to join is for the user.

`fit(past)` learns strength from whatever else a game counts, where that has clearly helped. A first version was better by .0048 on ten groups but worse in the WNBA, and was held back by its own rule (W640). Held more firmly it was better by .0026 [.0016, .0038] on seven others and worse in none (W641). Most of that is T20 cricket; the other six give .0004. No preset changes, and no app forecast.

Borrowing those weights from a bigger league helped where it was found and not on seven new pairs, and a shorter search for them lost a little more than was allowed (W642). Neither ships.

Reading a past game from the games after it as well as those before cuts the added time from about 100% to 22%, but missed its rule twice, by little (W643, W644). It does not ship. The way of W641 stays: on ten more histories it was better by .0022 [.0018, .0027] and worse in none, mostly in volleyball.

The time was cut another way: the inner loop of `fit` may be compiled, by a command the user runs once. It gives the same numbers, 20 times sooner in a league of up to 60 sides and about twice as soon with hundreds. Without it nothing changes.

Where nothing ends level, `fit` now lets how bold a forecast is go on learning from each result (W645). On six groups of histories never read before it was better by .0012 [.0008, .0016], and in none wholly worse. W627 had missed with the same idea on fewer games. No preset changes, and no app forecast.

`statseye.adapt.Live` finds a sport's settings again each time a quarter more results are out (W646). On twelve groups in which this was never asked it was better by .0099 [.0087, .0116] than settings found once, most where the past is short, and in none worse. It is the way the guide now shows for forecasting as results come. The app does not use it, and its forecasts are as they were.

`fit` now looks for settings from 20 games on and not from 100 (W647): better by .0052 [.0047, .0056] over the next 300 games on twelve groups, and in none wholly worse. Shorter searches saved a quarter of the time and were not kept, as rugby between nations and then men's college volleyball lost more than the plans allowed (W647, W648).

`Contest.people` names who starts, and the filter learns what it is worth that they were seen more often before (W649). On eleven groups in which this was never asked it was better by .0030 [.0025, .0036] and worse in none, .008 in college basketball and .004 in the NBA. Counting the side itself the same way, which needs no names, was better by .0017 [.0012, .0021] on twelve groups and worse in none, mostly in tennis and the FA Cup (W650). `fit` now does both. Beside people, the second cost cricket between lesser nations .0007, which is recorded and accepted. No preset changes, and no app forecast.

`Played.did` tells what each person did in a game, and the filter learns from results what the averages of those who start are worth (W651). It is one way for pitchers, goalkeepers, quarterbacks and shooters, with nothing said of the sport and nothing searched for. On twelve groups of games not used to design it, it was better than names alone by .0017 [.0013, .0022] and worse in none: .007 in the WNBA, .0035 in the NBA, .002 in the NFL, .0015 in baseball and .0013 in hockey, and nothing clear in football. `fit` does it where games tell. No preset changes, and no app forecast.

With `fit(games, about=...)` people are now known from other competitions as well (W653). One count holds every game they were in, and what it is worth besides to have been seen elsewhere is learned. On six groups in which this was not asked it was better than before by .0049 [.0031, .0067] and wholly worse in none: .012 in unofficial games between nations, .009 in women's cricket, .004 in short cricket leagues and in qualifying for Europe. Two separate counts were tried first and missed their rule (W652), as one was better in European cups. That test also showed that `about` threw away what people did, which made an NBA fit beside college games .0065 worse. That is mended. No preset changes, and no app forecast.

Where half of the past games carry a closing line, `fit` now finds a sport's settings by the chances these gave and not by who won (W655). Its forecasts came nearer to the closing chance by .0012 [.0011, .0014] on four histories, in each of them. In who won the gain is not settled, −.0005 [−.0011, +.0002]. A first count missed its rule by the NHL (W654), whose level games had lost their prices here; that was put right and asked again, mostly on other histories. The line of the game that is forecast is never read. Without lines nothing changes. No preset changes, and no app forecast.

A side may be better on one ground than on another, in any sport (W656). `Contest.on` says what a game is played on, and `fit` finds how much that matters. In tennis by surface the loss fell by .0005 [.0002, .0009] to .0034 [.0024, .0044] in four histories. A condition that says little cost .0003 on average, so it is to be given only where it is known to matter.

`fit` uses any number known before a game that would have told past games clearly better (W657). Over six histories the loss fell by .0022 [.0017, .0026], and by .0081 where only 100 games were past. Ranks in tennis help until about 1,000 matches are known, and the value of the starting eleven in football always. Numbers drawn by lot were never used. Rest in the NBA did not hold. `statseye.check.doubts` now tells of swapped columns and of events whose games all carry one date, as both were found in the tennis files.

`fit` now finds how much more a longer contest favours the better side, for games marked `Contest.long` (W658). In men's tennis from 2011 to 2024, best of five among best of three, the loss fell by .0011 [.0007, .0015] with past lines. Without lines it is not settled, −.0003 [−.0007, +.0001]. A part of each side's strength that fades in ten days, learned from past lines, was tried in the same count. It gave .0019 in design at 5,000 matches and −.0001 [−.0003, +.0001] on eight other histories, so it is not in the filter. No preset changes, and no app forecast.

`statseye.scores.fit` finds how much two sides score together in any sport from its own past scores, and tells it with who wins (W659). On twenty histories the log loss of over or under was lower than that of the average so far in every one, by .0233 [.0222, .0244] on average, and lower than that of the settings shipped before by .0089 [.0083, .0095]. In the NBA it may be worse than those, by .0016 [−.0000, .0033]. More is scored where sides are uneven, which the winner's model tells in advance. The closing total stays clearly better in the NBA, the NFL and baseball. In the NHL no difference can be told. No preset changes, and no app forecast. The first two counts had joined baseball runs and closing totals of different games and said that baseball was level with the closing total. That was wrong; these are the numbers of the third count.

`statseye.scores` also learns which places push totals up, and from what those who start did before, over both sides together (W660). Who starts lowered the loss by .0015 [.0010, .0019] over ten histories, mostly in basketball and baseball, and the place by .0002 [.0001, .0004] over twenty. Weather and a roof missed their rule in the NFL and baseball, .0007 lower [−.0007, .0020], and are not in the code. The closing total stays ahead in the NBA, the NFL and baseball. No preset changes, and no app forecast.

`statseye.scores` learns from what else was counted in a game, both sides together, from 500 past games on (W662): .0007 lower [.0004, .0010] over twelve histories where it had not been tried. The first form, without that floor, missed its rule (W661), as the NBA was .0017 worse. With 5,000 past games it was .0008 worse [.0002, .0013]. Who is missing gave nothing to rely on for how much is scored. No preset changes, and no app forecast.

What was not expected of a side's last games moves its next total a little, by a share that each sport finds for itself (W664): .0004 lower [.0003, .0006] over eighteen histories never looked at for it, .0011 in basketball, and nothing in baseball, ice hockey or football. In the NBA the forecasts, with past closing totals, are ahead of the opening total on used games, so what is missing comes in between the opening and the close. No preset changes, and no app forecast.

How the settings are found stays as it is (W665). On used games, sides set further apart, how sports differ learned anew from twelve sports, and the middle of all likely settings in place of the best were each no better, or by .0001 for up to twice the time. Looking for them again as results come, as `Live` does, is what helps with few games.

The settings of races are found at the bottom of a bowl laid through all that was tried (W674). On French horse racing, never used before, that was no worse than moving one number at a time (who wins −.0010 [−.0021, +.0000], who is ahead of whom −.0002 [−.0003, −.0001]) and a little faster. The race model as it is beat an Elo tuned on the same races there by .0885 [.0800, .0973] in who wins. Looking at the last 300 races first was tried before that and missed its rule on twelve Japanese tracks, so it is not kept (W673). French races from 2018 on are left untouched.

Contests of many at once are told by `statseye.race`, with speed and dropping out learned apart (W672). On alpine skiing, stock cars and horse racing, never used before, who wins was better than an Elo tuned on the same races by .1824 [.1675, .1975] and who is ahead of whom by .0319 [.0305, .0334] on the mean of the three. The first count said .2137, and was told part of the result: the ski file names the skis of those who finished alone. It is kept, the races were counted again with only what is told of everybody in a race, and `race.doubts` now looks for such columns. The rule was passed both times. No price was compared.

A side that is nothing but its people, as a pair is, is told by a strength of each of them (W671). It is read off the names of past games and not chosen, and clubs are never taken for such, so nothing changes for them. On tennis doubles and badminton, never used before, who wins was better by .0085 [.0067, .0102] than with what shipped, and wholly so in tennis by itself. Totals were no worse on average, but worse after 100 matches. The badminton file lacked a partner in every match, who was put back from other matches. W649's finding that such a strength adds nothing holds for team sports only.

`statseye.scores` learns who is better from the margin as a share of what was scored too, where past games were told better by it, and past games tell how wide margins come (W670). Nothing more is asked of the user, and no number is tuned for a sport. Who wins is told .0010 better [.0006, .0013] over thirteen histories, and all of that is beach volleyball, a sport new here: .0075 better after 1,000 games. Football and cricket never used it, and college football lost .0004. Beating a margin is .0002 better, which is little, and the exact score no better that can be told. No preset changes, and no app forecast.

The table of every score starts from something better (W669). Margins of one total stand two apart, past games tell how far to trust what is usual of totals, and how far each side scores by itself. No number is tuned for a sport. The exact score is told .024 better [.021, .027] over eleven histories never used for it, and better in each. Beating a total is .0003 better. Football is ahead of Dixon and Coles in the four asked, and level with it in Germany and the Netherlands, where it was behind. No preset changes, and no app forecast.

One table of every score of a game ships as `statseye.exact`, for any sport whose margins and totals are of the same points (W668). Where scores land is counted on past games and believed only as far as it strays by more than luck. The exact score is told .107 better [.104, .110] than by today's two forecasts multiplied, over sixteen histories never asked for this. Beating a margin is .0007 better. Dixon and Coles stay better by about .01 in the first divisions of Germany and the Netherlands. Totals lean to high ones while past games are few. No preset changes, and no app forecast.

Margins are taken times the root of how much is expected over what is usual, wherever totals are forecast (W667). No number is fitted. Beating a margin is told .0003 better [.0002, .0004] over nineteen histories never looked at for it, .0011 in football, .0006 worse in cricket, and who wins stays the same or gains a little where games can end level. No preset changes, and no app forecast.

The spread of a total does not go with how uneven the sides are (W666). It helped T20 cricket between nations, where it was found, and not the cricket it was tested on, −.0000 [−.0003, +.0003]. On average the spread that is told is right as it is.

By how much a side always scores more than its numbers say, or less, is learned and left out (W663). It was looked for because of the .0008 above. Over eleven histories where no such numbers had been used it was .0002 lower [.00002, .0006], and .0011 lower [.0005, .0026] with 5,000 past games. It met its rule narrowly: the NBA was .0010 worse [.0000 better, .0020 worse]. No preset changes, and no app forecast.

The filter ships as `statseye.skill` and as an option. No forecast shown to users changed. The E1 endpoints, journals, timing and review criteria stay frozen.

## Operations and recovery

The live collector owns the primary feeds. E1 reads the local ledger and writes a separate decision journal. Separate receipt and depth samplers still make requests for measurements the minute ledger cannot supply. See [operations](../docs/live.md) for the current limitations and [disaster recovery](../docs/recovery.md) for snapshot and restore checks.

## 6. Reproduce and audit

Run from the repository root in a full checkout with Python 3.11 or later.

```sh
uv sync --locked --all-extras
uv run --locked pytest -q
uv run --locked ruff check src tests tools research
uv run --locked python -m tools.research_inventory | cmp - research/inventory.json
```

The inventory reads the published checkpoint from Git. A shallow clone must contain that commit. The default test command includes both test trees. See the [original reproduction guide](development-history.md#6-reproduce-and-audit) for the early benchmarks. [Live inspection](race/README.md) and [historical replay](restart/replay.sh) need the corresponding private local data. Do not infer a fresh replication from rerunning saved inputs.

## December 24, 2026 · Season ranges and strength in play on real games

The owner was asked whether to run the test in [ranges/plan.md](ranges/plan.md), with real past results to be fetched, and answered "Proceed!". This allows that one study, counted once on the seasons its plan lists, and nothing else. The leagues, the rules and the code are committed and pushed before any result is fetched. No default, preset or forecast shown to users changes by it, whatever it finds: that stays a separate decision. The E1 endpoints, journals, timing and review are not touched.

Counted once on December 24, 2026 ([results](ranges/README.md)). **Strength in play passed:** with what `Contests` expects before the game, the loss of the result at halftime was lower by .0249 [.0175, .0323] over the 3. Liga and the VFL, and in each of them. **Ranges put right for doubt did not pass:** they were nearer by −0.05 points [−0.74, +0.97]. As told they stated 84% and held 83% over 50 seasons of eight leagues, so there was little to put right. The wider ranges are therefore not proposed as a default, in the app or elsewhere. Both stay options, and no forecast shown to users changes.

## December 24, 2026 · The hold on NBA season ranges is lifted for one option

The owner was asked: "Do you approve lifting the hold so I can build the NBA range fix as an off-by-default option and check it on the 2023–2026 seasons, downloading the NBA archive for those seasons?" and answered "Approve all". This allows building a season forecast that keeps the rating filter's doubt about each team and still plays games by possessions, and counting it on the four seasons that were looked at before. That count is development and confirms nothing. The season of 2026–27 is not read, for building or for checking. The default forecast stays as it is until the owner has seen the count and decides on it, in an entry of its own. E1, its journals, timing and review are not touched. The rules are in [doubted/plan.md](doubted/plan.md), committed and pushed before the count.

Counted once on December 24, 2026 ([results](doubted/README.md)). **The option passed its rule:** its ranges were nearer than the frozen forecast's in each of the four seasons, 2.479 games beside 2.605, and held 81% of 85% stated where the frozen ones held 67% of 87%. Single games were told .0007 worse, within the .001 allowed, and the title no better. The files of 2022 were opened with those of 2023 and not counted. This is development on seasons looked at before. The default is unchanged and waits for the owner's decision.

## December 24, 2026 · The NBA season forecast keeps the doubt about each team

The owner was shown the count above and asked: "Do you approve making it the app's default NBA season forecast at that point?", the point being once the reviewed repairs to the option are in. The answer was "approved, make it the default". So the NBA seasons of the app are played out with each team's strength drawn from the rating filter's doubt (`places.unsure`). The forecast that was the default stays, and can be asked for by name. This is a decision on development evidence: no season that nobody had looked at has been asked. The season of 2026–27 is still not read for any study, and the test on it stays on hold. Other sports, the presets of `statseye.skill`, E1, its journals, timing and review are not touched.

The switch was made the same day, once the reviewed repairs were in. The live services and watches already begun go on with the forecast they were begun with, as [the document says](../docs/seasons.md#keeping-the-doubt-about-each-team). An invented league is told as before.

**The words of [reliability](../docs/trust.md) for the NBA are counted again for the new forecast.** A word is of the one forecast that was counted, so the NBA would have none otherwise. Set down before that count: it is of the same four seasons, 2023 to 2026, once, with 4,000 draws, seed 42 and the rule for the words as it stands. Whatever comes out is shown. The count of the forecast of before stays beside it, for whoever asks for that one. The default does not hang on it. It is development on seasons looked at before, and 2026–27 is not read.

Counted once on December 24, 2026 ([what was found](../docs/trust.md#what-was-found)), from the code as pushed before (`cd15e03`), with all checks of the replays held at all 128 moments. Of the 52 words, eight changed and none for the worse. How many games a team wins became reliable with 61 or more games left (its ranges hold 80% of 83% stated, where they held 52% of 84%) and with 11 to 20 left. It is still too sure in between, at 76% of 83% and 79% of 85%. Whether a team gets to a later round became reliable with 11 to 40 games left. Four words went from no better than a plain guess to cannot be told yet. Who makes the playoffs with 60 or fewer games left, a team's place and who meets whom stay no better than a plain guess. A game that is on was not counted, since its play lists were not at hand. The old count is kept beside it, to the last digit.

## December 25, 2026 · How often a season from somebody's own file came true

The owner was told that no such count existed and that one was being prepared, to be made once from a plan pushed beforehand, and answered "keep going". The rules are in [owned/plan.md](owned/plan.md), pushed with the code and the hashes of the data at `4629c3f` before any season was scored. Past seasons only. The NBA season of 2026–27 is not read, and E1, its journals, timing and review are not touched.

Counted once on December 25, 2026 ([results](owned/README.md)): 93 seasons of 13 leagues in seven sports. **By the rule no question was reliable over all sports.** Points at the end, the top quarter of the table and single games came out as "cannot be told yet", and who ends first or last as "no better than a plain guess". Over the six sports with at least four seasons, 91 seasons without the two of handball, the forecast was on average nearer than both plain guesses at all 25 questions and moments, with the whole interval on one side for all 15 of points, the top quarter and single games, and for 5 of the 10 of first and last. Ranges for points held what they stated within 2 points. The chances to end last were too sure. A recount from the raw files by other code found the same numbers. No forecast changes. Whether the application tells any of this beside "Never measured" was left to the owner.

The owner was asked on the same day: "Do you want me to add that note to the app, and merge the finished count into `main`?", the note being "a short summary of the count's results, good and bad", beside "Never measured", which stays. The answer was "And yes". So the Reliability part shows the lines over all sports for a file of somebody's own, and what went less well. No word of any answer changes.

## December 25, 2026 · The NBA season of 2026–27 may be shown, and stays a fair test

The owner follows the NBA and asked for it as the first real example. They were told that the season of 2026–27 is kept unread so that it can be a fair last test of the season forecast, and that showing it means making forecasts from its results. They were asked: "Can I use the current 2026–27 NBA season for your page under those conditions?" and answered "All allow". The conditions:

- **The way of forecasting is frozen first.** The code and settings are named by commit before any result of the season is read for this. A later repair gets a new name, and what was said before stays beside it.
- **Each forecast is kept before its games begin,** with the time it was made and what was known then. None is changed or taken away afterwards.
- **Nothing is ever tuned on that season,** chosen by it or compared on it before it is over. How the kept forecasts do is told as they come, and no word of reliability is given for it until a count with a plan of its own.

This is for the page alone. It opens the season to no other study. E1, its journals, timing and review are not touched, and none of its files is read for this. What is put on the public site has to be something that its source allows to be shown.

**Withdrawn the same day, before anything was read.** Asked whether a daily job should keep the forecasts and put the site up by itself, the owner answered "Nonono don't do it just improve the core of statseye". So there is no such page and no such job. No result of the season of 2026–27 was read for it, and the season is again kept unread for every purpose but E1, as before.
