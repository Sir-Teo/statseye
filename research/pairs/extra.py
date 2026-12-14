"""Reconstruct W452 input distributions locally for the tilt audit."""

import numpy as np

from research.arena.data import checksum
from research.combinations.source import write
from research.conversion.fit import predict
from research.reconcile.transfer import observations
from research.stages.efficiency import predict as adjust
from research.walkforward.clock import monday

from .grade import INPUT, ROOT


def build():
    raw = observations()
    d = {k: v[raw["test"]] for k, v in raw.items()}
    f = {}
    for prefix, lag in (("", 0), ("lag_", 172800)):
        fit = predict(raw, 64, lag)
        curves = adjust(
            fit["a"], fit["b"], fit["primary"], monday(d["cut"]), d["ready"] + lag, d["a"], d["b"]
        )
        for k in ("a", "b"):
            f[prefix + k] = fit[k]
        f[prefix + "curve"] = curves["workload"]
        print(lag, len(fit["a"]), flush=True)
    dest = ROOT / "extra.npz"
    np.savez_compressed(dest, **f)
    write(
        ROOT / "extra.json", dict(fixtures=checksum(INPUT / "fixtures.json"), file=checksum(dest))
    )


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    build()
