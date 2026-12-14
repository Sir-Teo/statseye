"""W145. Retrospective transport check, never inserted into any prospective ledger."""

import json

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.live import Reader
from statseye.core import digest, instant, stamp

from .books import HERE, LEADS, ROOT, SCOPE, SEC, observe, snapshot

END = instant("2026-12-14T05:00:00Z")


def records(db):
    sql = """SELECT event,body,hash,available FROM facts WHERE scope=? AND kind='schedule'
        AND source='nba-observed-v1' AND basis='recorded' AND available<? ORDER BY event,revision"""
    games = {}
    for event, raw, h, t in db._db.execute(sql, (SCOPE.key, stamp(END))):
        require(digest(raw) == h, "schedule digest")
        row = json.loads(raw)
        if not row["withdrawn"] and row["value"]["status"] == "scheduled":
            start = instant(row["value"]["starts_at"])
            require(instant(t) < start - 5415 * SEC, "late schedule")
            games[event] = start
    require(len(games) == 6, "wrong slate")
    watermark = db._db.execute(
        "SELECT max(batch) FROM facts WHERE available<?", (stamp(END),)
    ).fetchone()[0]
    for event, tip in games.items():
        for lead in LEADS:
            t = tip - lead * 60 * SEC
            batch = snapshot(db, event, t, watermark)
            labels = observe(db, event, t, batch["lines"], END, watermark)
            yield dict(event=event, lead=lead, deadline=stamp(t), **batch, **labels)


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    with Reader() as db:
        rows = list(records(db))
    file = ROOT / "records.json"
    write(file, rows)
    coverage = []
    for r in rows:
        y = r["outcomes"]
        coverage.append(
            dict(
                event=r["event"],
                lead=r["lead"],
                n=len(y),
                seen=sum(x["ask"] is not None for x in y),
                series=len(r["books"]),
                inputs=len(r["hashes"]),
            )
        )
    n = sum(r["n"] for r in coverage)
    observed = sum(r["seen"] for r in coverage)
    require(n > 0 and observed > 0, "no paired data")
    write(
        ROOT / "local.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            file=checksum(file),
            n=n,
            observed=observed,
            coverage=coverage,
        ),
    )
    print(n, observed)


if __name__ == "__main__":
    run()
