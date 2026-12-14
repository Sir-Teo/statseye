"""W261. All candidate rows, and independently timed contract openings."""

import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.frontier.archive import ROOT as CURRENT
from research.frontier.counts import get
from research.participation.fit import LEADS, panel
from research.participation.fit import ROOT as W9
from research.prior.select import ROOT as PRIOR
from research.prior.select import catalog, parse
from statseye.nba_feeds import ET, Catalog

HERE = Path(__file__).parent
ROOT = Path(".data/availability")
TIMES = (90, 32, 30, 15)
PRODUCTS = ("pts", "ast", "reb", "fg3m", "pra")


def candidates():
    d = panel()
    path = W9 / "forecasts.npz"
    require(
        checksum(path) == json.loads((HERE.parent / "participation/fit.json").read_text())["file"],
        "W9 drift",
    )
    ix = (d["year"][d["pg"]] >= 2026) & np.isfinite(d["ready"][d["pg"]])
    g = d["pg"][ix]
    x = d["px"][ix]
    side = get(x, "home").astype(bool)
    a = {k: d[k][g] for k in ("year", "event", "home", "away", "cut", "ready")}
    a.update(
        pid=d["pids"][ix],
        team=np.where(side, a["home"], a["away"]),
        minutes=d["py"][ix, 0],
        role=get(x, "role_min"),
        fraction=get(x, "fraction"),
        recent=get(x, "min_10"),
        points=d["py"][ix, 1],
    )
    with np.load(path) as f:
        for lead in TIMES:
            a[f"prior{lead}"] = f[f"{lead}_full"][ix]
            a[f"status{lead}"] = d["paths"][LEADS.index(lead), ix, 1:6]
        a["priorblind"] = f["outage_full"][ix]
        a["statusblind"] = np.zeros_like(a["status30"])
    require((a["ready"] >= a["cut"] + 45000).all() and len(g) == 46640, "candidate mismatch")
    return a


def metadata(year):
    if year == 2026:
        file = PRIOR / "metadata.json"
        require(
            checksum(file)
            == json.loads((HERE.parent / "prior/selection.json").read_text())["metadata"],
            "metadata drift",
        )
        folder, keys, cat = PRIOR / "metadata", json.loads(file.read_text()), catalog()
    else:
        file = CURRENT / "archive.json"
        require(
            checksum(file)
            == json.loads((HERE.parent / "bridge/players.json").read_text())["archive"],
            "D1 drift",
        )
        manifest = json.loads(file.read_text())
        folder, keys, cat = CURRENT / "raw", manifest["raw"], Catalog(Path(".data/nba"), year)
        for k, sha in manifest["catalogs"].items():
            require(checksum(Path(".data/nba") / k) == sha, "catalog drift")
    for key, sha in sorted(keys.items()):
        body = gzip.decompress((folder / (key + ".gz")).read_bytes())
        require(hashlib.sha256(body).hexdigest() == sha, "raw drift")
        for r in json.loads(body)["markets"]:
            if "event_ticker" not in r:
                continue
            item = parse(r, cat)
            if item is None:
                continue
            # Neither the final status nor any result field is passed downstream.
            t = max(datetime.fromisoformat(r[k]).timestamp() for k in ("created_time", "open_time"))
            yield (*item, r["ticker"], t)


def recover(a):
    pos = {}
    rows = {}
    codes = {v: k for k, v in catalog().teams.items()}
    for i, e in enumerate(a["event"]):
        tip = datetime.fromtimestamp(a["cut"][i] + 1800, ET)
        tag = f"{tip:%y%b%d}{codes[a['away'][i]]}{codes[a['home'][i]]}".upper()
        require(pos.setdefault(tag, e) == e, "duplicate date and teams")
        rows[e, a["team"][i], a["pid"][i]] = i
    require(len(rows) == len(a["event"]), "ambiguous candidates")
    counts = Counter()
    contracts = {}
    for year in (2026, 2027):
        for tag, team, pid, stat, strike, key, t in metadata(year):
            e = pos.get(tag)
            if e is None:
                continue
            idx = rows.get((e, team, pid))
            if idx is None:
                counts[f"{year}_unmatched"] += 1
                continue
            require(a["year"][idx] == year and key not in contracts, "duplicate contract")
            contracts[key] = (idx, PRODUCTS.index(stat), t, strike)
            counts[f"{year}_matched"] += 1
    keys = sorted(contracts)
    i, j, t, line = np.array([contracts[k] for k in keys]).T
    return dict(
        ticker=np.array(keys), index=i.astype(int), stat=j.astype(int), opened=t, strike=line
    ), counts


def listing(a, tab, lead):
    cut = a["cut"] + (30 - lead) * 60
    ok = tab["opened"] <= cut[tab["index"]]
    i = tab["index"][ok]
    count = np.zeros((len(cut), len(PRODUCTS)), int)
    np.add.at(count, (i, tab["stat"][ok]), 1)
    first = np.full(len(cut), np.inf)
    np.minimum.at(first, i, tab["opened"][ok])
    return np.column_stack([count, np.maximum(0, cut - first) / 3600])


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    a = candidates()
    tab, counts = recover(a)
    coverage = {}
    for h in TIMES:
        v = listing(a, tab, h)
        a[f"listing{h}"] = v
        for y in (2026, 2027):
            ix = a["year"] == y
            present = ix & (v[:, :5].sum(axis=1) > 0)
            coverage[f"{y}_{h}"] = dict(
                candidates=int(ix.sum()),
                listed=int(present.sum()),
                games=len(set(a["event"][ix])),
                active_games=len(set(a["event"][present])),
                contracts=int(v[ix, :5].sum()),
            )
    for k, d in (("candidates", a), ("contracts", tab)):
        np.savez_compressed(ROOT / (k + ".npz"), **d)
    write(
        ROOT / "data.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            counts=counts,
            coverage=coverage,
            candidates=checksum(ROOT / "candidates.npz"),
            contracts=checksum(ROOT / "contracts.npz"),
        ),
    )
    print(coverage, flush=True)


def load(name="candidates"):
    pin = json.loads((HERE / "data.json").read_text())
    path = ROOT / (name + ".npz")
    require(
        pin["plan"] == checksum(HERE / "plan.md") and checksum(path) == pin[name],
        "availability drift",
    )
    with np.load(path) as f:
        return dict(f)


if __name__ == "__main__":
    run()
