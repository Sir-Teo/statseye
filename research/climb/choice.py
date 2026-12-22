"""After W635, on its games and on Transfermarkt's, all used by now: how sure must one be that other
competitions helped in the past before they are learned from? ``need`` is by how much, in summed log
loss over the games both were judged by. W635 asked for nothing more than better."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import joined

KEPT = Path(".data/climb/choice.json")
NEEDS = (0, 0.5, 1, 1.5, 2, 3, 4, 6, 8)


def slim(job):
    job, (old, _, new), _, more = joined.one(job)
    return dict(name=job[0], who=job[4], size=job[1], old=float(old.mean()), new=float(new.mean()), won=more["before"][0] - more["before"][1])


if __name__ == "__main__":
    with ProcessPoolExecutor(17) as pool:
        got = list(pool.map(slim, sorted(joined.jobs(), key=lambda j: -j[1])))
    KEPT.write_text(json.dumps(got))
    was = [dict(name="Transfermarkt " + ("cups" if "cups" in r["name"] else "leagues"), who=r["name"], size=r["asked"], old=r["own"],
                new=r["soft"], won=r["before"]["own"] - r["before"]["soft"]) for r in json.loads(Path(".data/climb/whole.json").read_text())]
    print(f"{'needs':46}", *(f"{n:7}" for n in NEEDS))
    for name in dict.fromkeys(r["name"] for r in got + was):
        rs = [r for r in got + was if r["name"] == name]
        out = []
        for need in NEEDS:
            by = [np.mean([(r["new"] - r["old"]) * (r["won"] > need) for r in rs if r["size"] == z]) for z in sorted({r["size"] for r in rs})]
            out.append(1e4 * np.mean(by))
        print(f"{name:46}", *(f"{x:7.1f}" for x in out), f"used {np.mean([r['won'] > 0 for r in rs]):.2f} {np.mean([r['won'] > 3 for r in rs]):.2f}")
    print("county windows:", [(r["who"], r["size"], round(r["won"], 2), round(1e4 * (r["new"] - r["old"]))) for r in got if "county" in r["name"]])
