"""W408–409. Calibrate one binary interaction from previously released results."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.universal.tour import TOURS
from research.walkforward.clock import monday
from statseye.conversion import conversion_joint
from statseye.offset import OddsUpdate

from . import data, tennis
from .data import HERE, PANELS, ROOT
from .grade import differences
from .questions import collapse, threshold

PLAN = "e1dab70badc0f4d4a9f475e0e87676b6ef3c1c6eb60ab515e325e875430aecfd"
PAIRS = [("bias", "base"), ("slope", "base")]


def adjust(p, y, week, ready):
    require((ready > week).all(), "labels must follow decisions")
    x = np.column_stack((np.ones(len(p)), np.log(p) - np.log1p(-p)))
    preds = dict(base=p, bias=p.copy(), slope=p.copy())
    for t in np.unique(week):
        fit = ready <= t
        test = week == t
        if fit.any():
            for n, k in enumerate(("bias", "slope"), 1):
                m = OddsUpdate.fit(p[fit], x[fit, :n], y[fit])
                preds[k][test] = m.predict(p[test], x[test, :n])
    return preds


def forecast(p, rate, left, right):
    chunks = []
    for i in range(0, len(p), 256):
        ix = slice(i, i + 256)
        q = conversion_joint(p[ix], rate[ix])
        chunks.append(collapse(q, left[ix], right[ix])[:, 3])
    return np.concatenate(chunks)


def evaluate(name):
    raw, _ = (tennis if name in TOURS else data).load(name)
    d = {k: v[raw["test"]] for k, v in raw.items()}
    ref = json.loads((HERE / ("tennis-fit.json" if name in TOURS else "fit.json")).read_text())
    path = ROOT / (name + "-fit.npz")
    require(checksum(path) == ref[name]["file"], "fit changed")
    week = monday(d["cut"])
    with np.load(path) as f:
        early = f["early"]
        left, right = threshold(f["a"]), threshold(f["b"])
        y = (d["a"] >= left) & (d["b"] >= right)
        p = forecast(f["a"], f["primary"], left, right)
        later = forecast(f["lag_a"], f["lag_primary"], left, right)
    original = json.loads((HERE / "questions.json").read_text())["panels"][name]
    np.testing.assert_allclose(p.mean(), original["means"]["primary"][3], rtol=0, atol=1e-12)
    np.testing.assert_allclose(
        np.mean((p - y) ** 2),
        original["results"]["both_brier"]["means"]["primary"],
        rtol=0,
        atol=1e-12,
    )
    now = adjust(p, y, week, d["ready"])
    delayed = adjust(later, y, week, d["ready"] + 172800)
    altered = adjust(p, np.where(d["ready"] > week[early].max(), ~y, y), week, d["ready"])
    for k in ("bias", "slope"):
        np.testing.assert_array_equal(now[k][early], altered[k][early])
        require((now[k][~early] != altered[k][~early]).any(), "inactive audit")

    def loss(group, m):
        if m == "brier":
            return {k: (v - y) ** 2 for k, v in group.items()}
        return {k: -np.log(np.where(y, v, 1 - v)) for k, v in group.items()}

    checks = {
        m: differences(d, loss(now, m), loss(delayed, m), early, PAIRS) for m in ("brier", "log")
    }
    bias = {k: (v - y).mean() for k, v in now.items()}
    passed = {
        k: all(t["tests"][k + "_vs_base"]["passed"] for t in checks.values()) for k, _ in PAIRS
    }
    print(name, bias, passed, flush=True)
    return dict(bias=bias, passed=passed, checks=checks)


if __name__ == "__main__":
    require(checksum(HERE / "calibrate.md") == PLAN, "design changed")
    write(
        ROOT / "calibrate.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "questions.json"),
            panels={k: evaluate(k) for k in (*PANELS, *TOURS)},
        ),
    )
