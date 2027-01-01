"""Numerical and runtime check of the bundled offline scenario calculator."""

import json
import subprocess

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.combinations.source import write
from statseye_lab.exposure import ExposureBridge

from .calendar import HERE, ROOT, sample
from .study import UNITS

CHECK = r"""
const fs=require('node:fs'),zlib=require('node:zlib');
const source=fs.readFileSync('research/workload/scenario.html','utf8');
const text=source.split("atob('")[1].split("'")[0];
const entries=JSON.parse(zlib.inflateSync(Buffer.from(text,'base64')).toString());
const table=[];
for(const i of JSON.parse(fs.readFileSync(0,'utf8'))){
  const r=entries.rows[i],w=r.work.map(x=>x/1e10);
  const byStat={};
  for(const [k,[seen,,raw]] of Object.entries(r.stats)){
    const mass=raw.map(x=>x/1e10),unit=k==='pts'||k==='pra'?2:1;
    const law={seen,mass,conditional:couple(w,mass,seen,unit)};
    const p=law.conditional;
    const cases=[...p,scenario(w,law,'limit',4,.35),scenario(w,law,'normal',0,1)];
    byStat[k]=cases;
  }
  table.push(byStat);
}
process.stdout.write(JSON.stringify(table));
"""


def run():
    ref = json.loads((HERE / "scenario.json").read_text())
    require(
        checksum(HERE / "scenario.html") == ref["file"]
        and checksum(HERE / "scenario.js") == ref["script"],
        "scenario drift",
    )
    d, reader = sample("recent")
    idx = np.unique(
        np.r_[
            np.linspace(0, len(d["at"]) - 1, 80).astype(int),
            [int(np.argmax(d[k])) for k in (*STATS, "minutes", "foul")],
        ]
    )
    proc = subprocess.run(
        ["node", "-e", (HERE / "scenario.js").read_text() + CHECK],
        input=json.dumps(idx.tolist()),
        capture_output=True,
        text=True,
        check=True,
    )
    browser = json.loads(proc.stdout)
    require(len(browser) == len(idx), "incomplete scenarios")
    w = d["work"][idx]
    errors = {}
    for k in STATS:
        p = reader(d, k)["role"][idx]
        seen = d[k][idx]
        exact = ExposureBridge(w, p, seen, unit=UNITS.get(k, 1))
        out = np.eye(p.shape[1])[seen]
        cap = 0.65 * exact.at_most(np.full(len(idx), 4)) + 0.35 * out
        target = np.concatenate([exact.conditional, cap[:, None, :], out[:, None, :]], axis=1)
        q = np.zeros_like(target)
        for i, row in enumerate(browser):
            actual = np.array(row[k])
            q[i, :, : actual.shape[1]] = actual
        np.testing.assert_allclose(q.sum(2), 1, atol=1e-10, rtol=0)
        np.testing.assert_array_equal(q[:, -1], out)
        delta = abs((q - target).cumsum(2))
        errors[k] = dict(
            max=float(delta.max()),
            typical=float(delta[:, :25].max()),
            cap=float(delta[:, -2].max()),
            mean=float(abs((q - target) @ np.arange(p.shape[1])).max()),
        )
    require(max(v["max"] for v in errors.values()) < 1e-5, "scenario approximation error")
    print(errors)
    write(
        ROOT / "verify.json",
        dict(
            source=checksum(HERE / "scenario.json"),
            players=len(idx),
            scenarios=len(idx) * len(STATS) * 39,
            errors=errors,
        ),
    )


if __name__ == "__main__":
    run()
