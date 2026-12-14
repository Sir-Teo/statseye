"""Freeze the latest released coefficients and audit the export against past forecasts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.calibration import Update, apply, moments
from research.dispersion.forecasts import cumulative, design, original
from research.frontier.counts import STATS5
from research.visibility.archive import HERE as W14
from research.visibility.export import FILE as REF
from research.visibility.export import FREEZE
from research.walkforward.clock import monday

from .data import HERE, ROOT, save
from .fit import DAY, equations, features, load, solve
from .isolation import columns
from .players import context, original_panel

FILE = ROOT / "pilot.npz"
METHODS = ("W13", "full", "opponent")


def snapshot(d, when):
    released = d["exact"] & (d["ready"] <= when)
    g = d["gi"]
    ix = np.flatnonzero(released[g])
    n = len(d["person"])
    w = 0.5 ** ((when - d["ready"][g[ix]]) / (365 * DAY))
    gram, rhs = equations(
        d["players"][ix], d["n"][ix], d["y"][ix], d["side"][ix], d["bonus"][g[ix]], n, w
    )
    coeff = solve(gram, rhs, np.zeros_like(rhs))
    teams = np.unique(np.r_[d["home"], d["away"]])
    pace = []
    for team in teams:
        keep = released & ((d["home"] == team) | (d["away"] == team))
        sel = np.flatnonzero(keep)
        sel = sel[np.argsort(d["ready"][sel], kind="stable")[-10:]]
        pace.append(np.mean(d["pace"][sel] - 100) if len(sel) else 0.0)
    return dict(
        players=d["person"],
        effects=100 * np.column_stack((coeff[:n], coeff[n:])),
        teams=teams,
        pace=np.array(pace),
    )


def run():
    pin = json.loads((W14 / "export.json").read_text())
    require(checksum(REF) == pin["artifact"] and pin["freeze"] == FREEZE, "W14 drift")
    p = load()
    current = snapshot(p, FREEZE)
    last = monday(p["cut"][p["pg"]].max())
    old = snapshot(p, last)
    mask = monday(p["cut"][p["pg"]]) == last
    previous = features("full")
    require(
        np.allclose(previous["own"][mask], old["effects"][p["player"][mask]], atol=1e-7, rtol=0),
        "rating export drift",
    )
    data, a, index, base, risk = original_panel()
    context_x = context(p, data, "full")
    use = data["y"][:, 0] > 0
    weeks = monday(data["cut"])
    test = data["year"] == 2027
    require(data["ready"].max() <= FREEZE and (weeks < FREEZE).all(), "unavailable outcomes")
    manifest = json.loads((ROOT / "players.json").read_text())
    checks = 0
    for j, stat in enumerate(STATS5, 1):
        pmf = original(data, a, index, base, j, stat)
        f = cumulative(pmf)
        g, h = moments(f, data["y"][:, j])
        x, _ = design(data, risk, j, stat, pmf)
        specs = columns(x.shape[1])
        z = np.column_stack((x, context_x))
        model = Update(z.shape[1])
        used = np.zeros(len(x), bool)
        path = ROOT / (stat + ".npz")
        require(checksum(path) == manifest["mass"][stat], "historical mass drift")
        with np.load(path) as file:
            expected = file["full"][-int(test.sum()) :]
        for t in [*np.unique(weeks[test]), FREEZE]:
            add = use & ~used & (data["ready"] <= t)
            used |= add
            model.add(z[add], g[add], h[add])
            if t == FREEZE:
                for k in METHODS:
                    current[k + "_" + stat] = model.fit(*specs[k])
            else:
                m = test & (weeks == t)
                actual = apply(f[m], z[m] @ model.fit(*specs["full"]))
                require(
                    np.allclose(actual, expected[weeks[test] == t], atol=1e-10, rtol=0),
                    "W17 distribution drift",
                )
                checks += len(actual)
        with np.load(REF) as frozen:
            require(
                np.allclose(current["W13_" + stat], frozen["full_" + stat], atol=1e-10, rtol=0),
                "W13 calibration drift",
            )
        print(stat, checks, flush=True)
    np.savez(FILE, **current)
    save(
        "export",
        dict(
            pilot=checksum(HERE / "pilot.md"),
            artifact=checksum(FILE),
            reference=checksum(REF),
            ratings=checksum(ROOT / "ratings.json"),
            players=checksum(ROOT / "players.json"),
            checks=checks,
            freeze=int(FREEZE),
            player_checks=int(mask.sum()),
            latest=int(data["ready"].max()),
        ),
    )


if __name__ == "__main__":
    run()
