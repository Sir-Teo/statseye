"""Measure first recorded arrival by distinct publication. No live outcomes accessed."""

import json
from contextlib import closing

import numpy as np

from research.arena.data import require
from research.edge.capture import epoch, read_db
from statseye.core import canonical, digest

from .select import save


def latency(records):
    first = {}
    for published, received in records:
        gap = epoch(received) - epoch(published)
        require(gap >= 0, "received before report timestamp")
        first[published] = min(gap, first.get(published, gap))
    gaps = np.array(list(first.values()))
    require(len(gaps) > 0, "no reports")
    return dict(
        publications=len(gaps),
        under_60=int((gaps <= 60).sum()),
        under_120=int((gaps <= 120).sum()),
        seconds=np.quantile(gaps, [0, 0.25, 0.5, 0.75, 0.9, 1]).tolist(),
    )


def run():
    with closing(read_db()) as db:
        rows = db.execute("""SELECT available,body FROM facts WHERE kind='availability'
          AND source='nba-observed-v1' AND available>='2026-12-13T05:00:00.000000Z'
          AND available<'2026-12-14T02:00:00.000000Z' ORDER BY available, event, revision""")
        entries = [(json.loads(v)["published_at"], ts) for ts, v in rows]
    times = sorted({p for p, _ in entries})
    out = dict(
        inputs=digest(canonical(entries)),
        rows=len(entries),
        all=latency(entries),
        after_first=latency([(p, t) for p, t in entries if p != times[0]]),
    )
    save("clock", out)
    print(out)


if __name__ == "__main__":
    run()
