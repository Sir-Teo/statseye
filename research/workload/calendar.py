"""W364. Hold projections fixed and replay exposure probabilities on both calendars."""

import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import model
from research.intermission.plays import load
from research.intermission.sports import split as recent_split
from research.replication import sports as earlier
from research.replication.archive import START, eligible
from research.walkforward.clock import monday
from statseye.remainder import replay_remainder

HERE = Path(__file__).parent
ROOT = Path(".data/workload")
PLAN = "47bfdfc68ec576e46596bf26dc2e1b1f278befd1f14060ff5b6fece4263e1375"
PANELS = ("earlier", "recent")


def group(quarters):
    return np.minimum((quarters + 2) // 4, 36)


def panel(key):
    require(key in PANELS, "unknown panel")
    recent = key == "recent"
    d = load() if recent else earlier.cohort()
    warm = d["year"] == 2026 if recent else d["ready"] + 172800 < START
    test = d["year"] == 2027 if recent else eligible(d)
    require(max(d["ready"][warm]) < min(monday(d["at"][test])), "training clock")
    return d, warm, test


def evaluate(key):
    d, warm, test = panel(key)
    remaining = d["y"][:, 0] - d["minutes"]
    actual = np.maximum(0, np.rint(remaining * 4).astype(int))
    seen = np.zeros_like(actual)
    x = np.column_stack(
        (
            *[
                d[k]
                for k in (
                    "minutes",
                    "prior_minutes",
                    "q1",
                    "q2",
                    "first",
                    "second",
                    "finish",
                    "recent",
                    "broken",
                    "lead",
                )
            ],
            abs(d["lead"]),
            d["total"],
            d["foul"],
        )
    )
    cells = model.learn(x, seen, actual, warm)
    p = replay_remainder(
        cells, seen, actual, size=193, decision=monday(d["at"]), released=d["ready"], evaluate=test
    )
    if key == "recent":
        ref = json.loads((model.HERE / "opportunity.json").read_text())
        path = model.ROOT / "minutes.npz"
        require(checksum(path) == ref["file"], "opportunity changed")
        with np.load(path) as f:
            np.testing.assert_array_equal(f["index"], d["index"][test])
            np.testing.assert_array_equal(f["mean"], p @ (np.arange(193) / 4))
            np.testing.assert_array_equal(f["short"], p[:, :9].sum(1))
    h = p @ np.eye(37)[group(np.arange(193))]
    h = 0.999 * h + 0.001 / 37
    np.testing.assert_allclose(h.sum(1), 1, rtol=0, atol=1e-12)
    z = group(actual[test])
    path = ROOT / (key + ".npz")
    np.savez_compressed(path, index=d["index"][test], prob=h, bins=z)
    return dict(
        file=checksum(path),
        n=len(z),
        games=len(set(d["event"][test])),
        small=int((z <= 2).sum()),
        mae=float(abs(h @ np.arange(37) - z).mean()),
        source=checksum((model.HERE if key == "recent" else earlier.HERE) / "model.json"),
    )


def sample(key):
    d, _, test = panel(key)
    d = {k: v[test] for k, v in d.items()}
    ref = json.loads((HERE / "calendar.json").read_text())
    info = ref[key]
    path = ROOT / (key + ".npz")
    require(
        ref["plan"] == PLAN == checksum(HERE / "plan.md")
        and info["file"] == checksum(path)
        and info["source"]
        == checksum((model.HERE if key == "recent" else earlier.HERE) / "model.json"),
        "different workload panel",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(f["index"], d["index"])
        d.update(work=f["prob"], bin=f["bins"])
    d["early"] = (recent_split if key == "recent" else earlier.split)(d["at"])
    return d, (model.forecasts if key == "recent" else earlier.forecasts)


def run():
    require(checksum(HERE / "plan.md") == PLAN, "design changed")
    ROOT.mkdir(exist_ok=True, parents=True)
    results = {k: evaluate(k) for k in PANELS}
    write(ROOT / "calendar.json", dict(plan=PLAN, **results))
    print(results)


if __name__ == "__main__":
    run()
