"""Save four forecasts together or grade saved league rounds without refitting."""

import argparse
import sys
from pathlib import Path

from .core import canonical
from .gui.league import forecast
from .gui.read import LARGEST, MATCH_RULES, read
from .league_blend import DRAW_MODES, SPORTS
from .rounds import METHODS, grade, issue

NAMES = dict(quick="Quick", adaptive="Adaptive", blend="Blend", challenger="Debut")
GROUPS = dict(
    all="All scored fixtures",
    debut="Debut · 0 vs 5+ at forecast time",
    first_scheduled="First saved date · 0 vs 5+",
    limited="1–4 vs 5+ games",
    both_new="Both under 5 games",
    established="Both with 5+ games",
    early="Under 100 earlier league results",
    changed="Debut estimate differs from Blend",
)


def _parser(command):
    save = command == "save-round"
    parser = argparse.ArgumentParser(
        prog=f"statseye {command}",
        description=(
            "Save Quick, Adaptive, Blend and Debut on the same future games. "
            "Use two or more completed games including a win. Leave both upcoming scores blank."
            if save
            else "Compare saved predictions with final scores on the same games. "
            "Match by date, competition and both sides in order. The earliest saved forecast "
            "counts if rounds overlap. A local timestamp cannot prove when a forecast was made."
        ),
        allow_abbrev=False,
    )
    parser.add_argument("path", type=Path, metavar="games.csv" if save else "results.csv")
    if save:
        parser.add_argument("--sport", choices=SPORTS, required=True)
        parser.add_argument("--competition", default="", help="Select a single named competition")
        parser.add_argument("--promotion", action="store_true", help="Use promotion and relegation")
        parser.add_argument("--draws", choices=DRAW_MODES, default="auto")
        parser.add_argument("--date", default="", help="Save only fixtures on YYYY-MM-DD")
        parser.add_argument(
            "--practice", action="store_true", help="Use historical dates for practice only"
        )
        parser.add_argument("--output", type=Path, required=True, help="Create a new JSON file")
    else:
        parser.add_argument("rounds", type=Path, nargs="+", metavar="round.json")
        parser.add_argument(
            "--json", action="store_true", help="Print a full JSON report including each game"
        )
    return parser


def _texts(paths):
    left = LARGEST
    texts = []
    for path in paths:
        with path.open("rb") as source:
            raw = source.read(left + 1)
        left -= len(raw)
        if left < 0:
            raise ValueError(f"Saved rounds together exceed {LARGEST >> 20} MB")
        texts.append(raw.decode("utf-8-sig"))
    return texts


def _print(report):
    print(
        f"{report['mode'].capitalize()} · {report['sport']} · {report['rounds']} round(s)"
        f" · {report['scored']} scored · {report['unplayed']} unplayed"
        f" · {report['unmatched']} unmatched · {report['repeated']} repeated"
    )
    if report["about"]:
        print(f"Competition {report['about']}")
    print(f"Result rule · {MATCH_RULES[report['result_rule']]}")
    print("Save times are recorded on the issuing computer. Keep the original files.")
    for warning in report["warnings"]:
        print(warning)
    if not report["scored"]:
        print("No completed matches yet. Use --json to review each fixture.")
        return
    print("Lower half Brier and log loss are better. Top picks share credit on ties.")
    for key, name in GROUPS.items():
        group = report["groups"].get(key)
        if group is None:
            continue
        print(f"\n{name} · {group['n']}\nModel       Half Brier    Log loss     Correct")
        for method in METHODS:
            row = group[method]
            print(
                f"{NAMES[method]:10} {row['brier']:11.6f} {row['log']:11.6f} {row['accuracy']:11.2%}"
            )
    scores = report["groups"]["all"]
    for method, other in (("blend", "quick"), ("blend", "adaptive"), ("challenger", "blend")):
        diff = scores[method]["brier"] - scores[other]["brier"]
        print(f"Half Brier · {NAMES[method]} minus {NAMES[other]} {diff:+.6f}")
    print(
        f"\nDebut differs from Blend on {report['changed']} scored game(s). "
        "Small samples can be misleading."
    )


def main(command, args, write):
    try:
        options = _parser(command).parse_args(args)
    except SystemExit as exc:
        return exc.code
    try:
        with options.path.open("rb") as src:
            file = read(src.read(LARGEST + 1), options.path.name)
        if command == "save-round":
            if file.kind != "games":
                raise ValueError("Choose a match CSV with two sides")
            for note in file.match_notes:
                print(note, file=sys.stderr)
            settings = dict(sport=options.sport, draws=options.draws, promotion=options.promotion)
            # An explicit fixture date lets an unresolved earlier match stay in the CSV.
            result = forecast(
                file.rows, about=options.competition, future_only=bool(options.date), **settings
            )
            record = issue(file, result, **settings, day=options.date, practice=options.practice)
            write([record], options.output)
            print(
                f"Saved {record['mode']} round with {len(record['games'])} game(s)"
                f" to {options.output} at {record['saved_at']}\nRound ID {record['id']}"
            )
        else:
            report = grade(file, _texts(options.rounds))
            if options.json:
                print(canonical(report))
            else:
                _print(report)
    except (ValueError, OSError, OverflowError) as exc:
        print(f"statseye {command}: {exc}", file=sys.stderr)
        return 1
    return 0
