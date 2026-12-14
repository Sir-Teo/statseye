"""Matured labels only. A fixed-lead sample is paired across systems before scoring."""

from collections import Counter, defaultdict
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.arena.metrics import binary
from statseye.core import instant, stamp
from statseye.nba_feeds import SOURCE

from .models import correction, moments

COMMON = ("price", "independent", "fallback", "informed", "routed")
EXTRA = ("mid", "calibrated", "mid_model", "adaptive", "price_width", "width_model", "bounded")


def monday(at):
    return (at - timedelta(days=at.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def facts(view, at):
    return tuple(
        {f.event_id: f for f in view.at(at, kind=k) if f.source == SOURCE}
        for k in ("schedule", "result")
    )


def resolve(row, label, deadline):
    require(label.available_at > deadline >= instant(row["finished"]), "invalid label timing")
    box = label.data
    h, a = (box["teams"][k]["pts"] for k in row["teams"])
    require(h != a, "tied game")
    truth = dict(winner=h - a, margin=h - a, total=h + a)
    skipped = Counter()
    cases = []
    for r in row["lines"]:
        if instant(r["expires"]) <= deadline:
            skipped["expired"] += 1
            continue
        if r["kind"] == "prop":
            player = box["players"].get(r["player"])
            if not player or player["min"] <= 0:
                skipped["no_minutes"] += 1
                continue
            value = player[r["stat"]]
        else:
            value = truth[r["kind"]]
        if value == r["line"]:
            skipped["push"] += 1
            continue
        cases.append(dict(r, y=int(value > r["line"]), event=row["event"], starts=row["starts"]))
    return cases, skipped, truth


def sample(store, schedules, labels, at, lead, *, mature=False):
    result = []
    groups = defaultdict(list)
    skipped = Counter()
    first = store.first()
    for event, s in schedules.items():
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=lead)
        if deadline > at or first is None or deadline < first:
            continue
        if s.data["status"] in ("cancelled", "postponed"):
            groups["excluded"].append(event)
            continue
        row = store.select(event, tip, deadline)
        if row is None:
            groups["missed"].append(event)
            continue
        if row["teams"] != s.data["participants"]:
            groups["excluded"].append(event)
            continue
        if event not in labels or (mature and tip + timedelta(hours=12) > at):
            groups["pending"].append(event)
            continue
        label = labels[event]
        if label.available_at <= deadline or label.available_at > at:
            groups["invalid_timing"].append(event)
            continue
        cases, losses, truth = resolve(row, label, deadline)
        skipped.update(losses)
        for kind in ("winner", "margin", "total", "prop"):
            if not any(r["kind"] == kind for r in row["lines"]):
                skipped["unavailable_" + kind] += 1
        groups["graded"].append(event)
        result.append((row, cases, truth, label))
    return result, dict(groups), dict(skipped)


def weekly(store, view, at, prior):
    boundary = monday(at)
    schedules, labels = facts(view, boundary)
    games, _, _ = sample(store, schedules, labels, boundary, 30, mature=True)
    props = [c for _, cases, _, _ in games for c in cases if c["kind"] == "prop"]
    gram, rhs = np.array(prior["gram"]), np.array(prior["rhs"])
    if props:
        g, r = moments(*(np.array([v[k] for v in props]) for k in ("price", "independent", "y")))
        gram += g
        rhs += r
    return dict(week=stamp(boundary), additional=len(props), coef=correction(gram, rhs))


def paired(cases, keys, *, interval=True):
    if not cases:
        return dict(n=0, games=0)
    y = np.array([c["y"] for c in cases])
    p = {k: np.array([c[k] for c in cases]) for k in keys}
    scores = {k: binary(v, y) for k, v in p.items()}
    events, ids = np.unique([c["event"] for c in cases], return_inverse=True)
    n = np.bincount(ids)
    losses = {k: (v - y) ** 2 for k, v in p.items()}
    for k, v in losses.items():
        scores[k]["equal_game_brier"] = float(np.mean(np.bincount(ids, weights=v) / n))
    weeks, group = np.unique(
        [stamp(monday(instant(c["starts"]))) for c in cases], return_inverse=True
    )
    weekly_counts = np.bincount(group)

    def sums(v):
        return np.bincount(group, weights=v)

    stats = {}
    for k, loss in losses.items():
        if k == "price":
            continue
        change = sums(loss - losses["price"])
        stats[k] = dict(
            delta=float(change.sum() / len(cases)), better_weeks=int((change < 0).sum())
        )
        if interval and len(weeks) >= 8:
            draws = np.random.default_rng(20261213).multinomial(
                len(weeks), np.ones(len(weeks)) / len(weeks), 4000
            )
            stats[k]["interval975"] = np.quantile(
                (draws @ change) / (draws @ weekly_counts), [0.0125, 0.9875]
            ).tolist()
    by_week = {
        w: dict(n=int(weekly_counts[i]), informed_delta=float(v))
        for i, (w, v) in enumerate(
            zip(weeks, sums(losses["informed"] - losses["price"]) / weekly_counts, strict=True)
        )
    }
    return dict(n=len(cases), games=len(events), scores=scores, vs_price=stats, weeks=by_week)


def unpriced(games):
    metrics = defaultdict(list)
    for row, _, truth, label in games:
        for k in ("independent", "fallback"):
            v = row["estimates"][k]
            metrics[k + "_winner_brier"].append((v["winner"] - int(truth["winner"] > 0)) ** 2)
            for target in ("total", "margin"):
                metrics[k + "_" + target + "_mae"].append(abs(v[target] - truth[target]))
        for pid, player in row["players"].items():
            mins = label.data["players"].get(pid, {}).get("min", 0)
            for k in ("independent", "fallback", "routed"):
                key = ("independent" if player["healthy"] else "fallback") if k == "routed" else k
                metrics[k + "_play_brier"].append((player[key]["play"] - int(mins > 0)) ** 2)
                metrics[k + "_minutes_mae"].append(abs(player[key]["minutes"] - mins))
    return {k: dict(n=len(v), mean=float(np.mean(v))) for k, v in metrics.items()}


def report(store, view, at):
    schedules, labels = facts(view, at)
    summary = dict(trial=store.trial, as_of=stamp(at), watermark=view.watermark, leads={})
    for lead in (90, 30, 5):
        games, counts, skipped = sample(store, schedules, labels, at, lead)
        groups = defaultdict(list)
        for row, cases, _, _label in games:
            for c in cases:
                groups[c["kind"]].append(c)
                if c["kind"] == "prop":
                    groups[c["stat"]].append(c)
                    groups["tight" if c["width"] <= 0.05 + 1e-12 else "wide"].append(c)
                    groups[
                        "healthy" if row["players"][c["player"]]["healthy"] else "outage"
                    ].append(c)
        scores = {
            k: paired(
                v,
                COMMON if k in ("winner", "margin", "total") else COMMON + EXTRA,
                interval=k in ("winner", "prop"),
            )
            for k, v in groups.items()
        }
        summary["leads"][str(lead)] = dict(
            events=counts,
            skipped=skipped,
            scores=scores,
            all_candidates=unpriced(games),
            labels={
                row["event"]: dict(revision=label.revision, issued=row["finished"])
                for row, _, _, label in games
            },
        )
        if lead == 30:
            summary["review"] = review(store, view, at)
    return summary


def review(store, view, at):
    first = store.first()
    # Exclude partial launch week. Fix the first eligible review boundary, with
    # a one-week delay for late game results. Always review the same cohort.
    if first is None:
        return {"state": "no forecasts"}
    start = monday(first) + timedelta(days=7)
    end = start + timedelta(weeks=16)
    quiet = monday(at) - timedelta(weeks=1)
    out = dict(state="collecting", start=stamp(start), earliest=stamp(end + timedelta(weeks=1)))
    if end > quiet:
        return out
    while end <= quiet:
        as_of = end + timedelta(weeks=1)
        games, _, _ = sample(store, *facts(view, as_of), as_of, 30)
        eligible = [
            cases
            for row, cases, _, label in games
            if start <= instant(row["starts"]) < end
            and label.available_at <= end + timedelta(weeks=1)
        ]
        selected = {
            k: [c for cases in eligible for c in cases if c["kind"] == k]
            for k in ("winner", "prop")
        }
        if all(len({r["event"] for r in v}) >= 400 for v in selected.values()):
            results = {k: paired(v, COMMON) for k, v in selected.items()}
            passes = all(
                len(v["weeks"]) >= 16
                and v["vs_price"]["informed"]["interval975"][1] < 0
                and v["vs_price"]["informed"]["better_weeks"] >= 0.6 * len(v["weeks"])
                for v in results.values()
            )
            out.update(state="reviewed", end=stamp(end), both_pass=passes, matched=results)
            break
        end += timedelta(weeks=1)
    return out
