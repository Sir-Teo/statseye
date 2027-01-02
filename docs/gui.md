# StatsEye in a browser

Run StatsEye locally to forecast a match, explore a season or rank a field of competitors. The app reads your CSV in memory. Any reports you download remain on your computer after you close it.

[First forecast](#first-forecast) · [CSV formats](#what-it-answers) · [Adaptive league](#adaptive-league) · [Track forecasts](#track-forecasts) · [Replay](#check-forecasts) · [Import help](#the-file)

## First forecast

Use Python 3.11 or newer and a virtual environment. From the repository root, run

```sh
python -m pip install ".[fit]"
statseye gui examples/first-match.csv
```

1. Under **Games to come**, select **Ashwick – Laurel**. The [example file](../examples/first-match.csv) contains two results and one fixture.
2. Compare **earlier games**. Ashwick has played twice and Laurel has no recorded results. A spelling change can also make a familiar team look new.
3. Check **Results through**. The 6 September forecast uses results through 3 September. Even an earlier kickoff on 6 September would be too late to count.

Two matches give a rough estimate. For a longer history, choose **Open another file** and try **A league**. Select [Check forecasts](#check-forecasts) and **Run check** to see how well past scores predicted later games. To save a prediction before play, try [the three-game practice round](#track-forecasts).

## Open another file

Drop a file on the start page. Or open **Use a spreadsheet or CSV file** to choose one or paste copied cells with their column names.

No file? Choose **Add scores** under **Your own league** and type in each game. Leave the score empty for a game to come. The first forecast needs two results including a win. Scores are kept in your browser. Use **Save a copy** to keep a CSV. Tick **Every game has a winner** for a sport without draws. Otherwise a draw keeps some chance, as nobody can tell from a few results.

All games you type in count as one season, also over New Year. To begin a new season, choose **Start over**.

On the website, **Share a link** puts the whole league in a link. Whoever opens it sees the same scores and forecasts without an account. The scores are in the part of the link after `#`, which browsers do not send to a server, but anybody who has the link can read them. A link is a copy: later scores need a new one.

| Command | What happens |
|---|---|
| `statseye gui` | Open the start page with ten sample files. |
| `statseye gui games.csv` | Load a local CSV directly. |
| `statseye gui --port 9000` | Use port 9000. By default, StatsEye tries 8766 and then a free port. |
| `statseye gui --no-browser` | Print the local address without opening a tab. |

Press **Ctrl+C** in the terminal to stop the app and any running forecasts.

[Match forecasts](skill.md) · [Races](race.md) · [Seasons](own.md) · [Source](../src/statseye/gui/__init__.py) · [Tests](../tests/test_gui.py)

## What it answers

| Format | Required columns | Minimum history for a forecast |
|---|---|---|
| Teams, singles or pairs | `date`, `home`, `away`, [two results](#scoring-a-match) | Two matches including a win |
| Races and rankings | `date`, `race`, `name`, [one result per starter](#scoring-a-field) | Ten completed events |

For [historical replay](#check-forecasts), keep later results in the file. For a forecast, leave the upcoming results blank.

### Scoring a match

Use one row per match. If the same home and away teams have two results on one date in the same competition, StatsEye flags duplicate or conflicting scores and shows both line numbers. Remove the accidental copy. For a real doubleheader, give **every** result in that pairing a distinct `game_id` or use distinct kickoff timestamps. If one match has an ID, supply IDs for the entire pairing. When distinguishing games by time, include UTC offsets on all those times or none. The same kickoff written in two time zones still counts as a duplicate even when the local dates differ. The replay still holds out the whole day.

Choose the home and away order before seeing the result. Set `neutral` to `1` or `true` on neutral ground. Use `0`, `false` or a blank for home ground. The reader ignores capitalization and surrounding spaces in this flag and rejects other values. Always putting the winner first can reveal the outcome. After 20 decisive matches, **Check forecasts** warns if the same side of the file always wins.

Use the same pair of result columns throughout. Enter both results or leave **both** blank. Keep the trailing commas, as in `2025-01-25,Ava,Bea,,`. A single score, a missing column or `TBD` stops the import and identifies the line.

For decimal scores, StatsEye subtracts the recorded values before rounding the margin for the model. A win by 0.3 to 0.2 has the same margin as a win by 0.2 to 0.1. Keep the original precision when exporting from a spreadsheet.

| Columns | Who wins | What the model uses |
|---|---|---|
| `home_score`, `away_score` | Higher score | The score difference and, where supported, totals |
| `home_low_score`, `away_low_score` | Lower score, such as fewer penalties | Wins, draws and losses |
| `home_elapsed`, `away_elapsed` | Faster time | Wins, draws and losses |

Use positive seconds, `M:SS` or `H:MM:SS` with optional fractions. Use numbers for strokes and penalties. Equal results draw. A single `DNF` loses. Omit matches without a finisher. If you know only who won, use 1–0, 0–1 or 0–0 for a draw throughout the file.

<details>
<summary>Example with times, non-finishers and a future fixture</summary>

```csv
date,home,away,home_elapsed,away_elapsed,neutral
2025-01-11,Ava,Bea,7.452,7.451,1
2025-01-18,Bea,Ava,DNF,7.302,1
2025-01-25,Ava,Bea,,,1
```

Bea wins by one thousandth of a second. Ava wins the next race after Bea falls. Try **Speed climbing** and open **Check how a match was scored**.

For unfamiliar column names, set **How to compare results**. In the terminal, use the standard headings with `statseye sport climbing.csv`. Leave `line` and `total_line` empty for times and lower scores. The model keeps outcomes only. The season table uses points, with +1, 0 or −1 as completed margins for tiebreaks.

</details>

### Scoring a field

Give each starter a row with the same date and event name. Choose [one result column](race.md#the-result-column) for the file. Use `place` for official places, `high_score` for points, `low_score` for strokes or `elapsed` for times. Mark non-finishers `DNF`. Omit non-starters or mark them `DNS`. Leave every result blank for an upcoming event.

Use `competition` for different disciplines. Each needs ten completed events. **Competition** changes counts, rankings, forecasts, checks and downloads together. StatsEye skips fields with fewer than two starters.

If your column has another name, choose **Result column** and **How to rank results**. For example, choose **Lowest score wins** for strokes. **Check how results were ranked** previews up to ten finishers. Equal results tie. If a tiebreak decided the winner, give official places instead.

### Forecasts and downloads

| View | What it shows | Terminal equivalent |
|---|---|---|
| **Two sides** | Win and draw chances, with margins and totals where supported | `statseye sport games.csv Reds Blues` |
| **Games to come** or **Unscored matches** | Fixtures with blank scores | `statseye sport games.csv` |
| [**Adaptive league**](#adaptive-league) | Experimental match probabilities for one league | `statseye adaptive games.csv` |
| [**Track forecasts**](#track-forecasts) | Save four predictions per fixture and score them later | `statseye save-round` and `statseye score-rounds` |
| **Strengths** | Team ratings and estimated ranges | See [`strengths()`](skill.md) in the Python API |
| **Cup** | Who wins a knockout between any 2 to 32 sides | | For the DFB-Pokal it opens **as it stands**: from the ties that are set, at the ground of the side named first. Later rounds are drawn anew each time and the final is on neutral ground. Where a round is not drawn yet, or a level game leaves open who went through, it starts with a cup between the strongest sides instead. The Champions League and the Europa League are played out from their league phase, and later from the ties as they are drawn: play-offs, ties of two games and the final. That was [checked on three past cups](../research/europe/README.md#who-wins-the-cup).
| **Rest of the season** | Final points and the chance of each finishing position. In ice hockey `3-2-1-0` counts a win after extra time, which a column `after_level` tells with `home` or `away` | `statseye season games.csv 3-1-0` |
| **Events** or **Races** | Win, top-three and non-finish probabilities, plus expected place | `statseye race results.csv` |
| [**Check forecasts**](#check-forecasts) | Accuracy on past games and events | Browser only |

Under **Games to come**, open **Make a picture to share** for a PNG of the next seven days of games, ten at most. Give it a title, then save or copy it. It is drawn in your browser and sent nowhere.

The browser and terminal use the same forecasting functions. See [the comparison tests](../tests/test_gui.py), [match studies](../research/climb/README.md) and [race studies](race.md#how-good-it-is).

**Reading the chart.** Each dot represents one of 100 equally likely outcomes. Blue means home win, orange means away win and gray means draw. Filled dots show the middle 80. Point to a margin or use the arrow keys to count how often a team wins by that much. Use the probabilities above the dots for greater precision.

### Comparing entrants

Open **Events** or **Races** to see the chance of a win, a top-three finish or a DNF, along with the average place. The [probabilities](race.md#reading-the-probabilities) assume at least one starter finishes. Only finishers can place in the top three. Non-finishers share the remaining places for the average. For example, in a field of 120 equally matched finishers, each has a 0.83% chance of winning.

The count below each name includes starts in completed events on earlier dates in this competition. A `DNF` counts as a start. A `DNS` and a blank event do not. Zero means the name has no earlier start in those results. A runner might have competed before the file began or under a different spelling.

With more than 12 starters, use **Find an entrant** to filter names within that field. **Order by** lets you compare win chances, top-three chances, the lowest risk of a DNF, average places or names. Choose **Fewest earlier starts** to find entrants with little history. Search and sorting leave the forecasts unchanged. **Copy as text** and **Download CSV** include everyone in order of win chance.

<details>
<summary>Download a field or compare two entrants</summary>

The CSV keeps the unrounded probabilities as fractions. Each row includes the event name, calendar date, the date or timestamp from the file under `when`, the event type under `on` and the latest result date used under `results through`. Two sessions with the same name and date can have different start times. With no upcoming event, `repeat` is 1 and `when` is the date of the hypothetical repeat.

Open **Compare two entrants** to see who is more likely to finish ahead. You can choose anyone in that event, even with a search active. The three outcomes are the first entrant ahead, both out, or the second entrant ahead. A finisher beats a non-finisher. The line below gives the first entrant’s chance if **both finish**. An entrant who often drops out can be the favourite on that line and the underdog overall.

The comparison accounts for uncertainty the two entrants share, for example if they use the same equipment. With five or more possible finishers, the table uses an approximation that can give different probabilities. **Download rival CSV** compares the first selection with everyone else in the event. See [how to read the columns](race.md#comparing-a-pair).

</details>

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

**Two sides** forecasts a new matchup on the day after the latest score. Choose a competition, venue and playing surface where available. Selecting a competition fits a model for it. Leaving that choice blank combines results across competitions.

**Rest of the season** plays out all blanks as games still to come. It uses results through the last date listed for that season and competition. If the last score was on 22 January, a blank on 18 January counts as postponed and a blank on the 22nd also uses that day's results. The [season explorer](own.md#what-was-known-when) lets you go back to an earlier day.

**CSV downloads** for listed matches, events and season tables give the date of the latest result used under `results through`. The match list also gives the fixture `date`, the number of `prior results` in the chosen competition and the reason for any match `skipped`.

With more than 12 fixtures, use **Find a side** or sort by **Closest win chances** to see the smallest gaps between the two sides’ win probabilities. **Highest outcome chance** includes draws. When some fixtures involve a team with zero earlier appearances, **Only fixtures with a newcomer** isolates those matches. The table shows up to 60 fixtures per page. Filtering and sorting leave downloads in the original forecast order with all fixtures included.

### Match details

Under each win chance, **earlier games** counts completed matches on previous dates for that exact side name in the selected results. Home and away games count together. Two experienced doubles partners can have zero games as a pair. The fixture list flags sides with zero games and exports counts under `home earlier games` and `away earlier games`. Skipped matches leave those cells blank.

**Starting lineups.** Use [`home_players` and `away_players`](skill.md#who-played-in-a-file). Separate player names with a semicolon. StatsEye needs both lineups to use them. Check the message above the forecast to see whether they contributed. Upcoming fixtures use the lineups in the file. Season simulations use team ratings alone.

**Live.** While a game is played, scroll to **Live** in **Two sides**, set the score and move the slider to how much is over. The bands show the chances from start to finish if the score stays. It carries the forecast made before the game on from the score, and learns nothing else from it. In [soccer, the NFL and handball](../research/live/README.md) it did better than the usual record after the same lead. In ice hockey it was ahead too, but not clearly. Other sports have not been checked.

**What if?** In **Rest of the season**, open **What if?** and choose how games to come end. The table then counts only the seasons in which they end so. That gives the points and also moves the strengths a little, as a side that wins is likelier to be good. Each change is told against the season without choices.

**Cup.** Choose how many sides take part. The strongest are kept apart, as in a seeded draw. **Draw at random** mixes them, and each place can be given to another side. All games are on neutral ground, and a level one is decided by lot. In the soccer leagues of the app half an hour more is played first, which [was better than a lot](../research/pokal/README.md) in 56 real ties. Up to 32 sides can play, with byes where the number is no power of two.

**Colours.** The app is dark. **Light** at the top changes it and your browser remembers.

**Compare venues.** In **Two sides**, wait for the forecast, then switch **Neutral ground** on or off. The page compares the first side’s chance of winning at home and on neutral ground. Both chances come from the model. A change smaller than one percentage point is described in words because the displayed percentages are rounded. Changing a side, line-up or other setting clears the comparison.

If every game in the file is on neutral ground, the box starts checked. The command `statseye sport games.csv A B` always puts A at home. Uncheck the box to match the command.

**Unscored matches** can have ranks or line-ups of their own. Earlier results determine how to read ranks, how many players usually start and whether to rate doubles partners individually. A future rank of zero or less is left out when the model uses log ratios. A doubles fixture without two named pairs shows a warning because it cannot use the individual ratings.

**An answer can be copied as text or saved as CSV.** A name that begins with `=`, `+`, `-` or `@` is saved with a `'` before it, so that a spreadsheet does not take it for a formula.

## Adaptive league

Use this experimental option for scheduled matches in one league. The first forecast needs two results including a win. The app leaves unresolved fixtures on or before the latest result out of new forecasts. For earlier dates, use [Unscored matches](#which-results-count).

1. Open [the practice league](../examples/adaptive.csv) with `statseye gui examples/adaptive.csv`. Choose **Adaptive league**.
2. Under **Forecast model**, choose **Blend**. Set **Sport** to **Soccer**, keep the **Automatic** draw rule and enable **Promotion and relegation** for this example.
3. Find Ashwick against Laurel on 6 September 2025. Ashwick has ten results and Laurel has none. Blend estimates a **71.5% home win**, **15.8% draw** and **12.7% away win**.
4. Select **Compare forecasts** to replay the league against **Quick replay** on the same games. Use **Earlier league results** to switch between opening games (2–19), 20–99, 100+ and all eligible games. The standard view starts at 20 when available. A shorter league can start at two results including a win, followed by a scored game on a later date.
5. In this example the first three games provide the initial history. **Opening games** adds 18 comparisons on six dates. The standard view covers the nine later games. Blend has lower error early and Quick leads later. These fictional results illustrate how to read the comparison. For a live comparison, [save a round before play](#track-forecasts).

**View matchup** opens a Blend fixture alongside Quick and Adaptive. The largest difference is the widest gap between any two estimates for the same outcome. It can be a draw. In lists of more than 12 fixtures, use **Order by → Largest model disagreement** to find those games first. Close the view with Escape to return to the same fixture.

**Similar Blend picks** uses all eligible earlier games in the league, grouped by the probability assigned to the top pick. It includes different opponents and seasons. It shows a rate only when the range contains at least ten games. This describes historical performance and leaves the current forecast unchanged.

**Correct top picks** compares the most likely outcomes from both models. A draw can be the pick. Each bar shows the share of correct picks, splitting credit for ties. The line marks the average probability assigned to those picks. A model can pick fewer winners and still have a better half Brier score because that score uses all three probabilities.

Use **Check confidence by range** to see how often, for example, picks given a 60–70% chance actually happened. Switch between models or download both sets of ranges in one CSV. Changing the history range updates the cards, table and download together.

**Compare by date** shows how busy dates affect the comparison. The main table gives each game equal weight. The per-date score averages the games on each date first, then gives each date equal weight. When you choose Blend, the app keeps the comparison from the same calculation that produced the fixtures. You can open it without training the league again.

StatsEye also checks the lead by leaving out each date in turn while keeping every forecast fixed. In the practice league, select **All eligible games**. Blend has lower error overall. Quick leads if you omit 14 September 2024. This check tells you how much one date matters. It cannot establish which model will do better next season.

Use the slider or the arrow buttons to inspect a date. The bars show mean half Brier scores across that day’s games. Shorter bars indicate lower error. Below them, the highlighted result comes from the game with the largest absolute difference in error between the models. For example, Eastfen drew with Ashwick on 14 September. Blend gave a draw a 22.3% chance and Quick gave it 0%. This example was selected after the results were known, so use the full comparison to judge performance.

**Download daily scores CSV** includes only the selected range. Each row gives the date’s game count, earlier result count and both mean scores. It also identifies the highlighted game, including its time or ID when available, the actual outcome, both models’ original probabilities and the error for each forecast. The game columns refer to that one match.

**Team experience** uses each team’s appearances before the forecast date. Both teams can be under five games. With an opponent on five or more, the other team is grouped as a debut, one to four games, or five or more. A debut in this table describes the team’s history. The experimental Debut model is only available in [saved rounds](#track-forecasts).

**After a change in form** compares the same models in games where both teams had at least 15 earlier appearances that season. At least one team’s win rate over the last five changed by 40 percentage points or more from the preceding ten. Draws count as half a win. For multiple matches on one date, each appearance gets the day’s average. The check uses only earlier dates and can overlap the experience groups. Opponent strength or chance may explain a swing.

For your own file, enable promotion only if teams enter from a lower league at season boundaries. Add `season` when a season spans two years. Otherwise StatsEye uses the calendar year. Mark neutral venues with `neutral=1`.

| Model | How it handles limited history |
|---|---|
| [Adaptive](../research/adaptive/README.md) | The initial selection. Combines six estimates that react at different speeds. Long breaks and season changes reduce the influence of older games. Draws receive zero probability until one occurs. |
| [Blend](../research/league_blend/schedule.md) | Combines Quick and Adaptive. In team sports, it also estimates how well each team played relative to its opponents. Its weight falls as results accumulate, with a floor of 50% in baseball. Tennis uses earlier appearances. For neutral matches between returning players it also considers recent activity and the strength of opponents faced in the past year. |

These models ignore odds, lineups and extra statistics. Adaptive and the appearance counts treat each named pair as one competitor. The Quick component of Blend can recognize individual partners. For changing partnerships or knockout tournaments, start with the regular match forecast. With fewer than 100 results the regular forecast is settled by [Starter](../research/small/README.md), while **Quick** in these comparisons is without it. The league options leave the usual fixture, strength and season models unchanged.

**Tennis.** Use `neutral=1` for neutral matches and keep player names consistent. Blend uses the ratings that opponents had when the matches were played. For two returning players, it also adjusts [confidence in the favorite](../research/league_blend/confidence.md) based on the shorter match history. It gives less weight to strong odds when one player has few recorded matches. Blend also checks [how recently earlier opponents had played](../research/league_blend/opponent_gaps.md) when each player faced them. It gives a small boost to the player who faced more recently active opponents. This adjustment leaves the favorite unchanged. Missing matches can make opponents look less active than they were.

When one player has [one to four earlier matches](../research/league_blend/tour_records.md) and the other has at least as many, Blend also compares how often they have played. More matches can indicate that a player advanced further in past tournaments. This can strengthen a small advantage for an experienced player or reduce confidence in a heavy favorite. It keeps the same favorite and draw probability. First appearances are unaffected.

Blend also looks back one year to see how often each player faced [opponents making their first appearance in the file](../research/league_blend/tour_field.md). It gives a small advantage to the player who faced fewer such opponents relative to their match count. This adjustment keeps the same favorite and draw probability. Gaps in the file can make experienced players look new.

A [quick return after a loss](../research/league_blend/tour_losses.md) can change the favorite. In neutral matches between returning players, Blend lowers a player's win probability if they lost in the last four days and recorded no win or draw in the last seven. If both qualify, the effects cancel. Only results from earlier dates count. Missing scores can make a win disappear from this comparison. Most of the improvement in the historical replay came from the WTA.

For two returning players on neutral ground, Blend also checks [earlier matches after a break](../research/league_blend/tour_breaks.md). It looks back one year at matches where the player had no result in the preceding three days. It raises the chance of the player who more often faced an opponent active in those three days, allowing for short records. This adjustment keeps the favorite and draw probability fixed. Late or missing scores can distort this comparison.

Blend then checks whether [both players played recently](../research/league_blend/tour_activity.md). If both have a recorded result in the previous four calendar days, it raises the favorite’s chance. If neither does, it lowers that chance. If only one does, the forecast stays the same. The window crosses seasons and uses the date played. The adjustment preserves the favorite and draw probability. In the 2026 replay, Blend was too confident when both players had played recently.

Blend also uses [both players’ records](../research/league_blend/tour_balance.md) from the preceding 365 days. For each player, it divides wins minus losses by matches played plus four, which limits the effect of short records. A positive sum raises confidence in the favorite and a negative sum lowers it. This applies only to neutral matches between returning players. The favorite and draw chance stay the same.

[Tennis v46](../research/league_blend/tour_frequency.md) gives a small advantage to the player who more often returned after a break. It counts matches in the last 90 days where the player had no result in the preceding four days, including first appearances in the file. It divides that count by matches played in the window plus two. This adjustment applies only to neutral matches between returning players and preserves the favorite and draw chance. Missing results can look like breaks.

[Tennis v47](../research/league_blend/tour_runs.md) compares how many matches each player had played since a break before each earlier win. A break means four calendar days without a recorded match. Beating someone who had played more matches earns extra credit. Beating someone who had played fewer earns less. Blend uses wins in the preceding year. This can change the favorite in neutral matches between returning players. It keeps the draw probability fixed. The count can cross tournament boundaries.

[Tennis v48](../research/league_blend/tour_follow.md) looks at the opponents each player faced in the last 90 days. For each opponent, it counts wins and losses after that meeting date and before today. If those opponents have generally won more than they lost, Blend increases confidence in the favorite. Losing records reduce confidence. The adjustment applies only to neutral matches between returning players and keeps every favorite and draw probability unchanged.

[Tennis v51](../research/league_blend/tour_exits.md) compares the same match counts as v47 before losses over the last 365 days. A loss to an opponent who had played more matches since a break counts less against the player. The reverse applies when the opponent had played fewer. This adjustment has less influence when both players have long records. It applies only to neutral matches between returning players and preserves the favorite and draw chance.

For US college football, choose **College football** when the file covers the whole competition. This [setting](../research/league_blend/football.md) revisits earlier opponents as their results come in and uses home and road appearances. When both teams have played this season, Blend gives a smaller chance to the team that hosted more [visitors with short records](../research/league_blend/coverage.md), relative to its own game count. The adjustment shrinks as those visitors catch up. Missing games can bias the comparison. Use `neutral=1` for neutral sites and a consistent `season` label through postseason games.

In the first college season in the file, Blend [increases confidence](../research/league_blend/college_mix.md) in the team it favors. When earlier seasons are available, this adjustment fades and Quick gets more weight as both teams accumulate games. In the historical comparison, this improved probability scores but cost four correct picks with continuous history.

Once both college teams have played this season, Blend [reduces home advantage](../research/league_blend/college_home.md) if either team has played only at home. The reduction is larger if both qualify. A neutral game ends a team's run of home games. The adjustment skips neutral fixtures, leaves draw probabilities unchanged and can change the favorite. Missing road games can make it apply too often.

With **automatic draws**, [college football v54](../research/league_blend/college_gaps.md) also checks every earlier opponent this season, at any venue. A team gets less credit when its opponents have played fewer games than it has. Larger scoring gaps count more, whether the team won or lost. The effect shrinks as opponents catch up. This can change the favorite while keeping the draw chance fixed. It skips neutral fixtures and each team's first game of the season.

For the NFL, choose **American football**. While both teams have fewer than 20 previous games in the file, Blend gives [opponent-adjusted scoring margins](../research/league_blend/openings.md) extra weight. After both teams have played this season, [v33](../research/league_blend/nfl_experience.md) also checks confidence against the teams’ season point differentials and Quick. Quick gets more weight when both teams have longer records from previous seasons. This adjustment leaves the favorite and draw chance alone. It improved both probability scores overall in the 2015–25 NFL replay but worsened them in restarted games with fewer than 100 earlier results.

With **automatic draws**, [American football v52](../research/league_blend/football_weekday.md) gives a small boost to the team with more Monday wins in its last three games this season. Both teams must have played this season. The adjustment preserves the favorite and draw chance. It improved probability scores in the regular season overall and worsened them in the playoffs. The weekday comes from NFL schedules and may be less useful in other leagues.

**Soccer winners.** For teams that have both played before, Blend uses [the number of earlier team and league results](../research/league_blend/soccer_history.md) to adjust the home and away win probabilities. With little league history it gives Adaptive more weight for teams with short records and scoring margins more weight for teams with longer records. As the league history grows, Quick and Adaptive have more influence together. This adjustment leaves the draw probability unchanged and can change the favorite.

When both teams have played this season, [v41](../research/league_blend/soccer_roles.md) also checks whether either has played only at home or only away. For example, when the host has played only away and the visitor only at home, Blend reduces the host’s win odds. Teams with more past results receive smaller adjustments. A team’s contribution ends after playing both roles or playing on neutral ground. Neutral fixtures skip this adjustment. It can change the favorite and keeps the draw probability unchanged. Include a season column for leagues that span calendar years.

**Soccer draws.** For league matches that can end level, choose **Soccer** and **Automatic**. After the first draw, Blend accounts for [home advantage](../research/league_blend/draw_edge.md) at non-neutral venues and [how closely the teams are matched](../research/league_blend/balance.md). In an earlier [comparison across 22 divisions](../research/league_blend/settings.md) with season restarts, Soccer lowered half Brier and log loss in every division compared with Other. It added 74 correct picks over 40,963 matches. With continuous history the gains were smaller and varied by division. Promotion had no effect on the single-season forecasts in this replay.

When both teams have played before, Soccer also checks [the win probabilities before the history adjustment](../research/league_blend/draw_odds.md) after accounting for earlier scoring margins. In a home fixture this can shift the chance of a draw by up to 2.5 percentage points. The adjustment leaves the favorite unchanged. It skips neutral games, games before the first recorded draw and draws already assigned at least one third probability.

For those same fixtures, [v40](../research/league_blend/soccer_pace.md) also compares the total goals in each team’s earlier matches with the league average. Higher scoring tends to lower the draw estimate. Blend counts the previous season at half weight. The adjustment keeps the same favorite. In the historical replay it improved draw estimates overall but raised errors with fewer than 20 earlier results.

[Soccer v44](../research/league_blend/soccer_spread.md) also uses the size of earlier wins and losses. If the favorite’s matches have had wider margins than its opponent’s, the draw estimate falls. If the opponent’s margins have been wider, it rises. The change is at most 2.5 percentage points and keeps the same favorite. The calculation uses the current season and half weight for the previous one. It skips neutral fixtures, first appearances, games through the first draw and draw probabilities of one third or more.

Once the league has recorded a draw, Blend uses the sport’s usual draw rate to steady the estimate in short histories. This adjustment fades as results accumulate. It leaves the relative chances of the two teams winning unchanged. See the [22-division comparison](../research/league_blend/draws.md).

**Baseball records.** Blend uses [season wins and losses](../research/league_blend/baseball_records.md) alongside run margins. It also [accounts for opponent strength](../research/league_blend/baseball_schedule.md) when assessing that record. The previous season counts one third as much as the current one. Include a season column to mark the boundary. Both adjustments preserve the draw probability and the set of favorites.

With **Automatic**, [baseball v56](../research/league_blend/baseball_confidence.md) also compares the runs each team allowed five, ten and fifteen games ago with the league average this season. It uses a score only if the dates fit the expected interval. Doubleheaders count toward the game numbers, but Blend skips both scores for that team. This adjusts confidence without changing the favorite or draw probability. It skips neutral fixtures and season debuts.

**Australian football.** With **Automatic**, Blend uses a 1% starting draw rate and [the estimated winner odds](../research/league_blend/afl_draw_odds.md) to calculate the chance of a tie once both teams have played. It then checks [each team's fixtures over the past month](../research/league_blend/afl_month.md). If both teams played in the last 11 days this season, it gives a small advantage to the team with fewer recent games. This can change the favorite. The draw probability stays fixed. Missing results can make a team look better rested.

With **Automatic**, [Australian football v55](../research/league_blend/afl_balance.md) then checks how often each team has played at home and away this season. It gives shorter records less weight. A combined surplus of home games increases confidence in the favorite. A surplus of away games reduces it. This step preserves the favorite and draw chance. It skips neutral games and requires an earlier non-neutral game for each team this season.

Choose **Draws allowed** to use the earlier draw calculation or **No draws** if the recorded scores always identify a winner. Both settings skip the monthly adjustment.

**Basketball records.** Once both teams have played, Blend uses [wins and losses in the last 60 games](../research/league_blend/records.md) alongside scoring margins. The record can carry across seasons.

**Basketball season records.** Include the season column. Once both teams have played this season, Blend makes a [separate adjustment](../research/league_blend/basketball_standings.md) for each team with more than 30 games. It raises the chances of teams near a 50% win rate and lowers them near 30%. The effect grows up to 70 games. It can change the favorite while leaving the draw chance unchanged. The recent NBA replay showed better probability estimates and fewer correct winner picks.

**Basketball form.** Blend tracks [how far teams beat or miss expectations](../research/league_blend/surprises.md) within the current season. A narrow win can count against a strong favorite. Beyond half the league’s typical margin, a larger win adds no more credit. This adjustment improved both probability scores in the recent NBA replay but reduced correct picks. Include a season column to reset form between seasons.

**Earlier basketball matchups.** Blend adds up the [gaps between the two teams’ pregame win probabilities](../research/league_blend/basketball_gaps.md) for each team this season. Once both have a forecast on record, the smaller total gets a slight advantage. For example, a 70% to 30% forecast adds 0.40 to each team’s total, whoever wins. Missing games can make one team’s total artificially low.

**Basketball home advantage.** On non-neutral fixtures, Blend uses [both teams’ scoring margins](../research/league_blend/basketball_agreement.md) over their last 20 games this season. If both teams have been winning by large margins, the host can get a small boost. If both have been losing heavily, the visitor can get the boost. Blend skips it when Quick and Adaptive both favor that side or either team has yet to play this season. This can change the favorite while keeping the draw probability fixed.

**Basketball workload.** If both teams played in the previous seven days of the current season, Blend gives a small advantage to the team with fewer [closely contested games](../research/league_blend/workload.md). It counts narrow margins more heavily than wide ones. Final scores give no direct measure of fatigue or player minutes. Include the full schedule so missing games do not distort the counts.

**Ice hockey draws.** Choose **No draws** when your scores always include an overtime or shootout winner. Choose **Draws allowed** when you know a tie is possible. With **Automatic**, after more than 60 results without a tie, Blend [reduces the draw estimate](../research/league_blend/hockey_split.md) for two returning teams and splits the difference equally between them. This preserves the favorite. The estimate stays positive, and the adjustment ends after the first recorded tie. Once a tie is recorded, Blend uses [the win odds after accounting for rest](../research/league_blend/hockey_odds.md) to refine the draw estimate for returning teams. This has more influence early in the league history. An incomplete file can make a tie look less likely than it is.

With **Automatic** after a tie, [v42](../research/league_blend/hockey_pace.md) also uses the goals scored by both sides in earlier games. A low-scoring matchup tends to raise the draw estimate. This adjustment moves the draw probability by at most 2.5 percentage points and preserves the favorite and the relative chances of either team winning.

**Ice hockey losses.** Once both teams have played this season, Blend lowers the win chance of the team with the higher [rate of heavy losses](../research/league_blend/hockey_losses.md). A defeat counts if the margin exceeds 1.5 times the league’s earlier root mean square margin. Each team's game count includes ten extra games without a heavy loss to limit the effect of short records. This can change the favorite. With automatic draws, the scoring adjustment uses the revised win odds.

**Ice hockey confidence.** With **Automatic**, [v53](../research/league_blend/hockey_confidence.md) gives a small boost to the side whose games have fewer goals this season. It counts both teams’ goals and adds five games at the league average to each record. This applies before and after the first tie. It leaves the favorite and draw chance unchanged. Both teams need an earlier game with scores this season. Neutral fixtures are unchanged.

**Basketball and ice hockey on consecutive days.** Open the [basketball example](../examples/basketball-rest.csv), select **Blend** and choose **Basketball**. Ashwick and Laurel played the previous day against different opponents. Their next opponents last played two days earlier. Blend lowers the win chances of Ashwick and Laurel. Eastfen and Cinder both played the previous day, so their fixture gets no consecutive-day adjustment.

The **Back-to-back** label identifies the side whose chance was lowered. The opponent must have a result 2–9 days earlier, and both results must come from the current season in the selected league. Keep the schedule complete and include a season column for leagues that span New Year. Missing games can distort the comparison. **Compare forecasts** shows the half Brier score with and without the consecutive-day adjustment on affected games only. Both forecasts keep the same basketball records, form, earlier matchup gaps, home advantage adjustment and weekly workload. In ice hockey, both forecasts keep the same adjustment for heavy losses. The [NBA replay](../research/league_blend/README.md#basketball-on-consecutive-days) found mixed results across seasons. The [hockey replay](../research/league_blend/schedule.md) found lower probability error with a smaller adjustment. You can still score older saved rounds. Score each model version separately.

<details>
<summary>Draw rules, supported sports and terminal commands</summary>

| Draw rule | Command | What it does |
|---|---|---|
| Automatic | `--draws auto` | Uses a starting draw rate for the sport and learns from previous games. Basketball and tennis start at zero. |
| Draws allowed | `--draws allowed` | Gives draws a chance before the first one, even in sports that usually resolve a tie. |
| No draws | `--draws never` | Gives draws zero probability and rejects any tied result in the selected competition. |

For **Other**, once both teams have played, Blend uses [earlier predictions and results](../research/league_blend/shifts.md) to adjust the relative chances of the two teams winning. It gives Adaptive more weight when the league’s earlier forecasts were good at separating favorites from underdogs. This applies under all three draw rules and leaves the draw estimate unchanged.

For **Other** with **Automatic** draws, Blend uses [earlier winning margins](../research/league_blend/spacing.md) as well as the number of ties. When every win has nearly the same margin, the file may record only winners. Until a draw occurs, Blend reduces the chance of a tie but keeps it above zero. After the first draw, Blend [estimates how often a game could finish level](../research/league_blend/width.md) using the smallest winning margin and the spread of earlier margins. If a team repeatedly wins or loses by unexpected margins, Blend may lower the chance of a draw.

[Other v45](../research/league_blend/other_pace.md) also uses team scoring totals and margins when draws are common and the smallest winning margin is large relative to typical margins. High combined scores and wider margins for the favorite lower the draw estimate. It needs earlier scores and at least one previous match for each team. The adjustment moves the draw chance by at most 2.5 percentage points and keeps the same favorite. Choose **Draws allowed** to use the standard starting draw rate without these automatic adjustments.

[Other v49](../research/league_blend/other_schedule.md) adjusts the two win chances after calculating the draw chance. It uses previous scoring margins, the strength of earlier opponents and repeated unexpected results. Both teams must have played before. A shorter break reduces the adjustment. With less than a week since either team played, the adjustment keeps the same team ahead. It skips neutral fixtures and applies only to **Other** with **Automatic** draws.

[Other v50](../research/league_blend/other_history.md) then updates the draw chance using those win odds and the average combined score in the league. When total scores are low, a clear favorite makes a draw less likely. Once the league has more than 200 results, repeated surprises have less influence on this update. It needs earlier scores, at least one prior draw and a previous game for each team. This step can move the draw chance by up to 2.5 percentage points. It keeps the same favorite and the same odds between the teams.

Choose the rule for the recorded scores. For example, hockey scores at the end of regulation may be tied. Blend defaults to **Automatic**.

Use a file with one competition in the terminal. Choose `soccer`, `handball`, `basketball`, `baseball`, `ice-hockey`, `american-football`, `college-football`, `australian-football`, `tennis` or `other` for `--blend`.

```sh
statseye adaptive games.csv
statseye adaptive examples/adaptive.csv --promotion
statseye adaptive examples/adaptive.csv --blend soccer --draws auto --promotion
statseye adaptive examples/adaptive.csv --blend soccer --draws allowed --promotion
```

</details>

## Track forecasts

Open a match CSV and choose **Track rounds** to compare Quick, Adaptive, Blend and Debut on the same fixtures. You can also save and score under **Adaptive league → Blend**. For a one-model download, follow [Score saved forecasts](#score-saved-forecasts).

Previous rounds still score using their saved probabilities. Load one model version at a time so that a comparison uses consistent methods. New rounds record the following versions.

| Sport and settings | Saved model version |
| --- | --- |
| American football, automatic draws | `league-debut-american-football-v52` |
| American football, draws allowed or disabled | `league-debut-american-football-v33` |
| Australian football, automatic draws | `league-debut-australian-football-v55` |
| Baseball, automatic draws | `league-debut-baseball-v56` |
| Baseball, allowed or disabled draws | `league-debut-baseball-v36` |
| Basketball | `league-debut-basketball-v35` |
| College football, automatic draws | `league-debut-college-football-v54` |
| College football, draws allowed or disabled | `league-debut-college-football-v32` |
| Ice hockey, automatic draws | `league-debut-ice-hockey-v53` |
| Ice hockey, draws allowed or disabled | `league-debut-ice-hockey-v37` |
| Soccer, automatic or allowed draws, promotion off | `league-debut-soccer-v44` |
| Soccer, automatic or allowed draws, promotion on | `league-debut-promoted-soccer-v44` |
| Soccer, draws disabled, promotion off | `league-debut-soccer-v41` |
| Soccer, draws disabled, promotion on | `league-debut-promoted-soccer-v41` |
| Tennis | `league-debut-tennis-v51` |
| Other, automatic draws | `league-debut-other-v50` |
| Other, draws allowed or disabled | `league-debut-other-v11` |
| Australian football, draws allowed or disabled | `league-debut-v4` |
| Handball, all draw settings | `league-debut-v4` |

### Practice with three matches

1. Start `statseye gui` and select **Try a practice round**. StatsEye uses [30 fictional results](../examples/adaptive.csv) with soccer, automatic draws and promotion enabled.
2. Compare the four estimates for Ashwick against Laurel. Choose **Save practice JSON** to keep a copy. You can score the example without saving a file.
3. Choose **Reveal practice results**. The app checks those same predictions against [three fictional scores](../examples/adaptive-results.csv).

Expect **3 scored, 0 unplayed and 0 unmatched**. Debut changes only the Ashwick–Laurel forecast. StatsEye scores the saved probabilities directly, so a results-only file is enough. Download the score and game tables to review individual decisions.

```sh
statseye save-round examples/adaptive.csv --sport soccer --promotion --practice --output practice.json
statseye score-rounds examples/adaptive-results.csv practice.json
```

### Before kickoff

Open the league CSV and select **Track rounds**. Under **Prepare a new round**, choose the sport, competition if needed, draw rule and promotion setting. Select **Calculate forecasts**. Review the cutoff and fixture date, leave practice off and choose **Save round JSON**. Keep the original file in a folder for this league and these settings.

Save fixtures dated **after today in UTC** using final results through today at the latest. Update the history before saving each new date. If you save several dates together, all fixtures use the same completed history.

```sh
statseye save-round games.csv --sport soccer --output round-01.json
statseye score-rounds results.csv round-01.json
```

The terminal expects all blank dates to follow the last result and saves them together by default. Use `--date YYYY-MM-DD` to select one later date even if an earlier fixture is still blank, `--competition "League"` for mixed files and a new output filename each time. To compare several rounds together, use `statseye score-rounds results.csv round-01.json round-02.json --json`.

### When results come in

1. Open the updated CSV and select **Track rounds**. Click **Choose saved rounds** or **Choose folder** where available. A folder selection reads only JSON files at its top level. Select files individually if the folder also contains unrelated JSON.
2. Review unresolved games before comparing scores. Selecting the same file twice leaves the averages unchanged.
3. To forecast again, use a CSV containing the full history plus the new blank fixtures. Choose **Use these settings for the next round** if available. Confirm the settings and calculate again. Save to a new file.

| Status | Meaning |
|---|---|
| Scored | The result matches by competition, calendar date, home and away in order. Keep season and venue consistent when supplied. |
| Unplayed | The fixture matches, but both scores are blank. |
| Unmatched | No matching fixture. Check names and dates. For a rescheduled match, keep the original forecast unmatched. |
| Repeated | Rounds overlap. Only the earliest saved forecast counts. |

Only scored games affect averages. Lower half Brier and log loss are better. Tied favorites share credit for correct picks.

<details>
<summary>Timing, matching and file limits</summary>

Dates follow the calendar day written in the CSV. For timestamps with explicit UTC offsets, StatsEye also rejects kickoffs at or before saving and results with future starts. Dates and local times without offsets cannot establish an exact kickoff. Always save before play and enter final results only. A digest detects accidental edits. It cannot authenticate the issuer or verify the computer clock.

Keep practice and prospective rounds separate. Use matching sport, competition, promotion and draw settings across rounds and the same outcome rule in the results CSV. Saved rounds identify matches by calendar date and ordered opponents within a competition. A doubleheader can be used as training history, but its two results cannot be scored as separate forecasts in this format. Keep combined browser uploads under 16 MiB including the request.

</details>

<details>
<summary>Debut, first saved date and comparison groups</summary>

[Debut](../research/entrants/README.md) is experimental. It adjusts Blend only if one side has no earlier appearances and the other has at least five. Earlier newcomers and the experienced opponent's recent results inform the adjustment. For soccer with promotion enabled, the [revised starting estimate](../research/entrants/promotion.md) gives a newcomer near the start of a season five wins and seven losses before counting how earlier newcomers performed. Blend's draw chance stays the same. A renamed team may look new. Games with identical probabilities provide no evidence about the adjustment.

If you save several dates together, one newcomer may qualify repeatedly. **First saved date** counts only qualifying games on the newcomer’s earliest fixture date across the selected rounds. Earlier unplayed fixtures still count when finding that date. Groups without scored games are omitted.

The four main experience groups use appearances at forecast time. The groups for fewer than 100 league results and for changed probabilities overlap them. Half Brier is half the sum of squared errors for home, draw and away. Log loss uses the natural logarithm with a minimum probability of one in a billion. [Read the forward evaluation plan](../research/rounds/README.md).

</details>

## Score saved forecasts

1. In the installed app, open **Games to come** or **Unscored matches**. Expand **Save forecasts for later scoring** and select **Save forecasts JSON**. The browser downloads `forecasts.json` with the match names, competition, date, last result date used, full probabilities, scoring rule, StatsEye version and save time in UTC. Skipped fixtures are excluded.
2. When the results arrive, save the updated CSV with the same names, dates, competitions and home and away order. Keep the same scoring rule and use unambiguous dates such as `2025-05-10`. Older exports omit the rule, so check whether higher or lower scores win before grading them.
3. From the directory containing both files, run the following command.

```sh
statseye score-saved forecasts.json results.csv
```

For one model from **Adaptive league**, use the same command with `adaptive-blend.json`, `adaptive-league.json` or `adaptive-promotion.json`.

The command reads the saved probabilities directly. It reports each completed match's half Brier score and the mean across those matches. Unplayed and unmatched matches are counted separately. Each combination of calendar date, competition, home and away must identify one game, even if the CSV includes times. For repeated pairings on the same date, use separate files for each round.

The save time comes from your computer. It records when you downloaded the file and cannot prove that the forecasts were made before play. Keep the original download if your data or model might change. StatsEye saves nothing automatically.

## Check forecasts

Leave the results in the file. Choose **Check forecasts** and press **Run check** to replay completed matches or events. The page shows how many results it used for training only and how many dates it checked. StatsEye forecasts a whole day before seeing any result from that day, even if the dates include times. A match replay needs 20 completed games including one win. A race replay needs ten completed events. Both need at least one scored result on a later date. The installed app offers two methods for matches.

- **Quick replay** uses scores and updates ratings after each day. It refits the settings when the history grows by at least 25% since the last scheduled fit. This is the default and the method shown in the recorded demo.
- **Refit each date** uses the same model as **Games to come**. For each date it blanks the scores, removes that day's match statistics and fits again from earlier results. It can learn from earlier odds and statistics and use pre-match information such as starting line-ups and known rankings. Include only details you actually knew before play. If you choose a competition, the forecast can learn from earlier results in other competitions too. Elo, the earlier result rates and the training count refer to the selected competition. This method can take considerably longer. You can stop it and run the quick replay instead. Its downloads start with `refit-`.

Both methods reconstruct forecasts from the current file. For example, in **Futsal** both give Eastfen a 53.4% chance against Briar on 10 May, the same as leaving both matches on that date blank. They can differ where the file tells more than scores, or from 60 results on. To check the probabilities you saved at the time, use [score-saved](#score-saved-forecasts).

<details>
<summary>Training requirements, new draws and non-finishers</summary>

In quick replay, if the first draw in a match or the first non-finish in a field comes after training, StatsEye refits before forecasting the next date. For example, if all ten training races had complete finishes and a runner drops out of Race 11, the next day’s forecast includes the risk of dropping out. The usual fit after 13 races still goes ahead. A first non-finish in a head-to-head match counts as a loss for that side.

**Two sides.** Pick a competition if there are several. The [match replay](../src/statseye/gui/history.py) needs at least 20 results in that competition, including one win, and another scored match on a later date. If any completed games name a competition, the check leaves out unlabelled results.

The quick replay uses scores, side names, dates, season labels and neutral-ground flags. For doubles, write both sides as pairs such as `Ann Lee / Bo Diaz`. With enough repeated pairings in earlier matches, StatsEye can rate each player and use those ratings when partners change. A draw gets zero probability until a fit includes one.

**Events and races.** The [replay](../src/statseye/gui/race_history.py) needs at least 10 completed events and another on a later date, each with at least two entrants and one finisher. It converts scores and times to places within each field. It uses entrant names, event names, dates, seasons and places to check each entrant's chance of winning. Joint winners share one win equally.

Event checks and quick match replays leave out odds, line-ups and extra statistics. All checks cover individual events only. They say nothing about the chances of winning a title.

</details>

**Lower is better** for the half Brier score. It measures errors across all outcomes. All three methods answer the same questions, with each event counting equally. Compare them on the same events. Shared wins can lower every method’s error. For example, a forecast of 50% for each of two entrants scores 0.25 if one wins outright and zero if they share first place.

Compare **StatsEye** with **Elo ratings**, which give competitors more credit for beating stronger opponents. The third score for matches uses **Earlier result rates**, based on how often each outcome happened before that day. For events with many entrants, **Equal chances** gives each starter the same chance of winning, such as 10% in a field of ten.

<details>
<summary>How the fixed Elo settings work</summary>

Each name starts at zero and carries its rating across seasons. All forecasts and rating changes on a date use the ratings at the start of that day. The formulas stay fixed throughout the replay.

**Matches.** Each pair in doubles has its own rating. The first side's odds start at `10^(rating difference / 400)`. On home ground multiply by `(home wins + 1) / (away wins + 1)` from earlier matches with a home side. Set aside the earlier share of draws, then split the remaining chance according to those odds. A win earns 1, a draw ½ and a loss 0. The expected score is the win chance plus half the draw chance. Add `20 × (actual − expected)` to the first side's rating and subtract it from the other's.

**Events and races.** Each starter's win chance is `exp(rating)` divided by the sum of those values for the field. Compare every starter with each rival using the same formula for just those two. Finishing ahead earns 1, tying ½ and finishing behind 0. Non-finishers tie behind all finishers. Add the average difference between actual and expected scores against those rivals to the starter's rating.

</details>

<details>
<summary>Compare dates and see how much a busy day matters</summary>

**Compare earlier and later dates** splits the checked dates in half. Each date stays together and the later half gets any extra date. Learning continues across the split. A single date gives little evidence and has no split. Even a lead in both halves gives no guarantee about future results.

**Does the lead depend on one date?** compares two ways to average the same forecasts. The main score gives each game or event equal weight. The score per date first averages the errors on each date, then averages those daily scores. Dates with no checked events are excluded. If each date has the same number of events, the two scores agree.

For example, in **Futsal**, 10 of 24 checked games took place on 5 April. That Saturday accounts for 41.7% of the games and 12.5% of the dates. Elo had the lowest error per game and StatsEye per date. Choose **Review 10 games from 5 Apr 2025** to see those forecasts. The example uses 1–0, 0–1 and 0–0 to record who won or drew.

**Download daily CSV** gives each date’s count, shares of all events and dates as fractions, and each method’s mean half Brier score. **Download comparison CSV** includes the scores per date, the fewest and most events on a date and the first busiest date for the whole check and each period.

The last table shows the difference in half Brier scores between StatsEye and each alternative, with equal weight per event. Negative means StatsEye had less error. Positive means the other method had less error. The table shows the lowest and highest differences when StatsEye leaves out one date at a time. Select a date in this table to review all the forecasts left out. This clears the other filters and keeps your review order. The remaining forecasts stay fixed, including those that learned from the omitted results. This measures how much each date contributes to the comparison.

For example, in **Golf**, Elo has less error across the eight checked rounds. Leaving out the round on 5 July gives StatsEye less error. **Download comparison CSV** includes both differences and the dates responsible for the extremes overall and within each period. With only one date, the range and date cells are blank.

</details>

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

<details>
<summary>Event CSV columns and how to reproduce the score</summary>

**Download event CSV** saves every matching replay in the selected order. It includes all outcomes of a match or all starters in a field, even when you search for just one name.

- `prior` counts completed matches or events on earlier dates. `date` is the day used for learning. `when` keeps the imported match date and any start time. For fields, `event` includes the date and any start time.
- `earlier_appearances` counts earlier matches for the named side or starts for the named entrant. It is blank for a draw. To reproduce the mixed group, select **Some names** before downloading, then add `forecast` and `credit` separately for rows with zero earlier appearances. Divide each total by the number of distinct replays in the download.
- `forecast`, `elo` and `baseline` are probabilities from 0 to 1. A `top_pick` of 1 marks each most likely outcome. The actual result earns 1 in `credit`, split equally among joint winners.
- `pick_weight` is zero for other outcomes, 1 for the only top pick or ½ for each of two tied picks. Multiply it by `credit` to get `pick_credit`. Add these values across the replay to get the top pick’s earned credit. A correctly picked draw earns 1 if the draw alone was most likely.
- To check the score for one replay, square each difference between probability and credit, add the squares and divide by two. The CSV repeats the three scores (`brier`, `elo_error`, `baseline_error`) on each row of the replay. To reproduce the overall scores, clear the search, select **All forecasts** and **No filter** where available and average **one score per replay** for each method. Counting each row would give larger fields more weight.

</details>

### Did the top picks come through?

**Most likely outcome** counts one pick per match or event. In a match that can be a win for either side or a draw. In an event it is the starter with the highest chance of winning. Compare the average chance with the actual rate. If the top picks averaged 70% and came through 62% of the time, the actual rate was 8 percentage points lower. Check the individual ranges too. Errors in opposite directions can cancel in the overall average.

<details>
<summary>Tied favorites, forecast ranges and sensitivity to dates</summary>

Equally likely picks share the credit. For instance, if two runners each had the highest forecast and one won outright, that race earns half a correct pick. If that runner shared first with a third runner, the race earns a quarter. StatsEye averages the chances and the credit across outcomes within `1e-12` of the highest probability. Changing the order of the names cannot break a tie.

When the history has both **One top pick** and **Tied top picks**, compare the two groups separately. If four debutants have equal chances, each gets 25%. Their combined pick always earns 25% credit, whoever wins. A small gap for these rounds tells you little about forecasts that favour one entrant. The comparison CSV includes each group’s count, average chance and actual rate. An empty group has a count of zero and blank rates.

Try **Golf** and open **Review individual forecasts**. Choose **Tied top picks** and look up Round 12. Eden and Flo were equally likely favourites, and Eden and Gus shared first place. Eden’s half of the pick times half of the win gives 25% credit for the round.

**Earlier and later top picks** show whether the gap changed over time. The two columns use the same dates as the error comparison. A positive gap means the picks earned more credit than forecast. A negative gap means they earned less. For example, a forecast of 60% and actual credit of 55% gives a gap of −5 percentage points. **Download comparison CSV** includes the top-pick probabilities, actual rates, gaps as fractions and numbers of tied picks for the entire check and both periods.

**How much did one date matter?** StatsEye leaves out each checked date in turn and shows the smallest and largest remaining gaps. The forecasts stay fixed. A busy date can move the average more than a quiet one. If the range crosses zero, omitting a single date can reverse the direction of the gap. This measures sensitivity to the results in the file and gives no confidence interval for future results. The comparison and range need at least two checked dates.

**Outcome** also lets you check either side or a draw separately. For neutral matches, **First side wins** and **Second side wins** follow the order in the file. For events and races, **All starters** counts every start, so big fields contribute more rows. The ranges below 20% separate favourites from outsiders even when the most likely winner has only a 5% chance. A single range containing every entrant would always show one expected win and one actual win per event.

**Read the ranges** from the lower end, including a chance exactly on that boundary. For top picks, 60% falls in the 60–70% group. The last group includes 100%. Check how many matches or entries went into each group. A few results can shift a small group sharply. The three overall half Brier scores stay the same whichever outcome you choose. **Download CSV** saves the selected table with the actual rate and the gap (actual minus forecast) as fractions, so `0.03` means 3 percentage points.

</details>

## The file

On the start page, expand **CSV format and examples** for [match](#scoring-a-match) and [field](#scoring-a-field) columns and example downloads. In the offline demo, choose **Use your own CSV** for installation instructions. Only the local app can open your files.

<details>
<summary>Check column names, date formats and missing rows</summary>

- **Column names and delimiters** · The browser can read comma, semicolon and tab separators. Confirm suggested column matches against the sample values. If two columns have the same name, use their positions.
- **Combined scores** · A cell such as `2-1` gives the home score first.
- **Dates** · Use `YYYY-MM-DD` for clarity. The browser asks about ambiguous dates like `03/04/2026` unless other rows settle the order. It accepts month names and reports how it interpreted two-digit years.
- **Damaged rows** · The browser identifies and skips matches with missing names or unreadable dates. For ranked fields, one missing starter can change every place. Missing names or dates, conflicting entries, invalid results and inconsistent row lengths stop the import. The browser reports and skips exact duplicates. The terminal requires one row per starter.
- **Unused columns** · Review the list before fitting. For example, `home_lineup` does not replace `home_players`. The `home_league` and `away_league` columns apply when you select one of several competitions. Name the competition when using them with `statseye sport`.
- **Warnings** · Check unusual scores, inconsistent names and any columns that reveal the result. StatsEye leaves your file unchanged. StatsEye reports when it trims surrounding spaces from team names, competition, season or game IDs. Internal spacing and capitalization can still create two teams. Review the original spellings before fitting.

</details>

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
