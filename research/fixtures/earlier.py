"""Evaluate the previously chosen transfer rule on two earlier soccer seasons."""

import argparse
import json
from collections import Counter

import numpy as np

from research.arena.data import checksum, require
from research.trust.football import fetch, read
from research.trust.transfer import normalize, price

from .archive import HERE, save
from .driver import movements
from .tennis import blocks, describe


def panel(download):
    rows = []
    audit = {}
    sources = json.loads((HERE / "earlier_sources.json").read_text())
    for year, sha in sorted(sources.items()):
        counts = Counter()
        rows.extend(read(int(year), fetch(int(year), sha, download), counts))
        audit[year] = dict(counts)
    keys = [(r["league"], r["home"], r["away"], r["tip"]) for r in rows]
    require(len(set(keys)) == len(keys), "duplicate event")
    d = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    d.update(
        cut=d["tip"] - 1800,
        ready=d["tip"] + 43200,
        market=price(d["Avg"]),
        close=price(d["AvgC"]),
        target=np.eye(3)[d["y"]],
        keys=list(zip(d["home"], d["away"], strict=True)),
    )
    for days, k in [(7, "movement"), (28, "delayed")]:
        shift = np.clip(movements(d, days)[:, None] * np.array([-0.05, 0, 0.05]), -0.05, 0.05)
        d[k] = normalize(np.maximum(1e-6, d["market"] + shift))
    return d, audit


def pay(p, odds, actual):
    valid = np.isfinite(odds).all(1) & (odds > 1).all(1)
    gross = p * odds
    best = gross.max(1)
    idx = gross.argmax(1)
    use = valid & (best > 1.03) & ((gross == best[:, None]).sum(1) == 1)
    return np.where(
        use, np.where(idx == actual, (odds[np.arange(len(p)), idx] - 1) * 0.98, -1.0), np.nan
    )


def score(d, mask):
    q, p, a = d["market"][mask], d["movement"][mask], d["delayed"][mask]
    g, w = blocks(d["cut"][mask])
    league = d["league"][mask]
    out = dict(n=len(q), weeks=w.shape[1], execution={})
    for key in ("close", "target"):
        y = d[key][mask]
        valid = np.isfinite(y).all(1)
        base = 0.5 * ((q - y) ** 2).sum(1)
        delta = 0.5 * ((p - y) ** 2).sum(1) - base
        delay = 0.5 * ((a - y) ** 2).sum(1) - base
        r = describe(delta, g, w, 8)
        r.update(
            market=float(base[valid].mean()),
            delayed=describe(delay, g, w, 8),
            by_league={
                str(k): float(delta[valid & (league == k)].mean()) for k in np.unique(league[valid])
            },
        )
        if key == "target":
            r["log_loss"] = describe((np.log(q / p) * y).sum(1), g, w, 8)
        out[key] = r
    for k, v in (("market", q), ("movement", p)):
        out["execution"][k] = describe(pay(v, d["B365"][mask], d["y"][mask]), g, w, 8)
    return out


def main(download):
    d, audit = panel(download)
    result = dict(
        plan=checksum(HERE / "earlier.md"),
        sources=checksum(HERE / "earlier_sources.json"),
        reference=checksum(HERE / "driver.json"),
        audit=audit,
        results={},
        gate={},
    )
    balanced = np.abs(d["market"][:, 0] - d["market"][:, 2]) <= 0.1
    for year in (2020, 2021):
        for k, m in (("all", d["year"] == year), ("tight", (d["year"] == year) & balanced)):
            r = score(d, m)
            result["results"][f"{year}_{k}"] = r
            print(
                year,
                k,
                r["n"],
                [
                    (name, r[name]["mean"], r[name]["interval"], r[name]["delayed"]["mean"])
                    for name in ("close", "target")
                ],
                r["execution"],
            )
    for key in ("close", "target"):
        result["gate"][key] = all(
            v[key]["interval"][1] < 0 and v[key]["delayed"]["mean"] < 0
            for k, v in result["results"].items()
            if k.endswith("_all")
        )
    save("earlier", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    main(parser.parse_args().download)
