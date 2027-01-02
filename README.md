<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="In this example, Cindervale win 73 of 100 possible outcomes and Fennick win 27.">
</picture>

# StatsEye

Forecast a match, a season or a race from a CSV. Save predictions before play, then compare them with the results. StatsEye runs locally on your CPU and keeps your data on your computer.

[Forecast explorer](https://teozeng.dev/statseye/) · [Quickstart](#start-with-any-sport) · [Track rounds](#save-and-score-a-round) · [Commands](#what-do-you-want-to-do) · [Accuracy](#how-good-it-is) · [NBA](#start-with-the-nba) · [All guides](docs/README.md)

## Start with any sport

The [browser app](docs/site.md#add-the-app) needs no installation and no file. Pick one of 14 competitions, from the Premier League to the NFL and national teams, or type in your own scores. Call the coming games yourself and see who knows better, you or StatsEye. Its [track record](docs/site.md#the-track-record) holds only forecasts that were public before the game.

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
| [Try Blend with limited history (experimental)](docs/gui.md#adaptive-league) | `statseye adaptive games.csv --blend soccer` |
| [Score a single saved forecast file](docs/gui.md#score-saved-forecasts) | `statseye score-saved forecasts.json results.csv` |
| [Simulate the rest of a season](docs/skill.md#any-league-from-a-file) | `statseye season games.csv 3-1-0` |
| [Rank a field of competitors](docs/race.md) | `statseye race results.csv` |

## How good it is

[Check your own forecasts](docs/gui.md#check-forecasts) against Elo and a simple baseline. Each replay uses only results from earlier dates. Lower half Brier scores mean better probability estimates.

For opening games, choose **Adaptive league → Compare forecasts → Earlier league results**. The 2–19 range begins after at least two completed games including a win.

**Start with `statseye sport`, called Quick in the app.** It is the default forecast and works for any sport. Adaptive, Blend and Debut are experimental. They can give different probabilities for the same match, most of all early in a season.

Half Brier across 433 league-seasons, each started from scratch. Lower is better.

| Earlier league results | Games | Quick | Adaptive | Blend 0.2.0 | Current Blend |
|---|---:|---:|---:|---:|---:|
| 2–19 | 7,284 | 0.288232 | 0.284721 | 0.280419 | **0.279228** |
| 20–99 | 34,053 | 0.276085 | 0.275998 | 0.274266 | **0.272813** |
| 100 or more | 202,693 | 0.251499 | 0.252732 | 0.251520 | **0.250513** |

**Limits.** Blend was developed on these same games, so expect less from it in future. Its edge over Quick is clear with fewer than 20 results and very small after 100. In the first [217 appearances of new teams](research/entrants/promotion.md), Debut picked three fewer winners than Blend. No model here has beaten closing prices. Blend is now [frozen](research/freeze/README.md) while v7, v56 and Quick are compared on NFL, NHL and German soccer games saved before play. Quick stays the default unless Blend beats it there.

**Small leagues.** With fewer than 100 results, `statseye sport` and the app now settle Quick's chances with [Starter](research/small/README.md). In 100 league-seasons that no model here had seen, half Brier fell from 0.2953 to 0.2901 and log loss from 1.10 to 0.97. Four in five of them were soccer. The Quick column above is without it.

[How Blend works](research/league_blend/README.md) · [Blend changelog](research/league_blend/changelog.md) · [First appearances](research/entrants/README.md) · [Testing before play](research/rounds/README.md)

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
uv run --locked python -m tools.check
```

This runs the linter, the page scripts and every test on your computer, split across your CPU cores. Add `--quick` for the smaller set that pull requests run. Some tests require external archives. To include the browser tests, set `STATSEYE_BROWSER` to your Chrome or Chromium executable and start it with `uv run --locked --with playwright==1.62.0 python -m tools.check`.

`src/statseye` is the installed package. `src/statseye_lab` holds models from past studies that nothing in it uses. They need a checkout.

</details>

[Project site](docs/site.md) · [Examples](examples) · [All guides](docs/README.md) · [Research](research/README.md)

## License

The code is under the [MIT License](LICENSE). Data from other sources keeps its own terms, listed below.

## Data notice

<details>
<summary>Sources and license terms</summary>

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.

</details>
