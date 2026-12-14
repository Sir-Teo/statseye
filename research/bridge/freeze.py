"""Build fixed weights on eligible bars strictly before the new dates."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.walkforward.clock import Ridge
from statseye.core import instant

from .ladder import load, snapshot, task
from .meta import HERE, save

BOUNDARY = int(instant("2026-12-12T00:00:00Z").timestamp())


def apply(q, model):
    base = q["base"]
    out = dict(carry=base, fixed=np.clip(base + 0.1 * q["interp"], 0, 1))
    for name in ("own", "linked"):
        weight = model[name]
        shift = np.sum(q[name] * np.array(weight["coef"]), axis=1) + weight["bias"]
        out[name] = np.clip(base + np.clip(shift, -0.05, 0.05), 0, 1)
    return out


def frozen():
    pin = json.loads((HERE / "curve.json").read_text())
    require(pin["collection"] == checksum(HERE / "collection.json"), "wrong source")
    return dict(
        through=BOUNDARY,
        plan=checksum(HERE / "later.md"),
        source=checksum(HERE / "curve.json"),
        models={},
    )


def main():
    out = frozen()
    d = load()
    for delay in (0, 1):
        q, _ = task(d, snapshot(d, delay), False)
        y = q["future"][:, 0] - q["base"]
        mask = np.isfinite(y) & (q["release"] <= BOUNDARY)
        require((q["release"] <= BOUNDARY).all(), "test contamination")
        model = dict(train=int(mask.sum()), through=int(q["release"].max()))
        expect = {}
        for name in ("own", "linked"):
            x = q[name]
            reg = Ridge(x.shape[1], 1, lam=500)
            reg.add(x[mask], y[mask, None])
            expect[name] = np.clip(q["base"] + np.clip(reg.predict(x)[:, 0], -0.05, 0.05), 0, 1)
            coef, intercept = reg.coef
            model[name] = dict(coef=coef[:, 0].tolist(), bias=float(intercept[0]))
        got = apply(q, model)
        model["max_error"] = max(float(np.max(abs(got[k] - v))) for k, v in expect.items())
        require(model["max_error"] < 1e-12, "coefficient error")
        out["models"][str(delay)] = model
        print(delay, model["train"], model["max_error"])
    save("frozen", out)


if __name__ == "__main__":
    main()
