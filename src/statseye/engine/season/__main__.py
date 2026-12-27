"""Simulate a season, or replay a night of one, from the command line. No network requests.

python -m statseye.engine.season demo --out season-report
python -m statseye.engine.season nba 2026 --as-of 2026-01-15T17:00:00Z --out report
python -m statseye.engine.season demo --size league --ask redfield
python -m statseye.engine.season night --out night
python -m statseye.engine.season night --day 2026-04-12 --out night
python -m statseye.engine.season year --out year
python -m statseye.engine.season year --season 2026 --out year
python -m statseye.engine.season explore --out explorer
python -m statseye.engine.season people --out people
python -m statseye.engine.season scenarios new work
python -m statseye.engine.season ask "chance of champion(corran)"
python -m statseye.engine.season app
python -m statseye.engine.season app --file games.csv --points 3-1-0
python -m statseye.engine.season studio --sport soccer --team ada
python -m statseye.engine.season snapshot .archives/live-nba .archives/follow-nba work/recorded
"""

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from datetime import datetime, timedelta
from pathlib import Path

from ...core import instant
from ..future import Unsupported
from .explore import explain, save
from .providers import Strengths
from .questions import brief

LEAGUES = ("england", "spain", "germany", "italy", "france", "all")
"""The leagues of the public soccer match archive, by the country its files are named for."""


def _parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="python -m statseye.engine.season", description="Simulate the rest of a season."
    )
    commands = root.add_subparsers(dest="command", required=True)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--draws", type=int, default=20_000, help="simulated seasons (20,000)")
    shared.add_argument("--seed", type=int, default=42)
    shared.add_argument("--workers", type=int, default=1)
    shared.add_argument("--focus", help="the team the report opens on, by name or ID")
    shared.add_argument(
        "--force", action="append", default=[], metavar="FIXTURE=TEAM",
        help="put a result in and compare. May be given again",
    )  # fmt: skip
    shared.add_argument(
        "--play", action="append", default=[], metavar="FIXTURE",
        help="play a fixture whose result is not known, as if still to come. May be given again",
    )  # fmt: skip
    shared.add_argument("--partial", action="store_true", help="leave out games listed nowhere")
    shared.add_argument(
        "--ask", metavar="TEAM",
        help="answer the questions worth asking for one team, and write no report",
    )  # fmt: skip
    shared.add_argument("--out", type=Path, help="write the report, JSON and CSV into this folder")
    demo = commands.add_parser("demo", parents=[shared], help="a made-up season. Needs no data")
    demo.add_argument("--size", choices=list(SIZES), default="nba", help="; ".join(SIZES.values()))
    nba = commands.add_parser("nba", parents=[shared], help="a season of the local NBA archive")
    nba.add_argument("season", type=int, help="the year it ends in")
    nba.add_argument("--data", type=Path, default=Path(".data/nba"))
    nba.add_argument(
        "--as-of", action="append", required=True, metavar="TIME",
        help="the cutoff. Give several to look back from one to another",
    )  # fmt: skip
    nba.add_argument(
        "--scale", type=float, default=13.0, help="points of spread in the rating filter (13)"
    )
    nba.add_argument("--home", type=float, default=2.0, help="points for the home floor (2)")
    night = commands.add_parser(
        "night", help="replay a night of simultaneous games as a page. Invented, unless --day"
    )
    night.add_argument("--day", metavar="DATE", help="a past night of the NBA, from local files")
    night.add_argument("--data", type=Path, default=Path(".data/nba"))
    night.add_argument("--plays", type=Path, default=Path(".data/realtime/plays"))
    night.add_argument(
        "--size", choices=["four", "nba"], default="nba",
        help="the invented season: thirty teams, or four and two games",
    )  # fmt: skip
    night.add_argument("--every", type=float, default=120, help="seconds between projections (120)")
    night.add_argument("--draws", type=int, default=10_000, help="simulated seasons (10,000)")
    night.add_argument("--seed", type=int, default=42)
    night.add_argument("--focus", help="the team the page opens on, by name or ID")
    night.add_argument(
        "--together", action="append", metavar="FIXTURE",
        help="a game for the scenario laboratory. May be given again. Those that move the title "
             "most, unless given",
    )  # fmt: skip
    night.add_argument("--out", type=Path, required=True, help="the folder for the page and JSON")
    year = commands.add_parser(
        "year", help="replay a whole season day by day as a page. Invented, unless --season"
    )
    year.add_argument("--season", metavar="YEAR", help="a past NBA season, from local files")
    year.add_argument("--data", type=Path, default=Path(".data/nba"))
    year.add_argument(
        "--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")],
        help="folders of saved play lists, the first first",
    )  # fmt: skip
    year.add_argument(
        "--size", choices=["four", "nba"], default="four",
        help="the invented season: four teams, or thirty",
    )  # fmt: skip
    year.add_argument("--every", type=int, default=1, help="days between projections (1)")
    year.add_argument("--look", type=int, default=7, help="days between full questions (7)")
    year.add_argument(
        "--until", metavar="DATE", help="the last day to replay. The end, if not given"
    )
    year.add_argument("--draws", type=int, default=4_000, help="simulated seasons (4,000)")
    year.add_argument("--seed", type=int, default=42)
    year.add_argument("--workers", type=int, default=4, help="days explained at once (4)")
    year.add_argument("--focus", help="the team the page opens on, by name or ID")
    year.add_argument("--out", type=Path, required=True, help="the folder for the page and JSON")
    look = commands.add_parser(
        "explore", help="several sports on one page. Invented, unless folders are given"
    )
    look.add_argument(
        "--sports", nargs="+", default=["basketball", "soccer", "tennis", "football"],
        help="the invented sports to show (all four)",
    )  # fmt: skip
    look.add_argument(
        "--size", choices=["small", "full"], default="full",
        help="the invented basketball: four teams, or thirty",
    )  # fmt: skip
    look.add_argument("--nba", type=int, metavar="YEAR", help="a season of the local NBA archive")
    look.add_argument(
        "--as-of", metavar="TIME", help="the cutoff for the NBA and the soccer season"
    )
    look.add_argument("--data", type=Path, default=Path(".data/nba"))
    look.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    look.add_argument("--soccer", type=Path, help="the public soccer match event data set")
    look.add_argument("--tennis", type=Path, help="the public tennis point-by-point archive")
    look.add_argument("--football", type=Path, help="one file of nflverse plays, CSV or Parquet")
    look.add_argument("--games", type=int, default=4, help="games shown of each sport (4)")
    look.add_argument("--draws", type=int, default=4_000, help="simulated seasons (4,000)")
    look.add_argument("--seed", type=int, default=42)
    look.add_argument("--out", type=Path, required=True, help="the folder for the page and JSON")
    who = commands.add_parser(
        "people", help="who played, with whom, how much and who was missing. Invented, unless --nba"
    )
    who.add_argument("--nba", type=int, metavar="YEAR", help="a season of the local NBA archive")
    who.add_argument("--as-of", metavar="TIME", help="the cutoff. Nothing known later is read")
    who.add_argument("--data", type=Path, default=Path(".data/nba"))
    who.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    who.add_argument("--team", action="append", help="a team to show. May be given again (all)")
    who.add_argument("--days", type=int, default=7, help="days that workload is summed over (7)")
    who.add_argument("--out", type=Path, required=True, help="the folder for the page and JSON")
    _scenario_parser(commands)
    words = commands.add_parser("ask", help="answer questions typed in words")
    words.add_argument("question", nargs="*", help='such as "average of wins(team) for each team"')
    words.add_argument("--names", action="store_true", help="list everything that can be asked")
    words.add_argument("--size", choices=list(SIZES), help="an invented season of another kind")
    words.add_argument("--workspace", type=Path, help="the season and scenarios of a workspace")
    words.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive")
    words.add_argument("--as-of", metavar="TIME", help="the NBA season's cutoff")
    words.add_argument("--data", type=Path, default=Path(".data/nba"))
    words.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    words.add_argument("--scale", type=float, default=13.0)
    words.add_argument("--home", type=float, default=2.0)
    words.add_argument("--draws", type=int, default=20_000)
    words.add_argument("--seed", type=int, default=42)
    words.add_argument("--json", action="store_true", help="print each answer as JSON")
    runs = commands.add_parser("service", help="rehearse a projector left running, or look at one")
    runs.add_argument("action", choices=("rehearse", "look", "incidents", "drill", "figures"))
    runs.add_argument("folder", type=Path, help="the service's folder")
    runs.add_argument("--minutes", type=float, help="how much of the invented night to run (all)")
    runs.add_argument("--draws", type=int, default=2_000)
    runs.add_argument("--json", action="store_true", help="print what is found as JSON")
    runs.add_argument("--html", type=Path, help="with drill or figures, write them as a page")
    runs.add_argument("--games", type=int, default=15, help="with drill, how many at once (15)")
    runs.add_argument("--days", type=int, default=1, help="with drill, how many nights running")
    runs.add_argument("--size", choices=("four", "nba"), default="nba", help="with drill")
    runs.add_argument("--trouble", choices=("all", "none"), default="all", help="with drill")
    runs.add_argument("--questions", action="store_true",
                      help="with drill, another program asks about the past meanwhile")  # fmt: skip
    live = commands.add_parser(
        "live", help="keep the NBA season up to date from what the follower brings in"
    )
    live.add_argument("action", choices=("run", "report", "look"))
    live.add_argument("folder", type=Path, help="the service's own folder")
    live.add_argument("--follower", type=Path, required=True,
                      help="the follower's folder, with follow.sqlite and kept")  # fmt: skip
    live.add_argument("--data", type=Path, default=Path(".data/nba"))
    live.add_argument("--year", type=int, help="the season, by the year it ends in (this one)")
    live.add_argument("--draws", type=int, default=4_000)
    live.add_argument("--seed", type=int, default=42)
    live.add_argument("--gap", type=float, default=30.0, help="seconds between projections (30)")
    live.add_argument("--hours", type=float, help="with run, stop after this many hours")
    live.add_argument("--keep-mb", type=int, default=64,
                      help="with run, megabytes of simulated seasons kept (64)")  # fmt: skip
    live.add_argument("--exact", action="store_true",
                      help="with run and a new folder, take how good each team is to be known. A "
                      "folder goes on with the forecast it was begun with")  # fmt: skip
    live.add_argument("--json", action="store_true", help="print what is found as JSON")
    live.add_argument("--cache", type=Path, metavar="FOLDER",
                      help="with run, keep the laws of games there between runs")  # fmt: skip
    held = commands.add_parser(
        "reliability", help="run every sport through the service, killed and not, and report"
    )
    held.add_argument("out", type=Path, help="a folder for the runs and reliability.json")
    held.add_argument("--sport", action="append", choices=("basketball", "soccer", "tennis",
                      "football"), help="May be given again (all four)")  # fmt: skip
    held.add_argument("--days", type=float, default=14.0, help="of recorded time (14)")
    held.add_argument("--draws", type=int, default=200)
    held.add_argument("--live", type=Path, metavar="FOLDER", help="a live service's folder too")
    held.add_argument("--follower", type=Path, help="with --live, the follower's folder")
    held.add_argument("--json", action="store_true", help="print what is found as JSON")
    app = commands.add_parser("app", help="every page as one application, in a browser here")
    app.add_argument("--sport", action="append", choices=("basketball", "soccer", "tennis",
                     "football"), help="an invented one. May be given again (all four)")  # fmt: skip
    app.add_argument("--file", type=Path, metavar="CSV",
                     help="your own file of scores instead, as statseye season reads it")  # fmt: skip
    app.add_argument("--points", metavar="WIN-LEVEL-LOSS",
                     help="with --file, what a win, a level game and a loss are worth (1-0-0)")  # fmt: skip
    app.add_argument("--level", metavar="RULES",
                     help="with --file, what parts sides that are level on points, in order, of "
                     "each other, margin, scored and wins, before a lot does (margin)")  # fmt: skip
    app.add_argument("--adjust", action="append", default=[], metavar="'SIDE -8 DAY'",
                     help="with --file, points taken from a side, or given with a +, and the day it "
                     "was decided, such as 'Everton -8 2024-02-26'. Without a day it is known from "
                     "the start. May be given again")  # fmt: skip
    app.add_argument("--competition", metavar="NAME", help="with --file, one of several")
    app.add_argument("--season", metavar="NAME",
                     help="with --file, one of several (that with games to come, or the last)")  # fmt: skip
    app.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive instead")
    app.add_argument(
        "--night",
        metavar="DAY",
        help="a past night of it, put together from play lists saved after the games",
    )
    app.add_argument("--recorded", type=Path, metavar="SNAPSHOT",
                     help="a snapshot of the recorded NBA service, made by snapshot")  # fmt: skip
    app.add_argument("--watch", type=Path, metavar="FOLDER",
                     help="what a watch published, from its folder, with the rest of the pages "
                     "from its latest pin")  # fmt: skip
    app.add_argument("--data", type=Path, default=Path(".data/nba"))
    app.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    app.add_argument("--keep", type=Path, metavar="FOLDER",
                     help="where questions and scenarios are kept. Forgotten at the end without")  # fmt: skip
    app.add_argument("--editions", type=Path, metavar="FOLDER",
                     help="where editions are kept, each compared with the one kept before it")  # fmt: skip
    app.add_argument("--keep-edition", action="store_true",
                     help="with --view edition, keep the edition printed in --editions")  # fmt: skip
    app.add_argument("--frozen", type=Path, metavar="FILE",
                     help="with --nba, the frozen per-game player forecasts of its games")  # fmt: skip
    app.add_argument("--bundle", type=Path, metavar="FILE",
                     help="with --frozen, the frozen model they must be from")  # fmt: skip
    app.add_argument("--studies", type=Path, metavar="FOLDER", help="show its studies")
    app.add_argument("--service", type=Path, metavar="FOLDER", help="show how a service has done")
    app.add_argument("--cache", type=Path, metavar="FOLDER",
                     help="keep the laws of games and the players of seasons there between runs")  # fmt: skip
    app.add_argument("--measured", type=Path, metavar="FILE",
                     help="what came of forecasts like these, as trust counted it, in place of "
                     "what comes with the package")  # fmt: skip
    app.add_argument("--doubt", action="store_true",
                     help="keep the doubt about how good each team is in an invented league too. "
                     "The NBA has it kept as it is. Not with --watch")  # fmt: skip
    app.add_argument("--exact", action="store_true",
                     help="take how good each team is to be known, as the NBA was forecast until "
                     "December 24, 2026. Ranges of a season come out too narrow. Not with "
                     "--watch")  # fmt: skip
    app.add_argument("--port", type=int, default=8765)
    app.add_argument("--view", help="print this view as JSON and serve nothing")
    app.add_argument("--select", metavar="JSON", help="with --view, the selection")
    app.add_argument("--with", dest="asked", action="append", default=[], metavar="NAME=VALUE",
                     help="with --view, what else it takes. May be given again")  # fmt: skip
    travel = commands.add_parser(
        "travel", help="live through a season gone by, from any day in it, in a browser here"
    )
    travel.add_argument("--nba", metavar="YEAR", nargs="+", default=[],
                        help="one or more seasons of the local NBA archive")  # fmt: skip
    travel.add_argument("--recorded", type=Path, metavar="SNAPSHOT",
                        help="a snapshot of the recorded NBA service, with the times and the "
                        "corrections as they came")  # fmt: skip
    travel.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                        help="with the soccer archive, the league of england, spain, germany, italy or "
                        "france, or all. May be given again (england)")  # fmt: skip
    travel.add_argument("--soccer", type=Path, metavar="FOLDER",
                        help="the public soccer match archive, for the Premier League of 2017-18")  # fmt: skip
    travel.add_argument("--tennis", type=Path, metavar="FOLDER",
                        help="the public archive of tennis points, for the women's singles of the "
                        "2014 Australian Open")  # fmt: skip
    travel.add_argument("--sport", action="append", choices=("basketball", "soccer", "football"),
                        help="an invented one. May be given again")  # fmt: skip
    travel.add_argument("--exact", action="store_true",
                        help="take how good each team of the NBA is to be known, as it was "
                        "forecast until December 24, 2026")  # fmt: skip
    travel.add_argument("--data", type=Path, default=Path(".data/nba"))
    travel.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    travel.add_argument("--cases", type=Path, metavar="FILE",
                        help="days to try, each with a team and a question, as reach writes them")  # fmt: skip
    travel.add_argument("--keep", type=Path, metavar="FOLDER",
                        help="where every step of every round is kept. Forgotten at the end without")  # fmt: skip
    travel.add_argument("--cache", type=Path, metavar="FOLDER",
                        help="keep the laws of games and the players of seasons there between runs")  # fmt: skip
    travel.add_argument("--measured", type=Path, metavar="FILE",
                        help="what came of forecasts like these, as trust counted it, in place "
                        "of what comes with the package")  # fmt: skip
    travel.add_argument("--port", type=int, default=8770)
    own = commands.add_parser(
        "predict",
        help="say what you expect of games that are on, the next ones and whole seasons, before "
        "the forecast is told, with seasons gone by beside them, in a browser here",
    )
    own.add_argument("--sport", action="append", choices=("basketball", "soccer", "tennis",
                     "football"), help="an invented one. May be given again (all four)")  # fmt: skip
    own.add_argument("--nba", metavar="YEAR", help="the season that is on, of the local archive")
    own.add_argument("--recorded", type=Path, metavar="SNAPSHOT",
                     help="a snapshot of the recorded NBA service, made by snapshot")  # fmt: skip
    own.add_argument("--watch", type=Path, metavar="FOLDER",
                     help="what a watch published, from its latest pin")  # fmt: skip
    own.add_argument("--auto", action="store_true",
                     help="find the records kept here, take those of the NBA that heard the "
                     "latest, and every season gone by that is here. Nothing is asked of anybody")  # fmt: skip
    own.add_argument("--service", type=Path, metavar="FOLDER",
                     help="with --auto, the saved ledgers of the recorded service (.archives/live-nba)")  # fmt: skip
    own.add_argument("--follower", type=Path, metavar="FOLDER",
                     help="with --auto, those of its follower (.archives/follow-nba)")  # fmt: skip
    own.add_argument("--now", metavar="MOMENT",
                     help="read the records only up to a day or a moment, to try it out")  # fmt: skip
    own.add_argument("--past-nba", metavar="YEAR", nargs="+", default=[],
                     help="seasons gone by of the local NBA archive, each behind its own clock")  # fmt: skip
    own.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                     help="with the soccer archive, the league of england, spain, germany, italy or "
                     "france, or all. May be given again (england)")  # fmt: skip
    own.add_argument("--past-soccer", type=Path, metavar="FOLDER",
                     help="the public soccer match archive, as travel takes it")  # fmt: skip
    own.add_argument("--past-tennis", type=Path, metavar="FOLDER",
                     help="the public archive of tennis points, as travel takes it")  # fmt: skip
    own.add_argument("--past-sport", action="append", default=[],
                     choices=("basketball", "soccer"), help="an invented one, as gone by")  # fmt: skip
    own.add_argument("--data", type=Path, default=Path(".data/nba"))
    own.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    own.add_argument("--keep", type=Path, metavar="FOLDER",
                     help="where everything you say is kept, with the rounds of seasons gone by. "
                     "Forgotten at the end without")  # fmt: skip
    own.add_argument("--cache", type=Path, metavar="FOLDER",
                     help="keep the laws of games and the players of seasons there between runs")  # fmt: skip
    own.add_argument("--measured", type=Path, metavar="FILE",
                     help="what came of forecasts like these, as trust counted it, in place of "
                     "what comes with the package")  # fmt: skip
    own.add_argument("--call", nargs=2, action="append", default=[], metavar=("WHAT", "CHANCE"),
                     help="say how likely something is, such as \"Corran beats Dunmere\" 60%%, and "
                     "print the page. May be given again")  # fmt: skip
    own.add_argument("--why", help="with one --call, the reason for it")
    own.add_argument("--show", action="append", default=[], metavar="WHAT",
                     help="tell the forecast of something without a chance of your own")  # fmt: skip
    own.add_argument("--list", action="store_true", help="print the page and serve nothing")
    own.add_argument("--json", action="store_true", help="print it as the interface gives it")
    own.add_argument("--day", help="with one of these, the day whose games are listed")
    own.add_argument("--team", help="with one of these, the team whose season is listed")
    own.add_argument("--draws", type=int, default=4_000)
    own.add_argument("--seed", type=int, default=42)
    own.add_argument("--port", type=int, default=8780)
    measure = commands.add_parser(
        "yardstick", help="ask the same of seasons gone by in any sport, and score what was said"
    )
    measure.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive")
    measure.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                         help="with the soccer archive, the league of england, spain, germany, italy or "
                         "france, or all. May be given again (england)")  # fmt: skip
    measure.add_argument("--soccer", type=Path, metavar="FOLDER",
                         help="the public soccer match archive")  # fmt: skip
    measure.add_argument("--tennis", type=Path, metavar="FOLDER",
                         help="the public archive of tennis points")  # fmt: skip
    measure.add_argument("--sport", action="append", choices=("basketball", "soccer"), default=[],
                         help="an invented one. May be given again")  # fmt: skip
    measure.add_argument("--data", type=Path, default=Path(".data/nba"))
    measure.add_argument("--draws", type=int, default=4_000)
    measure.add_argument("--seed", type=int, default=42)
    measure.add_argument("--workers", type=int, default=4, help="processes at once (4)")
    measure.add_argument("--most", type=int, metavar="N", help="only N moments, evenly spread")
    measure.add_argument("--cache", type=Path, metavar="FOLDER",
                         help="keep the laws of games there between runs")  # fmt: skip
    measure.add_argument("--into", type=Path, metavar="FOLDER",
                         help="keep all that was asked, said and found in a file of its own there")  # fmt: skip
    measure.add_argument("--paper", type=Path, metavar="FOLDER",
                         help="only write the questions there, for somebody else to answer")  # fmt: skip
    measure.add_argument("--answers", type=Path, action="append", default=[], metavar="FILE",
                         help="score these answers too. May be given again")  # fmt: skip
    again = commands.add_parser(
        "replays", help="replay whole seasons, and hold every kind of prediction to what came"
    )
    again.add_argument("--nba", metavar="YEAR", nargs="+", default=[],
                       help="one or more seasons of the local NBA archive")  # fmt: skip
    again.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                       help="with the soccer archive, the league of england, spain, germany, italy or "
                       "france, or all. May be given again (england)")  # fmt: skip
    again.add_argument("--soccer", type=Path, metavar="FOLDER",
                       help="the public soccer match archive")  # fmt: skip
    again.add_argument("--tennis", type=Path, metavar="FOLDER",
                       help="the public archive of tennis points")  # fmt: skip
    again.add_argument("--sport", action="append", choices=("basketball", "soccer"), default=[],
                       help="an invented one. May be given again")  # fmt: skip
    again.add_argument("--data", type=Path, default=Path(".data/nba"))
    again.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    again.add_argument("--into", type=Path, metavar="FOLDER", required=True,
                       help="where every moment is kept. One that is there is not made again")  # fmt: skip
    again.add_argument("--draws", type=int, default=4_000)
    again.add_argument("--seed", type=int, default=42)
    again.add_argument("--workers", type=int, default=4, help="processes at once (4)")
    again.add_argument("--most", type=int, metavar="N", help="only N moments, evenly spread")
    again.add_argument("--every", type=float, metavar="MINUTES",
                       help="look again this often whether the code or the files have changed, "
                            "until stopped")  # fmt: skip
    far = commands.add_parser(
        "reach", help="how far ahead the forecasts kept by replays saw, season by season"
    )
    far.add_argument("--nba", metavar="YEAR", nargs="+", default=[],
                     help="one or more seasons of the local NBA archive")  # fmt: skip
    far.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                     help="with the soccer archive, the league of england, spain, germany, italy or "
                     "france, or all. May be given again (england)")  # fmt: skip
    far.add_argument("--soccer", type=Path, metavar="FOLDER",
                     help="the public soccer match archive")  # fmt: skip
    far.add_argument("--sport", choices=("basketball", "soccer"), help="an invented one")
    far.add_argument("--data", type=Path, default=Path(".data/nba"))
    far.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")],
                     help="as replays was given them")  # fmt: skip
    far.add_argument("--from", dest="kept", type=Path, metavar="FOLDER", required=True,
                     help="the folder replays kept its moments in")  # fmt: skip
    far.add_argument("--into", type=Path, metavar="FOLDER", required=True,
                     help="where every forecast goes on a line of its own, each season apart, with "
                          "the report and the cases to try")  # fmt: skip
    far.add_argument(
        "--code", metavar="NAME", help="forecasts of other code, by how its name begins"
    )
    far.add_argument("--draws", type=int, default=4_000)
    far.add_argument("--seed", type=int, default=42)
    far.add_argument("--partly", action="store_true", help="also where moments are missing")
    trust = commands.add_parser(
        "trust", help="which questions it has answered reliably, how far ahead, and which never"
    )
    trust.add_argument("--measured", type=Path, metavar="FILE",
                       help="print this count, and not the one that comes with the package")  # fmt: skip
    trust.add_argument("--nba", metavar="YEAR", nargs="+", default=[],
                       help="count one or more seasons of the local NBA archive")  # fmt: skip
    trust.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                       help="with the soccer archive, the league of england, spain, germany, italy or "
                       "france, or all. May be given again (england)")  # fmt: skip
    trust.add_argument("--soccer", type=Path, metavar="FOLDER",
                       help="the public soccer match archive")  # fmt: skip
    trust.add_argument("--tennis", type=Path, metavar="FOLDER",
                       help="the public archive of tennis points")  # fmt: skip
    trust.add_argument("--sport", action="append", choices=("basketball", "soccer"), default=[],
                       help="an invented one. May be given again")  # fmt: skip
    trust.add_argument("--data", type=Path, default=Path(".data/nba"))
    trust.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")],
                       help="as replays was given them")  # fmt: skip
    trust.add_argument("--from", dest="kept", type=Path, nargs="+", metavar="FOLDER",
                       help="with seasons, the folders replays kept their moments in")  # fmt: skip
    trust.add_argument("--into", type=Path, metavar="FILE",
                       help="with seasons, the file to keep the count in, for --measured")  # fmt: skip
    trust.add_argument("--code", metavar="NAME", action="append",
                       help="forecasts of other code, by how its name begins. May be given again, "
                       "for seasons that were replayed at different times")  # fmt: skip
    trust.add_argument("--draws", type=int, default=4_000)
    trust.add_argument("--seed", type=int, default=42)
    trust.add_argument("--workers", type=int, default=4, help="seasons counted at once (4)")
    rehearsal = commands.add_parser("rehearse", help="exercise paired scoring on invented games")
    rehearsal.add_argument("--into", type=Path, required=True, help="a dedicated rehearsal folder")
    rehearsal.add_argument("--at", required=True, help="simulated clock, with timezone")
    rehearsal.add_argument("--score", action="store_true", help="score once after the result lock")
    moving = commands.add_parser(
        "dynamics", help="in development: strengths that are not sure and that move, beside the "
        "forecast that leaves the doubt out, over seasons whose replays are kept"
    )  # fmt: skip
    moving.add_argument("--nba", metavar="YEAR", nargs="+", default=[],
                        help="two or more seasons of the local NBA archive")  # fmt: skip
    moving.add_argument("--data", type=Path, default=Path(".data/nba"))
    moving.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")],
                        help="as replays was given them")  # fmt: skip
    moving.add_argument("--from", dest="kept", type=Path, metavar="FOLDER",
                        help="the folder replays kept its moments in")  # fmt: skip
    moving.add_argument("--into", type=Path, metavar="FOLDER",
                        help="a folder to keep every range and the report in")  # fmt: skip
    moving.add_argument("--code", metavar="NAME",
                        help="forecasts of other code, by how its name begins")  # fmt: skip
    moving.add_argument("--draws", type=int, default=4_000)
    moving.add_argument("--seed", type=int, default=42)
    moving.add_argument("--workers", type=int, default=4, help="moments played out at once (4)")
    moving.add_argument("--most", type=int, metavar="N",
                        help="only the first N moments of each season, to try it")  # fmt: skip
    issue = commands.add_parser("issue", help="issue editions on a schedule into a folder")
    issue.add_argument("--editions", type=Path, metavar="FOLDER", required=True,
                       help="where the editions and what became of each issue are kept")  # fmt: skip
    issue.add_argument("--sport", choices=("basketball", "soccer", "tennis", "football"),
                       help="an invented one")  # fmt: skip
    issue.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive instead")
    issue.add_argument("--night", metavar="DAY", help="a past night of it, from saved play lists")
    issue.add_argument("--recorded", type=Path, metavar="SNAPSHOT",
                       help="a snapshot of the recorded NBA service, made by snapshot. With --at")  # fmt: skip
    issue.add_argument("--data", type=Path, default=Path(".data/nba"))
    issue.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    issue.add_argument("--frozen", type=Path, metavar="FILE",
                       help="with --nba, the frozen per-game player forecasts of its games")  # fmt: skip
    issue.add_argument("--bundle", type=Path, metavar="FILE",
                       help="with --frozen, the frozen model they must be from")  # fmt: skip
    issue.add_argument("--cache", type=Path, metavar="FOLDER")
    issue.add_argument("--doubt", action="store_true",
                     help="keep the doubt about how good each team is in an invented league too. "
                     "The NBA has it kept as it is")  # fmt: skip
    issue.add_argument("--exact", action="store_true",
                     help="take how good each team is to be known, as the NBA was forecast until "
                     "December 24, 2026")  # fmt: skip
    issue.add_argument("--draws", type=int, default=4_000)
    issue.add_argument("--seed", type=int, default=42)
    issue.add_argument("--at", metavar="TIME",
                       help="replay this time gone by, into replay/ in the folder. Without it, now")  # fmt: skip
    issue.add_argument("--until", metavar="TIME",
                       help="with --at, run again every --every minutes until this time")  # fmt: skip
    issue.add_argument("--every", type=float, default=5.0, metavar="MINUTES")
    issue.add_argument("--follow", action="store_true",
                       help="run by the clock until stopped, at each issue and every --every")  # fmt: skip
    snap = commands.add_parser(
        "snapshot", help="copy the recorded service's ledgers, read-only, into a folder of its own"
    )
    snap.add_argument("service", type=Path, help="the service's folder")
    snap.add_argument("follower", type=Path, help="its follower's folder")
    snap.add_argument("into", type=Path, help="a new or empty folder, in neither of theirs")
    look = commands.add_parser(
        "sources", help="say which records are kept here, how old each is, and which predict "
        "--auto would take. Read only",
    )  # fmt: skip
    look.add_argument("--service", type=Path, metavar="FOLDER")
    look.add_argument("--follower", type=Path, metavar="FOLDER")
    look.add_argument("--data", type=Path, default=Path(".data/nba"))
    look.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    look.add_argument("--league", action="append", metavar="COUNTRY", choices=LEAGUES,
                      help="with the soccer archive, the league of england, spain, germany, italy or "
                      "france, or all. May be given again (england)")  # fmt: skip
    look.add_argument("--soccer", type=Path, metavar="FOLDER")
    look.add_argument("--tennis", type=Path, metavar="FOLDER")
    look.add_argument("--json", action="store_true")
    watch = commands.add_parser(
        "current", help="keep predictions current from the recorded NBA service, read only"
    )
    watch.add_argument("action", choices=("tick", "follow", "status", "coverage", "report"),
                       help="tick once, tick every --every until stopped, or read what was made; "
                       "report is all of it, to be read")  # fmt: skip
    watch.add_argument("service", type=Path, help="the service's folder")
    watch.add_argument("follower", type=Path, help="its follower's folder")
    watch.add_argument("--into", type=Path, metavar="FOLDER", required=True,
                       help="the watch's own folder, in neither of theirs")  # fmt: skip
    watch.add_argument("--data", type=Path, default=Path(".data/nba"))
    watch.add_argument("--frozen", type=Path, metavar="FILE",
                       help="the frozen per-game player forecasts of its games")  # fmt: skip
    watch.add_argument("--bundle", type=Path, metavar="FILE",
                       help="with --frozen, the frozen model they must be from")  # fmt: skip
    watch.add_argument("--draws", type=int, default=4_000)
    watch.add_argument("--seed", type=int, default=42)
    watch.add_argument("--exact", action="store_true",
                       help="in a new folder, take how good each team is to be known. A folder "
                       "goes on with the forecast it was begun with")  # fmt: skip
    watch.add_argument("--every", type=float, default=1.0, metavar="MINUTES")
    watch.add_argument("--until", metavar="TIME", help="with follow, the time to stop at")
    watch.add_argument("--as-of", dest="as_of", metavar="TIME",
                       help="with status, coverage or report, as of this time, and not now")  # fmt: skip
    watch.add_argument("--json", action="store_true", help="with report, as JSON")
    what = commands.add_parser(
        "studio", help="several things different in a season at once, each by itself and together"
    )
    what.add_argument("--sport", choices=("basketball", "soccer", "tennis", "football"),
                      help="an invented season (basketball)")  # fmt: skip
    what.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive instead")
    what.add_argument("--as-of", metavar="TIME", help="as it was known then")
    what.add_argument("--data", type=Path, default=Path(".data/nba"))
    what.add_argument("--plays", type=Path, nargs="+", default=[Path(".data/realtime/plays")])
    what.add_argument("--team", help="whom it is told of. The likeliest to win, if not given")
    _change_options(what)
    what.add_argument("--path", action="append", default=[], metavar="TEXT",
                      help="what happens in the knockout rounds, in words or in the language of "
                      "ask. May be given again")  # fmt: skip
    what.add_argument("--draws", type=int, default=4_000)
    what.add_argument("--seed", type=int, default=42)
    what.add_argument("--json", action="store_true", help="print it as the application has it")
    bench = commands.add_parser("bench", help="time the made-up NBA-format season on this machine")
    bench.add_argument("--draws", type=int, nargs="+", default=[1_000, 10_000, 100_000])
    bench.add_argument("--workers", type=int, default=1)
    return root


def _change_options(put) -> None:
    """What can be different in a season, for every command that takes it."""
    put.add_argument(
        "--force", action="append", default=[], metavar="FIXTURE=WAY",
        help="a game goes to a team, ends in a draw, or has a score, home side first: g1=3-1",
    )  # fmt: skip
    put.add_argument(
        "--without", action="append", default=[], metavar="PLAYER=TEAM", help="a player is missing"
    )
    put.add_argument(
        "--worth", action="append", default=[], metavar="PLAYER=NUMBER",
        help="how many points, or goals, a game the team is worse by without them. Below nothing "
        "for somebody who is back",
    )  # fmt: skip
    put.add_argument(
        "--games", type=int, help="for how many games. All that are left, if not given"
    )
    put.add_argument("--move", action="append", default=[], metavar="FIXTURE=TIME")
    put.add_argument("--cancel", action="append", default=[], metavar="FIXTURE")
    put.add_argument("--withdraw", action="append", default=[], metavar="TEAM")
    put.add_argument(
        "--counterfactual", action="store_true", help="a settled result may be changed"
    )


def _scenario_parser(commands) -> None:
    root = commands.add_parser("scenarios", help="keep, combine, compare and check named scenarios")
    actions = root.add_subparsers(dest="action", required=True)

    def action(name, text, **more):
        found = actions.add_parser(name, help=text, **more)
        found.add_argument("folder", type=Path, help="the workspace")
        return found

    new = action("new", "start a workspace on an invented season, or one of the NBA archive")
    new.add_argument("--size", choices=list(SIZES), default="four", help="; ".join(SIZES.values()))
    new.add_argument("--nba", metavar="YEAR", help="a season of the local NBA archive")
    new.add_argument("--as-of", metavar="TIME", help="the NBA season's cutoff")
    new.add_argument("--data", type=Path, default=Path(".data/nba"))
    new.add_argument("--scale", type=float, default=13.0)
    new.add_argument("--home", type=float, default=2.0)
    action("list", "the games to come, the scenarios kept and the runs on record")
    put = action("save", "keep a scenario under a name")
    put.add_argument("name")
    _change_options(put)
    both = action("combine", "several scenarios at once, under a new name")
    both.add_argument("name")
    both.add_argument("names", nargs="+")
    for found in (put, both):
        found.add_argument("--note", default="")
        found.add_argument(
            "--replace", action="store_true", help="the name may hold another already"
        )
    run = action("run", "play scenarios out and put the answers on record")
    side = action("compare", "set scenarios beside the season and each other, as a page")
    for found in (run, side):
        found.add_argument("names", nargs="*", help="every one kept, if none is named")
        found.add_argument("--draws", type=int, default=20_000)
        found.add_argument("--seed", type=int, default=42)
    side.add_argument("--focus", help="the team the page opens on")
    side.add_argument("--out", type=Path, required=True, help="the folder for the page and JSON")
    action("check", "make every run on record again and say whether it is the same")


def _seasons(args) -> tuple[list, str]:
    if args.command == "demo":
        from . import synthetic

        if args.size == "four":
            return [synthetic.four(days) for days in (7, 14)], "Invented teams and results."
        if args.size == "league":
            return [synthetic.league(played) for played in (20, 30)], (
                "Twenty invented clubs under the Premier League's rules. No match was ever played."
            )
        if args.size == "draw":
            return [synthetic.draw()], "An invented draw on the tennis tour's lines."
        return [synthetic.nba_format(days) for days in (45, 85)], (
            "Thirty invented teams under the NBA's rules. No game here was ever played."
        )
    from .nba import archive

    found = []
    for at in args.as_of:
        season = archive(args.data, args.season, as_of=at)
        provider = Strengths.learned(season, scale=args.scale, home=args.home)
        object.__setattr__(season, "provider", provider)
        found.append(season)
    return found, (
        "Real results to the cutoff, from an archive put together later. Chances are the "
        "repository's rating filter with the parameters shown. They have not been tested on "
        "how seasons end."
    )


SIZES = {
    "four": "four: four teams and a short postseason",
    "nba": "nba: thirty teams in the NBA's format",
    "league": "league: twenty soccer clubs and no postseason",
    "draw": "draw: a tennis knockout of 28",
}


def _aim(args) -> str:
    """What the demonstration asks of a team: the playoffs, staying up, or the title."""
    size = getattr(args, "size", "nba")
    return {"nba": "makes_playoffs", "league": "place:relegated"}.get(size, "champion")


def _asked(team, aim: str):
    return team.finishes(aim[6:]) if aim.startswith("place:") else getattr(team, aim)


def _peak_memory() -> str:
    try:
        import resource
    except ImportError:  # Windows
        return "unavailable"
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak /= 2**20 if sys.platform == "darwin" else 2**10
    return f"{peak:6.0f} MB"


def _bench(args) -> int:
    from .synthetic import nba_format

    season = nba_format()
    print(f"{platform.machine()} {platform.system()}, Python {platform.python_version()}")
    print(f"{len(season.remaining)} games left, then the postseason")
    first = None
    for draws in sorted(args.draws):
        began = time.perf_counter()
        future = season.simulate(draws, seed=42, workers=args.workers)
        took = time.perf_counter() - began
        peak = _peak_memory()
        same = first is None or (future._held["wins"][: len(first)] == first).all()
        first = future._held["wins"][: min(args.draws)].copy()
        print(
            f"{draws:>9,} draws {took:7.2f} s  peak {peak}  {future.id[:12]}"
            f"  first draws {'the same' if same else 'DIFFERENT'}"
        )
    return 0


def _night(args) -> int:
    from ...ledger import Ledger
    from .dashboard import gather
    from .dashboard import save as write
    from .night import archived, invented
    from .synthetic import four

    args.out.mkdir(parents=True, exist_ok=True)  # Before the work, if it cannot be written.
    began = time.perf_counter()
    tell = lambda text: print(f"{time.perf_counter() - began:6.0f} s  {text}", flush=True)  # noqa: E731
    with tempfile.TemporaryDirectory() as folder, Ledger(Path(folder) / "night.sqlite") as ledger:
        if args.day:
            night = archived(ledger, args.day, data=args.data, plays=args.plays)
        elif args.size == "four":
            night = invented(ledger, four(), games=2)
        else:
            night = invented(ledger)
        if args.focus:
            night.records.competition.team(args.focus)  # Refused now and not at the end.
        print(f"{night.title}, {len(night.games)} games\n{night.note}\n")
        projector = night.projector(draws=args.draws, seed=args.seed, keep=4)
        times = night.times(args.every)
        for n, at in enumerate(times):
            projector.at(at)
            if n % max(1, len(times) // 8) == 0:
                tell(f"projected {n + 1} of {len(times)}")
        body = gather(night, projector, together=args.together, focus=args.focus, tell=tell)
    print(f"\ndocument {body['id']}")
    for path in write(body, args.out).values():
        print(f"wrote {path}")
    return 0


def _year(args) -> int:
    from datetime import UTC, datetime, timedelta

    from ...ledger import Ledger
    from .chronicle import archived, gather, invented
    from .chronicle import save as write
    from .synthetic import nba_format

    until = None
    if args.until:
        until = datetime.fromisoformat(args.until).replace(tzinfo=UTC) + timedelta(days=1)
    args.out.mkdir(parents=True, exist_ok=True)  # Before the work, if it cannot be written.
    began = time.perf_counter()
    tell = lambda text: print(f"{time.perf_counter() - began:6.0f} s  {text}", flush=True)  # noqa: E731
    with tempfile.TemporaryDirectory() as folder, Ledger(Path(folder) / "year.sqlite") as ledger:
        if args.season:
            year = archived(ledger, args.season, data=args.data, plays=args.plays)
        else:
            year = invented(ledger, nba_format(-1) if args.size == "nba" else None)
        if args.focus:
            year.records.competition.team(args.focus)  # Refused now and not at the end.
        print(f"{year.title}, {len(year.days(args.every))} projections\n{year.note}\n")
        projector = year.projector(draws=args.draws, seed=args.seed, keep=2)
        body = gather(
            year, projector, every=args.every, look=args.look, focus=args.focus, until=until,
            workers=args.workers, tell=tell,
        )  # fmt: skip
        tell("done")
    for path in write(body, args.out).values():
        print(path)
    return 0


def _explore(args) -> int:
    from . import explorer

    args.out.mkdir(parents=True, exist_ok=True)  # Before the work, if it cannot be written.
    real = {}
    if args.nba:
        real["basketball"] = explorer.basketball(
            args.data, args.nba, plays=args.plays, as_of=args.as_of, games=args.games
        )
    if args.soccer:
        real["soccer"] = explorer.soccer(args.soccer, as_of=args.as_of, games=args.games)
    if args.tennis:
        real["tennis"] = explorer.tennis(args.tennis, games=args.games)
    if args.football:
        real["football"] = explorer.football(args.football, games=args.games)
    shown = real or explorer.invented(args.sports, size=args.size, games=args.games)
    body = explorer.gather(shown, draws=args.draws, seed=args.seed, tell=print)
    print(f"\ndocument {body['id']}")
    for path in explorer.save(body, args.out).values():
        print(f"wrote {path}")
    return 0


def _people(args) -> int:
    from . import people

    if args.as_of and not args.nba:
        raise ValueError("--as-of reads the archive. Give the season with --nba")
    args.out.mkdir(parents=True, exist_ok=True)  # Before the work, if it cannot be written.
    if args.nba:
        book = people.basketball(args.data, args.nba, plays=args.plays, as_of=args.as_of)
    else:
        book = people.invented()
    body = people.gather(book, teams=args.team, days=args.days)
    held = body["book"]
    print(f"{held['lines']:,} lines, {held['reports']:,} reports, {held['lineups']:,} games with "
          f"lineups, {len(held['unsound'])} left out as unsound")  # fmt: skip
    print(f"document {body['id']}")
    for path in people.save(body, args.out).values():
        print(f"wrote {path}")
    return 0


def _pairs(texts) -> dict:
    found = {}
    for text in texts:
        key, sign, value = text.partition("=")
        if not (key and sign and value):
            raise ValueError(f"{text!r} is not a pair with = between")
        if key in found:
            raise ValueError(f"{key} is given twice")
        found[key] = value
    return found


def _way(text: str):
    """How a game goes, as it is typed: a team, a draw or a score."""
    from .snapshot import Result

    home, dash, away = text.partition("-")
    if dash and home.isdecimal() and away.isdecimal():
        return Result.score(int(home), int(away))
    return None if text == "draw" else text


def _changes(args) -> dict:
    """What was typed of a season that is different, as a scenario is made of it."""
    return dict(
        force={k: _way(v) for k, v in _pairs(args.force).items()},
        unavailable=_pairs(args.without), duration_games=args.games, move=_pairs(args.move),
        cancel=args.cancel, withdrawn=args.withdraw, counterfactual=args.counterfactual,
        worth={k: float(v) for k, v in _pairs(args.worth).items()},
    )  # fmt: skip


def _studio(args) -> int:
    """Several things different at once: each by itself, all of them, and a way through the rounds."""
    from .application import Application
    from .places import archived, invented
    from .studio import words
    from .workspace import Scenario

    if args.nba and args.sport:
        raise ValueError("give one of --nba and --sport")
    with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
        place = (
            archived(Path(folder) / "nba.sqlite", args.nba, data=args.data, plays=args.plays)
            if args.nba else invented(folder, (args.sport or "basketball",))[0]
        )  # fmt: skip
        cleanup.callback(place.close)
        app = Application([place], folder=None, patience=None)
        asked = {"draws": args.draws, "seed": args.seed}
        if args.as_of:
            asked["cutoff"] = args.as_of
        season = app.world(app.select(asked)).season
        put = _changes(args)
        put = Scenario.of(season, **put) if any(put.values()) else Scenario()
        s = app.select({**asked, "scenario": put.to_dict()})
        told = app.answer("studio", s, team=args.team, path=json.dumps(args.path))
        if args.json:
            print(json.dumps(told))
        else:
            print(words(told["data"], lambda t: season.competition.team(t).name or t))
            if not put and season.remaining:
                print("\nThe next games, by the name to give them here:\n")
                for f in season.remaining[:10]:
                    day = season.day(f) if f.starts else "no date"
                    print(f"- {f.id}: {f.away} at {f.home}, {day}")
    return 0


def _recipe(told: dict):
    """The season a workspace was started on, found again from what it was made of."""
    if told.get("command") not in ("demo", "nba"):
        raise ValueError("this workspace was started in code. Open it there, with its rules")
    given = {**told, "data": Path(told.get("data", ".data/nba"))}
    seasons, note = _seasons(argparse.Namespace(**given))
    return seasons[-1], note


def _scenarios(args) -> int:
    from .workspace import Workspace
    from .workspace import save as write

    if args.action == "new":
        if args.nba:
            if not args.as_of:
                raise ValueError("give the NBA season's cutoff with --as-of")
            told = {"command": "nba", "season": args.nba, "as_of": [args.as_of],
                    "data": str(args.data), "scale": args.scale, "home": args.home}  # fmt: skip
        else:
            told = {"command": "demo", "size": args.size}
        season, note = _recipe(told)
        work = Workspace.start(args.folder, season, recipe={**told, "note": note})
        print(f"{note}\n{season}\nstarted {args.folder}")
        return 0
    work = _open(args.folder)
    if args.action == "list":
        for f in work.season.remaining:
            print(
                f"{f.id:<14} {work.season.day(f) if f.starts else 'no date'}  {f.away} at {f.home}"
            )
        for name in work.names:
            print(f"\n{name}  {work.scenario(name).id[:12]}")
            print("".join(f"  {text}\n" for text in work.scenario(name).says(work.season)), end="")
        print(f"\n{len(work.runs())} runs on record")
    elif args.action == "save":
        work.save(
            args.name, note=args.note, replaced=args.replace, **_changes(args)
        )  # fmt: skip
        print(f"{args.name}  {work.scenario(args.name).id}")
    elif args.action == "combine":
        held = work.combine(args.name, *args.names, note=args.note, replaced=args.replace)
        print(f"{args.name}  {held.id}")
    elif args.action == "run":
        for name in args.names or work.names:
            body = work.run(name, draws=args.draws, seed=args.seed)
            print(f"\n{name}  run {body['run_id'][:12]}")
            for team, asked in body["teams"].items():
                for what, told in asked.items():
                    if told["clear"]:
                        print(f"  {team:<14} {what:<18} {told['now']:8.3f} to {told['value']:8.3f}"
                              f"  ({told['change']:+.3f}, error {told['error']:.3f})")  # fmt: skip
        print("\nOnly changes that stand three standard errors out are listed.")
    elif args.action == "compare":
        args.out.mkdir(parents=True, exist_ok=True)
        body = work.gather(*args.names, focus=args.focus, draws=args.draws, seed=args.seed)
        print(f"document {body['id']}")
        for path in write(body, args.out).values():
            print(f"wrote {path}")
    else:
        checks = work.check()
        for c in checks:
            print(f"{c.run[:12]}  {', '.join(c.names) or 'no name now'}  "
                  f"{'the same' if c.same else '; '.join(c.reasons)}")  # fmt: skip
        print(f"{sum(c.same for c in checks)} of {len(checks)} came out the same")
        return 0 if all(c.same for c in checks) else 1
    return 0


def _world(args, questions):
    """What the questions are to be answered from, with nothing loaded that none of them needs."""
    from .ask import World, demo

    given = [args.size, args.workspace, args.nba]
    if sum(x is not None for x in given) > 1:
        raise ValueError("give one of --size, --workspace and --nba")
    how = dict(draws=args.draws, seed=args.seed)
    if not any(given):
        return demo(**how)
    if args.workspace:
        work = _open(args.workspace)
        return World(future=work.future(**how), workspace=work)
    if args.size:
        season, _ = _recipe({"command": "demo", "size": args.size})
        return World(future=season.simulate(**how))
    if not args.as_of:
        raise ValueError("give the NBA season's cutoff with --as-of")
    told = {"command": "nba", "season": args.nba, "as_of": [args.as_of],
            "data": str(args.data), "scale": args.scale, "home": args.home}  # fmt: skip
    season, _ = _recipe(told)
    world = World(future=season.simulate(**how))
    if any(q.ask == "rate" or q.ask.startswith("past") for q in questions):
        from ..analytics import history
        from ..rules import BASKETBALL_RULES
        from .people import basketball

        world.book = basketball(args.data, args.nba, plays=args.plays, as_of=args.as_of)
        games = [floor.actions for floor in world.book.floors.values()]
        world.history = history(BASKETBALL_RULES, games)
    return world


def _drill(args) -> int:
    """Run invented nights through a service with trouble. Returns 0 only if all that must hold does."""
    from contextlib import nullcontext

    from ...ledger import Ledger
    from .drill import TROUBLES, Drill, asking, small, stretch

    make, how = small if args.size == "four" else stretch, dict(games=args.games, days=args.days)
    troubles = TROUBLES if args.trouble == "all" else ()
    with Drill(
        args.folder, make(Ledger(":memory:"), **how), troubles=troubles, draws=args.draws
    ) as d:
        with asking(d, (make, how)) if args.questions else nullcontext():
            d.run(args.minutes)
        if d.clock() < d.night.end:
            print(f"stopped at minute {d.minute:.0f}. Run it again to go on")
            return 0
        found = d.checks()
        if not args.json:
            print("\n".join([f"{d.night.title}, {d.lives} lives of the program",
                             *(f"  {t}" for t in troubles)]))  # fmt: skip
            print("\n".join(f"{'no ' if v else 'yes'} {k}{': ' + v if v else ''}"
                            for k, v in found.items()))  # fmt: skip
            print(d.coverage())
        _figures(args, d.clock())
        return int(any(found.values()))


def _figures(args, now) -> int:
    from .operations import operations, page

    told = operations(args.folder, now)
    if args.html is not None:
        args.html.write_text(page(told), encoding="utf-8")
    print(json.dumps(told.to_dict()) if args.json else told)
    return int(told.state == "none")


def _by_name(args, places: list) -> list:
    """The places with the forecast that was asked for, or each with its own."""
    from .places import doubting, exactly

    if args.doubt and args.exact:
        raise ValueError("give one of --doubt and --exact")
    return doubting(places) if args.doubt else exactly(places) if args.exact else places


def _app(args) -> int:
    """Serve every page as one application, or print one view of it."""
    from .application import Application
    from .places import archived, evening, invented, keep
    from .server import _given, serve

    keep(args.cache)
    asked = dict(a.partition("=")[::2] for a in args.asked)
    if (args.select or asked) and not args.view:
        raise ValueError("--select and --with go with --view")
    if args.keep_edition and (args.view != "edition" or not args.editions):
        raise ValueError("--keep-edition goes with --view edition and --editions")
    if (args.frozen and not (args.nba or args.watch)) or (args.bundle and not args.frozen):
        raise ValueError("--frozen goes with --nba or --watch, and --bundle with --frozen")
    if (args.doubt or args.exact) and args.watch:
        raise ValueError("--doubt and --exact do not go with --watch: a watch goes on with the "
                         "forecast it was begun with, and what it published could not be made "
                         "again with another")  # fmt: skip
    if (args.points or args.competition or args.season) and not args.file:
        raise ValueError("--points, --competition and --season go with --file")
    if (args.level or args.adjust) and not args.file:
        raise ValueError("--level and --adjust go with --file")
    if args.file and (args.doubt or args.exact):
        raise ValueError("--doubt and --exact do not go with --file: its forecast always keeps the "
                         "doubt about each side")  # fmt: skip
    with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
        files, opener = dict(data=args.data, plays=args.plays), None
        if sum(map(bool, (args.file, args.nba, args.night, args.sport, args.recorded,
                          args.watch))) > 1:  # fmt: skip
            raise ValueError("give one of --nba, --night, --recorded, --watch and --sport, "
                             "or --file")  # fmt: skip
        if args.file:
            from . import own

            rows, lines = own.read(args.file)
            places = [own.place(rows, lines=lines, points=args.points or "1-0-0",
                                competition=args.competition or "", season=args.season or "",
                                name=args.file.name, level=args.level or "", adjust=args.adjust,
                                tell=lambda said: print(said, file=sys.stderr))]  # fmt: skip
        elif args.watch:
            from . import recorded
            from .current import forecast
            from .published import latest

            own = forecast(args.watch)

            def opener(into):
                return recorded.nba(into, data=args.data, forecast=own)

            places = [opener(latest(args.watch, Path(folder) / "pin"))]
        elif args.recorded:
            from . import recorded

            places = [recorded.nba(args.recorded, data=args.data)]
        elif args.nba:
            places = [archived(Path(folder) / "nba.sqlite", args.nba, **files)]
        elif args.night:
            places = [evening(Path(folder) / "night.sqlite", args.night, **files)]
        else:
            places = invented(folder, args.sport or ("basketball", "soccer", "tennis", "football"))
        frozen = {}
        if args.frozen:
            from .frozen import Frozen

            frozen[places[0].key] = Frozen.read(args.frozen, bundle=args.bundle)
        places = _by_name(args, places)
        for place in places:
            cleanup.callback(place.close)
        app = Application(places, folder=args.keep, studies=args.studies, service=args.service,
                          patience=None if args.view else 0.8, editions=args.editions,
                          frozen=frozen, watch=args.watch, opener=opener,
                          measured=args.measured)  # fmt: skip
        if not args.view:
            if args.file:
                app.world(app.select())  # The first page is there at once.
            serve(app, args.port)
            return 0
        selection = app.select(json.loads(args.select) if args.select else None)
        told = app.answer(args.view, selection, **_given(args.view, asked))
        if args.keep_edition:
            told["kept"] = str(app.editions.keep(told["data"]))
        print(json.dumps(told))
    return 0


def _leagues(args, folder=None) -> list[str]:
    """The leagues of the soccer archive that were asked for: England's where none was."""
    from .soccer import COUNTRIES

    asked = args.league or ["england"]
    return list(COUNTRIES if "all" in asked else dict.fromkeys(asked))


def _soccer(args) -> list[tuple]:
    """Each league that was asked for, as a few words another process can open it by. England's
    is named as it always was, so what was kept of it is found again."""
    if not args.soccer:
        if args.league:
            raise ValueError("--league goes with the soccer archive")
        return []
    return [("soccer", str(args.soccer), *(() if c == "england" else (c,)))
            for c in _leagues(args)]  # fmt: skip


def _travel(args) -> int:
    """Serve one or more seasons gone by, each behind a clock. See ``travel``."""
    from .places import archived, exactly, invented, keep, slam, soccer_leagues
    from .server import serve
    from .travel import Traveller

    keep(args.cache)
    if not (args.nba or args.recorded or args.soccer or args.tennis or args.sport):
        raise ValueError("give --nba, --recorded, --soccer, --tennis or --sport")
    if args.nba and args.recorded:
        raise ValueError("give --nba or --recorded, and not both: they are one competition")
    with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
        places = []
        for year in dict.fromkeys(args.nba):
            places.append(archived(Path(folder) / f"nba-{year}.sqlite", year, data=args.data,
                                   plays=args.plays))  # fmt: skip
        if args.recorded:
            from . import recorded

            places.append(recorded.nba(args.recorded, data=args.data))
        if args.league and not args.soccer:
            raise ValueError("--league goes with --soccer")
        if args.soccer:
            places += soccer_leagues(Path(folder), args.soccer, _leagues(args))
        if args.tennis:
            places.append(slam(Path(folder) / "tennis.sqlite", args.tennis))
        if args.sport:
            places += invented(Path(folder) / "invented", args.sport)
        if args.exact:
            places = exactly(places)
        for place in places:
            cleanup.callback(place.close)
        cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"] if args.cases else ()
        serve(Traveller(places, folder=args.keep, patience=0.8, cases=cases,
                        measured=args.measured), args.port)  # fmt: skip
    return 0


def _gone(args, folder: Path) -> list:
    """The seasons gone by that were asked for, as ``travel`` has them."""
    from .places import archived, invented, slam, soccer_leagues

    places = [archived(folder / f"nba-{year}.sqlite", year, data=args.data, plays=args.plays)
              for year in dict.fromkeys(args.past_nba)]  # fmt: skip
    if args.league and not args.past_soccer and not getattr(args, "auto", False):
        raise ValueError("--league goes with --past-soccer")
    if args.past_soccer:
        places += soccer_leagues(folder, args.past_soccer, _leagues(args))
    if args.past_tennis:
        places.append(slam(folder / "tennis.sqlite", args.past_tennis))
    if args.past_sport:
        places += invented(folder / "invented", args.past_sport)
    return places


def _looked(args, folder: Path, soccer=None, tennis=None) -> tuple:
    """What is kept here of the season that is on, the one taken, and a way to the seasons gone
    by."""
    from . import sources

    held = dict(data=args.data, plays=args.plays)
    seen = sources.on(folder / "found", service=args.service or sources.SERVICE,
                      follower=args.follower or sources.FOLLOWER, **held)  # fmt: skip
    pick = sources.taken(seen)
    apart = [str(pick.place.records.competition.season)] if pick else []

    def gone() -> list:
        return sources.gone(folder / "found", apart=apart, soccer=soccer or sources.SOCCER,
                            tennis=tennis or sources.TENNIS, **held)  # fmt: skip

    return seen, pick, gone


def _found(args, folder: Path) -> tuple:
    """The places predict takes where it is left to find them: what is on, the moment it is read
    up to, the seasons gone by, and what is said of the choice."""
    from . import sources

    seen, pick, gone = _looked(args, folder, args.past_soccer, args.past_tennis)
    if pick is None:
        raise ValueError("no records of anything that is on can be used here.\n"
                         + sources.words(sources.told(seen, None)(datetime.now().astimezone())))  # fmt: skip
    past = gone()
    # Records that end with games of which nothing was heard are read up to the last noon at
    # which nothing was missing. An archive is, by the desk itself.
    now = args.now or (pick.at if pick.at != pick.place.end and not pick.place.rebuilt else None)
    places = _gone(args, folder) if args.past_nba or args.past_sport else None
    if places is None:
        places = [f.open() for f in past if f.usable]
    return [pick.open()], now, places, sources.told(seen, pick, past)


def _sources(args) -> int:
    from . import sources

    with tempfile.TemporaryDirectory() as folder:
        seen, pick, gone = _looked(args, Path(folder), args.soccer, args.tennis)
        body = sources.told(seen, pick, gone())(datetime.now().astimezone())
        print(json.dumps(body, indent=1) if args.json else sources.words(body))
    return 0 if pick else 1


def _predict(args) -> int:
    """One place to predict from: what is on, what is next, whole seasons and seasons gone by."""
    from .beliefs import chance
    from .places import archived, invented, keep
    from .predict import Desk, words
    from .server import serve
    from .travel import Traveller

    keep(args.cache)
    if sum(map(bool, (args.nba, args.sport, args.recorded, args.watch, args.auto))) > 1:
        raise ValueError("give one of --nba, --recorded, --watch, --auto and --sport")
    if (args.service or args.follower) and not args.auto:
        raise ValueError("--service and --follower go with --auto")
    once = bool(args.call or args.show or args.list or args.json)
    if not once and (args.day or args.team):
        raise ValueError("--day and --team go with --call, --show, --list or --json")
    if args.why and len(args.call) != 1:
        raise ValueError("--why goes with one --call")
    said = []
    for what, text in args.call:
        low, high = chance(text)
        if low != high:
            raise ValueError("a chance of something to come is one number")
        said.append({"do": "call", "text": what, "chance": low, "why": args.why})
    said += [{"do": "show", "text": what} for what in args.show]
    with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
        files, folder = dict(data=args.data, plays=args.plays), Path(folder)
        now, source, gone = args.now, None, None
        if args.auto:
            places, now, gone, source = _found(args, folder)
        elif args.watch or args.recorded:
            from . import recorded
            from .current import forecast
            from .published import latest

            if args.watch:
                snapshot = latest(args.watch, folder / "pin")
                places = [recorded.nba(snapshot, data=args.data, forecast=forecast(args.watch))]
            else:
                places = [recorded.nba(args.recorded, data=args.data)]
        elif args.nba:
            places = [archived(folder / "nba.sqlite", args.nba, **files)]
        else:
            places = invented(folder / "now", args.sport or ("basketball", "soccer", "tennis",
                                                             "football"))  # fmt: skip
        gone, wait = _gone(args, folder) if gone is None else gone, None if once else 0.8
        for place in (*places, *gone):
            cleanup.callback(place.close)
        past = (
            Traveller(gone, folder=args.keep, patience=wait, measured=args.measured)
            if gone
            else None
        )
        app = Desk(places, past=past, now=now, folder=args.keep, patience=wait,
                   measured=args.measured, source=source)  # fmt: skip
        if not once:
            serve(app, args.port)
            return 0
        app.acts(said)
        told = app.answer("predict", app.select({"draws": args.draws, "seed": args.seed}),
                          day=args.day, team=args.team)  # fmt: skip
        if args.json:
            print(json.dumps(told))
        else:
            place = places[0]
            rules = place.records.competition
            print(words(told["data"], lambda t: place.names.get(t) or rules.team(t).name or t))
    return 0


def _yardstick(args) -> int:
    """Put the same questions to seasons gone by, and say what came of the answers."""
    from . import yardstick

    asked = [("nba", args.nba, str(args.data), [])] if args.nba else []
    asked += [*_soccer(args), *([("tennis", str(args.tennis))] if args.tennis else [])]
    asked += [("invented", sport) for sport in args.sport]
    if not asked:
        raise ValueError("give --nba, --soccer, --tennis or --sport")
    if args.paper and (args.answers or args.into):
        raise ValueError("--paper only writes the questions, and scores nothing")
    if args.most is not None and args.most < 1:
        raise ValueError("--most is at least 1")
    others = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in args.answers}
    if len(others) < len(args.answers) or set(others) & {yardstick.FORECAST, *yardstick.BESIDE}:
        raise ValueError("each file of answers is called by a name of its own")
    for n, recipe in enumerate(asked):
        with tempfile.TemporaryDirectory() as folder:
            if args.paper:
                place = yardstick.opened(recipe, Path(folder))
                args.paper.mkdir(parents=True, exist_ok=True)
                path = args.paper / f"{place.sport}-{place.competition}.json"
                with path.open("x", encoding="utf-8") as out:
                    json.dump(yardstick.paper(place), out, indent=1)
                print(path)
                continue
            place, issued = yardstick.season(
                recipe, Path(folder), draws=args.draws, seed=args.seed, workers=args.workers,
                cache=args.cache, most=args.most, tell=lambda s: print(s, file=sys.stderr),
            )  # fmt: skip
            more = {k: yardstick.read(told, place) for k, told in others.items()}
            graded = yardstick.grade(issued, place, {k: v for k, v in more.items() if v})
            print(("\n" if n else "") + yardstick.words(graded))
            if args.into:
                print(f"\n  kept in {yardstick.saved(args.into, issued, graded)}")
    return 0


def _years(args) -> list[tuple]:
    """Seasons of the NBA's archive, each once."""
    plays = [str(p) for p in args.plays]
    return [("nba", year, str(args.data), plays) for year in dict.fromkeys(args.nba)]


def _reach(args) -> int:
    """Count what was kept of whole seasons by how far ahead it was. It makes no forecast."""
    from . import reach

    given = [bool(args.nba), args.soccer is not None, args.sport is not None]
    if sum(given) != 1:
        raise ValueError("give --nba, --soccer or --sport, and one of them")
    if args.soccer and len(_leagues(args)) != 1:
        raise ValueError("how far ahead is counted of one league at a time")
    asked = _years(args) if args.nba else [
        _soccer(args)[0] if args.soccer else ("invented", args.sport)]  # fmt: skip
    body = reach.look(asked, args.kept, args.into, draws=args.draws, seed=args.seed, code=args.code,
                      partly=args.partly, tell=lambda s: print(s, file=sys.stderr))  # fmt: skip
    print(reach.words(body))
    return 0


def _trust(args) -> int:
    """Say what was counted of every kind of question, or count what replays kept of some seasons.
    It makes no forecast."""
    from . import trust

    asked = _years(args)
    asked += [*_soccer(args), *([("tennis", str(args.tennis))] if args.tennis else [])]
    asked += [("invented", sport) for sport in args.sport]
    if not asked:
        if args.kept or args.into:
            raise ValueError("--from and --into go with --nba, --soccer, --tennis or --sport")
        print(trust.words(trust.read(args.measured or trust.MEASURED)))
        return 0
    if args.measured or not (args.kept and args.into):
        raise ValueError("to count seasons, give --from and --into, and not --measured")
    if args.workers < 1:
        raise ValueError("--workers is at least 1")
    body = trust.count(asked, args.kept, draws=args.draws, seed=args.seed, code=args.code,
                       workers=args.workers, tell=lambda s: print(s, file=sys.stderr))  # fmt: skip
    trust.write(args.into, body)
    print(trust.words(body))
    return 0


def _dynamics(args) -> int:
    """Count ranges of wins with strengths that move, beside the forecast that takes them to be
    known. Development: it changes no forecast, and fetches nothing."""
    from . import dynamics

    asked = _years(args)
    if not asked:
        raise ValueError("give seasons with --nba: two at least, since a pace is chosen by others")
    if not args.kept:
        raise ValueError("give --from, the folder replays kept the seasons' moments in")
    if args.workers < 1:
        raise ValueError("--workers is at least 1")
    body = dynamics.count(asked, args.kept, args.into, draws=args.draws, seed=args.seed,
                          code=args.code, workers=args.workers, most=args.most,
                          tell=lambda s: print(s, file=sys.stderr))  # fmt: skip
    print(dynamics.words(body))
    return 0


def _replays(args) -> int:
    """Replay whole seasons by the code as it is, and hold what was said to what came. 1 where
    something did not hold that is to hold whatever came."""
    from . import replays

    asked = _years(args)
    asked += [*_soccer(args), *([("tennis", str(args.tennis))] if args.tennis else [])]
    asked += [("invented", sport) for sport in args.sport]
    if not asked:
        raise ValueError("give --nba, --soccer, --tennis or --sport")
    if min(args.workers, args.draws, 1 if args.most is None else args.most) < 1:
        raise ValueError("--workers, --draws and --most are at least 1")
    body = replays.run(
        asked, args.into, draws=args.draws, seed=args.seed, workers=args.workers, most=args.most,
        tell=lambda s: print(s, file=sys.stderr),
    )  # fmt: skip
    if args.every is not None and body["sound"] and not body["made"]:
        print(f"{body['finished']}: nothing has changed, and all of it is there")
    else:
        print(replays.words(body))
    return 0 if body["sound"] else 1


def _over_and_over(args) -> int:
    """The same command every so often, each time in a process of its own, so that it is always the
    code as it then is. One that finds nothing changed has nothing to make."""
    if args.every < 0:
        raise ValueError("--every is a number of minutes")
    once = [sys.executable, "-m", "statseye.engine.season", *args.given, "--every", "0"]
    try:
        while True:
            begun = time.monotonic()
            subprocess.run(once, check=False)  # noqa: S603
            time.sleep(max(1.0, args.every * 60 - (time.monotonic() - begun)))
    except KeyboardInterrupt:
        return 0


def _issue(args) -> int:
    """Issue editions on a schedule: once now, or by the clock until stopped. With ``--at``,
    replay a time gone by, or a span, into ``replay/`` in the folder, apart from what is
    published. Prints what each run did, one line each."""
    from .application import Application
    from .issue import Issuer
    from .places import archived, evening, invented, keep

    keep(args.cache)
    if sum(map(bool, (args.nba, args.night, args.sport, args.recorded))) != 1:
        raise ValueError("give one of --nba, --night, --recorded and --sport")
    if args.recorded and not args.at:
        raise ValueError("a snapshot is of a time gone by: replay it with --at")
    if args.until and not args.at:
        raise ValueError("--until goes with --at")
    if args.follow and args.at:
        raise ValueError("--follow runs by the clock, so it goes without --at")
    if (args.frozen and not args.nba) or (args.bundle and not args.frozen):
        raise ValueError("--frozen goes with --nba, and --bundle with --frozen")
    if not args.every > 0:
        raise ValueError("--every is a number of minutes above 0")
    with tempfile.TemporaryDirectory() as folder, ExitStack() as cleanup:
        files = dict(data=args.data, plays=args.plays)
        if args.recorded:
            from . import recorded

            places = [recorded.nba(args.recorded, data=args.data)]
        elif args.nba:
            places = [archived(Path(folder) / "nba.sqlite", args.nba, **files)]
        elif args.night:
            places = [evening(Path(folder) / "night.sqlite", args.night, **files)]
        else:
            places = invented(folder, (args.sport,))
        frozen = {}
        if args.frozen:
            from .frozen import Frozen

            frozen[places[0].key] = Frozen.read(args.frozen, bundle=args.bundle)
        places = _by_name(args, places)
        for place in places:
            cleanup.callback(place.close)
        app = Application(places, patience=None, editions=args.editions, frozen=frozen)
        issuer = Issuer(app, args.editions, draws=args.draws, seed=args.seed,
                        replay=bool(args.at))  # fmt: skip
        if args.follow:
            issuer.follow(every=60 * args.every)
            return 0
        at = instant(args.at) if args.at else None
        end = instant(args.until) if args.until else at
        if args.recorded and end > places[0].end:
            raise ValueError(f"the snapshot was copied at {places[0].end:%Y-%m-%dT%H:%M:%SZ}: "
                             "replay no later than that")  # fmt: skip
        while True:
            print(json.dumps(issuer.run(at)), flush=True)
            if at is None or at >= end:
                return 0
            at = min(at + timedelta(minutes=args.every), end)


def _current(args) -> int:
    """Keep predictions current from the recorded NBA service, read only, or read what was made
    and how it was delivered. Prints one JSON line, or, following, one for each tick that did
    anything but find nothing new: every tick is written down in the watch's folder."""
    from . import recorded
    from .current import Watch, forecast

    if args.bundle and not args.frozen:
        raise ValueError("--bundle goes with --frozen")
    if args.as_of and args.action not in ("status", "coverage", "report"):
        raise ValueError("--as-of goes with status, coverage and report")
    if args.json and args.action != "report":
        raise ValueError("--json goes with report: the others are JSON already")
    if args.until and args.action != "follow":
        raise ValueError("--until goes with follow")
    if not args.every > 0:
        raise ValueError("--every is a number of minutes above 0")
    frozen = None
    if args.frozen:
        from .frozen import reread

        frozen = reread(args.frozen, bundle=args.bundle)
        frozen()  # Read once before anything else, so that what is wrong with it is said now.
    own = None if args.exact else "doubted"
    if (args.into / "watch.json").is_file():
        own = forecast(args.into)
        if args.exact and own is not None:
            raise ValueError(f"{args.into} was begun with the doubt about each team kept. Begin "
                             "another folder with --exact")  # fmt: skip
    watch = Watch(args.service, args.follower, args.into, frozen=frozen, draws=args.draws,
                  seed=args.seed, forecast=own,
                  opener=lambda into: recorded.nba(into, data=args.data, forecast=own))  # fmt: skip
    if args.action == "follow":
        try:
            watch.follow(every=60 * args.every, until=instant(args.until) if args.until else None,
                         say=lambda c: print(json.dumps(c, sort_keys=True), flush=True))  # fmt: skip
        except KeyboardInterrupt:
            pass  # Stopped by hand: every tick that ended is written down.
        return 0
    as_of = instant(args.as_of) if args.as_of else None
    if args.action == "report":
        from . import nightly

        told = nightly.report(watch, as_of)
        print(json.dumps(told, sort_keys=True) if args.json else nightly.text(told))
        return 0
    found = {"tick": watch.tick, "status": lambda: watch.status(as_of),
             "coverage": lambda: watch.coverage(as_of)}[args.action]()  # fmt: skip
    print(json.dumps(found, sort_keys=True), flush=True)
    return 0


def _service(args) -> int:
    """Run the invented night, or tell how a service is. Looking returns 0 only if all is well."""
    from .service import incidents, look, rehearsal

    if args.action == "drill":
        return _drill(args)
    if args.action == "figures":
        return _figures(args, None)
    if args.action == "rehearse":
        service, night = rehearsal(args.folder, draws=args.draws)
        end = night.end + timedelta(minutes=10)
        if args.minutes is not None:
            end = min(end, service.clock() + timedelta(minutes=args.minutes))
        with service:
            service.run(end)
        found = look(args.folder, service.clock())
        print(json.dumps(found.to_dict()) if args.json else found)
        return 0
    if args.action == "incidents":
        for i in incidents(args.folder):
            line = f"{i['at']}  {i['kind']:<9}  {i['about']}  {i['why']}".rstrip()
            print(json.dumps(i) if args.json else line)
        return 0
    found = look(args.folder)
    print(json.dumps(found.to_dict()) if args.json else found)
    return 0 if found.well else 1


def _live(args) -> int:
    """Run the season on live nights, or tell how it went. Looking returns 0 only if all is well."""
    from datetime import UTC, datetime

    from . import live
    from .service import look

    if args.action == "look":
        found = look(args.folder / "service")
        print(json.dumps(found.to_dict()) if args.json else found)
        return 0 if found.well else 1
    if args.action == "report":
        found = live.report(args.folder, args.follower)
        print(json.dumps(found, indent=1) if args.json else live.text(found))
        return 0
    from .places import keep

    live.started_at(args.follower)  # Said before the archive is read, as it is quicker to put right.
    keep(args.cache)
    night = live.prepare(args.folder, args.follower, data=args.data, year=args.year,
                         exact=args.exact)  # fmt: skip
    live.started(args.folder, datetime.now(UTC), **{k: str(v) if isinstance(v, Path) else v
                                                    for k, v in vars(args).items()})  # fmt: skip
    try:
        until = None
        if args.hours is not None:
            until = datetime.now(UTC) + timedelta(hours=args.hours)
        running = live.service(
            night, draws=args.draws, seed=args.seed, gap=args.gap, most=args.keep_mb * 2**20
        )
        with running:
            running.run(until)
    finally:
        night.close()
    return 0


def _reliability(args) -> int:
    """Every sport through the service. Returns 0 only if everything held."""
    from . import reliability

    if (args.live is None) != (args.follower is None):
        raise ValueError("--live and --follower go together")
    found = reliability.report(
        args.out, args.sport or reliability.SPORTS, days=args.days, draws=args.draws,
        live=args.live, follower=args.follower,
    )  # fmt: skip
    print(json.dumps(found, indent=1) if args.json else reliability.text(found))
    return 0 if found["held"] else 1


def _ask(args) -> int:
    from .ask import ask, early

    if not args.question and not args.names:
        raise ValueError("ask something, or pass --names to see what can be asked")
    questions = [early(text) for text in args.question]  # Read before anything is loaded.
    world = _world(args, [q for q in questions if q is not None])
    if args.names:
        for title, held in world.vocabulary().items():
            print(title)
            for name, what in held.items():
                print(f"  {name:<44} {what}".rstrip())
    for answer in [ask(world, text) for text in args.question]:  # All of them, or none.
        print(json.dumps(answer.to_dict(), sort_keys=True) if args.json else f"{answer}\n")
    return 0


def _open(folder):
    from .workspace import Workspace

    season, _ = _recipe(Workspace.look(folder)["recipe"])
    return Workspace.open(folder, season.competition, season.provider)


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    args.given = list(sys.argv[1:] if argv is None else argv)
    try:
        return _run(args)
    except KeyboardInterrupt:
        if not getattr(args, "file", None):
            raise
        print("stopped", file=sys.stderr)  # Learning from a file can take a while.
        return 130
    except (Unsupported, ValueError, KeyError, OSError) as why:
        # Said on one line: what is missing and what to pass, not where it was noticed.
        text = why.args[0] if isinstance(why, KeyError) else why
        print(f"refused: {text}", file=sys.stderr)
        return 2


def _run(args) -> int:
    if args.command == "bench":
        return _bench(args)
    if args.command == "night":
        return _night(args)
    if args.command == "year":
        return _year(args)
    if args.command == "explore":
        return _explore(args)
    if args.command == "people":
        return _people(args)
    if args.command == "scenarios":
        return _scenarios(args)
    if args.command == "ask":
        return _ask(args)
    if args.command == "service":
        return _service(args)
    if args.command == "live":
        return _live(args)
    if args.command == "reliability":
        return _reliability(args)
    if args.command == "app":
        return _app(args)
    if args.command == "travel":
        return _travel(args)
    if args.command == "predict":
        return _predict(args)
    if args.command == "trust":
        return _trust(args)
    if args.command == "rehearse":
        from . import rehearsal

        print(json.dumps(rehearsal.run(args.into, args.at, score=args.score), indent=2))
        return 0
    if args.command == "dynamics":
        return _dynamics(args)
    if args.command == "studio":
        return _studio(args)
    if args.command == "reach":
        return _reach(args)
    if args.command == "yardstick":
        return _yardstick(args)
    if args.command == "replays":
        return _over_and_over(args) if args.every else _replays(args)
    if args.command == "issue":
        return _issue(args)
    if args.command == "current":
        return _current(args)
    if args.command == "sources":
        return _sources(args)
    if args.command == "snapshot":
        from .recorded import snapshot

        print(json.dumps(snapshot(args.service, args.follower, args.into), indent=1))
        return 0
    seasons, note = _seasons(args)
    how = dict(draws=args.draws, seed=args.seed, workers=args.workers)
    how["partial"] = args.partial
    futures = []
    for season in seasons:
        # One fixture can be unresolved at one cutoff and still to come at another.
        play = [f.id for f in season.fixtures if f.id in args.play and f.status == "unresolved"]
        futures.append(season.simulate(**how, play=play))
    last = futures[-1]
    if args.ask:
        earlier = futures[-2] if len(futures) > 1 else None
        print(f"{note}\n\n{brief(last, args.ask, earlier=earlier)}")
        print(f"\nsnapshot   {last.season.id}\nsimulation {last.id}")
        return 0
    print(last.season.audit())
    print()
    if last.competition.ranking is not None:
        print(last.season.standings())
    focus = last.team(args.focus).id if args.focus else None
    scenario = None
    if args.force:
        force = {}
        for text in args.force:
            fixture, _, team = text.partition("=")
            force[fixture] = last.competition.team(team).id
        scenario = last.season.scenario(force=force).simulate(**how, play=play)
    elif args.command == "demo" and not last.season.remaining:
        # A knockout has no table. Ask what becomes of it without its favourite.
        focus = focus or next(iter(last.championship_odds()))
        scenario = last.season.scenario(withdrawn=[focus]).simulate(**how, play=play)
    elif args.command == "demo":
        # Something to compare: a team that may or may not make it, and the result that says most.
        focus = focus or min(
            last.competition.ids,
            key=lambda t: (
                abs(last.estimate(_asked(last.team(t), _aim(args))).probability - 0.5),
                t,
            ),
        )
        lever = last.leverage(_asked(last.team(focus), _aim(args)), top=1)[0]
        best = max(lever.branches, key=lambda b: b.then)
        scenario = last.season.scenario(force={lever.fixture: best.winner}).simulate(
            **how, play=play
        )
    print()
    for team, chance in list(last.championship_odds().items())[:10]:
        print(f"  {last.competition.team(team).name:14} {chance}")
    body = explain(futures, scenario=scenario, focus=focus, target=_aim(args), note=note)
    print(f"\nsnapshot   {last.season.id}\nsimulation {last.id}\nreport     {body['id']}")
    if args.out:
        for path in save(body, args.out).values():
            print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
