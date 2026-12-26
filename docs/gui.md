# StatsEye in a browser

`statseye gui` opens a page on your own computer. Drop a file of past results on it to forecast a match, a league season or a race. You can also check the forecasts against results in your file.

```sh
python -m pip install '.[fit]'    # from a checkout
statseye gui                     # drop a file on the page, or try an invented one
statseye gui games.csv           # with a file open
statseye gui --port 9000         # on this port. Without it, 8766 or any that is free
statseye gui --no-browser        # only print the address
```

Ctrl-C stops it, and whatever it was working on. **The file is read in memory, is not written anywhere and does not leave your computer.** Nothing is kept once the program ends.

[Module](../src/statseye/gui/__init__.py) · [Tests](../tests/test_gui.py) · [The strength filter](skill.md) · [Contests of many](race.md) · [Your own season](own.md)

## What it answers

Choose the file format by how the sport is scored.

- **Two sides** can be teams, individual players or pairs. Give one row per match with `date`, `home`, `away` and [a pair of results](#scoring-a-match). On neutral ground set `neutral` to `1`. Put the sides in an order you could have chosen before the match. With at least 20 decisive matches, **Check forecasts** warns if the same side of the file always wins them, even if other matches ended in draws. Ordering by result can give away the winner.
- **Events with many entrants** take one row per starter with `date`, `race`, `name` and [one result column](race.md#the-result-column). Give official places in `place`, points in `high_score`, strokes or penalties in `low_score`, or times in `elapsed`. Use the same date and event name throughout a field. Omit non-starters or mark them `DNS`. Write `DNF` for a non-finisher. Leave every result blank for an upcoming event.

### Scoring a match

Use the same pair of result columns throughout the file. Leave both cells present and blank for a match still to come. For example, `2025-01-25,Ava,Bea,,` has two blank results. A single score, a missing column or a word such as `TBD` stops the import and names the line. If someone never started, leave the match out unless you have an official outcome to record.

| Columns | Who wins | What the model uses |
|---|---|---|
| `home_score`, `away_score` | Higher score | The score difference and, where supported, totals |
| `home_low_score`, `away_low_score` | Lower score, such as fewer penalties | Wins, draws and losses |
| `home_elapsed`, `away_elapsed` | Faster time | Wins, draws and losses |

In **Speed climbing**, two climbers race side by side. Neutral ground keeps the order of the lanes from counting as a home advantage. Try the example in the app, then open **Check how a match was scored**. In this shortened example Bea wins the first race by one thousandth of a second. Ava wins the second after Bea falls.

```csv
date,home,away,home_elapsed,away_elapsed,neutral
2025-01-11,Ava,Bea,7.452,7.451,1
2025-01-18,Bea,Ava,DNF,7.302,1
2025-01-25,Ava,Bea,,,1
```

Use positive seconds, `M:SS` or `H:MM:SS`, with optional fractions of a second. Enter strokes, penalties and other lower scores as numbers. Equal results draw, even if one time is written in seconds and the other as a clock time. A single `DNF` loses. Remove a match with no finisher. If a tiebreak settled the match or only the winner is known, use `home_score` and `away_score` with 1 for the winner and 0 for the loser throughout the file. Use two zeros for draws.

When mapping two unfamiliar columns, select **How to compare results**. Use the same column names in the terminal, for example `statseye sport climbing.csv` to forecast the scheduled matches. The time and low-score formats discard the raw results after determining the outcome. Leave `line` and `total_line` empty in these formats. The season table ranks teams by points and breaks ties with model margins, counting a completed win as +1, a draw as 0 and a loss as −1. It cannot break ties on actual times or strokes.

### Scoring a field

For events with two or more entrants, add [`competition`](race.md#separate-competitions) if your file covers different disciplines. Give every starter a label, including in upcoming events. **Competition** above the tabs changes the counts, ranking preview, forecasts, checks and downloads together. Each competition needs its own ten completed events. A field with only one starter is skipped.

If your result column has another heading, choose it under **Result column** and set **How to rank results**. For a column called `Strokes`, choose **Lowest score wins**. Open **Events** for scores or times, or **Races** for official places. Open **Check how results were ranked** to see up to ten finishers from the latest completed event alongside their original scores or times. Equal results tie. Win chances, top-three chances, dropouts and average places assume at least one finisher. Non-finishers share the remaining places. If a tiebreak decided the winner, give official places instead. Leave out any other columns that give the result away.

### Forecasts and downloads

| | What is told | The same as a command |
|---|---|---|
| **Two sides** | who wins, level where games end so, the margin, how much is scored, and what the margin adds up from | `statseye sport games.csv Reds Blues` |
| **Games to come** or **Unscored matches** | every game in the file without a score | `statseye sport games.csv` |
| **Strengths** | all sides from the best down, with the doubt about each | none, see `strengths()` in [the filter](skill.md) |
| **Rest of the season** | points at the end, and the chance of every place | `statseye season games.csv 3-1-0` |
| **Events** or **Races** | to win, the first three, to drop out, and the place to expect | `statseye race results.csv` |
| [**Check forecasts**](#check-forecasts) | how well earlier results predicted later matches or event winners | on the page only |

The page asks the same functions as the commands, and [the tests](../tests/test_gui.py) compare the two on invented files. How good such forecasts were on real games is in [the study of the filter](../research/climb/README.md) and [contests of many](race.md#how-good-it-is). The page itself adds no knowledge.

**The hundred dots** are a hundred ways the game may end, all as likely, set along the margin. Blue is the home side, orange the away side and grey is level. The middle 80 are filled. Point at a margin, or move there with the arrow keys, to read how many of the hundred go that far. Chances of single percents are drawn as whole dots, so the numbers above are the exact ones.

### Comparing entrants

Open **Events** or **Races** to see the chance of a win, a top-three finish or a DNF, along with the average place. The [probabilities](race.md#reading-the-probabilities) assume at least one starter finishes. For example, in a field of 120 equally matched finishers, each has a 0.83% chance of winning.

The count below each name includes starts in completed events on earlier dates in this competition. A `DNF` counts as a start. A `DNS` and a blank event do not. Zero means the name has no earlier start in those results. A runner might have competed before the file began or under a different spelling.

With more than 12 starters, use **Find an entrant** to filter names within that field. **Order by** lets you compare win chances, top-three chances, the lowest risk of a DNF, average places or names. Choose **Fewest earlier starts** to find entrants with little history. Search and sorting leave the forecasts unchanged. **Copy as text** and **Download CSV** include everyone in order of win chance.

The CSV keeps the unrounded probabilities as fractions. Each row includes the event name, calendar date, the date or timestamp from the file under `when`, the event type under `on` and the latest result date used under `results through`. Two sessions with the same name and date can have different start times. With no upcoming event, `repeat` is 1 and `when` is the date of the hypothetical repeat.

Open **Compare two entrants** to see who is more likely to finish ahead. You can choose anyone in that event, even with a search active. The three outcomes are the first entrant ahead, both out, or the second entrant ahead. A finisher beats a non-finisher. The line below gives the first entrant’s chance if **both finish**. An entrant who often drops out can be the favourite on that line and the underdog overall.

The comparison accounts for uncertainty the two entrants share, for example if they use the same equipment. With five or more possible finishers, the table uses an approximation that can give different probabilities. **Download rival CSV** compares the first selection with everyone else in the event. See [how to read the columns](race.md#comparing-a-pair).

### Missing race or event results

When a field contains both finishers and blank results, the page pauses before it learns from the file. A missing winning time could otherwise give the win to the runner-up.

1. Choose **Download affected rows** to get a CSV listing each affected line, competition, date, event and name.
2. Check those entries against the official results. Fill in missing results. Mark a starter who failed to finish `DNF` and a non-starter `DNS`. Save and open the corrected file.
3. If **every** affected blank means the starter failed to finish, you can choose **Count these blanks as DNF** instead. This applies to this upload only, across all its competitions. It preserves your column and date choices and leaves the original file untouched. Events with all results blank stay scheduled.

See the [example and command-line option](race.md#non-starters-and-missing-results).

### Which results count

**A match or event left blank** uses only results from earlier calendar dates in the file. A match at 7 pm on 18 January uses results through 17 January, even if another match ended that morning. If any blank match falls on or before the last result date, **Games to come** becomes **Unscored matches**. Choose a match to see its forecast for that date.

**Too few earlier results** lists fixtures skipped for lack of history. A match needs at least two earlier results, including one win. A field needs ten earlier completed events. If you choose a competition, those results must be in it.

**Two sides** lets you choose a new match for the day after the last score. Choose neutral ground, the competition, and what is played on, where the file has them. With no competition chosen, all are learned from alike. With one chosen it is learned apart, as `statseye sport` does when one is named, and that takes a fit of its own.

**Rest of the season** plays out all blanks as games still to come. It uses results through the last date listed for that season and competition. If the last score was on 22 January, a blank on 18 January counts as postponed and a blank on the 22nd also uses that day's results. The [season explorer](own.md#what-was-known-when) lets you go back to an earlier day.

**CSV downloads** for listed matches, events and season tables give the date of the latest result used under `results through`. The match list also gives the fixture `date`, the number of `prior results` in the chosen competition and the reason for any match `skipped`.

### Match details

Under each win chance, **earlier games** counts completed matches on previous dates for that exact side name in the selected results. Home and away games count together. Two experienced doubles partners can have zero games as a pair. The fixture list flags sides with zero games and exports counts under `home earlier games` and `away earlier games`. Skipped matches leave those cells blank.

**Who starts can be told too**, where the file has [the columns `home_players` and `away_players`](skill.md#who-played-in-a-file). Write the names of both sides with `;` between them. A line above the answer says whether it goes by them. Without them, or with those of one side only, it goes by the sides alone. A game to come takes its line-ups from the file. The rest of the season never uses them.

**Compare venues.** In **Two sides**, wait for the forecast, then switch **Neutral ground** on or off. The page compares the first side’s chance of winning at home and on neutral ground. Both chances come from the model. A change smaller than one percentage point is described in words because the displayed percentages are rounded. Changing a side, line-up or other setting clears the comparison.

If every game in the file is on neutral ground, the box starts checked. The command `statseye sport games.csv A B` always puts A at home. Uncheck the box to match the command.

**Unscored matches** can have ranks or line-ups of their own. Earlier results determine how to read ranks, how many players usually start and whether to rate doubles partners individually. A future rank of zero or less is left out when the model uses log ratios. A doubles fixture without two named pairs shows a warning because it cannot use the individual ratings.

**An answer can be copied as text or saved as CSV.** A name that begins with `=`, `+`, `-` or `@` is saved with a `'` before it, so that a spreadsheet does not take it for a formula.

## Check forecasts

Leave the results in the file. Choose **Check forecasts** and press **Run check** to replay completed matches or events. The page shows how many results it used for training only and how many dates it checked. StatsEye forecasts a whole day before seeing any result from that day, even if the dates include times. It updates ratings after each day and refits the settings when the history grows by at least 25% since the last scheduled fit.

If the first draw in a match or the first non-finish in a field comes after training, StatsEye refits before forecasting the next date. For example, if all ten training races had complete finishes and a runner drops out of Race 11, the next day’s forecast includes the risk of dropping out. The usual fit after 13 races still goes ahead. A first non-finish in a head-to-head match counts as a loss for that side.

**Two sides.** Pick a competition if there are several. The [match replay](../src/statseye/gui/history.py) needs at least 20 results in that competition, including one win, and another scored match on a later date. If any completed games name a competition, the check leaves out unlabelled results.

The replay uses scores, side names, dates, season labels and neutral-ground flags. For doubles, write both sides as pairs such as `Ann Lee / Bo Diaz`. With enough repeated pairings in earlier matches, StatsEye can rate each player and use those ratings when partners change. A draw gets zero probability until a fit includes one.

**Events and races.** The [replay](../src/statseye/gui/race_history.py) needs at least 10 completed events and another on a later date, each with at least two entrants and one finisher. It converts scores and times to places within each field. It uses entrant names, event names, dates, seasons and places to check each entrant's chance of winning. Joint winners share one win equally.

Both checks leave out odds, line-ups and extra statistics. A forecast for a blank fixture can differ because it fits afresh on earlier results and can use more information. The checks cover individual events only. They say nothing about the chances of winning a title.

**Lower is better** for the half Brier score. It measures errors across all outcomes. All three methods answer the same questions, with each event counting equally. Compare them on the same events. Shared wins can lower every method’s error. For example, a forecast of 50% for each of two entrants scores 0.25 if one wins outright and zero if they share first place.

Compare **StatsEye** with **Elo ratings**, which give competitors more credit for beating stronger opponents. The third score for matches uses **Earlier result rates**, based on how often each outcome happened before that day. For events with many entrants, **Equal chances** gives each starter the same chance of winning, such as 10% in a field of ten.

<details>
<summary>How the fixed Elo settings work</summary>

Each name starts at zero and carries its rating across seasons. All forecasts and rating changes on a date use the ratings at the start of that day. The formulas stay fixed throughout the replay.

**Matches.** Each pair in doubles has its own rating. The first side's odds start at `10^(rating difference / 400)`. On home ground multiply by `(home wins + 1) / (away wins + 1)` from earlier matches with a home side. Set aside the earlier share of draws, then split the remaining chance according to those odds. A win earns 1, a draw ½ and a loss 0. The expected score is the win chance plus half the draw chance. Add `20 × (actual − expected)` to the first side's rating and subtract it from the other's.

**Events and races.** Each starter's win chance is `exp(rating)` divided by the sum of those values for the field. Compare every starter with each rival using the same formula for just those two. Finishing ahead earns 1, tying ½ and finishing behind 0. Non-finishers tie behind all finishers. Add the average difference between actual and expected scores against those rivals to the starter's rating.

</details>

**Compare earlier and later dates** splits the checked dates in half. Each date stays together and the later half gets any extra date. Learning continues across the split. A single date gives little evidence and has no split. Even a lead in both halves gives no guarantee about future results.

**Does the lead depend on one date?** compares two ways to average the same forecasts. The main score gives each game or event equal weight. The score per date first averages the errors on each date, then averages those daily scores. Dates with no checked events are excluded. If each date has the same number of events, the two scores agree.

For example, in **Futsal**, 10 of 24 checked games took place on 5 April. That Saturday accounts for 41.7% of the games and 12.5% of the dates. Elo had the lowest error per game and StatsEye per date. Choose **Review 10 games from 5 Apr 2025** to see those forecasts. The example uses 1–0, 0–1 and 0–0 to record who won or drew.

**Download daily CSV** gives each date’s count, shares of all events and dates as fractions, and each method’s mean half Brier score. **Download comparison CSV** includes the scores per date, the fewest and most events on a date and the first busiest date for the whole check and each period.

The last table shows the difference in half Brier scores between StatsEye and each alternative, with equal weight per event. Negative means StatsEye had less error. Positive means the other method had less error. The table shows the lowest and highest differences when StatsEye leaves out one date at a time. Select a date in this table to review all the forecasts left out. This clears the other filters and keeps your review order. The remaining forecasts stay fixed, including those that learned from the omitted results. This measures how much each date contributes to the comparison.

For example, in **Golf**, Elo has less error across the eight checked rounds. Leaving out the round on 5 July gives StatsEye less error. **Download comparison CSV** includes both differences and the dates responsible for the extremes overall and within each period. With only one date, the range and date cells are blank.

### New and returning names

In **Check forecasts**, open **New and returning names** to see how often new competitors won against returning ones. The section appears if any checked match or field includes both. A name counts as returning after its first completed event on an earlier date, including training dates. A name can be new to a file even when the competitor has years of experience.

StatsEye adds the win chances for all new names in each mixed event, then averages across those events. The same calculation uses Elo and a simple forecast. Joint winners split credit. A draw gives neither side a win. **Gap** is the recorded rate minus the forecast in percentage points. For example, if new names earned 20% of wins and the forecast was 25%, the gap is −5 points.

Choose **Review mixed forecasts** to see which events contributed. This opens the review and clears its search and result filters. Changing the review selection leaves the overall comparison intact.

**Download comparison CSV** includes `mixed events`, `mixed dates`, `new names actual`, `new names StatsEye forecast`, `new names Elo forecast` and `new names baseline forecast`. The rates are fractions, such as 0.25 for 25%. Each period counts only its mixed events, using all earlier results to determine who has appeared before. When a period has none, the counts are zero and the rates are blank.

### Review individual forecasts

Open **Review individual forecasts** to see the largest StatsEye errors first. Look up a team, player, entrant, event name or date (`YYYY-MM-DD`). A complete date matches the date of the event exactly. Use **Review order** to read the results by date or choose **Largest Elo lead** or **Largest StatsEye lead**. These put the biggest differences in half Brier score in favour of the chosen method first. The replay number stays the same when you change the order or search.

When available, **Show forecasts** narrows the search to one top pick, tied top picks, drawn matches or events with shared first place. When only some events match, the review shows the mean error for each method on that selection. Each event counts once, including when you search for a single entrant in a large field. Searching for drawn matches selects by the result, so those scores cannot tell you which method to trust before a match. The main summary and calibration tables still cover the full check.

**Names seen on earlier dates** groups forecasts by whether all, some or none of the competitors have earlier results. This includes the initial training results. The control appears when the file contains more than one group. A draw has no appearance count.

Choose **Some names** to review mixed events. If all the selected forecasts mix new and returning names, the review shows the StatsEye forecast and recorded rate for that selection. Searching for one name still counts every new name in each matching event.

For example, **Cross-country** includes four such races. Hugo Reed shares first with a returning runner in Week 13 and Izzy Ford wins Week 15. Together the four new runners earn 1½ wins in four races, or 37.5%. A handful of races gives a noisy estimate.

Look for **Top pick** and **Actual result**. The table shows the probability each method gave every outcome before seeing the day's results. A large error can make a useful case to investigate, but even a good forecast will miss sometimes.

**Download event CSV** saves every matching replay in the selected order. It includes all outcomes of a match or all starters in a field, even when you search for just one name.

- `prior` counts completed matches or events on earlier dates. `date` is the day used for learning. `when` keeps the imported match date and any start time. For fields, `event` includes the date and any start time.
- `earlier_appearances` counts earlier matches for the named side or starts for the named entrant. It is blank for a draw. To reproduce the mixed group, select **Some names** before downloading, then add `forecast` and `credit` separately for rows with zero earlier appearances. Divide each total by the number of distinct replays in the download.
- `forecast`, `elo` and `baseline` are probabilities from 0 to 1. A `top_pick` of 1 marks each most likely outcome. The actual result earns 1 in `credit`, split equally among joint winners.
- `pick_weight` is zero for other outcomes, 1 for the only top pick or ½ for each of two tied picks. Multiply it by `credit` to get `pick_credit`. Add these values across the replay to get the top pick’s earned credit. A correctly picked draw earns 1 if the draw alone was most likely.
- To check the score for one replay, square each difference between probability and credit, add the squares and divide by two. The CSV repeats the three scores (`brier`, `elo_error`, `baseline_error`) on each row of the replay. To reproduce the overall scores, clear the search, select **All forecasts** and **No filter** where available and average **one score per replay** for each method. Counting each row would give larger fields more weight.

### Did the top picks come through?

**Most likely outcome** counts one pick per match or event. In a match that can be a win for either side or a draw. In an event it is the starter with the highest chance of winning. Compare the average chance with the actual rate. If the top picks averaged 70% and came through 62% of the time, the actual rate was 8 percentage points lower. Check the individual ranges too. Errors in opposite directions can cancel in the overall average.

Equally likely picks share the credit. For instance, if two runners each had the highest forecast and one won outright, that race earns half a correct pick. If that runner shared first with a third runner, the race earns a quarter. StatsEye averages the chances and the credit across outcomes within `1e-12` of the highest probability. Changing the order of the names cannot break a tie.

When the history has both **One top pick** and **Tied top picks**, compare the two groups separately. If four debutants have equal chances, each gets 25%. Their combined pick always earns 25% credit, whoever wins. A small gap for these rounds tells you little about forecasts that favour one entrant. The comparison CSV includes each group’s count, average chance and actual rate. An empty group has a count of zero and blank rates.

Try **Golf** and open **Review individual forecasts**. Choose **Tied top picks** and look up Round 12. Eden and Flo were equally likely favourites, and Eden and Gus shared first place. Eden’s half of the pick times half of the win gives 25% credit for the round.

**Earlier and later top picks** show whether the gap changed over time. The two columns use the same dates as the error comparison. A positive gap means the picks earned more credit than forecast. A negative gap means they earned less. For example, a forecast of 60% and actual credit of 55% gives a gap of −5 percentage points. **Download comparison CSV** includes the top-pick probabilities, actual rates, gaps as fractions and numbers of tied picks for the entire check and both periods.

**How much did one date matter?** StatsEye leaves out each checked date in turn and shows the smallest and largest remaining gaps. The forecasts stay fixed. A busy date can move the average more than a quiet one. If the range crosses zero, omitting a single date can reverse the direction of the gap. This measures sensitivity to the results in the file and gives no confidence interval for future results. The comparison and range need at least two checked dates.

**Outcome** also lets you check either side or a draw separately. For neutral matches, **First side wins** and **Second side wins** follow the order in the file. For events and races, **All starters** counts every start, so big fields contribute more rows. The ranges below 20% separate favourites from outsiders even when the most likely winner has only a 5% chance. A single range containing every entrant would always show one expected win and one actual win per event.

**Read the ranges** from the lower end, including a chance exactly on that boundary. For top picks, 60% falls in the 60–70% group. The last group includes 100%. Check how many matches or entries went into each group. A few results can shift a small group sharply. The three overall half Brier scores stay the same whichever outcome you choose. **Download CSV** saves the selected table with the actual rate and the gap (actual minus forecast) as fractions, so `0.03` means 3 percentage points.

## The file

The columns are those of the commands, and the page lists them with an example to download. It finds out by itself whether they are games or races. Beyond the commands it also:

- **reads other headings.** Where a column it needs has another name, it says which of yours it takes for it, with an example from the file, and asks before it goes on. Two columns with the same name are told apart by their place. Files parted by semicolons or tabs are read.
- **reads a score that stands in one cell**, such as `2-1`, with that of the home side first.
- **reads other dates.** It asks whether 03/04/2026 is in March or in April, unless the file itself shows it. A month may be a word, as in 10 Jan 2026. A year of two digits is taken for the latest that is not more than a year ahead, so 99 is 1999, and the page says which years it read.
- **reports damaged rows.** The page skips a match with an unreadable date or missing name and identifies its line. For ranked events, leaving out one person can change every place. A missing name or date, conflicting entries for one starter, an invalid result or the wrong number of cells stops the import. The page reports and skips exact duplicate entries. The terminal requires one row per starter.
- **says which columns it does not use.** `home_league` and `away_league` are used only where one competition of several is chosen. The command `statseye sport` cannot be asked about a file that has them and no competition.
- **says first what looks wrong**: a margin that cannot be true, one side under two names, a column of races that gives the result away. So does a line-up for one side only. A column such as `home_lineup` is not taken for `home_players`, and the page says what to call it. Nothing of it is put right for you. Names are kept as they stand, so with a space or a capital more it is another side.

**With fewer than 20 scored games**, the page gives a rough estimate using starting settings. For a selected competition the warning counts its results across seasons. Four cup games still trigger the warning when the same file has 20 league games. The file summary always counts all games. Combining competitions can distort the forecast when, for example, only league games can end in a draw.

The season table needs results from the competition in the remaining fixtures. If all your previous games belong to a different competition, check the competition names or add earlier results for the one you want.

**The lines on Strengths show the model's estimated 80% ranges.** These can be too narrow. In [simulated leagues](skill.md#a-whole-season), where the true strengths were known, the raw ranges contained them only 33–49% of the time. That check concerns team strength. The season simulations make a separate adjustment for uncertainty.

A file can have 16 MB. Four are held at once, and the one opened first is let go.

## While it works

Learning from a file takes from a second to minutes. It runs in a process of its own, so the page can still be used. What is told meanwhile is what it is doing and how long it has been at it. How long it still takes is not known, so nothing is said of that. It can be stopped and begun again. Each date with blanks among recorded results needs a separate fit if there is enough history. Fixtures after the last result share a fit. The season table and each competition you choose have their own fits.

**Explore a whole season** opens [your own season](own.md) in [another application](application.md) beside the page: what moved each chance, what if a game ends otherwise, which game matters most, questions in words, and any earlier day as it was known then. Choose the points, the competition and the season there. Two more fields can stay empty: [what parts sides that are level](own.md#sides-that-are-level), such as `margin, scored`, and [points taken or given](own.md#points-taken-or-given), one side to a line, such as `Everton -8 2024-02-26`. It gets the file through a pipe, holds it in memory and writes it nowhere. One such season is open at a time. Without a file of games, or with a press on "Try four invented competitions", it opens invented ones. Both end with the page.

## Who can reach it

Only this computer. It listens on 127.0.0.1, answers no other name than that and `localhost`, and refuses requests that a page from elsewhere sends. It opens no path that is asked for, and the page loads nothing from outside. Another user of the same computer could open the address while it runs.

## Without a program

[`tools/record_demo.py`](../tools/record_demo.py) saves the page and its answers for ten invented files in a folder. It opens from any web server or by a double click, and cannot open files of your own.

```sh
python -m tools.record_demo --into FOLDER
```

The [project site](site.md) includes this demo. Open **Check forecasts** in any example to see the recorded results. **Singles** has 112 neutral matches between eight tennis players, with only the winners recorded. **Archery** has eight archers and 30 completed rounds of 72 arrows each. Open **Events** to see their chances in the next round. In **Swimming**, change **Competition** to see the same swimmers in two strokes. **Golf** uses stroke totals in 18 nine-hole rounds to forecast Round 19.
