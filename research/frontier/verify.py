"""Check provenance of D1–D3 results, including the retained response bytes."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.verify import validate_evidence

from .archive import PLAN, ROOT
from .counts import BASE
from .diagnostics import PROTOCOL
from .gamebook import EXT, verify

HERE = Path(__file__).parent
SCORES = ("counts", "team", "game-results", "props", "robustness", "diagnostics")
SKIP = {"peak_mib", "train_seconds", "seconds", "cpu_ms_30_players_median_p95"}


def compare(a, b, path="results"):
    if isinstance(a, dict):
        require(a.keys() == b.keys(), path)
        for k, v in a.items():
            if k not in SKIP:
                compare(v, b[k], path + "." + k)
    elif isinstance(a, list):
        require(len(a) == len(b), path)
        for v, w in zip(a, b, strict=True):
            compare(v, w, path)
    elif isinstance(a, float):
        require(abs(a - b) < 1e-9, path)
    else:
        require(a == b, path)


def report():
    verify()
    require(checksum(HERE / "diagnostics.md") == PROTOCOL, "D3 plan")
    validate_evidence(BASE)
    scores = {k: json.loads((ROOT / (k + ".json")).read_text()) for k in SCORES}
    require(all(v["plan"] == PLAN for v in scores.values()), "protocol drift")
    require(scores["diagnostics"]["diagnostics"] == PROTOCOL, "diagnostic protocol")
    for k in ("game-results", "props", "robustness"):
        require(scores[k]["extension"] == EXT, "extension drift")
    n = 0
    evidence = {}
    for file, book in [("archive", "quotes"), ("game-archive", "gamebook")]:
        meta = ROOT / (file + ".json")
        refs = json.loads(meta.read_text())
        require(
            refs["plan"] == PLAN and refs["quotes"] == checksum(ROOT / (book + ".json")),
            "quote drift",
        )
        for key, sha in refs["raw"].items():
            raw = gzip.decompress((ROOT / "raw" / (key + ".gz")).read_bytes())
            require(hashlib.sha256(raw).hexdigest() == sha, "raw data changed")
            n += 1
        for name, sha in refs.get("catalogs", {}).items():
            require(sha == checksum(BASE.parent / "nba" / name), "catalog drift")
        evidence[meta.name] = checksum(meta)
    require(checksum(ROOT / "pmf.npz") == scores["counts"]["pmf"], "changed PMF evidence")
    for year, cost in scores["robustness"]["costs"].items():
        require(checksum(ROOT / f"opportunity-{year}.npz") == cost["sha256"], "changed model")
    with np.load(ROOT / "kalshi.npz") as d:
        require(np.all((d["age"] >= 0) & (d["age"] < 600)), "bad candle")
        keys = set(zip(d["event"], d["pid"], d["stat"], strict=True))
        require(len(keys) == len(d["y"]) == scores["props"]["coverage"]["graded"], "not unique")
        for model, value in scores["props"]["kalshi"]["all"]["brier"].items():
            compare(value, float(np.mean((d[model] - d["y"]) ** 2)), model)
    for pattern in (
        "counts-*.npz",
        "team-*.npz",
        "kalshi.npz",
        "pinnacle.npz",
        "stress.npz",
        "outage.npz",
    ):
        paths = list(ROOT.glob(pattern))
        require(paths, "missing scores")
        for path in paths:
            evidence[path.name] = checksum(path)
    files = [*HERE.glob("*.py"), HERE / "run.sh", HERE.parent / "test_frontier.py"]
    return dict(
        raw_responses=n,
        evidence=evidence,
        sources={p.name: checksum(p) for p in files},
        inputs=json.loads((BASE / "cache.json").read_text()),
        scores=scores,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--save", type=Path, help="write a new immutable reference")
    args = parser.parse_args()
    results = report()
    if args.save:
        with args.save.open("x") as out:
            json.dump(results, out, sort_keys=True, indent=2, allow_nan=False)
            out.write("\n")
    else:
        compare(json.loads((HERE / "results.json").read_text()), results)
    print(
        "Verified",
        results["raw_responses"],
        "cached responses and",
        len(results["scores"]),
        "scorecards",
    )
