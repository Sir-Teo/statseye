"""Small, portable CPU inference for one NBA decision. No numerical library needed."""

from math import exp, fsum, isfinite

from .core import canonical, digest, instant
from .nba_features import STATS, VERSION, inputs

MODEL = "nba-linear-v1"


def probability(score):
    return 1 / (1 + exp(-max(-35, min(35, score))))


def linear(model, features):
    return model["intercept"] + fsum(features[k] * v for k, v in model["weights"].items())


def validate(bundle):
    if not isinstance(bundle, dict):
        raise ValueError("expected a JSON model")
    body = dict(bundle)
    claimed = body.pop("model_id", None)
    if (
        claimed != digest(canonical(body))
        or body.get("version") != MODEL
        or body.get("features") != VERSION
    ):
        raise ValueError("model integrity or version mismatch")


def _check(bundle, row):
    validate(bundle)
    body = {k: v for k, v in row.items() if k not in ("feature_id", "watermark")}
    if digest(canonical(body)) != row.get("feature_id"):
        raise ValueError("feature integrity mismatch")
    if (
        row["version"] != bundle["features"]
        or row["source"] != bundle["source"]
        or row["mode"] != bundle["mode"]
        or row["lead_seconds"] != bundle["lead_seconds"]
        or int(row["season"]) != bundle["target"]
        or row["first_season"] != bundle["first"]
        or instant(row["cutoff"]) <= instant(bundle["trained_through"])
    ):
        raise ValueError("model does not match decision or training cutoff")


def distribution(bundle, stat, mean):
    """Return a discrete conditional-on-appearance PMF from prior seasons."""
    if stat not in STATS[1:] or not isfinite(mean):
        raise ValueError("expected pts, reb, ast, fg3m or pra and a finite mean")
    bins = bundle["distributions"][stat]
    prev, left = bins[0]
    if mean <= prev:
        return list(left)
    for center, right in bins[1:]:
        if mean <= center:
            w = (mean - prev) / (center - prev)
            return [(1 - w) * a + w * b for a, b in zip(left, right, strict=True)]
        prev, left = center, right
    return list(left)


def tails(pmf, line: float):
    if not isfinite(line) or line < 0:
        raise ValueError("line must be finite and non-negative")
    return {
        "over": sum(p for i, p in enumerate(pmf) if i > line),
        "under": sum(p for i, p in enumerate(pmf) if i < line),
        "push": sum(p for i, p in enumerate(pmf) if i == line),
    }


def _project(bundle, game, profiles, forced):
    candidates = {}
    for player, features in profiles.items():
        play = probability(linear(bundle["appearance"], features))
        if features["out"]:
            # A report can be superseded after cutoff. Only a forced absence is certain.
            play = bundle["reported_out_play_rate"]
        if forced.get(player) == "Out":
            play = 0.0
        if forced.get(player) == "Available":
            play = 1.0
        conditional = {k: max(0, linear(model, features)) for k, model in bundle["stats"].items()}
        # Stage one predicts appearance. Stage two is conditional on playing.
        candidates[player] = {
            "play": play,
            "if_playing": conditional if play else None,
            "expected": {k: play * v for k, v in conditional.items()},
        }
    models = {}
    for key, model in bundle["games"].items():
        parts = {k: game[k] * v for k, v in model["weights"].items()}
        models[key] = {
            "home_win": probability(model["intercept"] + fsum(parts.values())),
            "logit_intercept": model["intercept"],
            "logit_contributions": parts,
        }
    return models, candidates


def _minutes(team, candidates):
    # Regulation planning only. Retain a bucket for roles absent from our candidate set.
    weights = {p: candidates[p]["expected"]["min"] for p in team["roles"]}
    caps = {p: 48 * candidates[p]["play"] for p in weights}
    assigned = {p: 0.0 for p in weights}
    remaining = 240.0
    active = {p: w for p, w in weights.items() if w > 0}
    while active:
        scale = remaining / sum(active.values())
        clipped = [p for p, w in active.items() if scale * w > caps[p]]
        if not clipped:
            for p, w in active.items():
                assigned[p] = w * scale
            remaining = 0.0
            break
        for p in clipped:
            assigned[p] = caps[p]
            remaining -= caps[p]
            del active[p]
    return {"minutes": assigned, "unassigned": remaining, "raw_expected": sum(weights.values())}


def forecast(bundle, row, *, overrides=None, prop=None):
    _check(bundle, row)
    overrides = overrides or {}
    game, profiles = inputs(row, overrides)
    models, candidates = _project(bundle, game, profiles, overrides)
    rotations = {t: _minutes(team, candidates) for t, team in row["teams"].items()}
    warnings = []
    for t, team in sorted(row["teams"].items()):
        if team["coverage"] == "unknown":
            warnings.append(f"{t}: no listed team report")
        if len(team["games"]) < 10:
            warnings.append(f"{t}: fewer than ten prior team games")
        if rotations[t]["unassigned"] > 1e-6:
            warnings.append(f"{t}: insufficient projected rotation")
        if team["listed_without_role"]:
            warnings.append(f"{t}: reported players outside recent rotation")
    result = {
        k: row[k]
        for k in (
            "feature_id",
            "watermark",
            "mode",
            "event_id",
            "season",
            "home",
            "away",
            "cutoff",
            "starts_at",
            "lead_seconds",
            "report_at",
            "schedule_revision",
            "snapshot_id",
            "state_id",
        )
    }
    result.update(
        {
            "model_id": bundle["model_id"],
            "trained_through": bundle["trained_through"],
            "overrides": dict(overrides),
            "games": models,
            "players": candidates,
            "rotation": rotations,
            "reported": {t: dict(team["listed"]) for t, team in row["teams"].items()},
            "warnings": warnings,
        }
    )
    if row.get("markets"):
        result["observed_markets"] = [
            dict(
                q,
                odds=dict(q["odds"]),
                probabilities=dict(q["probabilities"]) if q["probabilities"] else None,
            )
            for q in row["markets"]
        ]
    if prop:
        player, stat, line = prop
        if player not in candidates or stat not in STATS[1:] or not isfinite(line) or line < 0:
            raise ValueError("invalid prop, expected recent player, stat and non-negative line")
        pick = candidates[player]
        conditional = pick["if_playing"]
        low, high = bundle["distributions"][stat][0][0], bundle["distributions"][stat][-1][0]
        if conditional and not low <= conditional[stat] <= high:
            warnings.append(f"{player}: {stat} distribution capped at nearest training group")
        result["prop"] = {
            "player": player,
            "stat": stat,
            "line": line,
            "no_appearance": 1 - pick["play"],
            "if_playing": tails(distribution(bundle, stat, conditional[stat]), line)
            if conditional
            else None,
        }
    return {**result, "forecast_id": digest(canonical(result))}


def compare(bundle, row, player, *, chance=None, prop=None):
    """One-player counterfactual. Use the fitted play probability unless explicitly supplied."""
    baseline = forecast(bundle, row, prop=prop)
    active = forecast(bundle, row, overrides={player: "Available"}, prop=prop)
    absent = forecast(bundle, row, overrides={player: "Out"}, prop=prop)
    if chance is None:
        chance = baseline["players"][player]["play"]
    if not 0 <= chance <= 1:
        raise ValueError("invalid play probability")

    def mix(a, b):
        return chance * a + (1 - chance) * b

    mixture = {
        "home_win": {
            k: mix(v["home_win"], absent["games"][k]["home_win"])
            for k, v in active["games"].items()
        },
        "players": {
            p: {
                k: mix(v, absent["players"][p]["expected"][k])
                for k, v in values["expected"].items()
            }
            for p, values in active["players"].items()
        },
    }
    if prop:
        left, right = active["prop"], absent["prop"]
        dnp = mix(left["no_appearance"], right["no_appearance"])
        joint = {
            outcome: mix(
                (1 - left["no_appearance"]) * (left["if_playing"] or {}).get(outcome, 0),
                (1 - right["no_appearance"]) * (right["if_playing"] or {}).get(outcome, 0),
            )
            for outcome in ("over", "push", "under")
        }
        mixture["prop"] = {"no_appearance": dnp, "joint_with_playing": joint}
    return {
        "player": player,
        "play_probability": chance,
        "baseline": baseline,
        "plays": active,
        "out": absent,
        "mixture": mixture,
    }
