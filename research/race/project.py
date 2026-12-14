"""Three parallel forecasts from one pinned, recorded NBA snapshot."""

import json
from copy import deepcopy
from pathlib import Path

import numpy as np

from research.arena.data import require
from research.arena.games import no_report
from research.arena.rotation import evaluate
from research.frontier.robustness import predict
from statseye import nba_features as features
from statseye.core import instant, stamp
from statseye.exchange import EXCHANGE, central
from statseye.learn import ROLE
from statseye.live_nba import Predictor
from statseye.nba_feeds import SOURCE
from statseye.predict import linear, probability
from statseye.replay import Deadline

from .models import BUNDLE, PROTOCOL, WARM, Strength, apply, over, verify_bundle
from .width import FILE, correct


def health(teams, report, at, heartbeat):
    status = {}
    for team in teams:
        reason = "healthy"
        if not 0 <= (at - heartbeat).total_seconds() <= 150:
            reason = "collector_stale"
        elif report is None or report.published_at is None:
            reason = "missing"
        elif not 0 <= (at - report.published_at).total_seconds() <= 2700:
            reason = "stale"
        elif report.data.get("coverage", {}).get(team) != "reported":
            reason = "pending"
        elif any(r["team_id"] == team for r in report.data.get("unresolved", [])):
            reason = "unresolved"
        status[team] = reason
    return status


def eligible(snap, archived):
    if snap.mode != "recorded" or snap.event_id in archived:
        return None
    schedule = None
    for fact in snap.facts:
        if fact.kind == "result" or (
            fact.kind == "lineup" and fact.source == SOURCE and fact.data["game_status"] in (2, 3)
        ):
            return None
        if fact.source == SOURCE and fact.kind == "schedule":
            schedule = fact
    if (
        schedule
        and schedule.data["status"] == "scheduled"
        and instant(schedule.data["starts_at"]) > snap.cutoff
    ):
        return schedule
    return None


def game_probs(models, game, strength):
    result = {}
    x = {
        **game,
        **dict(
            zip(
                ("rolling_total", "rolling_margin", "dynamic_total", "dynamic_margin"),
                strength[1:],
                strict=True,
            )
        ),
    }
    for k, m in models.items():
        result[k] = dict(
            winner=probability(linear(m["winner"], x)),
            margin=float(linear(m["margin"], x)),
            total=float(strength[0] + linear(m["total"], x)),
        )
    return result


def game_lines(frame, models, estimates, healthy):
    out = []
    for r in frame.get("markets", []):
        market = r["market"]
        if (
            r["source"] != SOURCE
            or r["subject"] != "espn.100." + market
            or r["state"] != "active"
            or market not in ("moneyline", "spread", "total")
        ):
            continue
        kind = {"moneyline": "winner", "spread": "margin", "total": "total"}[market]
        q = r["probabilities"]["over" if kind == "total" else "home"]
        line = 0.0 if kind == "winner" else r["line"] * (-1 if kind == "margin" else 1)
        p = {
            k: (v[kind] if kind == "winner" else over(v[kind], line, models[k][kind + "_errors"]))
            for k, v in estimates.items()
        }
        informed = 0.9 * q + 0.1 * p["independent"]
        out.append(
            dict(
                kind=kind,
                key=r["subject"],
                line=line,
                price=q,
                **p,
                informed=informed,
                routed=informed if healthy else p["fallback"],
                expires=r["expires_at"],
                revision=r["revision"],
            )
        )
    return out


def player_lines(snap, idx, pmfs, players, spec, adaptive):
    rows = []
    seen = set()
    for f in snap.facts:
        if f.kind != "player_book" or f.source != EXCHANGE:
            continue
        book = f.data
        if instant(book["expires_at"]) <= snap.cutoff:
            continue
        stat = book["stat"]
        quotes = {key: [*v, None] for key, v in book["quotes"].items() if v[0] in idx}
        for key in sorted(central(quotes)):
            pid, line, yes, no, _ = quotes[key]
            require(
                (pid, stat) not in seen
                and 0 < yes < 1
                and 0 < no < 1
                and yes + no >= 1 - 1e-9
                and line >= 0
                and line % 1 == 0.5,
                "invalid exchange contract",
            )
            seen.add((pid, stat))
            q = yes / (yes + no)
            mid = 0.5 * (yes + 1 - no)
            p = {
                k: float(np.clip(v[stat][idx[pid], int(line) + 1 :].sum(), 0.0, 1.0))
                for k, v in pmfs.items()
            }
            own = p["independent"]
            informed = apply(spec["market"]["coefficients"], q, own)
            rows.append(
                dict(
                    kind="prop",
                    stat=stat,
                    key=key,
                    player=pid,
                    line=line,
                    price=q,
                    mid=mid,
                    width=yes + no - 1,
                    **{
                        k: float(v) for k, v in correct(spec["width"], q, own, yes + no - 1).items()
                    },
                    **p,
                    informed=informed,
                    adaptive=apply(adaptive, q, own),
                    calibrated=apply(spec["market"]["calibration"], q, own),
                    mid_model=apply(spec["midpoint"]["coefficients"], mid, own),
                    routed=informed if players[pid]["healthy"] else p["fallback"],
                    expires=book["expires_at"],
                    revision=f.revision,
                )
            )
    return rows


def finalize(row, finished):
    """Invalidate expired prices at completion and retain both unpriced forecasts."""
    require(finished >= instant(row["cutoff"]), "clock regressed")
    if finished >= instant(row["starts"]):
        return None
    row["finished"] = stamp(finished)
    row["lines"] = [r for r in row["lines"] if instant(r["expires"]) > finished]
    return row


class Engine:
    def __init__(self):
        self.model = verify_bundle()
        self.spec = json.loads((BUNDLE / "settings.json").read_text())
        require(
            self.spec["plan"] == PROTOCOL and self.spec["through"] == WARM, "wrong training window"
        )
        self.spec["width"] = json.loads(FILE.read_text())
        require(self.spec["width"]["released"] <= instant(WARM).timestamp(), "future width fit")
        self.base = Predictor(
            Path(".data/dec13.sqlite"), BUNDLE / "nba-2027.json", WARM, BUNDLE / "minutes-2027.json"
        )
        require(tuple(self.base.shadow["keys"]) == ROLE, "unexpected shadow inputs")
        self.scope = self.base.scope
        self.seed = Strength()
        for year, *args in self.spec.pop("history"):
            self.seed.season(year)
            self.seed.add(*args)
        self.artifacts = {}
        for k, name in [("independent", "opportunity-2027.npz"), ("fallback", "blind.npz")]:
            with np.load(BUNDLE / name, allow_pickle=False) as bundle:
                self.artifacts[k] = dict(bundle)
        self.prior = None

    def prepare(self, view, at):
        self.base.prepare(view, at)
        if self.prior == self.base.state_id:
            return
        strength = deepcopy(self.seed)
        schedules = {f.event_id: f.data for f in view.at(at, kind="schedule") if f.source == SOURCE}
        rows = [
            f
            for f in view.at(at, kind="result")
            if f.source == SOURCE and f.event_id not in self.base.archived
        ]
        for f in sorted(rows, key=lambda r: (r.available_at, r.event_id)):
            pair, bonus = features._game_info(schedules[f.event_id])
            h, a = (f.data["teams"][k]["pts"] for k in pair)
            strength.add(*pair, h - a, h + a, bonus)
        self.strength = strength
        self.prior = self.base.state_id

    def project(self, snap, heartbeat, adaptation):
        schedule = eligible(snap, self.base.archived)
        if not schedule:
            return None
        tip = instant(schedule.data["starts_at"])
        deadline = Deadline(snap, tip - snap.cutoff, schedule.revision)
        frame = features.frame(
            deadline, self.base.state, self.prior, SOURCE, self.base.control["first"]
        )
        game, profiles = features.inputs(frame)
        teams = [frame["home"], frame["away"]]
        report = next(
            (f for f in snap.facts if f.source == SOURCE and f.kind == "availability"), None
        )
        status = health(teams, report, snap.cutoff, heartbeat)
        good = all(v == "healthy" for v in status.values())
        estimates = game_probs(self.spec["teams"], game, self.strength.features(*teams))
        lines = game_lines(frame, self.spec["teams"], estimates, good)
        players = {}
        if profiles:
            idx = {pid: i for i, pid in enumerate(profiles)}
            x = np.array([[v[k] for k in ROLE] for v in profiles.values()])
            matrices = dict(independent=x, fallback=no_report(x))
            pmfs = {k: predict(self.artifacts[k], z) for k, z in matrices.items()}
            for pid, i in idx.items():
                team = teams[0] if profiles[pid]["home"] else teams[1]
                entry = dict(team=team, healthy=status[team] == "healthy")
                for k, z in matrices.items():
                    p, m = evaluate(self.base.shadow, z[i].tolist(), missing=k == "fallback")
                    entry[k] = dict(
                        play=p,
                        minutes=m * p,
                        means={
                            stat: round(float(v[i] @ np.arange(v.shape[1])), 5)
                            for stat, v in pmfs[k].items()
                        },
                    )
                players[pid] = entry
            lines.extend(player_lines(snap, idx, pmfs, players, self.spec, adaptation["coef"]))
        return dict(
            event=snap.event_id,
            starts=stamp(tip),
            cutoff=stamp(snap.cutoff),
            teams=teams,
            watermark=snap.watermark,
            snapshot=frame["snapshot_id"],
            feature=frame["feature_id"],
            state=self.prior,
            heartbeat=stamp(heartbeat),
            model=self.model,
            adaptation=adaptation,
            health=status,
            report=stamp(report.published_at) if report and report.published_at else None,
            estimates=estimates,
            players=players,
            lines=lines,
        )
