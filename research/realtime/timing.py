"""W319–320. Hold the game, minute and price fixed as feed delay increases."""

import json

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.combinations.source import write
from research.endgame.pregame import inputs
from research.walkforward.clock import monday

from .acquire import HERE, ROOT, get
from .archive import DELAYS, WINDOWS, observe, panel, prefix_arg, timeline
from .grade import accuracy, forecasts, revise
from .model import features

PLAN = "1ba0eb7b1071d93804e6181dc0bff8aa1ca70ce6aecde5bd7b1eb80a6b3ad1b7"


def snapshots(q, pin):
    # One read per game, regardless of the number of overlapping windows.
    out = np.full((len(q["index"]), len(DELAYS), 3), np.nan)
    for i, event in enumerate(q["event"]):
        ids = np.flatnonzero((q["index"] == i) & (q["lag"] == 0))
        if not len(ids):
            continue
        key = pin["rows"][event]["id"]
        pins = {}
        body = get(key, pins)
        require(pins[key] == pin["pins"][key], "changed summary")
        teams = {
            row["id"]: 1 if row["homeAway"] == "home" else -1
            for row in body["header"]["competitions"][0]["competitors"]
        }
        states, _ = timeline(body["plays"], teams, {})
        for row in ids:
            t = q["tip"][i] + 60 * q["minute"][row]
            for j, lag in enumerate(DELAYS):
                v = observe(states, t, lag)
                if v is not None and v[1] <= 120:
                    out[row, j] = v[1:4]
            np.testing.assert_array_equal(
                out[row, 0], [q[k][row] for k in ("seconds", "margin", "side")]
            )
    return out


def assess(q, ids, states, strength, beta, expected, infer):
    i = q["index"][ids]
    minute = q["minute"][ids]
    cut = q["tip"][i] + 60 * minute
    book = q["book"][i, minute, 0]
    mid = (1 + book[:, 0] - book[:, 1]) / 2
    priced = np.isfinite(mid)
    y = q["paid"][i]
    eligible = np.isfinite(states[:, :, 0])
    common = eligible.all(axis=1)
    forecast = {}
    blended = dict(market=mid)
    changes = {}
    for j, lag in enumerate(DELAYS):
        ok = eligible[:, j]

        def predict(k, j=j, ok=ok):
            pred = np.full(len(ids), np.nan)
            x = features(states[ok, k, 1], states[ok, k, 0], states[ok, j, 2], strength[ok])
            pred[ok] = expit(np.sum(x * beta[ok], axis=1))
            return pred

        v = predict(j)
        if not j:
            np.testing.assert_allclose(v, expected, atol=1e-12, rtol=0)
            forecast["fresh"] = v
        else:
            forecast[f"both_{lag}"] = v
            forecast[f"side_{lag}"] = predict(0)
        blended[f"quarter_{lag}"] = np.where(ok, revise(v, mid, 0.25), mid)
        changes[str(lag)] = dict(
            available=int(ok.sum()),
            priced=int((ok & priced).sum()),
            lead=int((states[common, 0, 1] != states[common, j, 1]).sum()),
            side=int((states[common, 0, 2] != states[common, j, 2]).sum()),
        )

    def grade(mask, p, base, tests):
        frame = dict(event=q["event"][i][mask], cut=cut[mask])
        return dict(
            n=int(mask.sum()),
            **accuracy(frame, {k: v[mask] for k, v in p.items()}, y[mask], base, tests),
        )

    return dict(
        anchors=len(ids),
        changes=changes,
        matched=grade(common, forecast, "fresh", infer),
        book=grade(common & priced, dict(market=mid, **forecast), "market", False),
        fallback=grade(priced, blended, "market", infer),
    )


def run(prefix=""):
    require(checksum(HERE / "timing.md") == PLAN, "changed plan")
    q = panel(prefix)
    p = forecasts(prefix)
    model = HERE / (prefix + "model.json")
    fits = json.loads(model.read_text())["fits"]
    pin = json.loads((HERE / (prefix + "games.json")).read_text())
    data, _, _ = inputs()
    strength = dict(zip(data["event"], data["location"] * 48 / 46, strict=True))
    states = snapshots(q, pin)
    results = {}
    for w in WINDOWS:
        ix = np.flatnonzero((q["window"] == w) & (q["lag"] == 0))
        games = q["index"][ix]
        beta = np.array([fits[str(t)]["context"] for t in monday(q["tip"][games])])
        power = np.array([strength[e] for e in q["event"][games]])
        r = assess(q, ix, states[ix], power, beta, p["context"][ix], w == 60)
        print(w, r["matched"]["n"], r["matched"]["brier"]["means"], flush=True)
        results[str(w)] = r
    write(ROOT / (prefix + "timing.json"), dict(plan=PLAN, model=checksum(model), results=results))


if __name__ == "__main__":
    run(prefix_arg())
