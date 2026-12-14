"""Keep actual report changes and discard metadata that shifts on repetition."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.followup import portable
from research.arena.metrics import binary, fold_indices
from research.arena.players import boost
from research.frontier.counts import get
from research.participation.data import COLS, LEADS
from research.participation.fit import panel, reference, roster
from research.participation.score import paired

from .cadence import perturb, predict
from .transport import CACHE, HERE, ROOT, W9, mask_path, save


def stable(path):
    out = path.copy()
    out[:, np.array([0, 1, 3, 4]) + len(COLS)] = 0.0
    return out


def run():
    d = panel()
    ix, r = reference(d)
    g = d["pg"]
    x = d["px"]
    h = d["history"]
    club = 2 * g + get(x, "home").astype(int)
    require(
        checksum(CACHE / "forecasts.npz") == json.loads((W9 / "fit.json").read_text())["file"],
        "W9 drift",
    )
    reference_scores = json.loads((HERE / "transport.json").read_text())["results"]
    leads = (32, 30, 15)
    with np.load(CACHE / "forecasts.npz") as f:
        output = {lead: dict(B1=f[f"{lead}_B1"], full=f[f"{lead}_full"]) for lead in leads}
    for season in (2025, 2026, 2027):
        tr, te = fold_indices(d, season)
        train, test = tr[g], te[g]
        path = d["paths"][LEADS.index(30), train]
        z = roster(x[train], h[train], stable(path), club[train])
        model = boost(True).fit(z, d["py"][train, 0] > 0)
        tree = portable(model)
        if season == 2027:
            save("stable_model", tree)
        for lead in leads:
            path = d["paths"][LEADS.index(lead), test]
            features = x[test].copy()
            if lead != 30:
                features[:, COLS] = path[:, : len(COLS)]
            if lead == 32:
                repeated = perturb(path, count=True, fresh=True, short=True)
                require(np.array_equal(stable(path), stable(repeated)), "duplicate dependence")
            missing = get(features, "team_report") == 0
            current = output[lead]
            for key, m in (
                ("stable", stable(path)),
                ("stripped", stable(mask_path(path, blind=True))),
            ):
                inputs = roster(features, h[test], m, club[test])
                p = model.predict_proba(inputs)[:, 1]
                require(np.allclose(p, predict(tree, inputs), rtol=0, atol=1e-10), "tree drift")
                current.setdefault(key, np.full(len(g), np.nan))[test] = np.where(
                    missing, current["full"][test], p
                )
    groups = dict(
        primary=r["year"] < 2027,
        prior=r["year"] == 2025,
        later=r["year"] == 2026,
        partial=r["year"] == 2027,
    )
    results = {}
    y = (r["minutes"] > 0).astype(float)
    for lead, values in output.items():
        p = {k: v[ix] for k, v in values.items()}
        results[lead] = {}
        for name, m in groups.items():
            scores = {k: binary(v[m], y[m]) for k, v in p.items()}
            base = reference_scores[str(lead)][name]["scores"]
            require(
                scores["full"] == base["full"] and scores["B1"] == base["B1"], "comparison drift"
            )
            results[lead][name] = dict(
                n=int(m.sum()),
                scores=dict(scores, compact=base["compact"]),
                vs_full=paired(r, y, p, m, "full", lambda a, b: (a - b) ** 2),
                vs_B1=paired(r, y, p, m, "B1", lambda a, b: (a - b) ** 2),
            )
            print(lead, name, {k: round(float(v["brier"]), 6) for k, v in scores.items()})
    save(
        "stable",
        dict(
            plan=checksum(HERE / "stable.md"),
            model=checksum(ROOT / "stable_model.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
