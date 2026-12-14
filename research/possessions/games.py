"""Out-of-time corrections to the W15 game forecasts and W2 totals."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.impact.fit import correct
from research.tight.analysis import fresh_cent
from research.walkforward.longrun import sample
from research.winners.archive import HERE as W6
from research.winners.archive import ROOT as P6
from research.winners.evaluate import compare, expanding, join, models, simulate
from research.winners.strength import reference, spread_release

from .data import HERE, ROOT, save
from .fit import VARIANTS, features, load

P15 = ROOT.parent / "impact"
W15 = HERE.parent / "impact"


def corrected(g, p, x, available):
    t = g["cut"]
    out = {}
    for name, base, target, clock in [
        ("price", p["full"], g["spread"], g["release"]),
        ("sports", p["sports"], g["margin"], g["ready"]),
        ("total", p["total"], g["total"], g["ready"]),
    ]:
        predictions = {"anchor": base}
        for k, v in x.items():
            z = v[:, 0] + (1 if name == "total" else -1) * v[:, 1]
            z[~available] = np.nan
            predictions[k] = correct(t, clock, z, target, base)
            if k == "full":
                predictions["scoring"] = correct(t, clock, z[:, [0, 4]], target, base)
        out[name] = predictions
    return out


def report(g, out, m):
    y = g["margin"][m]
    t = g["cut"][m]
    year = g["year"][m]
    table = {}
    for name, p in out.items():
        forecasts = {k: v[m] for k, v in p.items()}
        target = g["total"][m] if name == "total" else y
        metrics = dict(mae={k: np.abs(v - target) for k, v in forecasts.items()})
        if name != "total":
            prob = {k: ndtr(v / 13) for k, v in forecasts.items()}
            metrics["brier"] = {k: (v - (y > 0)) ** 2 for k, v in prob.items()}
            metrics["spread"] = {k: np.abs(v - g["spread"][m]) for k, v in forecasts.items()}
        detail = {}
        for k, values in metrics.items():
            good = np.isfinite(values["anchor"])
            scores = {s: v[good] for s, v in values.items()}
            detail[k] = dict(
                n=int(good.sum()),
                mean={s: v.mean() for s, v in scores.items()},
                paired=intervals(year[good], t[good], scores.pop("anchor"), scores),
            )
        if name != "total":
            detail["binary"] = {k: binary(v, y > 0) for k, v in prob.items()}
        table[name] = detail
    return table


def exchange(g, p, full):
    for name, key in [("quotes", "quotes"), ("strength", "file")]:
        pin = json.loads(
            (W6 / ("archive.json" if name == "quotes" else "strength.json")).read_text()
        )
        require(checksum(P6 / (name + ".npz")) == pin[key], "W6 drift")
    f = dict(np.load(P6 / "strength.npz"))
    f.update(lagged=p["lagged"], W15=p["full"], W17=full)
    d, s = join(dict(np.load(P6 / "quotes.npz")), g, f)
    prev = models(d, s)
    use = np.isfinite(prev["aux"])
    q = prev["midpoint"]
    x = [
        s[k] - q
        for k in (
            "W1",
            "combined",
            "result_filter",
            "prices",
            "combined_prices",
            "spread_filter",
            "spread_ridge",
            "ensemble",
        )
    ]
    pred = dict(midpoint=q)
    for k in ("W15", "W17"):
        z = np.column_stack([*x, s[k] - s["lagged"]])
        pred[k] = expanding(d["cut"], d["ready"], d["y"], q, z)
        pred[k + "_fixed"] = q + 0.1 * (s[k] - q)
    expected = json.loads((W15 / "market.json").read_text())
    with np.load(P15 / "market.npz") as prior:
        require(
            checksum(P15 / "market.npz") == expected["predictions"]
            and np.array_equal(prior["event"], d["event"][use])
            and np.array_equal(prior["expanded"], pred["W15"][use])
            and np.array_equal(prior["fixed"], pred["W15_fixed"][use]),
            "W15 price mismatch",
        )
    result = {}
    for k, m in dict(
        all=use, tight=use & fresh_cent(*d["lead"][:, 2, 1:].T), partial=use & (d["year"] == 2027)
    ).items():
        result[k] = dict(scores=compare(d, pred, m), execution=simulate(d, pred, m))
        print(
            "market", k, {a: round(b["brier"], 7) for a, b in result[k]["scores"]["scores"].items()}
        )
    return result


def run():
    g = sample()
    g["release"] = spread_release(g)
    d = load()
    x = {name: features(name)["x"] for name in VARIANTS}
    require(
        checksum(P15 / "forecasts.npz")
        == json.loads((W15 / "results.json").read_text())["predictions"],
        "W15 drift",
    )
    p = dict(np.load(P15 / "forecasts.npz"))
    p["total"] = reference("games", "forecast", "games")["combined"][:, 1]
    for k in ("cut", "event"):
        require(np.array_equal(d[k], g[k]) and np.array_equal(p[k], g[k]), "calendar mismatch")
    mass = np.bincount(d["club"], weights=d["w"], minlength=len(g["cut"]) * 2)
    valid = np.isclose(mass.reshape(-1, 2), 5).all(1)
    changed = np.bincount(d["pg"], weights=d["news"], minlength=len(valid)) > 0
    out = corrected(g, p, x, valid)
    end = int(np.datetime64("2026-01-12", "s").astype(int))
    prior = g["cut"] <= end
    alt = dict(g)
    for k, clock in [("margin", "ready"), ("total", "ready"), ("spread", "release")]:
        alt[k] = np.where(g[clock] > end, 99, g[k])
    challenge = corrected(alt, p, dict(full=np.where(prior[:, None, None], x["full"], 0)), valid)
    for k, v in out.items():
        require(
            np.array_equal(v["full"][prior], challenge[k]["full"][prior], equal_nan=True),
            "leaking game label",
        )
    path = ROOT / "games.npz"
    np.savez(path, event=g["event"], cut=g["cut"], **{k: v["full"] for k, v in out.items()})
    main = np.isin(g["year"], [2025, 2026])
    require(main.sum() == 2460 and np.isfinite(g["ready"][main]).all(), "changed seasons")
    masks = dict(
        primary=main,
        news=main & changed,
        prior=g["year"] == 2025,
        later=g["year"] == 2026,
        partial=(g["year"] == 2027) & np.isfinite(g["ready"]),
    )
    reports = {k: report(g, out, m) for k, m in masks.items()}
    for name, r in reports.items():
        print(
            name,
            [
                (k, round(v["anchor"], 6), round(v["full"], 6))
                for k, values in r.items()
                for v in [values["mae" if k == "total" else "brier"]["mean"]]
            ],
        )
    save(
        "games",
        dict(
            ratings=checksum(ROOT / "ratings.json"),
            file=checksum(path),
            corrected=int(valid[main].sum()),
            audit=int((prior & main).sum()),
            reports=reports,
        ),
    )
    save(
        "winners",
        dict(games=checksum(ROOT / "games.json"), reports=exchange(g, p, out["price"]["full"])),
    )


if __name__ == "__main__":
    run()
