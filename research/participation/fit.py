"""Appearance probabilities from annual roster classifiers with blind fallback."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.followup import portable
from research.arena.games import no_report
from research.arena.metrics import fold_indices
from research.arena.players import boost
from research.frontier.counts import get
from research.walkforward.clock import Ridge, blocks
from statseye.nba_features import ABSENCE

from .data import COLS, HERE, LEADS, NAMES, NBA, ROOT, games, save

PINS = {
    "primary": "00a3261dbce6074e8a3d0b7d79e27c4da200a3ca840cfb6e210518e02e2a77a9",
    "partial": "eba93ea4e74826d29a4bbd09f126bf8a3c70c8a41af08c74e8bb886d65948d4d",
}


def panel():
    pin = json.loads((HERE / "features.json").read_text())
    require(
        checksum(ROOT / "features.npz") == pin["panels"]
        and checksum(NBA / "nba.npz") == pin["source"],
        "feature drift",
    )
    d = games()
    d.update(dict(np.load(ROOT / "features.npz")))
    return d


def reference(d):
    pieces = []
    for group, pin in PINS.items():
        file = NBA / f"b1-players-nba-{group}.npz"
        require(checksum(file) == pin, "B1 drift")
        pieces.append(dict(np.load(file)))
    r = {k: np.concatenate([p[k] for p in pieces]) for k in pieces[-1]}
    g = d["pg"]
    ix = (d["year"][g] >= 2025) & np.isfinite(d["ready"][g])
    require(
        np.array_equal(d["event"][g[ix]], r["event"])
        and np.array_equal(d["pids"][ix], r["player"])
        and np.array_equal(d["py"][ix, 0], r["minutes"]),
        "different B1 population",
    )
    return ix, r


def naive(x):
    return (0.15 + 0.85 * get(x, "fraction")) * (
        1 - sum(w * get(x, k.lower()) for k, w in ABSENCE.items())
    )


def history(x, h):
    return np.column_stack(
        (
            x,
            h[:, 1:],
            get(x, "gap") - get(x, "rest"),
            get(x, "min_3") - get(x, "role_min"),
            get(x, "min_10") - get(x, "previous_min"),
            get(x, "games") - get(x, "appearances"),
        )
    )


def roster(x, h, path, club):
    minutes = get(x, "role_min")
    chance = naive(x)

    def others(z):
        return np.bincount(club, weights=z)[club] - z

    energy = others(get(x, "min_10") * chance)
    peers = [others((minutes >= n) * chance) for n in (0, 8, 16, 24, 30)]
    return np.column_stack(
        (
            history(x, h),
            path[:, len(COLS) :],
            energy,
            240 - energy - get(x, "min_10"),
            others(chance * (1 - chance) * get(x, "min_10") ** 2),
            others((get(x, "previous_min") > 0) * chance),
            *peers,
        )
    )


def memory(d, p, *, weekly=True):
    g = d["pg"]
    cut = d["cut"][g]
    ready = np.where(np.isfinite(p), d["ready"][g], np.inf)
    y = (d["py"][:, 0] > 0).astype(float)
    flags = np.column_stack([get(d["px"], k.lower()) for k in NAMES])
    status = flags @ np.arange(1, len(NAMES) + 1)
    team = np.where(get(d["px"], "home"), d["home"][g], d["away"][g])
    h = np.zeros((len(p), 3))
    states = [{} for _ in range(3)]
    keys = [d["pids"], list(zip(d["pids"], status, strict=True)), team]
    result = p.copy()
    model = Ridge(3 + 2 + len(NAMES), 1, lam=500)

    def design(ix):
        return np.column_stack((h[ix], p[ix], p[ix] ** 2, flags[ix]))

    for _, ix, added in blocks(cut, ready, weekly=weekly):
        if len(added):
            err = y[added] - p[added]
            model.add(design(added), err[:, None])
            for field, (values, store) in enumerate(zip(keys, states, strict=True)):
                groups = {}
                for j, e in zip(added, err, strict=True):
                    k = (values[j], g[j]) if field == 2 else (values[j], j)
                    groups.setdefault(k, []).append(e)
                for (k, _i), ev in groups.items():
                    store[k] = 0.75 * store.get(k, 0) + 0.25 * sum(ev) / len(ev)
        valid = ix[np.isfinite(p[ix])]
        for field, (values, store) in enumerate(zip(keys, states, strict=True)):
            h[valid, field] = [store.get(values[j], 0) for j in valid]
        if model.n >= 100 and len(valid):
            v = p[valid]
            shift = np.clip(model.predict(design(valid))[:, 0], -0.05, 0.05)
            result[valid] = np.clip(v + 4 * v * (1 - v) * shift, 0, 1)
    return result


def variants(d):
    for k, lead in enumerate(LEADS):
        x = d["px"].copy()
        path = d["paths"][k]
        if lead != 30:
            x[:, COLS] = path[:, : len(COLS)]
        yield str(lead), x, path
    yield "outage", no_report(d["px"]), np.zeros_like(d["paths"][0])


def run():
    d = panel()
    ix, baseline = reference(d)
    g = d["pg"]
    x, h = d["px"], d["history"]
    club = 2 * g + get(x, "home").astype(int)
    played = d["py"][:, 0] > 0
    forecasts = {}
    log = {}
    for year in range(2023, 2028):
        tr, te = fold_indices(d, year)
        train, test = tr[g], te[g]
        require(np.max(d["ready"][tr]) < d["cut"][te].min() - 3600, "overlap")

        def fit(z, train=train):
            return boost(True).fit(z, played[train])

        blind = no_report(x[train])
        models = dict(
            blind=fit(history(blind, h[train])),
            full=fit(roster(x[train], h[train], d["paths"][LEADS.index(30)][train], club[train])),
        )
        if year >= 2025:
            models.update(
                base=fit(x[train]), fallback=fit(blind), history=fit(history(x[train], h[train]))
            )
        saved = {name: portable(models[name]) for name in ("full", "blind")}
        save(f"forest-{year}", saved)
        log[year] = dict(
            n=int(train.sum()),
            test=int(test.sum()),
            latest=int(d["ready"][tr].max()),
            earliest=int(d["cut"][te].min() - 3600),
            model=checksum(ROOT / f"forest-{year}.json"),
        )
        for label, features, path in variants(d):
            if year < 2025 and label != "30":
                continue
            z = features[test]
            hist = h[test]
            missing = get(z, "team_report") == 0
            z0 = no_report(z)

            def record(name, values, label=label, test=test):
                forecast = forecasts.setdefault(label + "_" + name, np.full(len(g), np.nan))
                forecast[test] = values

            fallback = models["blind"].predict_proba(history(z0, hist))[:, 1]
            full = models["full"].predict_proba(roster(z, hist, path[test], club[test]))[:, 1]
            record("full", np.where(missing, fallback, full))
            if year >= 2025:
                control = np.where(
                    missing,
                    models["fallback"].predict_proba(z0)[:, 1],
                    models["base"].predict_proba(z)[:, 1],
                )
                record("B1", control)
                record("rule", naive(z))
                record(
                    "history",
                    np.where(
                        missing, fallback, models["history"].predict_proba(history(z, hist))[:, 1]
                    ),
                )
        print(year, log[year], flush=True)
    require(
        np.allclose(forecasts["30_B1"][ix], baseline["play_specialist"], atol=1e-10, rtol=0),
        "B1 mismatch",
    )
    forecasts["30_memory"] = memory(d, forecasts["30_full"])
    np.savez(ROOT / "forecasts.npz", **forecasts)
    result = dict(
        plan=checksum(HERE / "models.md"), file=checksum(ROOT / "forecasts.npz"), fits=log
    )
    save("fit", result)


if __name__ == "__main__":
    run()
