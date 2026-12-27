# The project site

The **Forecast explorer** runs offline with fictional results. Choose **Match** to swap home and away, **Round** to [check a saved forecast](#check-a-round), **What if?** to [change a score](#change-a-result), **Season** to compare finishing positions or **Race** to compare win and top-three chances.

**Evidence** reports historical accuracy. A score of 84% in the market comparison means the model closed 84% of the log-loss gap between equal strength and closing prices. It says nothing about the percentage of winners picked.

**Open demo** offers [ten recorded examples](gui.md#without-a-program). Try **Cross-country** → **Check forecasts** → [New and returning names](gui.md#new-and-returning-names) to review first-time runners. To open your own CSV, [run StatsEye locally](gui.md#first-forecast).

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

1. Put the [Project site workflow](../.github/workflows/pages.yml) on the default branch.
2. In **Settings → Pages → Build and deployment**, choose **GitHub Actions**. Private repositories require a paid plan.
3. In **Actions → Project site**, choose **Run workflow**. Open the URL in the **deploy** job.

Repeat step 3 for each update. To take the site down, select **Unpublish site** beside the URL in **Settings → Pages**.

The workflow supplies `--address` for link previews. Only public repositories get `--source`, which links to the stable ZIP and puts developer commands under **Install from source**. Omit it for private builds. Update `STABLE` in the builder after publishing and verifying a new bundle.

## What is in it

| Files | Purpose |
|---|---|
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

The first command regenerates the README banners. Render `preview.svg` in Chromium at 1200 × 630 and save it as `site/preview.png`.

Refresh screenshots in light and dark themes with Playwright and Chromium at 2× resolution, then reduce to 96 colours.

- `docs/images/gui-*.png` shows **Half a season → Two sides** in `statseye gui`. Capture the top 1060 × 930 CSS pixels.
- `site/pictures/chance-*.png` shows **Explore → What made a chance** in `python -m statseye.engine.season app`. Capture widths of 1120 and 400 CSS pixels.
