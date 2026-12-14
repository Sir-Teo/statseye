"""W334–337. Test field position and potential time consumption separately."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.models import week_start
from statseye.offset import OddsUpdate

from . import college, states
from .data import HERE, ROOT
from .grade import METRICS, confidence, evaluate
from .model import design, ratings
from .resources import DESIGN, attach
from .transport import TEST, august, fit

PAIRS = [
    ("budget", "flex"),
    ("budget", "original"),
    ("budget", "score"),
    ("spread", "budget"),
    ("spread", "published"),
    ("flex", "original"),
]
DELAY = 43200


def features(d, power, arm):
    basic = design(d, power)
    if arm == "original":
        return basic
    m, t, s, r, u, y, b = [
        d[k] for k in ("lead", "clock", "side", "down", "distance", "yard", "defense")
    ]
    a = abs(m)
    sign = np.sign(m)
    bands = ((a == 1) | (a == 2), a == 3, (a >= 4) & (a <= 6), a == 7, a == 8, a > 8)
    score = [sign * band * (t <= sec) for sec in (900, 120, 60, 30) for band in bands]
    if arm == "score":
        return np.column_stack([basic[:, :7], *score])
    short = t <= 120
    z = (50 - y) / 30
    diff = np.log1p(u) / 2
    possession = [s * band for band in (a == 0, *bands)]
    field = [v * f for v in possession for f in (1, short, z, short * z)]
    field.extend(
        [
            s * diff * short,
            s * short * (r >= 3),
            s * short * (r >= 3) * diff,
            s * short * (r == 4) * z,
            s * short * (a == 0) * (y <= 35),
            s * short * (r == 4) * diff,
        ]
    )
    x = np.column_stack([basic, *score, *field])
    if arm == "flex":
        return x
    require(arm in ("budget", "spread"), "unexpected model")
    spare = 40 * np.maximum(4 - r - b, 0) - t
    lead = m * s > 0
    cover = spare >= 0
    soft = np.tanh(spare / 40)
    use = short * lead * s
    return np.column_stack(
        [
            x,
            use * cover,
            use * soft,
            use * b / 3,
            use * (r == 1),
            use * (r == 4),
            use * cover * (a <= 8),
            use * soft * (a <= 8),
            s * short * (~lead) * b / 3,
            s * short * (~lead) * soft,
        ]
    )


def inputs(d):
    power = ratings(d, DELAY)
    return power, np.where(np.isfinite(d["line"]), d["line"], power)


def build(d, key):
    ix = d["train"]
    sample = {k: v[ix] if len(v) == len(d["index"]) else v for k, v in d.items()}
    sample["train"] = np.arange(len(ix))
    power, line = inputs(d)
    models = {}
    for arm in ("original", "score", "flex", "budget", "spread"):
        x = features(sample, line if arm == "spread" else power, arm)
        for year in TEST if key == "college" else (2024,):
            _, audit = fit(sample, x, august(year), DELAY)
            models.setdefault(str(year), {})[arm] = audit
    return models


def evaluate_models(d, models, source):
    g, w, ix = d["anchors"].T
    choose = (d["year"][g] >= 2024) & (w == 120)
    g, ix = g[choose], ix[choose]
    years = d["year"][g]
    sample = {k: v[ix] if len(v) == len(d["index"]) else v for k, v in d.items()}
    power, line = inputs(d)
    pred = dict(published=d["vendor" if "vendor" in d else "vegas"][ix])
    for arm in ("original", "score", "flex", "budget", "spread"):
        x = features(sample, line if arm == "spread" else power, arm)
        pred[arm] = np.full(len(g), np.nan)
        for year in TEST:
            use = years == year
            fit_year = year if source == "college" else 2024
            require((d["tip"][g[use]] >= august(fit_year)).all(), "future model")
            model = OddsUpdate(tuple(models[str(fit_year)][arm]["beta"]), 30.0)
            pred[arm][use] = model.predict(np.full(use.sum(), 0.5), x[use])
    result = dict(all=evaluate(d, g, pred, PAIRS))
    for key, use in [("close", abs(d["lead"][ix]) <= 8)] + [(str(y), years == y) for y in TEST]:
        result[key] = evaluate(d, g[use], {k: v[use] for k, v in pred.items()})
    result["passed"] = {
        k + "_vs_" + ref: confidence(result["all"], k + "_vs_" + ref)
        and all(
            result[str(year)][m]["means"][k] < result[str(year)][m]["means"][ref]
            for m in METRICS
            for year in TEST
        )
        for k, ref in PAIRS
    }
    truth = 0.5 + 0.5 * np.sign(d["h"][g] - d["a"][g])
    result["tails"] = {}
    for k, p in pred.items():
        use = (p <= 0.05) | (p >= 0.95)
        result["tails"][k] = dict(
            n=int(use.sum()),
            expected=float(np.minimum(p, 1 - p)[use].sum()),
            observed=float(abs((p[use] > 0.5).astype(float) - truth[use]).sum()),
        )
    _, weeks = np.unique(week_start(d["tip"][g]), return_inverse=True)
    for k, ref in PAIRS:
        for metric in METRICS:

            def loss(p, metric=metric):
                return (
                    (p - truth) ** 2
                    if metric == "brier"
                    else -truth * np.log(p.clip(1e-6)) - (1 - truth) * np.log((1 - p).clip(1e-6))
                )

            delta = loss(pred[k]) - loss(pred[ref])
            keep = weeks != np.argmax(abs(np.bincount(weeks, weights=delta)))
            result["all"][metric]["tests"][k + "_vs_" + ref]["without_week"] = float(
                delta[keep].mean()
            )
    print(
        source,
        len(g),
        {k: round(v, 6) for k, v in result["all"]["brier"]["means"].items()},
        result["passed"],
        flush=True,
    )
    return result


def run():
    nfl = attach(states.load(), "nfl")
    cfb = attach(college.load(), "college")
    league = build(nfl, "nfl")
    school = build(cfb, "college")
    write(
        ROOT / "frozen.json",
        dict(
            design=DESIGN,
            resources=checksum(HERE / "resources.json"),
            cut=august(2024),
            models=league["2024"],
        ),
    )
    results = dict(
        nfl=evaluate_models(nfl, league, "nfl"),
        transfer=evaluate_models(cfb, league, "nfl"),
        local=evaluate_models(cfb, school, "college"),
    )
    write(
        ROOT / "budget.json",
        dict(design=DESIGN, frozen=checksum(ROOT / "frozen.json"), local=school, results=results),
    )


if __name__ == "__main__":
    run()
