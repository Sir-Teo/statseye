"""W401. Cross-check the installable trainer and serving API on every test prediction."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.universal.tour import TOURS
from research.walkforward.clock import monday
from statseye.chances import ChanceModel, Trainer

from . import data, tennis
from .data import HERE, PANELS, ROOT


def rows(d):
    t = monday(d["cut"])
    names = [f"input{j:03d}" for j in range(d["x"].shape[1])]
    result = []
    for i, x in enumerate(d["x"]):
        row = dict(
            event=str(d["event"][i]),
            entity=str(d["who"][i]),
            at=int(t[i]),
            released=int(d["ready"][i]),
            chances=int(d["a"][i]),
            successes=int(d["b"][i]),
            context=dict(zip(names, x.tolist(), strict=True)),
        )
        if "opponent" in d:
            row["opponent"] = str(d["opponent"][i])
        result.append(row)
    return result


def check(name):
    d, size = (tennis if name in TOURS else data).load(name)
    ref = json.loads((HERE / ("tennis-fit.json" if name in TOURS else "fit.json")).read_text())
    src = ROOT / (name + "-fit.npz")
    require(checksum(src) == ref[name]["file"], "fit changed")
    with np.load(src) as f:
        a = f["a"]
        rate = f["primary"]
    records = rows(d)
    cutoff = int(max(d["ready"][d["warm"]]))
    np.testing.assert_array_equal(d["warm"], d["ready"] <= cutoff)
    train = Trainer(records, size=size, fit_through=cutoff)
    query = [
        {k: v for k, v in records[i].items() if k not in ("chances", "successes", "released")}
        for i in np.flatnonzero(d["test"])
    ]
    times = monday(d["cut"][d["test"]])
    p = np.empty_like(a)
    r = np.empty_like(rate)
    weeks = np.unique(times)
    with TemporaryDirectory(dir=ROOT) as temp:
        for t in weeks:
            model = train.freeze(int(t))
            if t == weeks[-1]:
                file = Path(temp) / "model.npz"
                pin = model.save(file)
                model = ChanceModel.load(file, pin)
                nbytes = file.stat().st_size
            ix = np.flatnonzero(times == t)
            p[ix], r[ix] = model.predict([query[i] for i in ix])
    np.testing.assert_allclose(p, a, rtol=0, atol=1e-12)
    np.testing.assert_allclose(r, rate, rtol=0, atol=1e-12)
    return dict(
        rows=len(p),
        weeks=len(weeks),
        max_rate=float(abs(r - rate).max()),
        max_chance=float(abs(p - a).max()),
        last_bytes=nbytes,
        last_sha256=pin,
    )


if __name__ == "__main__":
    results = {}
    for key in (*PANELS, *TOURS):
        start = monotonic()
        results[key] = check(key)
        print(key, results[key], monotonic() - start, flush=True)
    write(ROOT / "service.json", dict(reference=checksum(HERE / "controls.json"), results=results))
