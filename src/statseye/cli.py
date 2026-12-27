"""Command-line entry point. Machine-readable JSON Lines on stdout, diagnostics on stderr.

The commands ``sport``, ``adaptive``, ``season`` and ``race`` tell of a file of scores in plain text, and ``gui``
answers the same in a browser on this computer. Use ``score-saved`` to grade forecasts saved there.
"""

import argparse
import hashlib
import os
import sqlite3
import sys
from collections.abc import Iterable
from dataclasses import asdict
from datetime import timedelta
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

from . import duel, nba, nba_commands
from .core import Fact, Scope, canonical, instant, parse_json
from .ledger import Ledger
from .replay import Deadline, timeline


def _parser():
    root = argparse.ArgumentParser(
        prog="statseye",
        usage=(
            "%(prog)s gui [games.csv]\n"
            "       %(prog)s sport games.csv [HOME AWAY]\n"
            "       %(prog)s adaptive games.csv [--blend SPORT [--draws MODE]] [--promotion]"
            "  (experimental)\n"
            "       %(prog)s season games.csv [3-1-0]\n"
            "       %(prog)s race results.csv\n"
            "       %(prog)s score-saved forecasts.json results.csv\n"
            "       %(prog)s save-round games.csv --sport SPORT --output round.json\n"
            "       %(prog)s score-rounds results.csv round.json [more.json ...]\n"
            "       %(prog)s --db DB COMMAND ..."
        ),
        description="Open the local app with 'statseye gui'. Only the ledger commands below "
        "require --db. Use --help after any command for details.",
    )
    root.add_argument("--db", type=Path, required=True, help="local SQLite ledger")
    cmds = root.add_subparsers(
        prog="statseye --db DB", title="ledger commands", dest="action", required=True
    )
    cmds.add_parser("init", help="create an empty ledger")
    cmds.add_parser("verify", help="check SQLite, hashes and index fields")
    backup = cmds.add_parser("backup", help="write a verified SQLite backup to a new file")
    backup.add_argument("destination", type=Path)
    cmds.add_parser("batches", help="list import provenance")
    ingest = cmds.add_parser("ingest", help="append a JSON Lines file atomically")
    ingest.add_argument("file", type=Path)
    load = cmds.add_parser("nba-import", help="load a season from pinned Parquet files")
    load.add_argument("year", type=int, help="season end year (2022–2026)")
    load.add_argument("--folder", type=Path, default=Path(".data/nba"))
    load.add_argument("--download", action="store_true", help="download absent files into --folder")
    load.add_argument(
        "--partial-through",
        type=instant,
        help="limit a pinned local archive to already visible facts",
    )
    load.add_argument(
        "--expected-games",
        type=int,
        default=nba.STANDARD_GAMES,
        help="expected number of regular-season games in the complete schedule",
    )
    load.add_argument("--manifest", type=Path, help="trusted SHA-256 manifest for a partial season")
    for name, help_text in [
        ("snapshot", "event state at one cutoff"),
        ("changes", "stream accepted changes through a cutoff"),
        ("replay", "emit snapshots at scheduled deadlines"),
        ("nba-replay", "NBA deadlines and rolling team form from archive imports"),
    ]:
        cmd = cmds.add_parser(name, help=help_text)
        if name == "nba-replay":
            cmd.add_argument("year", type=int)
            cmd.add_argument("--window", type=int, default=10)
        else:
            cmd.add_argument(
                "--scope", nargs=3, metavar=("SPORT", "COMPETITION", "SEASON"), required=True
            )
        cmd.add_argument("--mode", choices=["recorded", "historical"], default="recorded")
        cmd.add_argument("--watermark", type=int, help="highest committed batch ID to include")
        cmd.add_argument("--output", type=Path, help="create a new JSONL file atomically")
        if name == "snapshot":
            cmd.add_argument("--event", required=True)
            cmd.add_argument("--at", type=instant, required=True)
        else:
            cmd.add_argument("--until", type=instant, required=True)
        if name in ("replay", "nba-replay"):
            if name == "replay":
                cmd.add_argument("--source", required=True, help="authoritative schedule source")
            cmd.add_argument("--since", type=instant)
            cmd.add_argument(
                "--leads", type=int, nargs="+", default=[1440, 30, 5], help="minutes before start"
            )
    pair = cmds.add_parser("duel-backtest", help="walk forward on ordered two-participant contests")
    pair.add_argument("--scope", nargs=3, metavar=("SPORT", "COMPETITION", "SEASON"), required=True)
    pair.add_argument("--source", required=True, help="trusted schedule and result source")
    pair.add_argument(
        "--scale", type=float, required=True, help="margin noise scale in score units"
    )
    pair.add_argument(
        "--home", type=float, default=0.0, help="first participant advantage in score units"
    )
    pair.add_argument(
        "--draw-band", type=float, default=0.0, help="half-width for ties in noise units"
    )
    pair.add_argument(
        "--skill", action="store_true", help="add the joint strength filter (needs NumPy)"
    )
    pair.add_argument("--lead", type=int, default=30, help="minutes before scheduled start")
    pair.add_argument("--mode", choices=["recorded", "historical"], default="recorded")
    pair.add_argument("--watermark", type=int)
    pair.add_argument("--since", type=instant, help="first scored cutoff, keeping earlier warm-up")
    pair.add_argument("--until", type=instant, required=True)
    pair.add_argument("--predictions", action="store_true", help="also emit each issued prediction")
    pair.add_argument("--output", type=Path)
    nba_commands.configure(cmds)
    return root


def _ingest(db, path):
    checksum = hashlib.sha256()
    with path.open("rb") as reader:
        first = hashlib.file_digest(reader, "sha256").hexdigest()
        reader.seek(0)

        def records():
            for line, raw in enumerate(reader, 1):
                checksum.update(raw)
                try:
                    yield Fact.from_dict(parse_json(raw.decode("utf-8")))
                except (ValueError, OverflowError, RecursionError) as exc:
                    raise ValueError(f"{path}:{line}: {exc}") from exc
            if checksum.hexdigest() != first:
                raise ValueError("input changed while importing")

        return db.append(
            records(), provenance={"file": path.name, "sha256": first, "adapter": "jsonl-v1"}
        )


def _rows(db, args):
    match args.action:
        case "init":
            yield {"watermark": db.watermark}
        case "verify":
            yield {"verified": db.verify()}
        case "backup":
            yield {"watermark": db.backup(args.destination)}
        case "batches":
            yield from db.batches()
        case "ingest":
            yield asdict(_ingest(db, args.file))
        case "nba-import":
            yield asdict(
                nba.import_season(
                    db,
                    args.folder,
                    args.year,
                    download=args.download,
                    partial_through=args.partial_through,
                    manifest=args.manifest,
                    expected_games=args.expected_games,
                )
            )
        case "duel-backtest":
            yield from duel.rows(db, args)
        case action if action in nba_commands.COMMANDS:
            yield from nba_commands.rows(db, args)
        case _:
            is_nba = args.action == "nba-replay"
            if is_nba and args.mode != "historical":
                raise ValueError("NBA archive deadlines require --mode historical")
            scope = nba.scope(args.year) if is_nba else Scope(*args.scope)
            view = db.view(scope, mode=args.mode, watermark=args.watermark)
            if args.action == "snapshot":
                yield view.snapshot(args.event, args.at).to_dict()
            elif args.action == "changes":
                for fact in view.changes(args.until):
                    yield fact.to_dict()
            else:
                stream = timeline(
                    view,
                    source=nba.SOURCE if is_nba else args.source,
                    until=args.until,
                    since=args.since,
                    leads=[timedelta(minutes=n) for n in args.leads],
                )
                if is_nba:
                    yield from nba.form_rows(stream, args.window)
                else:
                    for item in stream:
                        if isinstance(item, Deadline):
                            yield {
                                **item.snapshot.to_dict(),
                                "lead_seconds": int(item.lead.total_seconds()),
                            }


def _write(records: Iterable[dict], output: Path | None):
    if output is None:
        for row in records:
            print(canonical(row))
        return
    if output.exists():
        raise FileExistsError(f"output already exists: {output}")
    with TemporaryDirectory(dir=output.parent) as temp:
        tmp = Path(temp) / "export"
        with tmp.open("w", encoding="utf-8") as stream:
            for row in records:
                stream.write(canonical(row) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        output.hardlink_to(tmp)


FILES = {
    "sport": "any_sport",
    "adaptive": "adaptive_cli",
    "season": "any_season",
    "race": "any_race",
    "score-saved": "saved",
}
"""Commands that read a file of results and need no ledger."""


def _gui(asked: list[str]) -> int:
    """The same in a browser on this computer."""
    if not {"-h", "--help"} & set(asked) and find_spec("numpy") is None:
        print("statseye: gui needs NumPy. Install statseye[fit]", file=sys.stderr)
        return 1
    from .gui import main as gui

    try:
        return gui(asked)
    except (ValueError, OSError) as exc:
        print(f"statseye: {exc}", file=sys.stderr)
        return 1


def _file(what: str, asked: list[str]) -> int:
    """Any sport of two sides, or any contest of many, from a file of its results."""
    from importlib import import_module
    from inspect import signature

    try:
        module = import_module(f".{FILES[what]}", __package__)
    except ModuleNotFoundError as exc:
        if exc.name != "numpy":
            raise
        print(f"statseye: {what} needs NumPy. Install statseye[fit]", file=sys.stderr)
        return 1
    if {"-h", "--help"} & set(asked):
        print(module.__doc__)
        return 0
    options = {}
    if what == "adaptive":
        try:
            path, options = module.arguments(asked)
        except SystemExit as exc:
            return exc.code
        asked = [path]
    if what == "race" and "--blank-as-dnf" in asked:
        positional = [arg for arg in asked if arg != "--blank-as-dnf"]
        if asked.count("--blank-as-dnf") > 1 or not positional or not positional[0]:
            print(module.__doc__)
            return 2
        asked = positional
        options["blank_as_dnf"] = True
    try:
        signature(module.main).bind(*asked, **options)
    except TypeError:
        print(module.__doc__)
        return 2
    try:
        module.main(*asked, **options)
    except (ValueError, OSError, KeyError) as exc:
        said = f"the file has no column {exc}" if isinstance(exc, KeyError) else exc
        print(f"statseye: {said}", file=sys.stderr)
        return 1
    return 0


def main(argv=None) -> int:
    given = sys.argv[1:] if argv is None else list(argv)
    if given and given[0] == "gui":
        return _gui(given[1:])
    if given and given[0] in ("save-round", "score-rounds"):
        try:
            from . import round_cli
        except ModuleNotFoundError as exc:
            if exc.name != "numpy":
                raise
            print(f"statseye: {given[0]} needs NumPy. Install statseye[fit]", file=sys.stderr)
            return 1

        return round_cli.main(given[0], given[1:], _write)
    if given and given[0] in FILES:
        return _file(given[0], given[1:])
    args = _parser().parse_args(argv)
    try:
        if args.action not in ("ingest", "init", "nba-import") and not args.db.is_file():
            raise ValueError(f"ledger does not exist: {args.db}")
        with Ledger(args.db) as db:
            _write(_rows(db, args), getattr(args, "output", None))
    except (ValueError, OSError, sqlite3.Error, OverflowError) as exc:
        print(f"statseye: {exc}", file=sys.stderr)
        return 1
    return 0
