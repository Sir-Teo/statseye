<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="In this example, Cindervale win 73 of 100 possible outcomes and Fennick win 27.">
</picture>

# StatsEye

Forecast a match, a season or a race from a CSV. Save predictions before play, then compare them with the results. StatsEye runs locally on your CPU and keeps your data on your computer.

[Forecast explorer](https://teozeng.dev/statseye/) · [Quickstart](#start-with-any-sport) · [Track rounds](#save-and-score-a-round) · [Commands](#what-do-you-want-to-do) · [Accuracy](#how-good-it-is) · [NBA](#start-with-the-nba) · [All guides](docs/README.md)

## Start with any sport

[Download the stable release](https://github.com/Sir-Teo/statseye/releases/latest) for the offline demo and installation instructions. To try the **0.3.0 release candidate** with round tracking and early comparisons, use Python 3.11 or newer in a virtual environment. From the repository root, run

```sh
python -m pip install ".[fit]"
statseye gui
```

Choose **A league** and pick two teams. Each dot represents one of 100 equally likely outcomes. Use the arrow keys to explore winning margins. Open **Check forecasts** and select **Run check** to see how well past scores predicted later games.

<details>
<summary>See a match forecast</summary>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/gui-dark.png">
  <img src="docs/images/gui-light.png" width="880" alt="Amberley Vale win in 52 of 100 outcomes, draw in 21 and lose to Juniper Hill in 27.">
</picture>

</details>

### Try a team’s first match

Open [this three-row CSV](examples/first-match.csv) with `statseye gui examples/first-match.csv`. Under **Games to come**, choose Ashwick against Laurel.

```csv
date,home,away,home_score,away_score
2025-09-01,Ashwick,Firth,2,1
2025-09-03,Briar,Ashwick,1,1
2025-09-06,Ashwick,Laurel,,
```

Ashwick has played twice. Laurel has no results yet. The first estimate needs two completed matches including a win. With fewer than 20 results, treat it as a rough guide.

Keep team names consistent and leave **both** scores blank for fixtures. If the same opponents play twice on one day, [identify both matches](docs/gui.md#scoring-a-match). Zero counts as a score. For [races and rankings](docs/gui.md#scoring-a-field), use one row per starter and at least ten completed events.

### Save and score a round

In the installed app, choose **Try a practice round**. Compare the predictions for Ashwick against newcomers Laurel, then **Reveal practice results**. To use your own league, open its CSV and choose [**Track rounds**](docs/gui.md#track-forecasts).

Prefer the terminal? These commands use [30 results and three fixtures](examples/adaptive.csv) to save Quick, Adaptive, Blend and Debut predictions, then score them against [three fictional results](examples/adaptive-results.csv).

```sh
statseye save-round examples/adaptive.csv --sport soccer --promotion --practice --output practice.json
statseye score-rounds examples/adaptive-results.csv practice.json
```

Expect **3 scored, 0 unplayed and 0 unmatched**. Debut changes only Laurel’s match. Use a new filename each time.

For a real round, omit `--practice` and save before kickoff. Fixtures must be after today in UTC.

## What do you want to do?

| Task | Command |
|---|---|
| [Forecast blank fixtures](docs/gui.md#which-results-count) | `statseye sport games.csv` |
| [Compare teams after the latest result](docs/gui.md#match-details) | `statseye sport games.csv Reds Blues` |
| [Try Blend with limited history](docs/gui.md#adaptive-league) | `statseye adaptive games.csv --blend soccer` |
| [Score a single saved forecast file](docs/gui.md#score-saved-forecasts) | `statseye score-saved forecasts.json results.csv` |
| [Simulate the rest of a season](docs/skill.md#any-league-from-a-file) | `statseye season games.csv 3-1-0` |
| [Rank a field of competitors](docs/race.md) | `statseye race results.csv` |

## How good it is

[Check your own forecasts](docs/gui.md#check-forecasts) against Elo and a simple baseline. Each replay uses only results from earlier dates. Lower half Brier scores mean better probability estimates.

For opening games, choose **Adaptive league → Compare forecasts → Earlier league results**. The 2–19 range begins after at least two completed games including a win.

When the sport is unknown, Blend uses [earlier results to weight Quick and Adaptive](research/league_blend/shifts.md). For **Other** with automatic draws, [v45](research/league_blend/other_pace.md) estimates draws using team scoring and [v49](research/league_blend/other_schedule.md) adjusts winner odds for opponent strength and recent surprises. [v50](research/league_blend/other_history.md) uses those odds and league scoring totals to refine the draw chance. With sport labels withheld, v50 lowered half Brier from 0.250494 to 0.250464 over 33,720 games with season restarts. With continuous history the gain was under 0.000001. Log loss also fell slightly and every favorite stayed the same. Use the named sport when available.

In the [American football replay](research/league_blend/openings.md), Blend gave opponent-adjusted scoring margins more weight in American football when both teams had fewer than 20 games. Both probability losses fell slightly with season restarts, with three fewer correct picks in 2,763 NFL games. Continuous predictions stayed the same. Baseball and hockey changes failed the comparison.

[Soccer v44](research/league_blend/soccer_spread.md) adjusts the draw estimate using the size of past winning and losing margins. Across 22 divisions it lowered half Brier, log loss and squared draw error with restarts and continuous history. Every favorite stayed the same. Half Brier improved in 13 of 20 transfer divisions under each history.

[Tennis v51](research/league_blend/tour_exits.md) adjusts confidence using how many matches each player and their opponent had played since a break before earlier losses. In the 2026 ATP and WTA replay, half Brier fell from 0.221429 to 0.221175 with a restart and from 0.215626 to 0.215576 with 2025 history. Log loss also fell and every favorite stayed the same. With 2025 history, the small pooled gains came from WTA. Both losses rose slightly on ATP and the pooled weekly intervals included zero.

[Tennis v47](research/league_blend/tour_runs.md) gives more credit for wins over players who had played more matches since their last break. Across ATP and WTA in 2026, it gained eight correct picks with a restart and 26 with 2025 history. Half Brier and log loss fell on both tours. With a restart, ATP lost two picks and WTA gained ten. These historical seasons have been used in earlier studies.

[Tennis v46](research/league_blend/tour_frequency.md) adjusts confidence using how often each player returned after a break in the previous 90 days. In the 2026 ATP and WTA replay, half Brier fell from 0.222392 to 0.222031 with a restart and from 0.216113 to 0.215826 with continuous history. Log loss fell on both tours and every favorite stayed the same. These seasons informed earlier trials.

[Tennis v43](research/league_blend/tour_balance.md) adjusts confidence using both players’ win and loss records over the previous year. In the pooled 2026 ATP and WTA replay, half Brier fell from 0.222410 to 0.222392 with season restarts and from 0.216148 to 0.216113 with continuous history. Log loss also fell and every favorite stayed the same. Both losses rose on WTA with a restart. The weekly intervals include zero.

[Ice hockey v53](research/league_blend/hockey_confidence.md) gives a small boost to the team whose games have fewer goals this season. With automatic draws, half Brier in the 1992–98 NHL fell from 0.289648 to 0.289540 with restarts and from 0.287795 to 0.287708 with continuous history. Log loss also fell and every favorite stayed the same. The pooled transfer results improved, although the 1970s scores worsened slightly with restarts.

[Ice hockey v42](research/league_blend/hockey_pace.md) uses earlier goal totals to adjust automatic draw probabilities after the first tie. Half Brier, log loss and squared draw error fell in the 1992–98 NHL and pooled transfer seasons under both histories. Every favorite stayed the same. The main sample still overpredicted draws with season restarts.

[Soccer v41](research/league_blend/soccer_roles.md) adjusts win odds while a team has played only at home or only away this season. Across 22 divisions it improved both probability scores and gained four correct picks with restarts and five with continuous history. The biggest gains came with 2–19 earlier results. The uncertainty intervals include zero.

The [soccer trial using each team’s previous venue](research/league_blend/soccer_venue.md) improved both probability scores with 2–19 earlier results. Across all 22 divisions it gained 12 correct picks with restarts and seven with continuous history. Both losses rose in the 20 transfer divisions with continuous history, so that rule was rejected.

[Soccer v40](research/league_blend/soccer_pace.md) compares goals in each team’s earlier matches with the league average. Across 22 divisions, it improved draw probabilities and both overall probability scores with season restarts and with continuous history. Every favorite stayed the same. Errors rose with 2–19 earlier results and fell with 20–99.

The [soccer trial using earlier goal totals](research/league_blend/soccer_totals.md) lowered half Brier in all 20 transfer divisions with season restarts and 15 with continuous history. It failed the continuous comparison in England and Germany combined.

The [tennis trial using recent upsets](research/league_blend/tour_upsets.md) lowered both probability losses in each 2025 development comparison but raised both on ATP and WTA in 2026. Most of the increase came from raising confidence in favorites.

The [tennis trial using weekend matches after a break](research/league_blend/tour_weekends.md) improved both probability scores on each tour with a season restart. With continuous history, higher losses on ATP outweighed the gains on WTA. Every favorite stayed the same.

The [baseball trial shifting weight from Quick toward season ratings](research/league_blend/baseball_quick.md) raised both probability losses in 2014–19 and 2023–25 under both histories. Losses rose most after swings in form. No picks changed.

The [trial for leagues with frequent draws](research/league_blend/draw_frequency.md) improved both probability scores with season restarts and across the 213-season archive. Both scores worsened slightly with continuous history across eight sports. Every pick stayed the same.

The [NFL trial using days between games](research/league_blend/nfl_breaks.md) raised half Brier in all three 2015–25 regular-season comparisons and left every pick unchanged. Both losses fell in a separate playoff check, where 39 of 42 changed forecasts came from the divisional round.

The [college football trial using both teams’ scoring margins](research/league_blend/college_margins.md) raised half Brier and lost four correct picks in each 2024–26 replay. Log loss fell slightly with season restarts and rose with continuous history.

The [Australian football trial using recent favorites](research/league_blend/afl_favorites.md) raised both probability losses in 2018–24. It lost four correct picks with restarts and three with continuous history. A smaller positive weight would still raise log loss with restarts.

[Tennis v39](research/league_blend/tour_activity.md) uses both players’ results over the previous four days. In the pooled 2026 ATP and WTA replay, half Brier fell from 0.222504 to 0.222410 with restarts and from 0.216292 to 0.216148 with continuous history. Log loss also fell and every favorite stayed the same. Lower confidence when neither player had played recently outweighed higher error when both had played. The weekly intervals include zero.

[Tennis v38](research/league_blend/tour_breaks.md) adjusts confidence using matches where a player returned from a break against a recently active opponent. Across the 2026 ATP and WTA tours, half Brier fell from 0.223135 to 0.222504 with restarts and from 0.216424 to 0.216292 with continuous history. Log loss also fell and every favorite stayed the same. With a three-day reporting delay, both scores worsened slightly under continuous history.

[Ice hockey v37](research/league_blend/hockey_losses.md) accounts for heavy defeats this season. Both probability losses fell in the 1992–98 NHL and the pooled transfer seasons with both histories. Across those games, Blend gained one correct pick with season restarts and nine with continuous history. In 2010–15 it lost three picks with each history, and both losses rose in the 1917–49 stress test.

[Baseball v56](research/league_blend/baseball_confidence.md) adjusts confidence using runs allowed five, ten and fifteen games ago. With automatic draws, both half Brier and log loss fell in 2014–19, 2023–25 and after swings in form under both histories. Every favorite stayed the same. These seasons informed the choice of adjustment, and all six paired intervals for each loss include zero.

[Baseball v36](research/league_blend/baseball_schedule.md) adjusts season records for opponent strength. Both half Brier and log loss fell slightly in 2014–19 and 2023–25 with either history. Every favorite stayed the same. In games after large swings in form, both losses rose in 2014–19 and fell in 2023–25.

[Basketball v35](research/league_blend/basketball_agreement.md) adjusts home advantage using both teams’ recent margins. It skips the boost when Quick and Adaptive already favor the side it would help. Half Brier and log loss fell in all six required comparisons. Across the NBA and WNBA evaluation games, Blend gained 27 correct picks with season restarts and two with continuous history. In the 2023–26 NBA it lost three picks under each history.

[Basketball v34](research/league_blend/basketball_standings.md) uses each team’s win rate after 30 games this season. Half Brier and log loss fell in the recent NBA, the older NBA and the WNBA with either history. Across the evaluation games, Blend gained one correct pick with season restarts and four with continuous history. The gains came from the older NBA games. In the 2023–26 NBA it lost six and nine correct picks respectively.

[American football v52](research/league_blend/football_weekday.md) adjusts confidence using Monday wins in each team’s last three games this season. With automatic draws, it lowered both probability losses in the 2015–25 NFL regular seasons across all three histories. Every favorite stayed the same. The gains were small, all six season-based intervals included zero and both losses rose in the playoffs.

[American football v33](research/league_blend/nfl_experience.md) adjusts confidence using this season’s scoring margins and Quick. In the 2015–25 NFL replay, both probability losses fell overall with restarts, two-season blocks and continuous history. Both losses rose in restarted games with fewer than 100 earlier league results. Every favorite stayed the same.

With automatic draws, [college football v54](research/league_blend/college_gaps.md) gives less credit to teams that played opponents with shorter records, especially in lopsided games. In 2024 through partial 2026, it gained six correct picks with restarts and four with continuous history. Half Brier fell from 0.181738 to 0.181249 with restarts and from 0.163304 to 0.163197 with continuous history. Log loss fell in all three seasons. With continuous history, the half Brier gain came from 2024 alone.

[College football v32](research/league_blend/college_home.md) reduces home advantage when either team has played only at home so far this season. Half Brier and log loss fell across the 2024–26 replay with either history, although both rose in 2025. Blend gained four correct picks in 2,840 games with continuous history and lost three in 2,823 games with season restarts. The 2026 season is partial.

[Tennis v31](research/league_blend/tour_losses.md) adjusts the odds when a player returns within four days of a loss without a win or draw in the past week. Across the 2026 ATP and WTA matches, Blend gained three correct picks in 5,510 matches with season restarts and two in 5,515 with continuous history. Both probability losses fell in each pooled comparison. With continuous history both rose slightly on the ATP tour.

[Basketball v30](research/league_blend/basketball_gaps.md) gives a small advantage to the team with the lower total gap between earlier win probabilities this season. Across the NBA and WNBA evaluation games, it gained 34 correct picks in 21,377 games with season restarts and 30 in 21,471 with continuous history. Both probability losses fell under each history in the recent NBA, the transfer sample and the wider basketball archive. With continuous history, both losses rose in the oldest NBA and ABA games.

[Australian football v55](research/league_blend/afl_balance.md) adjusts confidence using earlier home and away game counts. With automatic draws in the 2018–24 AFL, half Brier fell from 0.216384 to 0.216365 with season restarts and from 0.211274 to 0.211271 with continuous history. Log loss also fell slightly. Every favorite stayed the same. Both gains depended on 2024 and the paired intervals include zero.

[Australian football v29](research/league_blend/afl_month.md) accounts for the past month of fixtures with automatic draws. In the 2018–24 AFL replay, it gained seven correct picks over 1,345 games with season restarts and four over 1,359 games with continuous history. Half Brier and log loss fell in both comparisons. Most of the pick gain came from 2023.

[Tennis v28](research/league_blend/tour_field.md) adjusts confidence based on how often players faced opponents making a first recorded appearance. Across the 2026 ATP and WTA replay, half Brier fell from 0.223350 to 0.223271 with restarts and from 0.216628 to 0.216602 with continuous history. Log loss also fell in both comparisons. The gains were small and uncertain. Every favorite stayed the same.

[Ice hockey v27](research/league_blend/hockey_odds.md) uses the final winner odds to refine automatic draw probabilities after the first tie. In 6,982 NHL games with season restarts, half Brier fell from 0.289760 to 0.289692. The continuous gain was smaller and uncertain. Every favorite stayed the same. In the 2010–15 seasons without ties, no forecasts changed.

[Australian football v26](research/league_blend/afl_draw_odds.md) uses the final winner odds to refine automatic draw probabilities. In 1,345 AFL games with season restarts, log loss fell from 0.657018 to 0.654031. The continuous half Brier gain was very small and Adaptive still led in that sample. Every favorite stayed the same.

[Baseball v25](research/league_blend/baseball_records.md) uses wins and losses alongside run margins, giving the previous season one-third weight. Half Brier and log loss fell in both MLB periods with either history. Every favorite stayed the same. After a large swing in form, both losses fell in 2023–25 but rose in 2014–19.

[Ice hockey v24](research/league_blend/hockey_split.md) reduces the estimated chance of a draw after more than 60 results without one under **Automatic**. In the 2010–15 NHL replay, log loss fell from 0.693659 to 0.686255 with restarts and from 0.677733 to 0.677355 with continuous history. Half Brier fell slightly and every favorite stayed the same. The adjustment left the 1992–98 benchmark unchanged.

[Soccer v23](research/league_blend/soccer_history.md) adjusts the chance of each team winning as team and league records grow. Across 22 divisions, both probability losses fell. Blend gained 12 correct picks in 40,963 games with season restarts and 21 in 41,529 games with continuous history. The English and German top divisions together lost two picks with restarts. These historical samples overlap.

[Soccer v22](research/league_blend/draw_odds.md) uses the final win probabilities to refine the chance of a draw. Across 22 divisions, all three probability losses fell in both pooled histories and every top pick stayed the same. Error rose in Germany’s top division and for fixtures with 2–19 earlier league results after a restart.

[Tennis v21](research/league_blend/tour_records.md) adjusts confidence when the shorter record is one to four matches. Across the 2026 ATP and WTA replay, half Brier fell from 0.223470 to 0.223350 with season restarts and from 0.216663 to 0.216628 with continuous history. Pooled log loss also fell. Both losses rose slightly on the WTA with continuous history. Every top pick stayed the same.

In the [earlier tennis confidence replay](research/league_blend/confidence.md), Blend adjusted confidence in tennis favorites using both players’ match counts. Across the two tours, probability error fell with either history and every pick stayed the same. ATP accounted for most of the gain. WTA error rose slightly with continuous history.

In the [earlier basketball replay](research/league_blend/records.md), Blend used recent basketball wins and losses alongside scoring margins. Both probability scores improved in the NBA and WNBA. In the NBA seasons ending in 2023–26, the change added four correct picks with season restarts and lost one with continuous history. The other seven sports were unchanged.

In an [earlier tennis replay](research/league_blend/opponents.md), Blend used a year of earlier opponents for tennis. Both probability losses fell on each tour. With season restarts it picked 10 more winners in 5,510 tennis matches. With continuous history it picked four fewer in 5,515 matches. The other seven sports were unchanged.

In the [eight-sport comparison against Quick and Adaptive](research/league_blend/error_parts.md), Blend v19 had lower half Brier and log loss than both controls in all eight sports with season restarts. With continuous history, Quick scored better on both losses in American football and soccer, and Adaptive did so in Australian football.

[Basketball v19](research/league_blend/surprises.md) tracks how far teams beat or miss expectations during the season. Both probability losses fell in all four required comparisons. In the NBA seasons ending in 2023–26, Blend made six fewer correct picks with restarts and seven fewer with continuous history. Across the older NBA and WNBA games, it lost eight picks with restarts and gained 19 with continuous history.

[College football v18](research/league_blend/college_mix.md) increases confidence in first-season favorites and gives Quick more weight as team histories grow. Half Brier and log loss fell in all three evaluation seasons. With restarts, half Brier fell from 0.183289 to 0.182414 and every pick stayed the same. With continuous history, half Brier fell from 0.164107 to 0.163678. Blend made four fewer correct picks than [v17](research/league_blend/coverage.md) and seven more than Quick across 2,840 games.

[Basketball v16](research/league_blend/workload.md) gives a small advantage to the team with fewer close games in the previous week. In the NBA seasons ending in 2023–26, half Brier and log loss fell every season under both histories. With continuous history it gained seven correct picks in 4,920 games. With restarts it broke even in 4,912 games. The pooled older NBA and WNBA sample also improved on both probability scores.

[Soccer v15](research/league_blend/draw_edge.md) accounts for home advantage when estimating draws after the first tie. With season restarts and 2–99 earlier results, half Brier fell from 0.316011 to 0.315898 over 11,328 games. No top picks changed. The smallest continuous group, with 2–19 earlier results, had higher error.

[Soccer v14](research/league_blend/balance.md) adjusts draw chances based on how closely matched the teams are. Half Brier, log loss and draw error fell in all four pooled comparisons. With continuous history, it gained three correct picks in the 20 transfer divisions. With season restarts it broke even on picks and the probability gains varied by division.

In an earlier [soccer replay across 22 divisions](research/league_blend/draws.md), Blend’s revised draw probabilities reduced half Brier in 20 divisions with season restarts and 21 with continuous histories. In the two main leagues the gain with continuous history was very small.

In an [earlier eight-sport replay](research/league_blend/schedule.md), Blend reduced half Brier and log loss in baseball, ice hockey and tennis. The other five sports were unchanged. With season restarts it picked 12 more winners in 33,720 games. With continuous history it picked three fewer in 34,043 games. These overlapping historical checks leave the effect on future picks uncertain.

In the [433-season comparison](research/league_blend/archive.md), current Blend had lower half Brier than Quick and the [0.2.0 release](research/league_blend/release.md) in all three history ranges. All models started each season from scratch. Compared with v55, both losses fell with 100 or more earlier results, rose slightly with 20–99 and stayed the same with 2–19. Only baseball changed. The number of correct picks stayed the same. The archive includes development and evaluation games.

| Earlier league results | Games | Quick | Adaptive | Blend 0.2.0 | Current Blend |
|---|---:|---:|---:|---:|---:|
| 2–19 | 7,284 | 0.288232 | 0.284721 | 0.280419 | **0.279228** |
| 20–99 | 34,053 | 0.276085 | 0.275998 | 0.274266 | **0.272813** |
| 100 or more | 202,693 | 0.251499 | 0.252732 | 0.251520 | **0.250513** |

When **both teams had fewer than five appearances**, Blend averaged 0.2777078 against Quick’s 0.2842688 across 17,381 games. These teams can be established competitors at the start of a season.

After [a large swing in recent form](research/league_blend/archive.md), Blend had lower probability error than Quick and made 12 more correct picks in 53,342 games. The difference in pick accuracy remains uncertain. Compared with v55, both probability losses fell in the 16,908 baseball games in this group. These games overlap the table. A run of wins or losses can reflect the opponents as well as a change in strength.

**Debut is experimental.** In [217 first appearances](research/entrants/promotion.md), the revised soccer promotion adjustment helped Debut pick one more winner than its predecessor. Debut had lower probability error than Blend but picked three fewer winners. The difference in error was too uncertain to recommend switching.

[How Blend works](research/league_blend/README.md) · [First appearances](research/entrants/README.md) · [Testing before play](research/rounds/README.md)

<details>
<summary>Comparison with closing prices</summary>

StatsEye has yet to demonstrate a reliable advantage over closing market prices or a profit after costs. The [market studies](research/climb/README.md) measured how much of the log-loss gap between an equal-strength prediction and the last market price before play the model closed.

Using prior results, one study put the NBA 72% and 84% of the way, college football 77%, men's tennis 58%, and women's tennis 50% and 61%. Another comparison put the NHL 81%, the NFL 68% and baseball 53%.

</details>

## Start with the NBA

<details>
<summary>Import a season and verify the archive</summary>

In a POSIX shell, run

```sh
python -m pip install ".[nba,fit]"
mkdir -p .data
statseye --db .data/nba.sqlite nba-import 2026 --download
statseye --db .data/nba.sqlite verify
```

Seasons use the year they end. Importing 2026 downloads the 2025–26 archive. Some historical availability times are estimates. Review the [timing assumptions](docs/engine.md#nba-archive-v1) before interpreting a replay.

[Game and player forecasts](docs/forecast.md) · [Live collection](docs/live.md) · [Season replay](docs/engine.md)

</details>

## Ask any model one question

Run `python examples/engine_tour.py` to try the [Python interface](docs/unified.md) with fictional soccer teams.

## Develop

<details>
<summary>Set up the development environment and run checks</summary>

```sh
uv sync --locked --extra nba --extra fit --extra live
uv run --locked pytest -q
uv run --locked ruff check src tests tools research
```

Some tests require external archives. For browser checks, install Playwright and set `STATSEYE_BROWSER` to your Chrome or Chromium executable. See the [CI workflow](.github/workflows/checks.yml) for exact commands.

</details>

[Project site](docs/site.md) · [Examples](examples) · [All guides](docs/README.md) · [Research](research/README.md)

## Data notice

<details>
<summary>Sources and license terms</summary>

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.

</details>
