"""Frozen NBA model with archived warm-up and exclusively recorded subsequent updates."""

from copy import deepcopy
from datetime import UTC, datetime

from . import exchange, nba
from . import nba_features as features
from .core import canonical, digest, instant, parse_json, stamp
from .ledger import Ledger
from .nba_feeds import SOURCE
from .predict import _project, distribution, probability, tails, validate
from .replay import Deadline
from .state import Completed, EventFold


def warm(db, first, year, through):
    state, seed = features.State(), ""
    for n in range(first, year + 1):
        end = through if n == year else datetime(n, 7, 1, tzinfo=UTC)
        view = db.view(nba.scope(n), mode="historical")
        fold = EventFold(
            view.scope,
            nba.SOURCE,
            state.offseason,
            features._update,
            version=features.VERSION,
            context=("schedule", "price_archive"),
            seed_id=seed,
        )
        for f in view.changes(end):
            fold.accept(f)
        state, seed = fold.read(end)
        if not state.count:
            raise ValueError("empty historical warm-up")
    return state, seed


def tree_score(model, values):
    score = model["bias"]
    for nodes in model["trees"]:
        i = 0
        for _ in nodes:
            if len(nodes[i]) == 1:
                score += nodes[i][0]
                break
            column, threshold, left, right = nodes[i]
            i = left if values[column] <= threshold else right
        else:
            raise ValueError("invalid tree")
    return score


class Predictor:
    def __init__(self, archive, model, through, shadow=None):
        self.control = parse_json(model.read_text())
        validate(self.control)
        self.year = self.control["target"]
        self.scope = nba.scope(self.year)
        self.through = instant(through)
        if not archive.is_file() or self.through <= instant(self.control["trained_through"]):
            raise ValueError("invalid archive or warm-up cutoff")
        self.shadow = parse_json(shadow.read_text()) if shadow else None
        if self.shadow is not None:
            body = dict(self.shadow)
            if (
                body.pop("id") != digest(canonical(body))
                or body["control"] != self.control["model_id"]
                or body["version"] != "role-shadow-b1"
            ):
                raise ValueError("unmatched shadow model")
        with Ledger(archive) as db:
            self.seed, self.seed_id = warm(db, self.control["first"], self.year, self.through)
            self.archived = {
                f.event_id
                for f in db.view(self.scope, mode="historical").at(self.through, kind="result")
            }
        self.model = digest(
            canonical(
                [
                    "live-nba-1",
                    self.control["model_id"],
                    self.shadow and self.shadow["id"],
                    self.seed_id,
                ]
            )
        )
        self.state_id = None

    def prepare(self, view, at):
        if at <= self.through or view.scope != self.scope or view.mode != "recorded":
            raise ValueError("invalid live state boundary")

        def facts(kind):
            return {
                f.event_id: f
                for f in view.at(at, kind=kind)
                if f.source == SOURCE and f.event_id not in self.archived
            }

        results = facts("result")
        schedules = facts("schedule")
        prices = facts("price_archive")
        history = sorted(
            [
                Completed(f, tuple(x[g] for x in (schedules, prices) if g in x))
                for g, f in results.items()
            ],
            key=lambda r: r.order,
        )
        key = digest(
            canonical(
                [
                    self.seed_id,
                    [[r.result.to_dict(), *[v.to_dict() for v in r.context]] for r in history],
                ]
            )
        )
        if key != self.state_id:
            state = deepcopy(self.seed)
            for row in history:
                features._update(state, row)
            self.state, self.state_id = state, key

    def __call__(self, snap):
        if snap.event_id in self.archived or not self.state_id or snap.mode != "recorded":
            raise ValueError("invalid prediction state")
        schedule = next(f for f in snap.facts if f.kind == "schedule" and f.source == SOURCE)
        lead = instant(schedule.data["starts_at"]) - snap.cutoff
        frame = features.frame(
            Deadline(snap, lead, schedule.revision),
            self.state,
            self.state_id,
            SOURCE,
            self.control["first"],
        )
        game, profiles = features.inputs(frame)
        forecasts, players = _project(self.control, game, profiles, {})
        p = forecasts["prior_prices"]["home_win"]
        out = {}
        for key, v in players.items():
            row = profiles[key]
            roles = {"baseline": dict(play=v["play"], minutes=v["expected"]["min"])}
            if self.shadow:
                roles["challenger"] = roles["baseline"]
                if row["team_report"]:
                    branch = self.shadow["reported"]
                    x = [row[k] for k in self.shadow["keys"]]
                    play = probability(tree_score(branch["entry"], x))
                    roles["challenger"] = dict(
                        play=play, minutes=play * max(0, tree_score(branch["duration"], x))
                    )
            out[key] = dict(
                roles=roles, stats={k: n for k, n in (v["if_playing"] or {}).items() if k != "min"}
            )
        # A separate provider can supply player_total offers without changing the model.
        props = []
        for offer in frame.get("markets", []):
            if offer["market"] != "player_total" or offer["state"] != "active":
                continue
            pid, stat = offer["player_id"], offer["stat"]
            mean = out.get(pid, {}).get("stats", {}).get(stat)
            if mean is None or offer["line"] < 0:
                continue
            mass = tails(distribution(self.control, stat, mean), offer["line"])
            if mass["over"] + mass["under"] > 0:
                props.append(
                    dict(
                        source=offer["source"],
                        subject=offer["subject"],
                        over=mass["over"] / (mass["over"] + mass["under"]),
                    )
                )
        books = exchange.project(snap, self.control, out)
        return dict(
            **({"books": books} if books else {}),
            **({"props": props} if props else {}),
            probabilities=dict(home=p, away=1 - p),
            players=out,
            feature_id=frame["feature_id"],
            training_model=self.control["model_id"],
            training_lead=self.control["lead_seconds"],
            archived_through=stamp(self.through),
            history=self.state.count,
            shadow=self.shadow and self.shadow["id"],
            games=forecasts,
        )
