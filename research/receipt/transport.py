"""Isolate the effect of fields that differ between the NBA archive and live reports."""

import json
from pathlib import Path

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.followup import portable
from research.arena.metrics import binary, fold_indices
from research.arena.players import boost
from research.arena.rotation import raw
from research.frontier.counts import get
from research.participation.data import COLS, LEADS
from research.participation.data import HERE as W9
from research.participation.data import ROOT as CACHE
from research.participation.fit import panel, reference, roster
from research.participation.score import paired

HERE = Path(__file__).parent
ROOT = Path(".data/receipt")


def save(name, value):
    (ROOT / (name + ".json")).write_text(
        json.dumps(value, allow_nan=False, indent=2, sort_keys=True) + "\n"
    )


def mask_path(path, *, compact=False, blind=False):
    z = path.copy()
    j = len(COLS)
    if compact:
        z[:, j : j + 2] = 0
        z[:, j + 3 : j + 8] = 0
    if blind:
        z[:, j + 8 : j + 14] = 0
    return z


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d = panel()
    ix, r = reference(d)
    g = d["pg"]
    x = d["px"]
    h = d["history"]
    club = 2 * g + get(x, "home").astype(int)
    pin = json.loads((W9 / "fit.json").read_text())
    require(checksum(CACHE / "forecasts.npz") == pin["file"], "W9 drift")
    leads = (32, 30, 15)
    with np.load(CACHE / "forecasts.npz") as f:
        predictions = {lead: dict(B1=f[f"{lead}_B1"], full=f[f"{lead}_full"]) for lead in leads}
    log = {}
    for year in (2025, 2026, 2027):
        tr, te = fold_indices(d, year)
        train, test = tr[g], te[g]
        path = d["paths"][LEADS.index(30), train]
        y = d["py"][train, 0] > 0

        def fit(p, train=train, y=y):
            return boost(True).fit(roster(x[train], h[train], p, club[train]), y)

        full = fit(path)
        compact = fit(mask_path(path, compact=True))
        original = CACHE / f"forest-{year}.json"
        require(
            checksum(original) == pin["fits"][str(year)]["model"]
            and portable(full) == json.loads(original.read_text())["full"],
            "W9 fit drift",
        )
        tree = portable(compact)
        if year == 2027:
            save("compact", tree)
        checks = 0
        for lead in leads:
            path = d["paths"][LEADS.index(lead), test]
            z = x[test].copy()
            if lead != 30:
                z[:, COLS] = path[:, : len(COLS)]
            current = predictions[lead]
            missing = get(z, "team_report") == 0
            for name, model, simple, blind in (
                ("base", full, False, False),
                ("stripped", full, False, True),
                ("compact", compact, True, False),
                ("compact_stripped", compact, True, True),
            ):
                m = roster(z, h[test], mask_path(path, compact=simple, blind=blind), club[test])
                p = model.predict_proba(m)[:, 1]
                if name == "base":
                    require(
                        np.allclose(
                            p[~missing], current["full"][test][~missing], atol=1e-10, rtol=0
                        ),
                        "W9 probability drift",
                    )
                    continue
                if name == "compact" and year == 2027:
                    require(
                        np.allclose(expit([raw(tree, row) for row in m]), p, atol=1e-10, rtol=0),
                        "portable drift",
                    )
                    checks += len(m)
                current.setdefault(name, np.full(len(g), np.nan))[test] = np.where(
                    missing, current["full"][test], p
                )
        log[year] = dict(train=int(train.sum()), test=int(test.sum()), checked=checks)
    results = {}
    y = (r["minutes"] > 0).astype(float)
    for lead, pred in predictions.items():
        p = {k: v[ix] for k, v in pred.items()}
        results[lead] = {}
        for group, m in dict(
            primary=r["year"] < 2027,
            prior=r["year"] == 2025,
            later=r["year"] == 2026,
            partial=r["year"] == 2027,
        ).items():
            results[lead][group] = dict(
                n=int(m.sum()),
                scores={k: binary(v[m], y[m]) for k, v in p.items()},
                vs_full=paired(r, y, p, m, "full", lambda a, b: (a - b) ** 2),
                vs_B1=paired(r, y, p, m, "B1", lambda a, b: (a - b) ** 2),
            )
            print(
                lead,
                group,
                {k: round(float(v["brier"]), 6) for k, v in results[lead][group]["scores"].items()},
            )
    save(
        "transport",
        dict(
            plan=checksum(HERE / "plan.md"),
            artifact=checksum(ROOT / "compact.json"),
            fits=log,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
