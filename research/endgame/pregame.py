"""W303–304. Integrate over possible late leads, then over extra time."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint import data as joint
from research.joint.model import configuration
from research.joint.overtime import group
from research.lateprops.grade import paired
from research.paths import engine
from research.teamplay.data import load as teams
from research.walkforward.clock import blocks, monday
from statseye.finish import Finish

from .clock import CAP, LIMIT
from .data import HERE, PLAN, ROOT, load

M = np.arange(-100, 101)


def inputs():
    d = load()
    g, _, _ = teams()
    path = joint.ROOT / "nba.npz"
    pin = json.loads((joint.HERE / "report.json").read_text())["nba"]
    require(checksum(path) == pin["forecast"], "margin forecast drift")
    with np.load(path) as f:
        pos = {k: i for i, k in enumerate(f["event"])}
        take = np.array([pos[e] for e in d["event"]])
        for k in ("event", "cut", "ready", "year"):
            np.testing.assert_array_equal(f[k][take], d[k])
        p = f["p"][take]
    # A missing team roster is irrelevant for estimating late lead variance.
    d["location"] = (p @ M) * (46 / 48)
    pos = {e: i for i, e in enumerate(d["event"])}
    ix = np.array([pos[e] for e in g["event"]])
    for k in ("cut", "event", "ready", "total", "margin", "year"):
        np.testing.assert_array_equal(d[k][ix], g[k])
    np.testing.assert_array_equal(p[ix], g["p"])
    return d, g, ix


def integrate(model, mu, sd, extra, conditional):
    # A matrix advances every possible pre-finish lead into regulation.
    support = np.clip(M, -CAP, CAP)
    delta = model.distributions(np.arange(-CAP, CAP + 1), conditional=conditional)[0]
    index = M[None, :] - M[:, None]  # final column minus starting row
    kernel = delta[support[:, None] + CAP, index.clip(-LIMIT, LIMIT) + LIMIT] * (
        abs(index) <= LIMIT
    )
    prior = np.exp(-0.5 * ((mu[:, None] - M) / sd) ** 2)
    prior /= prior.sum(1, keepdims=True)
    regulation = prior @ kernel
    regulation /= regulation.sum(1, keepdims=True)
    overtime = regulation[:, 100].copy()
    regulation[:, 100] = 0
    extra_mass = overtime[:, None] * (extra / extra.sum())
    final = regulation + extra_mass
    risk = np.divide(extra_mass, final, out=np.zeros_like(final), where=final > 0)
    np.testing.assert_allclose(final.sum(1), 1, atol=1e-12)
    np.testing.assert_allclose((risk * final).sum(1), overtime, atol=1e-12)
    return final, risk, overtime


def learn(d, ix, lag=0, mutate=None):
    model = Finish(LIMIT, CAP)
    n = len(ix)
    result = {k: (np.empty((n, 201)), np.empty((n, 201)), np.empty(n)) for k in ("base", "lead")}
    ready = d["ready"] + lag * 3600
    end = d["last"][:, 0].copy()
    lead = d["lead"][:, 0].copy()
    margin = d["margin"].astype(int).copy()
    if mutate is not None:
        later = ready > mutate
        end[later] = [1, 9]
        lead[later] = 15
        margin[later] = 10
    extra = np.exp(-0.5 * (M / 6) ** 2) * (M != 0)
    extra *= 20 / extra.sum()
    count, ss = 50, 50 * 14.0**2
    row = np.full(len(ready), -1)
    row[ix] = np.arange(n)
    for t, now, past in blocks(monday(d["cut"] + 900), ready):
        if len(past):
            require(ready[past].max() <= t, "late training score")
            use = past[d["valid"][past]]
            model.update(lead[use], *end[use].T)
            ss += ((lead[use] - d["location"][use]) ** 2).sum()
            count += len(use)
            ot = past[d["ot"][past] > 0]
            np.add.at(extra, 100 + margin[ot], 0.5)
            np.add.at(extra, 100 - margin[ot], 0.5)
        now = now[row[now] >= 0]
        if not len(now):
            continue
        for k, v in result.items():
            values = integrate(model, d["location"][now], np.sqrt(ss / count), extra, k == "lead")
            for a, b in zip(v, values, strict=True):
                a[row[now]] = b
    return result


def rps(p, y, start):
    return ((p.cumsum(1) - (np.arange(p.shape[1]) + start >= y[:, None])) ** 2).sum(1)


def loss(g, ot, model):
    v = {}
    for name, (p, _, rate) in model.items():
        win = p[:, 101:].sum(1)
        actual = g["margin"].astype(int)
        v[name] = dict(
            ot=(rate - ot) ** 2,
            winner=-np.log(np.where(actual > 0, win, 1 - win)),
            margin=rps(p, actual, -100),
            exact_margin=-np.log(p[np.arange(len(p)), actual + 100]),
        )
    return v


def paths(g, ot):
    parts = [engine.paths(k) for k in ("linked", "repeat")]
    for q in parts:
        np.testing.assert_array_equal(q["event"], g["event"])
    m = np.concatenate([q["meta"].astype(int) for q in parts], axis=1)
    margin = m[:, :, 4] - m[:, :, 5]
    win = ((margin > 0).sum(1) + 0.5) / (margin.shape[1] + 1)
    rate = (m[:, :, 0] > 0).mean(1)
    require(abs(margin).max() <= 100, "simulated margin support")
    pmf = np.stack([np.bincount(a + 100, minlength=201) for a in margin]) / margin.shape[1]
    # Half a pseudo-observation for every nonzero margin for exact loss.
    smooth = (pmf * margin.shape[1] + 0.5 * (M != 0)) / (margin.shape[1] + 100)
    return dict(
        ot=(rate - ot) ** 2,
        winner=-np.log(np.where(g["margin"] > 0, win, 1 - win)),
        margin=rps(pmf, g["margin"], -100),
        exact_margin=-np.log(smooth[np.arange(len(m)), g["margin"].astype(int) + 100]),
    ), rate


def totals(g, risk):
    grid = configuration("nba")[0]
    out = {k: np.empty((len(g["cut"]), 2)) for k in risk}
    for i, params in enumerate(g["params"]):
        m, t = int(g["margin"][i]), int(g["total"][i])
        laws = [grid.normal(g["p"][i], g["mu"][i] + params[j], params[j + 2]) for j in (0, 1)]
        for k, r in risk.items():
            f = laws[0].mix(laws[1], r[i])
            np.testing.assert_allclose(f.pmf("margin"), g["p"][i], atol=1e-12)
            out[k][i] = (
                -np.log(f.exact((t + m) // 2, (t - m) // 2)),
                rps(f.pmf("total")[None], np.array([t]), 0)[0],
            )
    return {k: dict(score=a[:, 0], total=a[:, 1]) for k, a in out.items()}


def report(g, metrics, rate):
    results = {}
    for year in (2026, 2027):
        mask = g["year"] == year
        f = dict(cut=g["cut"][mask] + 900, event=g["event"][mask])
        r = dict(n=int(mask.sum()), rate={k: v[mask].mean() for k, v in rate.items()}, metrics={})
        for metric in metrics["reference"]:
            values = {k: v[metric][mask] for k, v in metrics.items()}
            tests = paired(f, values, [("lead", k) for k in values if k != "lead"])
            passed = all(
                v[unit]["interval"][1] < 0 for v in tests.values() for unit in ("week", "game")
            )
            r["metrics"][metric] = dict(
                means={k: v.mean() for k, v in values.items()}, tests=tests, passed=passed
            )
        results[str(year)] = r
    return results


def run():
    d, g, ix = inputs()
    ot = d["ot"][ix] > 0
    old, prior = paths(g, ot)
    ref = g["params"][:, 5:][:, group(M)]
    expected = (ref * g["p"]).sum(1)
    pivot = np.median(g["cut"])
    early = g["cut"] + 900 <= pivot
    results = {}
    for delay in (0, 48):
        v = learn(d, ix, delay)
        alt = learn(d, ix, delay, pivot)
        for k in v:
            for r, s in zip(v[k], alt[k], strict=True):
                np.testing.assert_array_equal(r[early], s[early])
                require((r != s).any(), "ineffective audit")
        v["reference"] = (g["p"], ref, expected)
        metrics = loss(g, ot, v)
        metrics["paths"] = old
        rates = {k: r[2] for k, r in v.items()}
        rates.update(paths=prior, observed=ot)
        risk = {k: r[1] for k, r in v.items()}
        held = {k: (p * g["p"]).sum(1) for k, p in risk.items()}
        results[str(delay)] = dict(
            direct=report(g, metrics, rates), anchored=report(g, totals(g, risk), held)
        )
        for kind, years in results[str(delay)].items():
            for year, r in years.items():
                print(
                    delay,
                    kind,
                    year,
                    r["rate"],
                    {k: q["passed"] for k, q in r["metrics"].items()},
                    flush=True,
                )
                if kind == "direct":
                    ref_score = json.loads((engine.HERE / "score.json").read_text())["reports"]
                    for k in ("winner", "margin"):
                        for key, arm in (("reference", "reference"), ("paths", "both")):
                            np.testing.assert_allclose(
                                r["metrics"][k]["means"][key],
                                ref_score[k][year]["means"][arm],
                                atol=1e-12,
                                rtol=0,
                            )
    write(
        ROOT / "pregame.json",
        dict(
            data=checksum(HERE / "data.json"),
            engine=checksum(engine.HERE / "engine.json"),
            plan=PLAN,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
