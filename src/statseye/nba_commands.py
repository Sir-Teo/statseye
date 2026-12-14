"""Feature, training and forecast CLI handlers."""

from datetime import timedelta
from pathlib import Path

from . import nba
from .audit import audit
from .core import instant, parse_json
from .nba_features import frames
from .predict import compare, forecast, validate

COMMANDS = {
    "nba-audit": "verify an unmodified prediction run and score visible outcomes",
    "nba-features": "emit pregame team and role features",
    "nba-train": "fit a model for YEAR using prior seasons only",
    "nba-backtest": "evaluate rolling annual fits through YEAR inclusive",
    "nba-predict": "forecast games with a frozen model",
}


def configure(cmds):
    for name, help_text in COMMANDS.items():
        cmd = cmds.add_parser(name, help=help_text)
        cmd.add_argument("year", type=int)
        cmd.add_argument("--source", default=nba.SOURCE)
        cmd.add_argument("--mode", choices=["recorded", "historical"], default="recorded")
        cmd.add_argument("--watermark", type=int)
        cmd.add_argument("--output", type=Path)
        if name == "nba-audit":
            cmd.add_argument("--predictions", type=Path, required=True)
            cmd.add_argument("--model", type=Path, required=True)
            cmd.add_argument("--as-of", type=instant, required=True)
            cmd.add_argument("--until", type=instant, required=True)
            cmd.add_argument("--since", type=instant)
            continue
        if name != "nba-predict":
            cmd.add_argument("--first", type=int, required=True, help="initial season end year")
            cmd.add_argument("--lead", type=int, default=30, help="minutes before tip")
        if name == "nba-backtest":
            cmd.add_argument("--test-from", type=int, required=True)
        if name in ("nba-predict", "nba-features"):
            cmd.add_argument("--event")
            cmd.add_argument("--since", type=instant)
            cmd.add_argument("--until", type=instant, required=True)
        if name == "nba-predict":
            cmd.add_argument("--model", type=Path, required=True)
            cmd.add_argument("--compare", metavar="PLAYER", help="show plays, out and mixture")
            cmd.add_argument("--chance", type=float, help="optional play probability for --compare")
            cmd.add_argument("--out", nargs="+", default=[])
            cmd.add_argument("--plays", nargs="+", default=[])
            cmd.add_argument("--prop", nargs=3, metavar=("PLAYER", "STAT", "LINE"))


def _learn(db, args, options):
    try:
        from .learn import evaluate, samples, train
    except ImportError as exc:
        raise ValueError("install statseye[fit] for training") from exc
    testing = args.action == "nba-backtest"
    target = args.test_from if testing else args.year
    if not 1 < args.first < target <= args.year <= 9999:
        raise ValueError("test or target season must follow training")
    train_params = {**options, "lead": args.lead}
    blocks = []
    for block in samples(
        db, first=args.first, last=args.year if testing else args.year - 1, **train_params
    ):
        if block.season >= target:
            yield evaluate(train(blocks, **train_params), block)
        blocks.append(block)
    if not testing:
        yield train(blocks, **train_params)


def rows(db, args):
    if args.source == nba.SOURCE and args.mode != "historical":
        raise ValueError("NBA archive requires --mode historical")
    options = dict(
        source=args.source,
        mode=args.mode,
        watermark=db.watermark if args.watermark is None else args.watermark,
    )
    if args.action in ("nba-train", "nba-backtest"):
        yield from _learn(db, args, options)
        return
    predicting = args.action == "nba-predict"
    if predicting or args.action == "nba-audit":
        bundle = parse_json(args.model.read_text(encoding="utf-8"))
        validate(bundle)
        if (
            bundle["target"] != args.year
            or bundle["source"] != args.source
            or bundle["mode"] != args.mode
        ):
            raise ValueError("model does not match year, source or mode")
        if args.action == "nba-audit":
            with args.predictions.open(encoding="utf-8") as lines:
                yield audit(
                    db,
                    bundle,
                    (parse_json(line) for line in lines),
                    until=args.until,
                    as_of=args.as_of,
                    since=args.since,
                    watermark=options["watermark"],
                )
            return
        if (args.compare or args.out or args.plays or args.prop) and not args.event:
            raise ValueError("player scenarios and props require --event")
        if (args.chance is not None and not args.compare) or (
            args.compare and (args.out or args.plays)
        ):
            raise ValueError(
                "use --compare with optional --chance separately from --out or --plays"
            )
        if set(args.out) & set(args.plays):
            raise ValueError("conflicting overrides")
        forced = {p: "Out" for p in args.out} | {p: "Available" for p in args.plays}
        prop = (*args.prop[:2], float(args.prop[2])) if args.prop else None
        first = bundle["first"]
        lead = timedelta(seconds=bundle["lead_seconds"])
    else:
        first = args.first
        lead = timedelta(minutes=args.lead)
    found = False
    for row in frames(
        db,
        first=first,
        year=args.year,
        leads=[lead],
        emit_from=args.year,
        event_id=args.event,
        since=args.since,
        until=args.until,
        **options,
    ):
        found = True
        if not predicting:
            yield row
        elif args.compare:
            yield compare(bundle, row, args.compare, chance=args.chance, prop=prop)
        else:
            yield forecast(bundle, row, overrides=forced, prop=prop)
    if not found:
        raise ValueError("no eligible decision for this scope, event and time window")
