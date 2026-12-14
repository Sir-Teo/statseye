"""W268. Verify the archived receipt and full W10 projection on December 13."""

import json
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.project import models
from research.receipt.seed import Trend
from statseye.core import canonical, digest, instant
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .data import HERE, ROOT
from .receipt import apply
from .transfer import frozen


def scores(batches):
    entries = [
        (v, minutes[pid] > 0)
        for row, minutes in sorted(batches, key=lambda x: x[0]["event"])
        for pid, v in sorted(row["players"].items())
    ]
    y = np.array([flag for _, flag in entries])
    out = {}
    for h in ("blind", "30"):
        result = {}
        for k in ("W9", "sports", "listed", "combined"):
            p = np.array([v["p"][h][k] for v, _ in entries])
            result[k] = dict(brier=np.mean((p - y) ** 2), log=-np.log(np.where(y, p, 1 - p)).mean())
        out[h] = result
    return dict(
        n=len(entries),
        listed=sum(v["listed"] > 0 for v, _ in entries),
        played=int(y.sum()),
        scores=out,
    )


def run():
    pin = json.loads((HERE.parent / "receipt/check.json").read_text())
    engine = Engine()
    require(engine.model == pin["engine"], "engine drift")
    w9 = models(engine)
    cat = Catalog(Path(".data/nba"), 2027)
    trend = Trend(w9["trend"])
    fitted = frozen()
    rows = []
    originals = []
    with Reader() as db, closing(Decisions(pin["trial"])) as src:
        games, labels = facts(db.view(engine.scope), now())
        for e, s in sorted(games.items()):
            tip = instant(s.data["starts_at"])
            if not instant("2026-12-13T05:00:00Z") <= tip < instant("2026-12-14T05:00:00Z"):
                continue
            row = src.select(e, tip, tip - timedelta(minutes=30))
            result, old = apply(engine, db, row, w9, trend, cat, fitted)
            originals.append(old)
            rows.append(result)
            print(e, result["receipt"]["reason"], len(result["receipt"]["hashes"]), flush=True)
    require(digest(canonical(originals)) == pin["summary"]["30"]["hash"], "W10 parity")
    batches = []
    for row in rows:
        f = labels[row["event"]]
        require(
            f.available_at > instant(row["starts"])
            and f.effective_at == instant(row["starts"])
            and set(f.data["teams"]) == set(row["teams"]),
            "result mismatch",
        )
        minutes = {pid: f.data["players"].get(pid, {}).get("min", 0) for pid in row["players"]}
        require(
            all(
                not m or f.data["players"][pid]["team_id"] == row["players"][pid]["team"]
                for pid, m in minutes.items()
            ),
            "player team mismatch",
        )
        batches.append((row, minutes))
    summary = scores(batches)
    require(summary["n"] == 179 and len(rows) == 6, "wrong slate")
    print(summary)
    write(
        ROOT / "check.json",
        dict(
            model=checksum(HERE / "model.json"),
            source=pin["trial"],
            engine=engine.model,
            reference=pin["summary"]["30"]["hash"],
            forecasts=digest(canonical(rows)),
            coverage={v["event"]: v["receipt"] for v in rows},
            summary=summary,
        ),
    )


if __name__ == "__main__":
    run()
