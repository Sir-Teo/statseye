"""W220. Hide each player's own market and use other players' forecasts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conditional.forecast import snapshot
from research.lateprops.quotes import LEADS, decision, inputs
from research.possessions.market import tail
from research.teamplay.games import bridge, rosters
from research.teamplay.players import update
from statseye.conditioning import adjust_mass, location_scale
from statseye.sums import include_absence

from .roles import HERE, ROOT
from .scores import evaluate, retrieve


def lookup(d, tab):
    ix = {key: i for i, key in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(ix) == len(d["event"]), "duplicate identity")
    pos = np.array([ix.get(k, -1) for k in zip(tab["event"], tab["pid"], strict=True)])
    use = pos >= 0
    np.testing.assert_array_equal(d["cut"][pos[use]], tab["t30"][use])
    require(tab["known"][use].all(), "missing W167 match")
    return pos


def informed(original, position, strike, price, var):
    """Each observed marginal uses only its own point ladder and independent forecast."""
    out = original.copy()
    take = np.flatnonzero((position >= 0) & np.isfinite(price))
    counts = np.bincount(position[take], minlength=len(out))
    if not len(take):
        return out, counts
    ordered = take[np.argsort(position[take], kind="stable")]
    for ix in np.split(ordered, np.flatnonzero(np.diff(position[ordered])) + 1):
        j = position[ix[0]]
        surv = tail(original[position[ix]], strike[ix])
        shift = location_scale(
            surv, np.zeros(len(ix), int), price[ix], var[ix] * 0.01, np.ones((1, 1))
        )[0]
        out[j] = adjust_mass(original[j], *shift)
    return out, counts


def revise(prior, market, play, reserve, target):
    # All positions including the unlisted component have an explicit baseline.
    replacements = [include_absence(q, v) for q, v in zip(play, prior, strict=True)]
    law = bridge(market, play, reserve, limit=len(target) - 1)
    parts = law.leave_one_out(target, [*replacements, reserve])
    return update(prior, play, parts[:-1])


def infer(d, reserve, targets, models, tab, pos, q, var):
    points = (tab["stat"] == "pts") & (pos >= 0)
    prior, play = models["personal"]
    args = pos[points], tab["strike"][points], q[points], var[points]
    market, count = informed(prior, *args)
    # Alter one player's entire ladder per team, including reliability.
    groups = rosters(d)
    picked = np.array([ix[np.argmax(count[ix])] for ix in groups])
    alter = np.isin(args[0], picked)
    changed, _ = informed(
        prior, *args[:2], np.where(alter, 0.05, args[2]), np.where(alter, 1.5, args[3])
    )
    output = np.empty_like(prior)
    probability = np.empty_like(play)
    other = np.empty_like(count)
    checks = 0
    impact = 0
    for i, ix in enumerate(groups):
        params = play[ix], reserve[i], targets[i]
        prob = prior[ix]
        seen = market[ix]
        output[ix], probability[ix] = revise(prob, seen, *params)
        other[ix] = (count[ix] > 0).sum() - (count[ix] > 0).astype(int)
        j = int(np.argmax(count[ix]))
        if count[ix[j]]:
            # Independent direct reconstruction with every target input removed.
            adjusted = seen.copy()
            adjusted[j] = prob[j]
            law = bridge(adjusted, *params[:2], limit=len(targets[i]) - 1)
            *parts, _ = law.marginals(targets[i])
            m, a = update(adjusted, play[ix], parts)
            np.testing.assert_allclose(m[j], output[ix[j]], atol=1e-12, rtol=0)
            np.testing.assert_allclose(a[j], probability[ix[j]], atol=1e-12, rtol=0)
            m, a = revise(prob, changed[ix], *params)
            np.testing.assert_array_equal(m[j], output[ix[j]])
            require(a[j] == probability[ix[j]], "target price leaked")
            impact += int((abs(m - output[ix]).max(1) > 1e-9).sum())
            checks += 1
    require(checks and impact, "inactive exclusion control")
    for x, y in zip((output, probability), models["combined"], strict=True):
        np.testing.assert_allclose(x[other == 0], y[other == 0], atol=1e-12, rtol=0)
    return (output, probability), count, other, dict(checked=checks, other_changes=impact)


def selected(tab, a, bars, h, pos):
    frame, _ = decision(a, tab, bars, h)
    valid = (frame["stat"] == "pts") & (pos[frame["index"]] >= 0)
    d = {k: v[valid] for k, v in frame.items()}
    require((d["cut"] >= d["t30"] + 900).all(), "unavailable player input")
    return d, pos[d["index"]]


def run():
    d, reserve, targets, models = retrieve()
    tab, a, bars = inputs()
    pos = lookup(d, tab)
    results = {}
    for h in LEADS:
        q, var = snapshot(bars, h)
        q0, v0 = snapshot(bars[:, : 31 - h], h)
        np.testing.assert_array_equal(q, q0)
        np.testing.assert_array_equal(var, v0)
        peers, count, other, audit = infer(d, reserve, targets, models, tab, pos, q, var)
        select, ix = selected(tab, a, bars, h, pos)
        np.testing.assert_array_equal(q[select["index"]], select["midpoint"])
        forecasts = dict(models, peers=peers)
        predictions = {k: tail(m[ix], select["strike"]) for k, (m, _) in forecasts.items()}
        path = ROOT / f"peers{h}.npz"
        np.savez_compressed(path, ticker=select["ticker"], cut=select["cut"], **predictions)
        r = results[str(h)] = dict(
            audit=audit, file=checksum(path), n=len(ix), with_teammates=int((other[ix] > 0).sum())
        )
        for k, mask in (
            ("all", np.ones(len(count), bool)),
            ("missing", (count == 0) & (other > 0)),
            ("priced", (count > 0) & (other > 0)),
        ):
            tests = evaluate(d, forecasts, [("peers", v) for v in models], mask)
            r[k] = dict(
                rows=int(mask.sum()), played=int((mask & (d["y"][:, 0] > 0)).sum()), scores=tests
            )
        print(
            h,
            audit,
            r["missing"]["played"],
            r["missing"]["scores"]["conditional_rps"]["means"],
            flush=True,
        )
    write(ROOT / "peers.json", dict(scores=checksum(HERE / "scores.json"), results=results))


def read(frame, h):
    pin = json.loads((HERE / "peers.json").read_text())
    path = ROOT / f"peers{h}.npz"
    require(
        pin["scores"] == checksum(HERE / "scores.json")
        and pin["results"][str(h)]["file"] == checksum(path),
        "teammate drift",
    )
    with np.load(path) as f:
        for k in ("ticker", "cut"):
            np.testing.assert_array_equal(f[k], frame[k])
        return {k: f[k] for k in f.files if k not in ("ticker", "cut")}


if __name__ == "__main__":
    run()
