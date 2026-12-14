"""Optional minutes-only comparison. Eligibility requires a complete confirmed starting five."""

from math import fsum

VERSION = "starter-residual-v1"


def five(roster):
    starters = {p for p, v in roster.items() if v["position"] and v["lineupStatus"] == "Confirmed"}
    return starters if len(starters) == 5 else set()


def features(minutes, play, starter):
    m = minutes / 30
    return [m, max(0, m - 0.7), float(starter), starter * m, starter * (1 - play)]


def adjusted(weights, minutes, play, starter):
    x = features(minutes, play, starter)
    return max(0, min(48, minutes + fsum(w * v for w, v in zip(weights, x, strict=True))))


class Trial:
    def __init__(self, model, path):
        from .core import canonical, digest, instant, parse_json

        self.base = model
        self.scope = model.scope
        body = parse_json(path.read_text())
        self.artifact = body.pop("id")
        if (
            self.artifact != digest(canonical(body))
            or body["version"] != VERSION
            or not model.shadow
            or body["shadow"] != model.shadow["id"]
            or instant(body["through"]) > model.through
        ):
            raise ValueError("invalid lineup trial bundle")
        self.weights = body["weights"]
        self.model = digest(canonical([model.model, self.artifact]))

    @property
    def state_id(self):
        return self.base.state_id

    def prepare(self, view, at):
        self.base.prepare(view, at)

    def __call__(self, snap):
        from .core import instant
        from .nba_features import frame
        from .nba_feeds import SOURCE
        from .replay import Deadline

        control = self.base(snap)
        schedule = next(f for f in snap.facts if f.source == SOURCE and f.kind == "schedule")
        lead = instant(schedule.data["starts_at"]) - snap.cutoff
        context = frame(
            Deadline(snap, lead, schedule.revision),
            self.base.state,
            self.state_id,
            SOURCE,
            self.base.control["first"],
        )
        confirmed = {}
        for f in snap.facts:
            if (
                f.source == SOURCE
                and f.kind == "lineup"
                and f.subject in context["teams"]
                and f.data["game_status"] == 1
            ):
                starters = five(f.data["players"])
                if starters:
                    confirmed[f.subject] = starters
        people = {}
        for team, data in context["teams"].items():
            for pid in data["roles"]:
                ref = control["players"][pid]["roles"]["challenger"]
                roles = {"reference": ref, "lineup": ref}
                if team in confirmed:
                    start = pid in confirmed[team]
                    minutes = adjusted(self.weights, ref["minutes"], ref["play"], start)
                    roles["lineup"] = dict(play=ref["play"], minutes=minutes)
                    group = "starter" if start else "bench"
                    roles[group + "_reference"] = ref
                    roles[group + "_lineup"] = roles["lineup"]
                people[pid] = dict(roles=roles)
        return dict(
            probabilities=control["probabilities"],
            players=people,
            confirmed=sorted(confirmed),
            trial=self.artifact,
        )
