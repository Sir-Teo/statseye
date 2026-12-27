# StatsEye in a browser

Run StatsEye locally to forecast a match, explore a season or rank a field of competitors. The app reads your CSV in memory. Any reports you download remain on your computer after you close it.

## First forecast

Use Python 3.11 or newer and a virtual environment. From the repository root, run

```sh
python -m pip install ".[fit]"
statseye gui examples/first-match.csv
```

1. Open **Games to come** and choose **Ashwick vs Laurel**. The [example file](../examples/first-match.csv) has two results and one blank fixture.
2. Look at the number of **earlier games** for each side. Ashwick has two and Laurel has zero. Check the spelling of any name you expected to see before.
3. Check the date under **Results through**. The forecast for 6 September uses results through 3 September. A result on 6 September would be too late to use, even if it happened before kickoff.

The example demonstrates a first appearance. Two games give little evidence about a league. For a longer history, choose **Open another file** and try **A league**. Open [Check forecasts](#check-forecasts) and select **Run check** to see how well the model predicted later games.

## Open another file

| Command | What happens |
|---|---|
| `statseye gui` | Open the start page with ten sample files. |
| `statseye gui games.csv` | Load a local CSV directly. |
| `statseye gui --port 9000` | Use port 9000. By default, StatsEye tries 8766 and then a free port. |
| `statseye gui --no-browser` | Print the local address without opening a tab. |

Press **Ctrl+C** in the terminal to stop the app and any running forecasts.

[Match forecasts](skill.md) · [Races](race.md) · [Seasons](own.md) · [Source](../src/statseye/gui/__init__.py) · [Tests](../tests/test_gui.py)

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

| View | What it shows | Terminal equivalent |
|---|---|---|
| **Two sides** | Win and draw chances, with margins and totals where supported | `statseye sport games.csv Reds Blues` |
| **Games to come** or **Unscored matches** | Fixtures with blank scores | `statseye sport games.csv` |
| **Strengths** | Team ratings and estimated ranges | See [`strengths()`](skill.md) in the Python API |
| **Rest of the season** | Final points and the chance of each finishing position | `statseye season games.csv 3-1-0` |
| **Events** or **Races** | Win, top-three and non-finish probabilities, plus expected place | `statseye race results.csv` |
| [**Check forecasts**](#check-forecasts) | Accuracy on past games and events | Browser only |

The browser and terminal use the same forecasting functions. See [the comparison tests](../tests/test_gui.py), [match studies](../research/climb/README.md) and [race studies](race.md#how-good-it-is).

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

When several completed matches have the same start time, the model orders their updates by the fixtures, independently of their scores. This keeps the forecast stable when you rearrange distinct matches on a date. If the same sides play twice under the same conditions, include their distinct start times in the file.

**Too few earlier results** lists fixtures skipped for lack of history. A match needs at least two earlier results, including one win. A field needs ten earlier completed events. If you choose a competition, those results must be in it.

**Two sides** lets you choose a new match for the day after the last score. Choose neutral ground, the competition, and what is played on, where the file has them. With no competition chosen, all are learned from alike. With one chosen it is learned apart, as `statseye sport` does when one is named, and that takes a fit of its own.

**Rest of the season** plays out all blanks as games still to come. It uses results through the last date listed for that season and competition. If the last score was on 22 January, a blank on 18 January counts as postponed and a blank on the 22nd also uses that day's results. The [season explorer](own.md#what-was-known-when) lets you go back to an earlier day.

**CSV downloads** for listed matches, events and season tables give the date of the latest result used under `results through`. The match list also gives the fixture `date`, the number of `prior results` in the chosen competition and the reason for any match `skipped`.

### Match details

Under each win chance, **earlier games** counts completed matches on previous dates for that exact side name in the selected results. Home and away games count together. Two experienced doubles partners can have zero games as a pair. The fixture list flags sides with zero games and exports counts under `home earlier games` and `away earlier games`. Skipped matches leave those cells blank.

**Starting lineups.** Use [`home_players` and `away_players`](skill.md#who-played-in-a-file). Separate player names with a semicolon. StatsEye needs both lineups to use them. Check the message above the forecast to see whether they contributed. Upcoming fixtures use the lineups in the file. Season simulations use team ratings alone.

**Compare venues.** In **Two sides**, wait for the forecast, then switch **Neutral ground** on or off. The page compares the first side’s chance of winning at home and on neutral ground. Both chances come from the model. A change smaller than one percentage point is described in words because the displayed percentages are rounded. Changing a side, line-up or other setting clears the comparison.

If every game in the file is on neutral ground, the box starts checked. The command `statseye sport games.csv A B` always puts A at home. Uncheck the box to match the command.

**Unscored matches** can have ranks or line-ups of their own. Earlier results determine how to read ranks, how many players usually start and whether to rate doubles partners individually. A future rank of zero or less is left out when the model uses log ratios. A doubles fixture without two named pairs shows a warning because it cannot use the individual ratings.

**An answer can be copied as text or saved as CSV.** A name that begins with `=`, `+`, `-` or `@` is saved with a `'` before it, so that a spreadsheet does not take it for a formula.

## Adaptive league

Try this experimental forecast for a scheduled league of teams or individuals. It works best with consistent names and numeric scores. Adaptive and the appearance counts treat each named side as one competitor. The Quick component of Blend can recognize partners in names such as `Ann Lee / Bo Diaz`. Both models ignore odds, line-up columns and extra statistics. Tournament advancement and frequent changes of partners can make appearances informative, so use the regular model for those competitions.

1. Open [the example](../examples/adaptive.csv) with `statseye gui examples/adaptive.csv`. Select **Adaptive league**. Laurel has no earlier results. The original Adaptive model is selected initially. For the combined forecast choose **Blend** under **Forecast model**, then select **Soccer** and your draw rule.
2. Leave **Promotion and relegation** off for ordinary entrants. Turn it on only if your league replaces teams with promoted sides at season boundaries. Use a `season` column for seasons that span two years. Otherwise the calendar year is used. Mark neutral games with `neutral=1`.
3. Choose **Compare forecasts** to check the model against **Quick replay** on identical games. The check needs at least 20 results including a win, followed by a completed game on a later date. Lower half Brier scores mean better probabilities. Look at the counts too. A single debut can move a small group a long way.
4. Choose **Save forecasts for later scoring** before the matches begin. The JSON records the method, exact probabilities and last result date. For Blend use `statseye score-saved adaptive-blend.json results.csv`. That file also records the sport, draw rule and promotion setting. For the original model the filename is `adaptive-promotion.json` or `adaptive-league.json` with promotion off.

For a file of your own, give both scores for completed matches and leave both blank for upcoming matches. Keep every blank fixture on a later date than the last result in the selected league. The first forecast needs two results including a win. The original Adaptive model gives draws zero probability until it has seen one. Treat forecasts with few games or new teams as rough estimates.

The terminal accepts a file with one competition.

```sh
statseye adaptive games.csv
statseye adaptive examples/adaptive.csv --promotion
statseye adaptive examples/adaptive.csv --blend soccer --draws allowed --promotion
```

**Blend** combines Quick and Adaptive. Its starting estimates depend on the sport. Earlier results tell it which forecast to favor and how much to trust favorites. It learns from other recent entrants in the same competition, with separate estimates for promoted sides. A series of unexpected margins can change the forecast more than a single upset. [Read the comparison and its limitations](../research/league_blend/README.md).

For the command line, `--blend` takes `soccer`, `handball`, `basketball`, `baseball`, `ice-hockey`, `american-football`, `australian-football`, `tennis` or `other`. Use **Other** for an unlisted sport.

| Draw rule | Command | What it does |
|---|---|---|
| Automatic | `--draws auto` | Uses a starting draw rate for the sport and learns from previous games. Basketball and tennis start at zero. |
| Draws allowed | `--draws allowed` | Gives draws a chance before the first one, even in sports that usually resolve a tie. |
| No draws | `--draws never` | Gives draws zero probability and rejects a file with any tied result in the selected competition. |

Use the rule for the scores in the file. For example, ice hockey scores at the end of regulation may be tied. If the file includes every overtime or shootout winner, choose **No draws**. Automatic is the default when using Blend.

**Adaptive** averages six estimates that differ in how far apart teams usually are and how fast they change. A model that predicted earlier margins more accurately gets more weight. Long absences and a change of season reduce the influence of a team's older results. Later entrants share information, so earlier entrants' results can lift or lower a new team's initial estimate.

In [a comparison using historical football scores](../research/adaptive/README.md), estimates were a little better on average with limited history. For a team's first game the regular model did better. This option only forecasts match outcomes. **Games to come**, strength tables and season forecasts keep their usual models.

## Track forecasts

Save all four models together before a fixture and compare them on the same results. This works in the installed app. The single-model JSON files for `score-saved` use a different format.

1. Open a match CSV in **Adaptive league**. Choose **Blend**, the sport and the draw rule. Set promotion only for a league that promotes teams. Check the competition and correct any CSV warnings.
2. Find **Track forecasts**, choose a fixture date and review Quick, Adaptive, Blend and Debut. Select **Save round JSON**. Keep that file unchanged. Each forecast uses the same completed history, including when you save several dates from one file.
3. Once results are final, open the updated CSV in **Adaptive league** and choose **Blend**. Under **After play**, select **Choose saved rounds** and open the original JSON files together. The scorer uses the settings saved in those files. It never trains on the new scores. You can use a file containing only the results of the forecast games.
4. Review scored, unplayed and unmatched fixtures, check the groups and download the score and game tables. Use the original JSON when you repeat the comparison.

For a practice run, use [the invented league](../examples/adaptive.csv) with Soccer, Automatic and promotion. Tick **Practice with historical dates** before saving. Open [the three invented finals](../examples/adaptive-results.csv) to score the saved round. Only the match involving Laurel qualifies for a Debut adjustment. Here is the same exercise in a terminal.

```sh
statseye save-round examples/adaptive.csv --sport soccer --promotion --practice --output practice.json
statseye score-rounds examples/adaptive-results.csv practice.json
```

For live use, omit `--practice`. Add `--competition "League"` to choose one competition in a mixed file. Use `--date YYYY-MM-DD` for one fixture date. The CLI saves all dates by default and creates a new output file each time. To compare several saved rounds run `statseye score-rounds results.csv round1.json round2.json --json`.

**Timing and identity.** Prospective rounds accept only fixtures after today's date in UTC, using completed results through today at the latest. Dates follow the calendar day written in the CSV. If an ISO timestamp includes a UTC offset, StatsEye also rejects a start at or before the save time and a result with a future start. A date or a local time without an offset cannot establish the kickoff instant. Always save before actual play and enter only final results. A digest detects accidental edits. It cannot authenticate the issuer or prove the local clock was right. Practice and prospective rounds must stay separate. Use the same sport, competition, promotion setting and draw rule across rounds. Keep combined uploads under 16 MiB including the browser request.

Use the same outcome rule for both files, especially if lower scores or faster times win. Match results by competition, date, home and away in the original order. Keep season and venue consistent when supplied. Ambiguous doubleheaders on the same date with the same ordered opponents cannot be scored this way. If the date changes, leave the original forecast unmatched and record the rescheduling separately. When rounds overlap, the first forecast counts once. Blank scores stay unplayed. Missing matches stay unmatched. Neither contributes to the average.

**Reading the comparison.** Lower half Brier and log loss are better. Half Brier is half the sum of squared errors across home, draw and away. Log loss uses the natural logarithm and a minimum probability of one in a billion for scoring. Correct picks split credit when outcomes are tied for the highest probability. The four main experience groups use earlier appearances at the time of the forecast. The groups for fewer than 100 earlier league results and for changed probabilities overlap them.

**Debut** is an [experimental comparison](../research/entrants/README.md). It can change Blend only when one side has never appeared in this history and the other has played at least five times. It uses earlier newcomers in the same league and the experienced opponent's recent record. It keeps Blend's draw probability. In a multi-date round the same newcomer can qualify several times because no results were known at the time of saving.

If this happens, **First saved date** restricts the comparison to qualifying games on the newcomer’s earliest fixture date in the selected rounds. An earlier missing result still counts as scheduled. No row appears for a group without a scored game. To measure actual first appearances, save one date at a time and update the history after each date. A renamed team can look new. Check the names before saving. If none of the probabilities changed, the results provide no evidence about this adjustment. [Read the forward evaluation plan](../research/rounds/README.md).

## Score saved forecasts

1. In the installed app, open **Games to come** or **Unscored matches**. Expand **Save forecasts for later scoring** and select **Save forecasts JSON**. The browser downloads `forecasts.json` with the match names, competition, date, last result date used, full probabilities, StatsEye version and save time in UTC. Skipped fixtures are excluded.
2. When the results arrive, save the updated CSV with the same names, dates, competitions and home and away order. Use the standard column headings and unambiguous dates such as `2025-05-10`.
3. From the directory containing both files, run the following command.

```sh
statseye score-saved forecasts.json results.csv
```

The command reads the saved probabilities directly. It reports each completed match's half Brier score and the mean across those matches. Unplayed and unmatched matches are counted separately. Each combination of calendar date, competition, home and away must identify one game, even if the CSV includes times. For repeated pairings on the same date, use separate files for each round.

The save time comes from your computer. It records when you downloaded the file and cannot prove that the forecasts were made before play. Keep the original download if your data or model might change. StatsEye saves nothing automatically.

## Check forecasts

Leave the results in the file. Choose **Check forecasts** and press **Run check** to replay completed matches or events. The page shows how many results it used for training only and how many dates it checked. StatsEye forecasts a whole day before seeing any result from that day, even if the dates include times. The installed app offers two methods for matches.

- **Quick replay** uses scores and updates ratings after each day. It refits the settings when the history grows by at least 25% since the last scheduled fit. This is the default and the method shown in the recorded demo.
- **Refit each date** uses the same model as **Games to come**. For each date it blanks the scores, removes that day's match statistics and fits again from earlier results. It can learn from earlier odds and statistics and use pre-match information such as starting line-ups and known rankings. Include only details you actually knew before play. If you choose a competition, the forecast can learn from earlier results in other competitions too. Elo, the earlier result rates and the training count refer to the selected competition. This method can take considerably longer. You can stop it and run the quick replay instead. Its downloads start with `refit-`.

Both methods reconstruct forecasts from the current file. For example, in **Futsal** the quick replay gives Eastfen a 52.3% chance against Briar on 10 May. Refitting gives 57.9%, the same as leaving both matches on that date blank. To check the probabilities you saved at the time, use [score-saved](#score-saved-forecasts).

In quick replay, if the first draw in a match or the first non-finish in a field comes after training, StatsEye refits before forecasting the next date. For example, if all ten training races had complete finishes and a runner drops out of Race 11, the next day’s forecast includes the risk of dropping out. The usual fit after 13 races still goes ahead. A first non-finish in a head-to-head match counts as a loss for that side.

**Two sides.** Pick a competition if there are several. The [match replay](../src/statseye/gui/history.py) needs at least 20 results in that competition, including one win, and another scored match on a later date. If any completed games name a competition, the check leaves out unlabelled results.

The quick replay uses scores, side names, dates, season labels and neutral-ground flags. For doubles, write both sides as pairs such as `Ann Lee / Bo Diaz`. With enough repeated pairings in earlier matches, StatsEye can rate each player and use those ratings when partners change. A draw gets zero probability until a fit includes one.

**Events and races.** The [replay](../src/statseye/gui/race_history.py) needs at least 10 completed events and another on a later date, each with at least two entrants and one finisher. It converts scores and times to places within each field. It uses entrant names, event names, dates, seasons and places to check each entrant's chance of winning. Joint winners share one win equally.

Event checks and quick match replays leave out odds, line-ups and extra statistics. All checks cover individual events only. They say nothing about the chances of winning a title.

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

The start page lists the [match](#scoring-a-match) and [field](#scoring-a-field) columns and includes example downloads. The browser detects the format and offers help with common import issues.

- **Column names and delimiters** · The browser can read comma, semicolon and tab separators. Confirm suggested column matches against the sample values. If two columns have the same name, use their positions.
- **Combined scores** · A cell such as `2-1` gives the home score first.
- **Dates** · Use `YYYY-MM-DD` for clarity. The browser asks about ambiguous dates like `03/04/2026` unless other rows settle the order. It accepts month names and reports how it interpreted two-digit years.
- **Damaged rows** · The browser identifies and skips matches with missing names or unreadable dates. For ranked fields, one missing starter can change every place. Missing names or dates, conflicting entries, invalid results and inconsistent row lengths stop the import. The browser reports and skips exact duplicates. The terminal requires one row per starter.
- **Unused columns** · Review the list before fitting. For example, `home_lineup` does not replace `home_players`. The `home_league` and `away_league` columns apply when you select one of several competitions. Name the competition when using them with `statseye sport`.
- **Warnings** · Check unusual scores, inconsistent names and any columns that reveal the result. StatsEye leaves your file unchanged. Extra spaces or different capitalization can create a second team.

**With fewer than 20 scored games**, the page gives a rough estimate using starting settings. For a selected competition the warning counts its results across seasons. Four cup games still trigger the warning when the same file has 20 league games. The file summary always counts all games. Combining competitions can distort the forecast when, for example, only league games can end in a draw.

The season table needs results from the competition in the remaining fixtures. If all your previous games belong to a different competition, check the competition names or add earlier results for the one you want.

**The lines on Strengths show the model's estimated 80% ranges.** These can be too narrow. In [simulated leagues](skill.md#a-whole-season), where the true strengths were known, the raw ranges contained them only 33–49% of the time. That check concerns team strength. The season simulations make a separate adjustment for uncertainty.

Each file can be up to 16 MiB. The app keeps up to four files in memory. Opening another releases the oldest one.

## While it works

The model fits in a separate process. You can keep using the page, stop a fit or start again. The app shows the current step and elapsed time. A large file can take several minutes.

Each historical date with blank fixtures needs its own fit if enough history is available. Fixtures after the last result share a fit. The season table and each competition you select use separate fits.

**Explore a whole season** opens [the season explorer](application.md) alongside the page. Choose the competition, season and points system. You can also set [tiebreak rules](own.md#sides-that-are-level) such as `margin, scored` and [points adjustments](own.md#points-taken-or-given) such as `Everton -8 2024-02-26`, one per line. Use [your own league](own.md) or try four built-in competitions.

The explorer receives your data in memory. One season can be open at a time. Stopping the app also closes the explorer.

## Who can reach it

StatsEye listens on `127.0.0.1`. It accepts that address and `localhost`, rejects requests from other origins and loads no external resources. Another user on the same computer could open the address while the app is running.

## Without a program

[`tools/record_demo.py`](../tools/record_demo.py) saves the page and its answers for ten invented files in a folder. It opens from any web server or by a double click, and cannot open files of your own.

```sh
python -m tools.record_demo --into FOLDER
```

The [project site](site.md) includes this demo. Open **Check forecasts** in any example to see the recorded results. **Singles** has 112 neutral matches between eight tennis players, with only the winners recorded. **Archery** has eight archers and 30 completed rounds of 72 arrows each. Open **Events** to see their chances in the next round. In **Swimming**, change **Competition** to see the same swimmers in two strokes. **Golf** uses stroke totals in 18 nine-hole rounds to forecast Round 19.
