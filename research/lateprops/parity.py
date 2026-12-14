"""Earlier-clock control. Match the W86 inputs, history and output exactly."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.transfer import build
from research.combinations.source import write
from research.linked.corrections import adjust
from research.linked.data import HERE as W86
from research.linked.data import ROOT as OLD

from .archive import HERE, ROOT
from .grade import paired
from .payout import designs
from .pricing import load
from .quotes import decision


def run():
    a = build(True)
    tab = load()
    # Treat the W42 grid beginning at T-40 as offset zero. Only the last six bars enter.
    times = dict(tab, t30=tab["t30"] - 600)
    earlier = dict(a, cut=a["cut"] - 600)
    d, x = decision(earlier, times, a["bars"][tab["i"], tab["j"]], 20)
    pin = json.loads((W86 / "history.json").read_text())["results"]["30"]
    file = OLD / "history10.npz"
    require(pin["file"] == checksum(file), "control drift")
    with np.load(file) as f:
        for key in (
            "ticker",
            "event",
            "cut",
            "pid",
            "stat",
            "strike",
            "midpoint",
            "age",
            "paid",
            "ready",
            "actual",
        ):
            np.testing.assert_array_equal(d[key], f[key])
        q = d["midpoint"]
        np.testing.assert_array_equal(np.where(d["known"], d["W24"], q), f["sports"])
        ctrl = designs(d)["W24"]
        for k, v in [("ladder", x), ("W24", ctrl), ("combined", np.column_stack((x, ctrl)))]:
            p = adjust(v, d["cut"], d["ready"], q, d["paid"], floor=0)
            np.testing.assert_array_equal(p, f["payout_" + k])
    loss = {
        k: (v - d["actual"]) ** 2
        for k, v in dict(midpoint=q, W24=d["W24"], W12=d["W12"], early=d["early"]).items()
    }
    scores = paired(d, loss, [("early", k) for k in ("midpoint", "W12", "W24")])
    write(
        ROOT / "parity.json",
        dict(
            source=checksum(file),
            sports=checksum(HERE / "sports.json"),
            decisions=len(q),
            played=int(d["played"].sum()),
            tests=scores,
        ),
    )
    print(len(q), scores)


if __name__ == "__main__":
    run()
