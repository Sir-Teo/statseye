"""Read-only preflight on today's public books. Never enters the forward journal."""

import json
import time
from contextlib import closing

from research.arena.data import require
from research.edge.live import Decisions, Reader
from research.race.evaluate import facts
from research.receipt.grade import slate
from research.retention.books import SCOPE, SEC
from statseye.core import instant, stamp
from statseye.live import publish
from statseye.nba_feeds import ET
from statseye.prospective import now

from .books import SERIES, capture, read, tag_for
from .model import HERE, ROOT
from .project import game, hashes, summarize


def run():
    root = ROOT / "preflight"
    root.mkdir(parents=True, exist_ok=True)
    with Reader() as db:
        at = now()
        sched, _ = facts(db.view(SCOPE), at)
    pin = json.loads((HERE / "replay.json").read_text())["settings"]
    trial = json.loads((HERE.parent / "receipt/check.json").read_text())["trial"]
    cases = {}
    with closing(Decisions(trial)) as src:
        for event, s in sorted(sched.items()):
            tip = instant(s.data["starts_at"])
            if (
                not slate(s)
                or s.data["status"] != "scheduled"
                or tip.astimezone(ET).date() != at.astimezone(ET).date()
                or tip - at < 7200 * SEC
            ):
                continue
            tag = tag_for(s.data["participants"], tip)
            start = now()
            row = src.latest(event)
            require(
                row
                and row["model"] == pin["engine"]
                and row["teams"] == s.data["participants"]
                and instant(row["starts"]) == tip
                and 0 <= (start - instant(row["finished"])).total_seconds() <= 180,
                "stale E1",
            )
            pages = {}
            for k in SERIES:
                pages[k] = capture(k, tag, start + 60 * SEC)
                time.sleep(0.25)
            cut = now()
            quotes, coverage = read(pages, tag, cut)
            estimates = row["estimates"]["independent"]
            laws = summarize(game(pin, estimates, quotes))
            publish(
                root / (event + ".json"),
                dict(
                    tag=tag,
                    cut=stamp(cut),
                    estimates=estimates,
                    raw=pages,
                    source=hashes(row),
                    laws=laws,
                ),
            )
            cases[event] = dict(
                coverage=coverage, n=len(quotes), models=sorted(laws), cut=stamp(cut)
            )
            print(tag, coverage, len(laws), flush=True)
    publish(
        root / "status.json",
        dict(preflight=True, games=cases, started=stamp(at), finished=stamp(now())),
    )


if __name__ == "__main__":
    run()
