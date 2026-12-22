"""Two-participant adapter from the existing ledger to the online model interface."""

from dataclasses import asdict
from datetime import timedelta
from math import isfinite

from .core import Scope, canonical, digest, instant, stamp
from .online import Key, Question, Resolution, evaluate
from .replay import Deadline, timeline
from .strength import MODELS, Rules, Strength


def margin(data, sides):
    points = data.get("points")
    if points is None and "teams" not in data and "winner" in data:
        if data["winner"] is None:
            return 0
        if data["winner"] not in sides:
            raise ValueError("winner is not a scheduled participant")
        return 1 if data["winner"] == sides[0] else -1
    if points is None:
        teams = data.get("teams")
        if not isinstance(teams, dict) or not all(isinstance(v, dict) for v in teams.values()):
            raise ValueError("result requires points or teams with pts")
        points = {k: v.get("pts") for k, v in teams.items()}
    if (
        not isinstance(points, dict)
        or set(points) != set(sides)
        or any(type(v) not in (int, float) or not isfinite(v) for v in points.values())
    ):
        raise ValueError("expected one finite score per scheduled participant")
    difference = points[sides[0]] - points[sides[1]]
    expected = None if difference == 0 else sides[0 if difference > 0 else 1]
    if "winner" in data and data["winner"] != expected:
        raise ValueError("winner and points disagree")
    return difference


def stream(view, source, until, lead, rules):
    """Schedules can move. Score only decisions matching the latest scheduled start."""
    issued = {}
    for item in timeline(view, source=source, until=until, leads=[lead]):
        if isinstance(item, Deadline):
            snap = item.snapshot
            schedule = next(f for f in snap.facts if f.kind == "schedule" and f.source == source)
            data = schedule.data
            sides = data.get("participants", [])
            if len(sides) != 2:
                raise ValueError("duel-backtest requires two ordered participants")
            key = Key(
                snap.scope,
                snap.event_id,
                f"winner-{lead // timedelta(minutes=1)}m-r{schedule.revision}",
            )
            issued[snap.event_id] = (key, instant(data["starts_at"]), sides)
            yield Question(
                key,
                snap.cutoff,
                rules.classes,
                dict(
                    participants=sides,
                    neutral=data.get("neutral", False),
                    schedule=schedule.revision,
                ),
                ordered=True,
            )
            continue
        if item.source != source or item.event_id not in issued:
            continue
        key, tip, sides = issued[item.event_id]
        if item.kind == "schedule":
            data = item.data or {}
            if (
                item.withdrawn
                or data.get("status") in ("cancelled", "postponed")
                or ("starts_at" in data and instant(data["starts_at"]) != tip)
                or data.get("participants", sides) != sides
            ):
                del issued[item.event_id]
            continue
        if item.kind != "result":
            continue
        if item.withdrawn:
            yield Resolution(key, item.available_at, None, item.revision)
            continue
        if item.available_at <= tip or (item.effective_at is not None and item.effective_at != tip):
            raise ValueError("result timing does not match schedule")
        data = item.data
        delta = margin(data, sides)
        outcome = "home" if delta > 0 else "away" if delta < 0 else "draw"
        if outcome not in rules.classes:
            raise ValueError("tie encountered, configure a positive --draw-band")
        yield Resolution(
            key,
            item.available_at,
            outcome,
            item.revision,
            dict(margin=delta, expected_margin=data.get("expected_margin")),
        )


def rows(db, args):
    view = db.view(Scope(*args.scope), mode=args.mode, watermark=args.watermark)
    lead = timedelta(minutes=args.lead)
    if args.since is not None and args.since > args.until:
        raise ValueError("since must be <= until")
    rules = Rules(args.scale, args.home, args.draw_band)
    version = "strength-v1-" + digest(canonical([asdict(rules), args.mode, args.source, args.lead]))
    models, factory = MODELS, lambda: Strength(rules)
    if getattr(args, "skill", False):
        from .skill import Settings
        from .skill_online import NAME, Beside, SkillModel

        home = args.home / args.scale
        settings = Settings(
            scale=args.scale, draws=bool(args.draw_band), band=args.draw_band, home=home,
            **({} if home else {"home_sd": 0.0, "home_drift": 0.0}),
        )
        models = (*MODELS, NAME)
        factory = lambda: Beside(Strength(rules), SkillModel(settings))  # noqa: E731
        version += "+skill-v1-" + digest(canonical(settings.to_dict()))
    run = evaluate(
        stream(view, args.source, args.until, lead, rules),
        factory,
        models=models,
        version=version,
    )

    def selected(q):
        return args.since is None or q.at >= args.since

    if args.predictions:
        for v in run.forecasts.values():
            q = v.question
            if selected(q):
                yield dict(
                    kind="forecast",
                    event_id=q.key.event,
                    cutoff=stamp(q.at),
                    target=q.key.target,
                    inputs=q.data,
                    classes=q.classes,
                    probabilities=dict(v.probabilities),
                    trained=v.trained,
                    history_id=v.history_id,
                    forecast_id=v.forecast_id,
                )
    yield dict(
        kind="summary",
        scope=asdict(view.scope),
        mode=args.mode,
        watermark=view.watermark,
        source=args.source,
        version=version,
        rules=asdict(rules),
        lead_minutes=args.lead,
        since=stamp(args.since) if args.since else None,
        until=stamp(args.until),
        rebuilds=run.rebuilds,
        **run.report(select=selected),
    )
