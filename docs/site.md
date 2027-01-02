# The project site

The **Forecast explorer** runs offline with fictional results. Choose **Match** to swap home and away, **Round** to [check a saved forecast](#check-a-round), **What if?** to [change a score](#change-a-result), **Season** to compare finishing positions or **Race** to compare win and top-three chances.

**Evidence** reports historical accuracy. A score of 84% in the market comparison means the model closed 84% of the log-loss gap between equal strength and closing prices. It says nothing about the percentage of winners picked.

**Open demo** offers [ten recorded examples](gui.md#without-a-program). Try **Cross-country** → **Check forecasts** → [New and returning names](gui.md#new-and-returning-names) to review first-time runners. To open your own CSV, use [the app in the browser](#add-the-app) or [run StatsEye locally](gui.md#first-forecast).

## Look at it on your computer

From the repository root, use a Python 3.11+ virtual environment. The [builder](../tools/build_site.py) needs a new or empty folder.

```sh
python -m pip install ".[fit]"
preview=$(mktemp -d)
python -m tools.build_site --into "$preview/statseye"
python -m http.server 8000 --bind 127.0.0.1 --directory "$preview"
```

Open [the local preview](http://127.0.0.1:8000/statseye/). Serving `site/` directly skips the generated forecasts and demo. Stop the server with **Ctrl+C**.

Run the [site tests](../tests/test_site.py) with `uv` and an installed Chrome or Chromium. Set `STATSEYE_BROWSER` to its executable name or path for offline keyboard and mobile checks.

```sh
STATSEYE_BROWSER=chromium uv run --locked --with playwright==1.62.0 pytest -q tests/test_site.py
```

## Add the app

`--app` adds StatsEye itself as a page, and puts every forecast of every league on the first page, above the invented examples: all games to come, and the season or cup as it stands. They can be read by league or by day, of one sport or one team. A line for each of the first three shows how the title race went, every two weeks: the season is forecast again from only the results known on that day, as it is told today and not as it was told then. Each league names the coming game on which the first place hangs most, and the chance after each result: the season is played out 10,000 times for each. For the NFL the card tells who makes the play-offs, by the rules of the league for who is level (`tools/playoffs.py`), and who wins the Super Bowl. Once the regular season is over it goes on from the seeds: what is played counts as it went, and the rest of the bracket is played out. Who looks for a team has its place, its cups and its next games in one card, and can follow it: the card is then at the top at the next visit. The name is kept in that browser only. Above the forecasts stand the next games, and the last ones of the track record with their results, whether they were told well or not. Visitors pick a real league or type in their own scores, with no file and nothing to install. A CSV or cells from a spreadsheet work too.

```sh
python -m tools.leagues --into "$preview/leagues"
python -m tools.build_site --into "$preview/statseye" --app --leagues "$preview/leagues"
```

`--leagues` adds every league of [`tools/leagues.py`](../tools/leagues.py) that is up to date, with this season and up to two before it. Their forecasts are calculated during the build, so they open quickly. **They stay as old as the build.** Publish again for newer results. The page shows the date of the last result.

| Source | Licence | Leagues |
|---|---|---|
| [OpenLigaDB](https://www.openligadb.de) | ODbL 1.0 | Bundesliga, 2. Bundesliga, 3. Liga, Frauen-Bundesliga, three regional leagues, Premier League, Eredivisie, Champions League, Europa League, DFB-Pokal, DEL |
| [openfootball](https://github.com/openfootball/football.json) | CC0 | Earlier seasons of the Premier League and the Eredivisie. La Liga, Serie A, Ligue 1, Primeira Liga and the Championship once it has newer scores |
| [International results](https://github.com/martj42/international_results) | CC0 | National teams |
| [nflverse](https://github.com/nflverse/nflverse-data) | CC BY 4.0 | NFL |

A link to one game is the page of the app with the league, the day and the two sides after `#`, as in
`app/index.html#pl/2027-01-02/Arsenal/Fulham`. The games on the first page have such links. Once a game is over, its link opens the league.

OpenLigaDB is kept by volunteers, and a few of its scores are wrong. `python -m tools.compare` holds the leagues that
openfootball has too against it. Scores known to be wrong are put right in `tools/leagues.py`. The leagues that openfootball does not have have no such second look.

The Champions League and the Europa League are learned from together with the national leagues of their clubs, as [this test](../research/europe/README.md) supports. `tools/europe.py` says in which country each club plays. A new club stops the build until it is added there. The DFB-Pokal is learned from with the [first three divisions](../research/pokal/README.md) in the same way.

A league whose source has fallen behind is left out and comes back by itself. The NHL is left out because its terms are unclear, and the NBA because this season is [kept for a study](../research/decisions.md).

### The track record

Each publish first **locks** the chances of every game of the next 45 days that has not begun, in one new file in [`track/locks`](../track/locks), and pushes it to `main`. No lock is changed later. When a source has the result, [`track/results.json`](../track) gets it and [`tools/track.py`](../tools/track.py) scores the last lock before the start, beside how often the home side wins, draws and loses in that league. Every locked game that is played counts.

- **Seasons:** each lock also holds the points and the chance of first place told for every side. When a season is over, the first lock of each month is scored. The points are set beside those at the pace each side had then. The final tables are in `track/seasons.json`. Play-offs are no part of a table, and **Rest of the season** goes away once the source has any.
- **Not scored:** What if and Cup, as they have no real result.
- **Live** is scored where the source tells the score on the way, in soccer and ice hockey.
- **You against StatsEye** uses the same locks. Picks are kept in the visitor's browser. A link to them holds them after the `#`, which is not sent to a server.
- If a build fails after its lock was pushed, run it again. It makes another lock, and the last one before each game counts.

To build the page alone, run `python -m tools.build_app --into FOLDER`. Serve either over HTTP. A double click will not open it.

- **Where files go.** Python and NumPy run in the visitor's browser through [Pyodide](https://pyodide.org). No server receives the file. The page's security policy blocks requests to any other site, and the [tests](../tests/test_web.py) try to break it from the page and from its workers.
- **Typed scores.** They are kept in that browser only. Clearing its data removes them. **Save a copy** downloads them as a CSV.
- **The same numbers.** The page runs the same code as the installed app. The tests compare match, season, race and replay answers with the installed program.
- **Size and speed.** The first visit loads about 10 MB when the server compresses files. Long calculations took about twice as long as installed in one comparison.
- **Left out.** The season explorer needs the installed app. Very long files can run out of memory on a phone.

The [builder](../tools/build_app.py) downloads the pinned runtime once into `.data` and stops if a checksum differs. The app holds the package's source, so publish it only while the repository is public.

## Check a round

In **Round**, switch between **Before play**, **Date change** and **All on time**. The same four forecasts appear in every view. When a match moves, one game counts, one remains unmatched and one is unplayed. Change the model to compare errors. Three games are too few to evaluate a model.

The [recording](../tools/round_story.py) uses the [practice league](../examples/adaptive.csv), the installed app’s scorer and three versions of the [fictional results](../examples/adaptive-results.csv). No personal files or real forecasts appear on the site.

## Change a result

Open [What if?](http://127.0.0.1:8000/statseye/#what-if) and switch Juniper Hill’s 0–0 draw against Amberley Vale to a win or loss. The [replay](../tools/season_story.py) uses the same seed and 40 remaining fixtures for 10,000 simulated seasons per scenario.

- **Change from standings** counts the effect of points and goal difference with the original ratings.
- **Change from refitting** counts the additional effect of updating team strengths and uncertainty.

Add both changes to the original title count. To try other fixtures, use the [season explorer](own.md).

## Put it up

**Treat the site as public even if the repository is private.** The Pages URL can reveal the account name. A push never publishes the site.

Inspect the built files before publishing. The builder rejects broken links, unexpected external addresses, incomplete recordings and unsupported file types. It also checks for local paths, email addresses, Git identity details, source imports and selected NBA names. These checks can miss sensitive content.

Commit, push to `main` and run:

```sh
python -m tools.publish            # add --dry-run to build and check without the push
```

[It](../tools/publish.py) fetches today's scores, [locks the forecasts](#the-track-record), pushes them to `main`, builds and checks the site, and replaces the branch `gh-pages` by one commit that holds only the site. There is no schedule and no workflow. Run it again for each update.

Once, in **Settings → Pages → Build and deployment**, choose **Deploy from a branch**, then `gh-pages` and `/ (root)`. Private repositories require a paid plan. To take the site down, select **Unpublish site** there.

`--address` in the builder is for link previews. `--source` links to the stable ZIP and puts developer commands under **Install from source**. Omit it for private builds. Update `STABLE` in the builder after publishing and verifying a new bundle.

## What is in it

| Files | Purpose |
|---|---|
| [`web/`](../web) | How the page runs the program inside the browser |
| [index.html](../site/index.html), [site.css](../site/site.css), [site.js](../site/site.js) | Interactive forecasts and install instructions |
| [evidence.html](../site/evidence.html) | Historical results and limitations |
| [404.html](../site/404.html) | Update the `/statseye/` links if the repository moves |
| `demo/`, `invented.js` | Generated [demo recordings](../tools/record_demo.py), sample CSVs and explorer forecasts |

Keep the homepage and Evidence figures in sync with the [0.2.0 replay](../research/league_blend/release.md), [market comparisons](../research/climb/README.md), [93 seasons](../research/owned/README.md), [races](race.md), [reliability](trust.md), [season ranges](../research/doubted/README.md) and [player forecasts](../research/engine.md). Tests check key figures.

## How the images were made

```sh
python -m tools.make_images
python -m tools.make_images --preview preview.svg
```

The first command regenerates the README banners. Render `preview.svg` in Chromium at 1200 × 630 and save it as `site/preview.png`. It names no game and no chance, so it stays true while the forecasts change.

Refresh screenshots in light and dark themes with Playwright and Chromium at 2× resolution, then reduce to 96 colours.

- `docs/images/gui-*.png` shows **Half a season → Two sides** in `statseye gui`. Capture the top 1060 × 930 CSS pixels.
- `site/pictures/chance-*.png` shows **Explore → What made a chance** in `python -m statseye.engine.season app`. Capture widths of 1120 and 400 CSS pixels.
