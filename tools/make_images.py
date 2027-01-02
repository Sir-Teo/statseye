"""Draw the banner of the README and the picture that stands for the site where a link is shared.

    python -m tools.make_images                # docs/images/banner-light.svg and banner-dark.svg
    python -m tools.make_images --preview FILE # the site's picture as an SVG, to be made a PNG

Both are the hundred dots of the game that the site opens with, as the program tells it of its
invented league, placed as ``src/statseye/gui/page/spread.js`` places them. GitHub takes scripts and
fonts out of an SVG, so the words in it are few and large, in a font of the reader's own system.
``docs/site.md`` says how the PNG is made of the preview, and how the screenshots were taken.
"""

import argparse
import re
from collections import Counter
from html import escape
from math import floor
from pathlib import Path

from statseye.gui.desk import Opened
from statseye.gui.read import read
from statseye.gui.samples import csv_of
from tools.build_site import FIRST, ROOT
from tools.record_demo import _Done

FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Inter,Roboto,'Helvetica Neue',Arial,sans-serif"
PALETTE = ROOT / "site/site.css"


def colours(dark: bool) -> dict[str, str]:
    """The colours of the light or the dark set of ``site.css``."""
    sets = re.findall(r"color-scheme:(light|dark);(.*?)\}", PALETTE.read_text("utf-8"), re.S)
    wanted = dict(sets)["dark" if dark else "light"]
    return dict(re.findall(r"--([\w-]+):(#\w+)", wanted))


def game() -> dict:
    """The game that the site opens with."""
    file = Opened(read(csv_of("league").encode(), "league.csv"), "league", run=_Done)
    file.learn("who")
    return file.ask("game", {"home": FIRST[0], "away": FIRST[1], "neutral": ""})


def spread(answer: dict, left: float, ground: float, width: float, ink: dict[str, str]):
    """The dots of a game without level ends as SVG, and where the level line is."""
    ways = answer["dots"]
    size = (ways[-1] - ways[0]) / 31
    columns = [-1 - floor(x / size) if x > 0 else floor(-x / size) for x in ways]
    first, last = min(columns), max(columns)
    step = width / (last - first + 1)
    middle, put, out = left - first * step, Counter(), []
    for i, column in enumerate(columns):
        x, y = middle + (column + 0.5) * step, ground - (put[column] + 0.5) * step - step * 0.12
        put[column] += 1
        colour = ink["s1"] if column < 0 else ink["s2"]
        fill = colour if 10 <= i < 90 else "none"
        out.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{step * 0.41 - 1:.1f}" fill="{fill}" '
            f'stroke="{colour}" stroke-width="{step * 0.055:.1f}"/>'
        )
    return "\n".join(out), middle, max(put.values()) * step


def text(x: float, y: float, said: str, size: float, colour: str, more: str = "") -> str:
    where = f'x="{x:.0f}" y="{y:.0f}" font-size="{size}" fill="{colour}"'
    return f"<text {where} {more}>{escape(said)}</text>"


def sides(answer: dict, ink: dict, left: float, right: float, top: float, big: float) -> list[str]:
    """The chance and the name of each side, in the two upper corners."""
    out, strong = [], f'font-weight="700" letter-spacing="-{big * 0.04:.1f}"'
    small, r = round(big * 0.33), big * 0.095
    for x, chance, name, colour, end in (
        (left, answer["win"], answer["home"], ink["s1"], ""),
        (right, answer["lose"], answer["away"], ink["s2"], 'text-anchor="end"'),
    ):
        out.append(
            text(x, top + big * 0.74, f"{chance * 100:.0f}%", big, ink["ink"], f"{strong} {end}")
        )
        dot = x - r if end else x + r
        out.append(
            f'<circle cx="{dot:.0f}" cy="{top + big * 1.14:.0f}" r="{r:.1f}" fill="{colour}"/>'
        )
        out.append(
            text(
                x + (-3.3 if end else 3.3) * r,
                top + big * 1.25,
                f"{name} win",
                small,
                ink["ink"],
                end,
            )
        )
    return out


def drawing(width: int, height: int, title: str, inside: list[str], plane: str | None) -> str:
    back = f'<rect width="{width}" height="{height}" fill="{plane}"/>\n' if plane else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" font-family="{FONT}">\n<title>{escape(title)}</title>\n'
        + back
        + "\n".join(inside)
        + "\n</svg>\n"
    )


def title(answer: dict) -> str:
    return (
        f"In 100 possible outcomes, {answer['home']} win {answer['win'] * 100:.0f} "
        f"and {answer['away']} {answer['lose'] * 100:.0f}"
    )


def banner(answer: dict, dark: bool) -> str:
    ink, width, ground = colours(dark), 1280, 352
    dots, level, high = spread(answer, 40, ground, width - 80, ink)
    inside = [
        f'<path d="M0 {ground}H{width}" stroke="{ink["axis"]}" stroke-width="1.5"/>',
        f'<path d="M{level:.1f} {ground - high - 20:.0f}V{ground + 9}" stroke="{ink["ink"]}" '
        'stroke-width="1.5"/>',
        dots,
        *sides(answer, ink, 0, width, 16, 104),
        text(level, ground + 38, "level", 24, ink["ink"], 'text-anchor="middle"'),
        text(0, ground + 38, "Fictional match", 24, ink["ink-2"]),
        text(width, ground + 38, "100 possible outcomes", 24, ink["ink-2"], 'text-anchor="end"'),
    ]
    return drawing(width, ground + 52, title(answer), inside, None)


def preview(answer: dict) -> str:
    """The dark picture of a shared link. It names no game and no chance, as it stays the same while those change."""
    ink = colours(True) | dict(s1="#3d9bff", s2="#ff7a3d")  # The sides as in the hero of the site.
    width, ground = 1200, 590
    dots, _, _ = spread(answer, 90, ground, width - 180, ink)
    inside = [
        '<defs><pattern id="net" width="40" height="40" patternUnits="userSpaceOnUse">'
        f'<path d="M40 0H0V40" fill="none" stroke="{ink["grid"]}" stroke-width="1" opacity=".55"/></pattern>'
        '<linearGradient id="fade" x2="0" y2="1"><stop offset=".3" stop-color="#fff" stop-opacity=".1"/>'
        '<stop offset="1" stop-color="#fff"/></linearGradient>'
        f'<mask id="low"><rect y="250" width="{width}" height="380" fill="url(#fade)"/></mask></defs>',
        f'<rect width="{width}" height="630" fill="url(#net)"/>',
        f'<g mask="url(#low)">{dots}</g>',
        f'<g fill="{ink["accent"]}"><rect x="64" y="80" width="10" height="18" rx="3"/>'
        '<rect x="79" y="70" width="10" height="28" rx="3"/><rect x="94" y="58" width="10" height="40" rx="3"/></g>',
        text(118, 98, "StatsEye", 46, ink["ink"], 'font-weight="700" letter-spacing="-1.6"'),
        text(60, 236, "Who wins next?", 124, ink["ink"], 'font-weight="700" letter-spacing="-5"'),
        text(64, 300, "Forecasts for every game to come and every title race.", 36, ink["ink-2"]),
    ]  # fmt: skip
    return drawing(width, 630, "StatsEye: Who wins next?", inside, ink["plane"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--into", type=Path, default=ROOT / "docs/images", metavar="FOLDER")
    parser.add_argument("--preview", type=Path, metavar="FILE", help="write this SVG instead")
    asked, answer = parser.parse_args(argv), game()
    if asked.preview:
        asked.preview.write_text(preview(answer), "utf-8")
        return 0
    asked.into.mkdir(parents=True, exist_ok=True)
    for name, dark in (("light", False), ("dark", True)):
        (asked.into / f"banner-{name}.svg").write_text(banner(answer, dark), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
