"""Nested annual distribution tests with expanding, release-by-release mean forecasts."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.arena.players import rps
from research.frontier.counts import STATS5, context, design, get, threshold
from research.walkforward.longrun import predict, sample

from .state import HERE, ROOT, histories, latent, regime

CANDIDATES = ("opportunity", "bayes", "regime", "memory", "combined")
YEARS = (2020, 2021, 2025, 2026, 2027)


def reference(tag):
    f = Path(".data/walkforward") / (tag + ".npz")
    report = json.loads(Path("research/walkforward/longrun.json").read_text())
    require(checksum(f) == report[tag]["forecast_hash"], "W1 archive mismatch")
    with np.load(f) as data:
        return data["autoregressive"]


def mean_forecasts(d):
    game, key, x, y = d["pg"], d["pids"], d["px"], d["py"]
    team = np.where(get(x, "home"), d["home"][game], d["away"][game])
    t = d["cut"][game]
    release = np.where(y[:, 0] > 0, d["ready"][game], np.inf)
    base = design(x)
    means = {}
    for tag in CANDIDATES:
        if tag == "opportunity":
            z = base
        elif tag == "bayes":
            fixed, _ = latent(key, team, x, t, release, y, False)
            z = np.column_stack((base, fixed))
        elif tag == "regime":
            state, flags = latent(key, team, x, t, release, y, True)
            switches = regime(x, state, flags)
            z = np.column_stack((base, state, switches))
        elif tag == "memory":
            error = y - means["opportunity"]
            residual = histories(key, t, np.where(np.isfinite(error[:, 0]), release, np.inf), error)
            z = np.column_stack((base, residual))
        else:
            z = np.column_stack((base, state, switches, residual))
        means[tag], last = predict(z, y, t, release)
        require((last <= t).all(), "late player fit")
        del z
        print(tag, flush=True)
    return means, flags, release


def choose(means, y, mask):
    require(mask.any(), "empty inner validation")
    errors = {k: np.mean((p[mask] - y[mask]) ** 2, axis=0) for k, p in means.items()}
    relative = {k: float((err / errors["opportunity"]).mean()) for k, err in errors.items()}
    return min(relative, key=relative.get), relative


def d1(d, rows, year):
    name = "counts-older.npz" if year <= 2021 else "counts-nba.npz"
    pins = json.loads(Path("research/frontier/results.json").read_text())["evidence"]
    f = Path(".data/frontier") / name
    require(checksum(f) == pins[name], "D1 scores drift")
    with np.load(f) as data:
        mask = data["year"] == year
        for k, a in [
            ("player", d["pids"]),
            ("cut", d["cut"][d["pg"]]),
            ("event", d["event"][d["pg"]]),
        ]:
            require(np.array_equal(data[k][mask], a[rows]), "D1 sample drift")
        require(np.array_equal(data["played"][mask], d["py"][rows, 0] > 0), "D1 labels drift")
        return data["opportunity"][mask]


def distributions(d, means, release):
    year = d["year"][d["pg"]]
    t = d["cut"][d["pg"]]
    x, y = d["px"], d["py"]
    scores = []
    log = {}
    saved = {}
    for season in YEARS:
        test = (year == season) & np.isfinite(d["ready"][d["pg"]])
        start = t[test].min()
        fit = (year >= 2018) & (year < season) & (release <= start)
        require(
            (t[fit] < start).all()
            and all(np.isfinite(m[fit | test]).all() for m in means.values()),
            "training overlap",
        )
        chosen, losses = choose(means, y, fit)
        log[str(season)] = dict(
            chosen=chosen,
            relative_mse=losses,
            train=int(fit.sum()),
            start=int(start),
            last=int(release[fit].max()),
        )
        results = {"D1": d1(d, test, season)}
        for j, name in enumerate(STATS5, 1):
            pair = context(x[fit], name), context(x[test], name)
            for k, v in means.items():
                pmf = threshold(
                    np.maximum(v[fit, j], 0), np.maximum(v[test, j], 0), y[fit, j], pair
                )
                if season == 2027:
                    saved[k + "_" + name] = pmf.astype("f4")
                results.setdefault(k, []).append(rps(pmf, y[test, j]))
        for k in means:
            results[k] = np.column_stack(results[k])
        results["nested"] = results[chosen]
        scores.append((np.flatnonzero(test), results))
        if season == 2027:
            np.savez(
                ROOT / "pmfs.npz",
                event=d["event"][d["pg"][test]],
                player=d["pids"][test],
                cut=t[test],
                **saved,
            )
        print(season, chosen, flush=True)
    ix = np.concatenate([a for a, _ in scores])
    full = {k: np.concatenate([b[k] for _, b in scores]) for k in scores[0][1]}
    return ix, full, log


def summarize(year, t, scores, keep):
    base = scores["D1"][keep]
    alt = {k: v[keep] for k, v in scores.items() if k != "D1"}
    return dict(
        n=int(keep.sum()),
        reference=base.mean(0).tolist(),
        by_stat={k: (v.mean(0) / base.mean(0) - 1).tolist() for k, v in alt.items()},
        tests=intervals(year[keep], t[keep], base, alt, relative=True),
    )


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d = sample()
    means, flags, release = mean_forecasts(d)
    ix, full, log = distributions(d, means, release)
    event = d["pg"]
    year, t = d["year"][event], d["cut"][event]
    known = np.isfinite(release) & (year >= 2018)
    y = d["py"]
    w1 = reference("player")
    require(w1.shape == y.shape, "bad W1 shape")
    result = dict(
        plan=checksum(HERE / "plan.md"),
        inner=log,
        mae={
            k: np.abs(v[known] - y[known]).mean(axis=0).tolist()
            for k, v in dict(means, W1=w1).items()
        },
        n=int(known.sum()),
        pmfs=checksum(ROOT / "pmfs.npz"),
    )
    np.savez(ROOT / "means.npz", **means, flags=flags)
    result["means"] = checksum(ROOT / "means.npz")
    result["rps"] = {}
    for k, m in [
        ("all", known),
        ("role_change", flags.any(axis=1)),
        ("no_flag", ~flags.any(axis=1)),
        *((str(s), year == s) for s in YEARS),
    ]:
        result["rps"][k] = summarize(year[ix], t[ix], full, (known & m)[ix])
    (ROOT / "players.json").write_text(
        json.dumps(result, indent=2, allow_nan=False, sort_keys=True) + "\n"
    )
    print(result["mae"], result["rps"]["all"]["tests"])


if __name__ == "__main__":
    run()
