"""Record observations and genuine pre-event decisions in a shared, pinned ledger."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from math import fsum, isclose, log
from statistics import fmean

from .core import Fact, canonical, digest, identifier, instant, parse_json, stamp
from .markets import market_rows

SYSTEM = "statseye-live-v1"


def now():
    return datetime.now(UTC)


@dataclass(frozen=True)
class Update:
    event: str
    kind: str
    value: dict | None
    subject: str = "_"
    published: datetime | None = None
    effective: datetime | None = None


def _last(db, scope, key):
    row = db._db.execute(
        """SELECT body FROM facts WHERE scope=? AND event=? AND source=? AND kind=?
        AND subject=? ORDER BY revision DESC LIMIT 1""",
        (scope.key, *key),
    ).fetchone()
    return Fact.from_dict(parse_json(row[0])) if row else None


def capture(db, scope, source, updates, *, received, clock=now, provenance=None):
    """One response, one transaction. Allocate revisions inside the ledger writer lock."""
    items = list(updates)
    received = instant(received)

    def records():
        ready = instant(clock())
        if ready < received:
            raise ValueError("receipt ahead of local clock")
        seen = set()
        for item in items:
            key = (item.event, source, item.kind, item.subject)
            if item.kind == "prediction" or key in seen:
                raise ValueError("reserved or duplicate update")
            seen.add(key)
            prev = _last(db, scope, key)
            fact = Fact(
                scope=scope,
                event_id=item.event,
                source=source,
                kind=item.kind,
                subject=item.subject,
                revision=prev.revision + 1 if prev else 1,
                value=item.value,
                withdrawn=item.value is None,
                received_at=received,
                ready_at=ready,
                published_at=item.published,
                effective_at=item.effective,
            )
            if fact.available_at > ready:
                raise ValueError("future publication")
            if prev:
                if (
                    prev.basis != "recorded"
                    or prev.received_at > received
                    or prev.available_at > ready
                ):
                    raise ValueError("regressing receipt or mixed feed")
                if (
                    prev.published_at
                    and fact.published_at
                    and prev.published_at > fact.published_at
                ):
                    raise ValueError("regressing publication")
                if (
                    prev.data == fact.data
                    and prev.effective_at == fact.effective_at
                    and (item.kind != "availability" or prev.published_at == fact.published_at)
                ):
                    continue
            elif fact.withdrawn:
                continue
            yield fact

    return db.append(records(), provenance=provenance)


def _probabilities(value):
    if (
        not isinstance(value, dict)
        or len(value) < 2
        or any(type(p) not in (float, int) or not 0 <= p <= 1 for p in value.values())
        or not isclose(fsum(value.values()), 1, abs_tol=1e-9)
    ):
        raise ValueError("expected exhaustive outcome probabilities")


def decide(
    db, scope, event, source, model, predict, *, state_id, clock=now, refresh=300, watermark=None
):
    """Call predict(snapshot) on recorded facts only. Never replay a missed decision."""
    view = db.view(scope, watermark=watermark)
    at = instant(clock())
    snap = view.snapshot(event, at, inputs_only=True)
    schedule = next((f for f in snap.facts if f.kind == "schedule" and f.source == source), None)
    if not schedule or schedule.data["status"] != "scheduled":
        return False
    start = instant(schedule.data["starts_at"])
    if (
        at >= start
        or db._db.execute(
            """SELECT 1 FROM facts WHERE scope=? AND event=? AND basis='recorded' AND
        kind='result' AND batch<=? AND available<=? LIMIT 1""",
            (scope.key, event, view.watermark, stamp(at)),
        ).fetchone()
    ):
        return False
    # A terminal result or a started event must never reopen on a correction.
    if db._db.execute(
        """SELECT 1 FROM facts WHERE scope=? AND event=? AND source=? AND kind='schedule'
        AND basis='recorded' AND json_extract(body,'$.value.status') IN ('started','final')
        AND batch<=? AND available<=? LIMIT 1""",
        (scope.key, event, source, view.watermark, stamp(at)),
    ).fetchone():
        return False
    markets = list(market_rows(snap))
    signature = digest(
        canonical(
            [
                state_id,
                [f.to_dict() for f in snap.facts if f.kind != "price_quote"],
                [
                    {
                        k: m.get(k)
                        for k in (
                            "source",
                            "subject",
                            "market",
                            "odds",
                            "line",
                            "stat",
                            "player_id",
                            "state",
                        )
                    }
                    for m in markets
                ],
            ]
        )
    )
    key = (event, SYSTEM, "prediction", identifier(model))
    prev = _last(db, scope, key)
    if prev and prev.available_at > at:
        raise ValueError("prediction clock regressed")
    if (
        prev
        and prev.data["inputs"] == signature
        and (at - prev.available_at).total_seconds() < refresh
    ):
        return False
    output = predict(snap)
    _probabilities(output["probabilities"])
    body = dict(
        inputs=signature,
        state_id=state_id,
        cutoff=stamp(at),
        watermark=view.watermark,
        schedule_source=source,
        schedule_revision=schedule.revision,
        starts_at=stamp(start),
        snapshot_id=snap.to_dict()["snapshot_id"],
        markets=markets,
        output=output,
    )

    def record():
        # Reject races, including a label or competing prediction committed during inference.
        if db.watermark != view.watermark + 1:
            raise RuntimeError("ledger changed during forecast")
        finished = instant(clock())
        if finished < at:
            raise ValueError("clock regressed during forecast")
        if finished < start:
            yield Fact(
                scope=scope,
                event_id=event,
                source=SYSTEM,
                kind="prediction",
                subject=model,
                revision=1 if not prev else prev.revision + 1,
                value=body,
                received_at=finished,
                effective_at=start,
            )

    return bool(db.append(record(), provenance={"model": model, "inputs": signature}).inserted)


def check_input(db, prediction):
    data = prediction.data
    snap = db.view(prediction.scope, watermark=data["watermark"]).snapshot(
        prediction.event_id, instant(data["cutoff"]), inputs_only=True
    )
    if snap.to_dict()["snapshot_id"] != data["snapshot_id"]:
        raise ValueError("forecast input mismatch")
    return snap


def movements(view, event, until):
    """Stream observed changes, hiding identical quote renewals except after a gap."""
    previous = {}
    for f in view._rows(until, event=event, changes=True):
        if f.kind in ("price_quote", "player_book"):
            value = f.data
            prior = previous.get(f.key)
            previous[f.key] = value
            if value and prior and "expires_at" in value and "expires_at" in prior:
                renewal = {**prior, "expires_at": value["expires_at"]}
                if renewal == value and instant(prior["expires_at"]) > f.available_at:
                    continue
        yield f


def verify_forecasts(db, model, until, event=None):
    """Recompute from saved input pins. The model must supply prepare(view, time)."""
    view = db.view(model.scope)
    verified = 0
    for f in view._rows(until, event=event, kind="prediction", changes=True):
        if f.source != SYSTEM or f.subject != model.model:
            continue
        snap = check_input(db, f)
        model.prepare(db.view(model.scope, watermark=snap.watermark), snap.cutoff)
        if (
            not snap.cutoff <= f.available_at < instant(f.data["starts_at"])
            or f.data["state_id"] != model.state_id
            or f.data["markets"] != list(market_rows(snap))
            or canonical(f.data["output"]) != canonical(model(snap))
        ):
            raise ValueError("cannot reproduce forecast")
        verified += 1
    return verified


def _scores(rows):
    # Multiclass Brier divided by two matches ordinary binary Brier for two outcomes.
    return {
        "n": len(rows),
        "log_loss": fmean(-log(max(1e-15, p[y])) for p, y in rows),
        "brier": fmean(fsum((v - (side == y)) ** 2 for side, v in p.items()) / 2 for p, y in rows),
        "accuracy": fmean(max(p, key=p.get) == y for p, y in rows),
    }


def grade(view, as_of, *, source, model, lead=1800, tolerance=180, book_score=None):
    """One latest eligible prediction per game. Late runs and stale quotes get no credit."""
    if view.mode != "recorded" or lead <= 0 or tolerance < 0:
        raise ValueError("use recorded mode, positive lead and nonnegative tolerance")
    schedules = {f.event_id: f for f in view.at(as_of, kind="schedule") if f.source == source}
    labels = {f.event_id: f for f in view.at(as_of, kind="result") if f.source == source}
    games = []
    metrics = defaultdict(list)
    matched = defaultdict(list)
    props = defaultdict(list)
    void = 0
    audit = []
    books = []
    missed = []
    pending = []
    before_collection = []
    for event, s in schedules.items():
        slot = s.data
        if slot["status"] in ("cancelled", "postponed") or instant(slot["starts_at"]) > instant(
            as_of
        ) + timedelta(seconds=lead):
            continue
        target = instant(slot["starts_at"]) - timedelta(seconds=lead)
        # Query only predictions inside this event's scoring window.
        rows = view.ledger._db.execute(
            """SELECT body FROM facts WHERE scope=? AND event=? AND source=? AND kind='prediction'
            AND subject=? AND available BETWEEN ? AND ? AND batch<=? AND basis='recorded'
            ORDER BY available DESC, revision DESC""",
            (
                view.scope.key,
                event,
                SYSTEM,
                model,
                stamp(target - timedelta(seconds=tolerance)),
                stamp(target),
                view.watermark,
            ),
        )
        for (body,) in rows:
            f = Fact.from_dict(parse_json(body))
            if f.data["starts_at"] == slot["starts_at"] and f.data["schedule_source"] == source:
                break
        else:
            known = view.ledger._db.execute(
                """SELECT 1 FROM facts WHERE scope=? AND event=? AND source=? AND kind='schedule'
                AND basis='recorded' AND available<=? AND batch<=? LIMIT 1""",
                (view.scope.key, event, source, stamp(target), view.watermark),
            ).fetchone()
            (missed if known else before_collection).append(event)
            continue
        if event not in labels:
            pending.append(event)
            continue
        label = labels[event]
        row = f.data
        out = row["output"]
        actual = label.data
        if book_score and "books" in out and "players" in actual:
            books.append((event, f.available_at, out["books"], actual["players"]))
        winner = actual["outcome"]
        probs = out["probabilities"]
        if label.available_at <= f.available_at or winner not in probs:
            raise ValueError("invalid label or timing")
        games.append((probs, winner))
        audit.append(
            {
                "event": event,
                "prediction_revision": f.revision,
                "generated": stamp(f.available_at),
                "label_revision": label.revision,
            }
        )
        for q in row["markets"]:
            if (
                q["market"] == "moneyline"
                and q["state"] == "active"
                and instant(q["expires_at"]) > f.available_at
                and q["probabilities"].keys() == probs.keys()
            ):
                matched[canonical([q["source"], q["subject"]])].append(
                    (probs, q["probabilities"], winner)
                )
            if (
                q["market"] == "player_total"
                and q["state"] == "active"
                and instant(q["expires_at"]) > f.available_at
                and "players" in actual
            ):
                for pick in out.get("props", []):
                    if (pick["source"], pick["subject"]) != (q["source"], q["subject"]):
                        continue
                    line = actual["players"].get(q["player_id"], {})
                    stat = q["stat"]
                    if not line.get("min", 0) or stat not in line or line[stat] == q["line"]:
                        void += 1
                        continue
                    over = int(line[stat] > q["line"])
                    props[canonical([q["source"], stat])].append(
                        ((pick["over"] - over) ** 2, (q["probabilities"]["over"] - over) ** 2)
                    )
        if "players" in actual:
            for p, expect in out.get("players", {}).items():
                line = actual["players"].get(p, {})
                minutes = line.get("min", 0)
                for name, v in expect["roles"].items():
                    metrics[name + "/appearance_brier"].append((v["play"] - (minutes > 0)) ** 2)
                    metrics[name + "/minutes_mae"].append(abs(v["minutes"] - minutes))
                if minutes > 0:
                    for k, v in expect.get("stats", {}).items():
                        metrics[k + "/mae"].append(abs(v - line[k]))
    return dict(
        as_of=stamp(as_of),
        watermark=view.watermark,
        model=model,
        lead_seconds=lead,
        tolerance_seconds=tolerance,
        missed=missed,
        unknown_at_cutoff=before_collection,
        pending=pending,
        graded=audit,
        **({"exchange": book_score(books)} if book_score else {}),
        void_or_push=void,
        props={
            k: dict(
                n=len(v), model_brier=fmean(a for a, b in v), market_brier=fmean(b for a, b in v)
            )
            for k, v in props.items()
        },
        scores=_scores(games) if games else {"n": 0},
        metrics={k: dict(n=len(v), mean=fmean(v)) for k, v in metrics.items()},
        matched={
            k: {
                "model": _scores([(p, y) for p, q, y in v]),
                "market": _scores([(q, y) for p, q, y in v]),
            }
            for k, v in matched.items()
        },
    )
