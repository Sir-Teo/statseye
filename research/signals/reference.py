"""W111–112. Test the same residual under earlier regimes and stronger controls."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.fixtures.driver import features
from research.fixtures.earlier import panel
from research.fixtures.replay import archive, design
from research.fixtures.tennis import blocks, describe
from research.trust.transfer import load, normalize, price, ridge

from .archive import HERE, ROOT
from .challenge import soccer

BASE = HERE.parent / "fixtures"
EARLY = (("sports", "market"), ("sports", "fixed"), ("movement", "fixed"))
RECENT = (
    ("sports", "provider"),
    ("blend", "provider"),
    ("blend", "sports"),
    ("sports", "movement"),
)


def study(d, year, pairs, family):
    mask = d["year"] == year
    g, w = blocks(d["cut"][mask])
    out = dict(n=int(mask.sum()))
    for key in ("close", "target"):
        y = d[key][mask]
        scores = {}
        for a, b in pairs:
            for k in (a, b):
                if k not in scores:
                    scores[k] = 0.5 * ((d[k][mask] - y) ** 2).sum(1)
        out[key] = dict(
            loss={k: float(v.mean()) for k, v in scores.items()},
            pairs={k + "_vs_" + b: describe(scores[k] - scores[b], g, w, family) for k, b in pairs},
        )
    return out


def provider(raw):
    x, _ = features(raw, design(raw, archive())[0])
    design_matrix = x[:, :, [0, 1, 2, 3, 8]]
    p = price(raw["Avg"])
    end = price(raw["AvgC"])
    out = np.full_like(p, np.nan)
    ref = json.loads((BASE / "driver.json").read_text())["soccer"]
    for year in range(2024, 2028):
        use = (raw["year"] == year) & ~raw["source"]
        fit = (raw["year"] < year) & raw["source"]
        require(raw["tip"][fit].max() + 7 * 86400 < raw["tip"][use].min() - 1800, "overlap")
        beta = ridge(design_matrix[fit], end[fit] - p[fit], 1)
        np.testing.assert_allclose(beta, ref["weights"][str(year)], atol=1e-12, rtol=0)
        out[use] = normalize(
            np.maximum(1e-6, p[use] + np.clip(design_matrix[use] @ beta, -0.05, 0.05))
        )
    for name, mask in (("main", raw["year"] <= 2026), ("partial", raw["year"] == 2027)):
        take = mask & ~raw["source"] & (raw["year"] >= 2024)
        for metric, y in (("close", end), ("outcome", np.eye(3)[raw["y"]])):
            old = ref["results"][name][metric]
            score = 0.5 * ((out[take] - y[take]) ** 2).sum(1).mean()
            require(
                abs(score - old["books"] - old["models"]["movement"]["delta"]) < 1e-12, "W33 drift"
            )
    return out


def run():
    earlier, _ = panel(False)
    earlier["fixed"] = earlier.pop("movement")
    earlier["keys"] = np.array(earlier["keys"])
    prior = soccer(earlier)
    report = {str(year): study(prior, year, EARLY, 12) for year in (2020, 2021)}
    print("earlier", flush=True)
    raw = load()
    raw["provider"] = provider(raw)
    d = soccer(raw)
    d["blend"] = (d["sports"] + d["provider"]) / 2
    for year in range(2024, 2028):
        report[str(year)] = study(d, year, RECENT, 32)
    write(
        ROOT / "reference.json",
        dict(
            plan=checksum(HERE / "reference.md"),
            earlier=checksum(BASE / "earlier.json"),
            recent=checksum(HERE / "challenge.json"),
            driver=checksum(BASE / "driver.json"),
            results=report,
        ),
    )
    for k, v in report.items():
        print(k, v["n"], v["close"]["loss"], flush=True)


if __name__ == "__main__":
    run()
