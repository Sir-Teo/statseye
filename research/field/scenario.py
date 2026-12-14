"""Export frozen models and verify the independent scalar implementation."""

import json
import subprocess

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.offset import OddsUpdate

from . import college, states
from .budget import features, inputs
from .data import HERE, ROOT
from .resources import attach


def weights():
    frozen = json.loads((HERE / "frozen.json").read_text())["models"]
    source = json.loads((HERE / "transport.json").read_text())["fitted"]
    require(source["nfl_field"]["beta"] == frozen["original"]["beta"], "different NFL model")
    result = {k: v["beta"] for k, v in frozen.items() if k != "spread"}
    result["context"] = source["nfl_context"]["beta"]
    return result


def validate(js, slopes, league, d):
    g, w, ix = d["anchors"].T
    keep = d["year"][g] >= 2024
    g, ix = g[keep], ix[keep]
    sample = {k: v[ix] if len(v) == len(d["index"]) else v for k, v in d.items()}
    power = inputs(d)[0]
    side = sample["side"]
    a = np.where(side == 1, sample["defense"], sample["defense"] - sample["timeouts"])
    h = a + sample["timeouts"]
    args = dict(
        lead=sample["lead"],
        seconds=sample["clock"],
        offense=side,
        down=sample["down"],
        distance=sample["distance"],
        yard=sample["yard"],
        homeTimeouts=h,
        awayTimeouts=a,
        power=power[g],
        venue=(~d["neutral"][g]).astype(int),
    )
    rows = [
        dict(zip(args, r, strict=True))
        for r in zip(*(v.tolist() for v in args.values()), strict=True)
    ]
    check = (
        js
        + """
const data=JSON.parse(require('fs').readFileSync(0,'utf8'));
process.stdout.write(JSON.stringify(data.rows.map(row=>predict(row,data.slopes))));
"""
    )
    output = subprocess.run(
        ["node", "-e", check],
        input=json.dumps(dict(rows=rows, slopes=slopes)),
        text=True,
        capture_output=True,
        check=True,
    )
    pred = json.loads(output.stdout)
    for k, beta in slopes.items():
        matrix = features(sample, power, "original" if k == "context" else k)
        x = matrix[:, :13] if k == "context" else matrix
        expected = OddsUpdate(tuple(beta), 30.0).predict(np.full(len(g), 0.5), x)
        np.testing.assert_allclose(expected, [p[k] for p in pred], rtol=0, atol=1e-12)
    print(league, len(rows), "states", len(slopes), "models", flush=True)
    return len(rows)


def run():
    slopes = weights()
    js = (HERE / "scenario.js").read_text()
    audit = {
        k: validate(js, slopes, k, attach(mod.load(), k))
        for k, mod in (("nfl", states), ("college", college))
    }
    template = (HERE / "template.html").read_text()
    dest = ROOT / "scenario.html"
    dest.write_text(
        template.replace("/*PREDICT*/", js).replace(
            "/*MODELS*/", json.dumps(slopes, allow_nan=False, sort_keys=True)
        )
    )
    write(
        ROOT / "scenario.json",
        dict(
            audit=audit,
            models=len(slopes),
            file=checksum(dest),
            frozen=checksum(HERE / "frozen.json"),
            transport=checksum(HERE / "transport.json"),
        ),
    )


if __name__ == "__main__":
    run()
