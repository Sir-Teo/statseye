"""W46. Separate win probabilities from the conditional severity of a win."""

from dataclasses import replace

import numpy as np
from scipy.special import ndtri

from research.arena.data import checksum, require
from research.flow.features import mid, quotes, width
from research.universal.data import FIRST, NBA, NFL, SOCCER, load
from research.walkforward.clock import monday
from research.walkforward.longrun import sample
from research.winners.strength import spread_release

from .market import BASE, DECISION, archive
from .model import HERE, compare, density, fit, save
from .transfer import basketball, brier, grade, law_for, summary, team


def reconcile(p, outcomes):
    b = p.shape[1] // 2
    require(
        p.shape[1] == 2 * b + 1
        and outcomes.shape in ((len(p), 2), (len(p), 3))
        and (p >= 0).all()
        and (outcomes >= 0).all()
        and np.allclose(outcomes.sum(1), 1, atol=1e-12, rtol=0),
        "invalid reconciliation",
    )
    result = p.copy()
    for j, sl in ((0, slice(0, b)), (-1, slice(b + 1, None))):
        mass = p[:, sl].sum(1, keepdims=True)
        require((mass > 0).all(), "missing side")
        result[:, sl] = p[:, sl] / mass * outcomes[:, j, None]
    result[:, b] = outcomes[:, 1] if outcomes.shape[1] == 3 else 0
    return result


def generate(base, x, y, test, outcomes):
    slope = float((x @ y) / (x @ x)) if x @ x else 1.0
    scale = float(np.sqrt(np.mean((y - x * slope) ** 2)))
    normal = replace(base, scale=scale)
    law = fit(normal, slope * x, y)
    grid = density(normal, x * slope)
    prior = grid.mean(0)
    counts = np.bincount(y.astype(int) + base.bound, minlength=len(prior))
    hist = counts + 100 * prior
    masses = dict(
        flat=density(normal, test * slope, conditional=True),
        learned=density(law, test * slope, conditional=True),
        empirical=np.repeat(((hist + hist[::-1]) / 2)[None, :], len(test), axis=0),
    )
    forecasts = {k: reconcile(m, outcomes) for k, m in masses.items()}
    # Exercise the dependency-free serving path for every season.
    for j in (0, len(test) - 1):
        target = outcomes[j] if outcomes.shape[1] == 3 else (outcomes[j, 0], 0, outcomes[j, 1])
        np.testing.assert_allclose(
            law.reconcile(slope * test[j], target), forecasts["learned"][j], atol=1e-13, rtol=0
        )
    return forecasts, dict(scale=scale, slope=slope, n=len(y), weights=law.weights)


def study(d):
    league = d["league"]
    y, x, year, cut, ready, original = [
        d[k] for k in ("margin", "x", "year", "cut", "ready", "original")
    ]
    audit = {}
    blocks = []
    for season in np.unique(year[year >= FIRST[league]]):
        use = year == season
        past = (year < season) & (ready < min(cut[use]))
        p, h = generate(law_for(league), x[past], y[past], x[use], original[use])
        audit[str(season)] = h
        block = dict(year=year[use], week=monday(cut[use]), original=brier(original[use], y[use]))
        for k, v in p.items():
            scores = grade(v, y[use], league != NBA)
            np.testing.assert_allclose(scores["brier"], block["original"], atol=1e-12, rtol=0)
            block.update({k + "_" + a: t for a, t in scores.items()})
        blocks.append(block)
    return {k: np.concatenate([b[k] for b in blocks]) for k in blocks[0]}, audit


def markets():
    d, _, _, _ = archive()
    g = sample()
    old = (g["year"] < 2027) & (spread_release(g) < min(d["cut"]))
    w = mid(quotes(d["winner"][:, :, : DECISION + 1])[0][:, :, -1]).mean(1)
    forecasts, audit = generate(
        BASE, g["spread"][old], g["margin"][old], 13 * ndtri(w), np.column_stack((1 - w, w))
    )
    price = quotes(d["spread"][:, :, : DECISION + 1])[0][:, :, -1]
    raw = mid(price)
    results = {}
    scores = {}
    for k, p in forecasts.items():
        scores[k] = grade(p, d["margin"], False)
    for mask, valid in (("all", np.isfinite(raw)), ("cent", width(price) <= 0.01000001)):
        has = valid.any(1)

        def avg(t, valid=valid, has=has):
            return np.where(valid, t, 0).sum(1)[has] / valid.sum(1)[has]

        ref = avg((raw - d["paid"]) ** 2)
        r = {}
        for k, p in forecasts.items():
            s = np.cumsum(p[:, ::-1], 1)[:, ::-1]
            q = np.take_along_axis(s, BASE.bound + 1 + np.floor(d["level"]).astype(int), axis=1)
            r[k] = dict(
                brier=compare(d["date"][has], ref, avg((q - d["paid"]) ** 2), 6),
                quote_mae=float(avg(np.abs(raw - q)).mean()),
            )
        results[mask] = r
    return dict(
        audit=audit,
        spreads=results,
        scores={k: {s: float(t.mean()) for s, t in vals.items()} for k, vals in scores.items()},
    )


def run():
    groups, audits = {}, {}
    for k, d in basketball():
        groups[k], audits[k] = study(d)
    rows = load()
    for league in (NFL, *SOCCER):
        groups[league], audits[league] = study(team(rows[league]))
    groups["soccer"] = {
        k: np.concatenate([groups[t][k] for t in SOCCER]) for k in groups[SOCCER[0]]
    }
    stats = {k: summary(v, 6) for k, v in groups.items()}
    for k in ("full", "nfl", "soccer"):
        print(
            k,
            stats[k]["all"],
            stats[k]["pairs"]["exact"]["interval"],
            stats[k]["pairs"]["rps"]["interval"],
        )
    market = markets()
    print(market["spreads"])
    save(
        "condition",
        dict(protocol=checksum(HERE / "condition.md"), audit=audits, reports=stats, market=market),
    )


if __name__ == "__main__":
    run()
