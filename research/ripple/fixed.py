"""W276. Separate current evidence from changes to fitted coefficients."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.availability.models import metadata
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import Ridge, blocks, monday
from statseye.offset import OddsUpdate
from statseye_lab.peers import peer_totals

from .data import HERE, ROOT, chances, inputs
from .fit import peer_features
from .nfl import TRANSFER


def empty_book(a, h, arms, use):
    p, x, _ = metadata(a, h)
    _, null, _ = metadata(dict(a, listing30=np.zeros_like(a["listing30"])), h)
    out = p.copy()
    for t in np.unique(monday(a["cut"])[use]):
        m = monday(a["cut"]) == t
        released = a["ready"] <= t
        model = OddsUpdate.fit(p[released], x["combined"][released], a["minutes"][released] > 0)
        np.testing.assert_array_equal(model.predict(p[m], x["combined"][m]), arms["combined"][m])
        out[m] = model.predict(p[m], null["combined"][m])
    return out


def fixed(a, h, arms, null):
    own = np.column_stack((a["own"], arms["W9"], a["status" + h]))
    x = {
        k: np.column_stack((own, peer_features(a, v)))
        for k, v in dict(arms, empty=null).items()
        if k != "listed"
    }
    release = np.where(a["minutes"] > 0, a["ready"], np.inf)
    errors = a["y"] - a["mu"]
    model = Ridge(x["combined"].shape[1], errors.shape[1], lam=2000)
    out = {k: a["mu"][:, 1].copy() for k in x}
    for t, rows, train in blocks(monday(a["cut"]), release):
        if len(train):
            require(release[train].max() <= t, "late train")
            model.add(x["combined"][train], errors[train])
        if model.n >= 1000:
            for k, v in x.items():
                out[k][rows] = np.maximum(0, out[k][rows] + model.predict(v[rows])[:, 1])
    listed = a["listing30"][:, :5].sum(1) > 0
    active = np.isin(a["event"], a["event"][listed])
    peer = peer_totals(a["group"], listed) > 0
    out["game_gate"] = np.where(active, out["combined"], out["W9"])
    out["peer_gate"] = np.where(peer, out["combined"], out["W9"])
    return out, active, peer


def run():
    pin = json.loads((HERE / "replay0.json").read_text())
    file = ROOT / "means.npz"
    require(
        checksum(HERE / "transfer.md") == TRANSFER and checksum(file) == pin["means"], "input drift"
    )
    a, _ = inputs()
    cases = {}
    with np.load(file) as f:
        for h in ("30", "blind"):
            arms, use = chances(a, h, 0)
            pred, active, peer = fixed(a, h, arms, empty_book(a, h, arms, use))
            np.testing.assert_array_equal(pred["combined"], f[h + "_combined"][:, 1])
            pred["original"] = f[h + "_W9"][:, 1]
            pairs = [("combined", k) for k in ("original", "W9", "sports", "empty")]
            pairs.extend([(k, "W9") for k in ("game_gate", "peer_gate")])
            for year in (2026, 2027):
                m = (a["year"] == year) & use & (a["minutes"] > 0)
                d = {k: a[k][m] for k in ("event", "cut")}
                loss = {k: abs(v[m] - a["points"][m]) for k, v in pred.items()}
                result = dict(
                    n=int(m.sum()),
                    active=int(active[m].sum()),
                    peer=int(peer[m].sum()),
                    means={k: v.mean() for k, v in loss.items()},
                    tests=paired(d, loss, pairs),
                )
                cases[f"{h}_{year}"] = result
                print(h, year, result["means"], flush=True)
    write(
        ROOT / "fixed.json",
        dict(plan=TRANSFER, baseline=checksum(HERE / "replay0.json"), cases=cases),
    )


if __name__ == "__main__":
    run()
