# The project site

A page that says what StatsEye does and how good it is, with a [recording of `statseye gui`](gui.md#without-a-program) as a demo. It needs no server of its own and is made to stand on GitHub Pages.

The demo includes [Check forecasts](gui.md#check-forecasts) for all ten invented files. Compare win chances in **A league**, switch to draws in **Half a season**, or try **Singles** for 112 tennis matches on neutral ground. **Speed climbing** uses 57 head-to-head races to predict three more. A fall counts as a loss. **Races** uses the riders' finishing places. **Archery** ranks eight archers by their scores in 30 rounds of 72 arrows each. Open **Events** to forecast the next round. Try **Swimming** and switch between backstroke and freestyle. Each stroke uses its own results, even when the swimmers and dates are identical.

In **Futsal**, five clubs play a ten-game tournament. Under **Check forecasts**, open **Does the lead depend on one date?** Elo has the lowest error per game. StatsEye has the lowest error per date. Choose **Review 10 games from 5 Apr 2025** to inspect each forecast. The file records wins, draws and losses only.

In **Golf**, four players compete over nine holes. The lowest stroke count wins. Open **Check forecasts** to see how the two rounds with tied favourites compare with the six rounds with one favourite. Under **Does the lead depend on one date?**, see how the comparison with Elo changes when you leave out 5 July.

In **Cross-country**, select **Check forecasts** and open **New and returning names**. The four races with a new runner give those runners 37.5% of the wins. Choose **Review mixed forecasts** to find the shared win in Week 13 and the outright win in Week 15. Switch to **Events** to see how many earlier starts each runner has before Week 19.

[Pages](../site/index.html) · [Builder](../tools/build_site.py) · [Images](../tools/make_images.py) · [Workflow](../.github/workflows/pages.yml) · [Tests](../tests/test_site.py)

## Look at it on your computer

```sh
python -m tools.build_site --into /tmp/pages/statseye
python -m http.server 8000 --bind 127.0.0.1 --directory /tmp/pages
```

Then open `http://127.0.0.1:8000/statseye/`. It has to be built first, as `site/` alone has neither the demo nor the answers that the first page draws. Build from a checkout with `.[fit]` installed. The folder has to be new or empty.

The [browser test](../tests/test_site.py) opens the built files offline, tries all three scores by keyboard, opens [Check forecasts](gui.md#check-forecasts) and checks its CSV. To run it with an installed Chrome or Chromium, set `STATSEYE_BROWSER` to the executable name or path. For example, on Linux with Chromium installed, run

```sh
STATSEYE_BROWSER=chromium uv run --locked --with playwright==1.62.0 pytest -q tests/test_site.py
```

## Change a result

Open `index.html#what-if` on the built site. In the invented league from **Half a season**, Juniper Hill and Amberley Vale drew 0–0. Choose a goal for either side to see how often Juniper Hill would finish first.

[The builder's replay](../tools/season_story.py) plays out 10,000 seasons per scenario with the same random seed and the same 40 fixtures. Each win earns three points and a draw earns one. It first updates the standings, including goal difference, while keeping the original model. Then it fits the model again with the changed result, including the estimates of uncertainty. The second change is measured from the first step, so the two changes add up to the full difference in simulated titles.

The results are precomputed. Visitors can switch scores offline. The full [season explorer](own.md) can replay other games with a file of your own.

**The builder looks over what it built** and ends with an error where:

- a link leads nowhere, or a page would load anything from another address
- the demo lacks a file or an answer
- it finds source code, a local path, an e-mail address, the name in the address of the repository or in the settings of git, or the names of well-known NBA teams and players

It finds what it was told to look for. Look at the pages yourself before you put them up.

## Put it up

**The site is public, also where the repository is private.** Everybody with the address can read it. So nothing puts it up by itself: a push does not, and the workflow runs only when it is started by hand.

1. The workflow has to be on the default branch.
2. In the repository, open Settings, then Pages. Under "Build and deployment", choose **GitHub Actions** as the source. In a private repository this needs a paid GitHub plan.
3. Open Actions, choose "Project site" and press "Run workflow".
4. When it is done, the address stands beside the step "deploy". It has the name of the account in it.

Do step 3 again after a change that should be seen. To take the site down, open Settings, then Pages, and choose "Unpublish site" in the menu beside the address.

While the repository is public, the workflow gives the builder `--source`, and the page links to it and shows how to clone it. In a private one, or built by hand without `--source`, the page says that a copy of the source is needed. That link is the only address elsewhere that the builder lets through.

## What is in it

| | |
|---|---|
| `site/index.html`, `site.css`, `site.js` | the first page, written by hand and kept short |
| `site/evidence.html` | how good it is, in full, also what went badly |
| `site/404.html` | shown at any address that does not exist. Its links are the only ones that name `/statseye/`, so change them if the repository is renamed |
| `site/preview.png`, `icon.svg` | the picture for shared links, and the icon |
| `site/pictures/` | the season application with an invented league |
| `demo/` | written by the builder, from [`tools/record_demo.py`](../tools/record_demo.py) |
| `invented.js` | the demo's answers and the [three versions of the draw](#change-a-result) |

Colours and the drawing of dots are the files of the program itself, taken from the demo's folder. Every entrant, team and league in the demo is invented. The counts on `evidence.html` are written by hand from [the study](../research/climb/README.md), [the count of 93 seasons](../research/owned/README.md), [races](race.md), [reliability](trust.md), [the count of season ranges](../research/doubted/README.md) and [the player lines](../research/engine.md). When one of those changes, change the page too. The first page repeats some of them. The tests hold the main ones against these files, and the first page against the other.

A shared link shows the picture only where its whole address is known. The workflow gives it with `--address`.

## How the images were made

The banner of the README and the picture for shared links are drawn from the same game that the site opens with:

```sh
python -m tools.make_images                         # docs/images/banner-light.svg and banner-dark.svg
python -m tools.make_images --preview preview.svg   # opened in Chromium at 1200 by 630, kept as PNG
```

The screenshots were taken with Chromium through Playwright, at two pixels to a point, in the light and the dark theme, and brought down to 96 colours:

- `docs/images/gui-*.png`: `statseye gui`, the sample "Half a season", "Two sides", 1060 points wide, the upper 930
- `site/pictures/chance-*.png`: `python -m statseye.engine.season app`, Explore, "What made a chance", 1120 points wide, and 400 for narrow screens

They do not change by themselves. Take them again when the pages look different.
