<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="A hundred dots along the margin of an invented game. Cindervale, at home, win 73 of the 100 ways it may end, and Fennick 27.">
</picture>

# StatsEye

Forecast a match, a season or a race from a CSV of past results. Replay completed games to see how well the probabilities held up against Elo and a simple baseline.

StatsEye runs locally on your CPU. Your CSV stays on your computer. The ten built-in examples work without an account, a database or a data feed.

[Quickstart](#start-with-any-sport) · [Commands](#what-do-you-want-to-do) · [Accuracy](#how-good-it-is) · [NBA](#start-with-the-nba) · [Python](#ask-any-model-one-question) · [All guides](docs/README.md)

## Start with any sport

Use Python 3.11 or newer. From the repository root in a virtual environment, run

```sh
python -m pip install ".[fit]"
statseye gui
```

Select **A league**, then choose two teams. Each dot represents one of 100 equally likely outcomes. Point at the chart or use the arrow keys to see how often a team wins by a given margin.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/gui-dark.png">
  <img src="docs/images/gui-light.png" width="880" alt="Amberley Vale win in 52 of 100 outcomes, draw in 21 and lose to Juniper Hill in 27.">
</picture>

To test the predictions, open **Check forecasts** and select **Run check**. StatsEye predicts a whole day before seeing any scores from that day. Compare the half Brier scores. Lower scores mean better probability estimates.

### Try a team’s first match

The [short example](examples/first-match.csv) has two completed games and one fixture. Open it with `statseye gui examples/first-match.csv`, then select **Games to come**.

```csv
date,home,away,home_score,away_score
2025-09-01,Ashwick,Firth,2,1
2025-09-03,Briar,Ashwick,1,1
2025-09-06,Ashwick,Laurel,,
```

Ashwick has played twice. Laurel has never played in this file. Look for **2** and **0** under **earlier games**. StatsEye can make an estimate from two earlier results including one win. With fewer than 20 results, it uses starting settings. Treat the probabilities as rough estimates.

For your own match, enter both scores or leave **both** blank. Zero counts as a score. Keep team names consistent so a spelling change doesn't make a returning side look new. For a race, use one row per starter and at least ten completed events.

[Match columns and scoring rules](docs/gui.md#scoring-a-match) · [Race and ranking formats](docs/gui.md#scoring-a-field) · [Which results count](docs/gui.md#which-results-count)

## What do you want to do?

| Task | Run from the repository root | Guide |
|---|---|---|
| Forecast blank fixtures | `statseye sport games.csv` | [Matches](docs/skill.md) |
| Compare two teams after the last result | `statseye sport games.csv "Reds" "Blues"` | [Match details](docs/gui.md#match-details) |
| Estimate points and finishing places | `statseye season games.csv 3-1-0` | [League rules](docs/skill.md#any-league-from-a-file) |
| Rank a field of competitors | `statseye race results.csv` | [Races](docs/race.md) |
| Change a result and explore the standings | `python -m statseye.engine.season app --file games.csv --points 3-1-0` | [Your league](docs/own.md) |
| Record your own picks | `python -m statseye.engine.season predict` | [Predictions](docs/predict.md) |

Replace the filenames and team names with yours. Run `statseye sport`, `statseye season` or `statseye race` without a file to try invented data.

**Dates matter.** Blank fixtures use results from earlier calendar dates. A named matchup uses all completed games. The season simulation treats blanks as games still to play, including postponed fixtures.

## How good it is

Start with [Check forecasts](docs/gui.md#check-forecasts) on your own data. A match replay needs 20 completed games including a win, plus another scored game on a later date. For races, start with ten completed events and a later result.

- **New competitors** · Open **Cross-country** and compare [new and returning runners](docs/gui.md#new-and-returning-names).
- **Busy schedules** · In **Futsal**, one Saturday has ten games. Compare error per game with error per date.
- **Tied favorites** · In **Golf**, [review Round 12](docs/gui.md#review-individual-forecasts) to see how a shared win earns a quarter of a correct pick.

### What the historical studies found

StatsEye has yet to demonstrate a reliable advantage over closing market prices or a profit after costs.

| Question | Evidence |
|---|---|
| How does it compare with Elo? | The [scores-only study](research/climb/README.md) found lower error in seven of eight new groups. Results against FiveThirtyEight’s published NBA Elo were inconclusive. |
| Can it handle large fields? | [Race studies](docs/race.md#how-good-it-is) found gains over Elo in alpine skiing, stock car racing and horse racing. The French racing study needed rider and trainer names to show an advantage. |
| How reliable are season forecasts? | In [four NBA seasons](docs/trust.md), game forecasts held up better than playoff forecasts. The [85% ranges for final wins](research/doubted/README.md) covered the result 81% of the time. |

<details>
<summary>Comparison with closing prices</summary>

A closing price is the last market price before play. The studies measured how much of the log-loss gap between an equal-strength prediction and closing market probabilities the model closed. A value of 100% means it matched the market on that measure.

Using prior results, [one study](research/climb/README.md) put the NBA 72% and 84% of the way, college football 77%, men's tennis 58%, and women's tennis 50% and 61%. Another comparison put the NHL 81%, the NFL 68% and baseball 53%.

With sport-specific settings learned from historical closing prices, the model closed 94% of the gap for soccer, 93% for the NBA, 91% for the NFL and 78% for tennis across 15,556 held-out games.

[Market comparisons](research/climb/README.md) · [Player forecasts](research/engine.md#player-prop-market-comparison) · [Research decisions](research/decisions.md)

</details>

## Start with the NBA

The NBA tools use a separate archive. In a POSIX shell, install the extra dependencies and verify the import.

```sh
python -m pip install ".[nba,fit]"
mkdir -p .data
statseye --db .data/nba.sqlite nba-import 2026 --download
statseye --db .data/nba.sqlite verify
```

Seasons use the year they end. Importing 2026 downloads the 2025–26 archive. Some historical availability times are estimates. Review the [timing assumptions](docs/engine.md#nba-archive-v1) before interpreting a replay.

[Game and player forecasts](docs/forecast.md) · [Live collection](docs/live.md) · [Season replay](docs/engine.md)

## Ask any model one question

Run a soccer example with invented teams and no external data.

```sh
python examples/engine_tour.py
```

The [Python interface](docs/unified.md) supports match and event forecasts, scenarios, replay and scoring.

## Develop

```sh
uv sync --locked --extra nba --extra fit --extra live
uv run --locked pytest -q
uv run --locked ruff check src tests tools research
```

Some tests need archives kept outside this repository. For the offline browser checks, install Playwright and set `STATSEYE_BROWSER` to your Chrome or Chromium executable. See the [CI workflow](.github/workflows/checks.yml) for the exact commands.

[Project site](docs/site.md) · [Examples](examples) · [All guides](docs/README.md) · [Research](research/README.md)

## Data notice

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.
