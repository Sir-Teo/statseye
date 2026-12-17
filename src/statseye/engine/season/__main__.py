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
"""

import argparse
import platform
import resource
import sys
import tempfile
import time
from pathlib import Path

from ..future import Unsupported
from .explore import explain, save
from .providers import Strengths
from .questions import brief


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
    bench = commands.add_parser("bench", help="time the made-up NBA-format season on this machine")
    bench.add_argument("--draws", type=int, nargs="+", default=[1_000, 10_000, 100_000])
    bench.add_argument("--workers", type=int, default=1)
    return root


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
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak /= 2**20 if sys.platform == "darwin" else 2**10
        same = first is None or (future._held["wins"][: len(first)] == first).all()
        first = future._held["wins"][: min(args.draws)].copy()
        print(
            f"{draws:>9,} draws {took:7.2f} s  peak {peak:6.0f} MB  {future.id[:12]}"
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


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        return _run(args)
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
