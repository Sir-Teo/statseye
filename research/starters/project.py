"""W53. Frozen T−30 role comparison. No network access."""

import json
import math

import numpy as np
from scipy.special import expit, logit

from research.arena.data import checksum, require
from research.arena.rotation import raw as tree_score
from research.stints.fit import basic, slots
from research.stints.history import aggregate
from research.stints.live import past
from research.stints.score import load
from research.stints.source import HERE as W12
from research.stints.source import ROOT as P12
from statseye.core import instant
from statseye.nba_feeds import lineups
from statseye.roster import roster

from .audit import HERE, LIVE, five, raw, save
from .roles import calibrate

DAY = "2026-12-14"
METHODS = ("W12", "fixed", "calibrated", "lineup")


def external(catalog, day, event, cut):
    path = LIVE / f"polls-{day}.jsonl"
    if not path.exists():
        return {}, None
    # Read only terminated records. Later polls cannot replace the snapshot.
    for line in reversed(path.read_bytes().split(b"\n")[:-1]):
        poll = json.loads(line)
        done = instant(poll["finished"])
        if done > cut:
            continue
        if (cut - done).total_seconds() > 150:
            break
        for q in poll["requests"]:
            if not q.get("url", "").endswith(f"00_daily_lineups_{day.replace('-', '')}.json"):
                continue
            if "error" in q:
                return {}, None
            received = instant(q["received_at"])
            if not (
                instant(q["requested_at"]) <= received <= done
                and 0 <= (cut - received).total_seconds() <= 150
                and 0 <= (received - instant(q["response_at"])).total_seconds() <= 150
            ):
                return {}, None
            result = {}
            for u in lineups(raw(q), catalog, day):
                if u.event == event:
                    value = five(u.value)
                    if value:
                        result[u.subject] = dict(status=value[0], ids=sorted(value[1]))
            return result, dict(
                sha256=q["sha256"], done=poll["finished"], received=q["received_at"]
            )
    return {}, None


def inputs(tree, b, play, teams, role, stint, coef):
    club = np.unique(teams, return_inverse=True)[1]
    z = basic(b, play, club)
    c = expit([tree_score(tree, v) for v in np.column_stack((z, role, stint))])
    marginal, conditional = slots(club, play, c)
    base = logit(np.clip(c, 1e-6, 1 - 1e-6))
    x = np.column_stack(
        (
            np.ones(len(c)),
            base,
            logit(np.clip(conditional, 1e-6, 1 - 1e-6)) - base,
            logit(play),
            base * (1 - play),
            role[:, [0, 1, 2, 3, 4, 9]],
        )
    )
    require(np.isfinite(x).all(), "invalid live logits")
    return marginal, c, expit(base + x @ coef)


def export():
    d, means, _, p = load()
    c, fits = calibrate(d, p, portable=True)
    coef = fits["2027"]
    m = d["year"] == 2027
    pin = json.loads((W12 / "fit.json").read_text())
    require(checksum(P12 / "starter.json") == pin["starter"], "W12 tree drift")
    tree = json.loads((P12 / "starter.json").read_text())
    marginal, conditional, adjusted = inputs(
        tree, means["W11"][m], d["play"][m], d["club"][m], d["role"][m], d["stint"][m], coef["coef"]
    )
    for v, w in (
        (marginal, p["slots"][m]),
        (conditional, p["raw_conditional"][m]),
        (adjusted, c[m]),
    ):
        np.testing.assert_allclose(v, w, atol=1e-10, rtol=0)
    save(
        "export",
        dict(
            fit=coef,
            tree=pin["starter"],
            candidates=len(adjusted),
            pilot=checksum(HERE / "pilot.md"),
        ),
    )


def team_predictions(ids, play, raw, cal, lineup):
    scores = {}
    for name, c in (("fixed", raw), ("calibrated", cal)):
        result, _ = roster(
            {p: (float(x), float(v)) for p, x, v in zip(ids, play, c, strict=True)},
            5,
            unlisted=0.02,
            preserve_play=True,
        )
        scores[name] = {p: v.start for p, v in result.items()}
    if lineup is None:
        scores["lineup"] = dict(scores["calibrated"])
    else:
        group = set(lineup["ids"])
        require(
            len(group) == len(lineup["ids"]) == 5
            and lineup["status"] in ("confirmed", "projected"),
            "bad five",
        )
        if lineup["status"] == "confirmed":
            scores["lineup"] = {p: float(p in group) for p in ids}
        else:
            shifted = expit(logit(cal) + math.log(3) * np.isin(ids, list(group)))
            out, _ = roster(
                {p: (float(x), float(v)) for p, x, v in zip(ids, play, shifted, strict=True)},
                5,
                unlisted=0.02,
                preserve_play=True,
            )
            scores["lineup"] = {p: v.start for p, v in out.items()}
    return scores


def project(a, row, coef, news):
    out = {}
    cut = instant(row["cutoff"])
    for t in row["teams"]:
        ids = np.array(sorted(k for k, v in row["players"].items() if v["team"] == t))
        if not len(ids):
            continue
        play = np.array([row["players"][i]["play"] for i in ids])
        b = np.array([row["players"][i]["pairs"] for i in ids])
        role, stint = aggregate(ids, past(a, row["event"], t, cut), play)
        marginal, c, cal = inputs(a["tree"], b, play, np.zeros(len(ids)), role, stint, coef)
        estimates = team_predictions(ids, play, c, cal, news.get(t))
        for i, p in enumerate(ids):
            out[str(p)] = dict(
                team=t,
                play=float(play[i]),
                lineup_play=max(float(play[i]), estimates["lineup"][p]),
                p=dict(W12=float(marginal[i]), **{k: v[p] for k, v in estimates.items()}),
            )
    require(out and out.keys() == row["players"].keys(), "candidate mismatch")
    return out


if __name__ == "__main__":
    export()
