"""Experimental forecasts for upcoming games in one competition.

    statseye adaptive games.csv [--blend SPORT [--draws MODE]] [--promotion]

The default model is Adaptive. To use Blend, choose a sport with --blend.
Use other, soccer, handball, basketball, baseball, ice-hockey, american-football,
college-football, australian-football or tennis. For example, run

    statseye adaptive games.csv --blend soccer --draws allowed --promotion

With Blend, --draws auto uses the sport and earlier results. Use allowed if
games can end level, or never if they must produce a winner.

Use the columns date, home, away, home_score and away_score. Include at least
two results with at least one win. Leave both scores blank for upcoming games.
For doubleheaders give both results distinct game_id values or start times.
All upcoming games must fall on dates after the last result.

Use --promotion for leagues with promotion and relegation. It starts new
teams below average at a season boundary. Give a season column when a season
spans two calendar years. Use neutral=1 for games without a home advantage.

The forecast uses team names and scores. Odds, line-ups and extra statistics
are ignored. Prior games count completed results only, so a new team has zero.
"""

import argparse
import sys

from .adaptive import upcoming
from .any_sport import read_csv
from .league_blend import DRAW_MODES, SPORTS


def arguments(asked):
    parser = argparse.ArgumentParser(prog="statseye adaptive", allow_abbrev=False)
    parser.add_argument("path", metavar="games.csv")
    parser.add_argument("--promotion", action="count", default=0)
    parser.add_argument("--blend", action="append", choices=SPORTS, default=[])
    parser.add_argument("--draws", action="append", choices=DRAW_MODES, default=[])
    args = parser.parse_args(asked)
    if args.promotion > 1 or len(args.blend) > 1 or len(args.draws) > 1:
        parser.error("Give each option only once")
    if args.draws and not args.blend:
        parser.error("--draws requires --blend SPORT")
    return args.path, dict(
        promotion=bool(args.promotion),
        sport=args.blend[0] if args.blend else None,
        draws=args.draws[0] if args.draws else "auto",
    )


def blend_label(sport, draws, promotion):
    if sport not in SPORTS or draws not in DRAW_MODES or type(promotion) is not bool:
        raise ValueError("Expected a Blend sport, draw rule and promotion setting")
    return f"Blend · sport {sport} · draws {draws} · promotion {'on' if promotion else 'off'}"


def main(path, *, promotion=False, sport=None, draws="auto"):
    rows, _ = read_csv(path)
    games = upcoming(rows, promotion=promotion, sport=sport, draws=draws)
    if sport is not None:
        print(blend_label(sport, draws, promotion))
    print("Experimental. The default forecast is: statseye sport games.csv", file=sys.stderr)
    if not games:
        print("No upcoming games. Add a later match with both scores blank.")
    for game in games:
        home, away = game["home"], game["away"]
        print(
            f"{game['date']} {home} vs {away}   home win {game['win']:.1%}   "
            f"draw {game['level']:.1%}   away win {game['lose']:.1%}   "
            f"prior games {game['prior']} ({home} {game['home_games']}, {away} {game['away_games']})"
        )
