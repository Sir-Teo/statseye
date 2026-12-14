"""W350. Exposure as a separate output on the same release clock."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import monday
from statseye.remainder import replay_remainder

from .archive import HERE, ROOT
from .model import learn
from .plays import load
from .sports import split

PLAN = "d17d07a8eb5947718492c6b2041cfcd267b2275d7cf9dc2da6722494276d4f3b"


def run():
    require(checksum(HERE / "opportunity.md") == PLAN, "opportunity rules changed")
    d = load()
    warm = d["year"] == 2026
    test = d["year"] == 2027
    y = d["y"][:, 0] - d["minutes"]
    actual = np.maximum(np.rint(y * 4).astype(int), 0)
    seen = np.zeros_like(actual)
    base = np.column_stack((d["minutes"], d["prior_minutes"]))
    rotation = np.column_stack(
        (base, *[d[k] for k in ("q1", "q2", "first", "second", "finish", "recent", "broken")])
    )
    context = np.column_stack((rotation, d["lead"], abs(d["lead"]), d["total"]))
    features = dict(
        base=base,
        rotation=rotation,
        context=context,
        complete=np.column_stack((context, d["foul"])),
    )
    mean = dict(repeat=d["minutes"][test], half=d["prior_minutes"][test] / 2)
    short = {}
    for name, x in features.items():
        cells = learn(x, seen, actual, warm)
        for lag in [0, 172800] if name == "complete" else [0]:
            k = "delay" if lag else name
            p = replay_remainder(
                cells,
                seen,
                actual,
                size=193,
                decision=monday(d["at"]),
                released=d["ready"] + lag,
                evaluate=test,
            )
            mean[k] = p @ (np.arange(p.shape[1]) / 4)
            short[k] = p[:, :9].sum(1)
    loss = dict(
        mae={k: abs(v - y[test]) for k, v in mean.items()},
        mse={k: (v - y[test]) ** 2 for k, v in mean.items()},
        brier={k: (v - (actual[test] <= 8)) ** 2 for k, v in short.items()},
    )
    pairs = [
        ("rotation", "base"),
        ("context", "rotation"),
        ("complete", "context"),
        ("complete", "base"),
    ]
    frame = dict(cut=d["at"][test], event=d["event"][test])
    tests = {
        m: paired(
            frame,
            series,
            pairs + ([] if m == "brier" else [("complete", "half"), ("complete", "repeat")]),
        )
        for m, series in loss.items()
    }
    early = split(frame["cut"])
    groups = dict(
        all=np.ones_like(early),
        early=early,
        late=~early,
        foul=d["foul"][test] >= 3,
        blowout=abs(d["lead"][test]) >= 15,
        small=d["minutes"][test] < 6,
    )
    result = {}
    for k, ix in groups.items():
        result[k] = dict(
            n=int(ix.sum()),
            remaining=y[test][ix].mean(),
            short=(actual[test][ix] <= 8).mean(),
            estimate=mean["complete"][ix].mean(),
            risk=short["complete"][ix].mean(),
            **{m: {n: v[ix].mean() for n, v in series.items()} for m, series in loss.items()},
        )
    path = ROOT / "minutes.npz"
    np.savez(path, index=d["index"][test], mean=mean["complete"], short=short["complete"])
    write(
        ROOT / "opportunity.json",
        dict(
            plan=PLAN,
            plays=checksum(HERE / "plays.json"),
            file=checksum(path),
            tests=tests,
            groups=result,
        ),
    )
    print(result["all"])


if __name__ == "__main__":
    run()
