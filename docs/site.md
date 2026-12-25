# The project site

A page that says what StatsEye does and how good it is, with a [recording of `statseye gui`](gui.md#without-a-program) as a demo. It needs no server of its own and is made to stand on GitHub Pages.

[Pages](../site/index.html) · [Builder](../tools/build_site.py) · [Images](../tools/make_images.py) · [Workflow](../.github/workflows/pages.yml) · [Tests](../tests/test_site.py)

## Look at it on your computer

```sh
python -m tools.build_site --into /tmp/pages/statseye
python -m http.server 8000 --bind 127.0.0.1 --directory /tmp/pages
```

Then open `http://127.0.0.1:8000/statseye/`. It has to be built first, as `site/` alone has neither the demo nor the answers that the first page draws. Building takes some fifteen seconds, from a checkout with `.[fit]` installed. The folder has to be new or empty.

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
| `site/index.html`, `site.css`, `site.js` | the first page, written by hand |
| `site/404.html` | shown at any address that does not exist. Its links are the only ones that name `/statseye/`, so change them if the repository is renamed |
| `site/preview.png`, `icon.svg` | the picture for shared links, and the icon |
| `site/pictures/` | the season application with an invented league |
| `demo/` | written by the builder, from [`tools/record_demo.py`](../tools/record_demo.py) |
| `invented.js` | written by the builder: the answers that the first page draws, taken from the demo |

Colours and the drawing of dots are the files of the program itself, taken from the demo's folder. Every team, rider and league is invented. The counts under "How good it is" are written by hand from [the study](../research/climb/README.md), [races](race.md), [reliability](trust.md), [the count of season ranges](../research/doubted/README.md) and [the player lines](../research/engine.md). When one of those changes, change the page too. The tests hold the main ones against these files.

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
- `site/pictures/possession-*.png`: the same application, Replay, the game Brinmouth at Dunmere, possession 70. Its table is wider than a phone, so on narrow screens the page has the numbers of it in a table written by hand

They do not change by themselves. Take them again when the pages look different.
