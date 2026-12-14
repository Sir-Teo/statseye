"""Experimental two-stage minutes inference. Runs without NumPy or a tree library."""

import argparse
from pathlib import Path

from statseye.core import canonical, digest, parse_json
from statseye.nba_features import inputs
from statseye.predict import _check, linear, probability

VERSION = "role-shadow-b1"


def raw(tree_model, values):
    total = tree_model["bias"]
    for tree in tree_model["trees"]:
        index = 0
        while len(tree[index]) != 1:
            column, split, left, right = tree[index]
            index = left if values[column] <= split else right
        total += tree[index][0]
    return total


def evaluate(model, values, *, missing):
    branch = model["no_report" if missing else "reported"]
    return probability(raw(branch["entry"], values)), max(0.0, raw(branch["duration"], values))


def shadow(model, control, frame, *, overrides=None, route="specialist"):
    _check(control, frame)
    body = dict(model)
    claimed = body.pop("id", None)
    if (
        claimed != digest(canonical(body))
        or body["version"] != VERSION
        or body["control"] != control["model_id"]
    ):
        raise ValueError("shadow bundle does not match the control")
    if route not in ("specialist", "linear", "tree"):
        raise ValueError("unknown route")
    overrides = overrides or {}
    _, profiles = inputs(frame, overrides)
    rows = {}
    for p, r in profiles.items():
        if route == "linear" and not r["team_report"]:
            play = probability(linear(control["appearance"], r))
            mins = max(0, linear(control["stats"]["min"], r))
            branch = "linear"
        else:
            blind = route == "specialist" and not r["team_report"]
            values = [r[k] for k in model["keys"]]
            play, mins = evaluate(model, values, missing=blind)
            branch = "no_report" if blind else "reported"
        if p in overrides:
            play = float(overrides[p] == "Available")
        rows[p] = {
            "play": play,
            "if_playing": mins if play else None,
            "minutes": play * mins,
            "branch": branch,
        }
    return {
        "feature_id": frame["feature_id"],
        "model_id": claimed,
        "overrides": overrides,
        "event_id": frame["event_id"],
        "route": route,
        "players": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("model", "control", "frame"):
        parser.add_argument("--" + label, required=True, type=Path)
    parser.add_argument("--route", choices=["specialist", "linear", "tree"], default="specialist")
    parser.add_argument("--out", nargs="+", default=[])
    args = parser.parse_args()
    print(
        canonical(
            shadow(
                *(parse_json(f.read_text()) for f in (args.model, args.control, args.frame)),
                route=args.route,
                overrides=dict.fromkeys(args.out, "Out"),
            )
        )
    )
