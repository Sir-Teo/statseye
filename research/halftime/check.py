"""W360. Offline handoff checks. Historical rows never enter the prospective journal."""

from collections import Counter
from datetime import UTC, datetime
from email.utils import format_datetime
from time import perf_counter

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import archive, plays
from research.intermission.sports import current

from .export import HERE, ROOT, STATS, restore
from .forecast import forecast, state
from .inputs import Mark, Tracker, verify_game


def check():
    models = restore()
    d = current()
    prior = {k: np.load(ROOT.parent / "matchups" / (k + ".npz"))["full"][d["index"]] for k in STATS}
    mapping = plays.names("")
    counts = Counter()
    issues = Counter()
    times = []
    for key, g, b in archive.summaries(""):
        rows = np.flatnonzero(d["event"] == key)
        if not len(rows):
            continue
        game = dict(
            g, event=key, espn=g["id"], teams=[mapping.teams[g[k]] for k in ("home", "away")]
        )
        verify_game(b, game)
        parent = dict(hash="check", finished="historical", watermark=0, players={}, minutes={})
        original = {}
        for i in rows:
            pid = str(d["pid"][i])
            original[pid] = i
            parent["minutes"][pid] = float(d["prior_minutes"][i])
            parent["players"][pid] = dict(
                team=str(d["team"][i]), mass={k: p[i] for k, p in prior.items()}
            )
        end, cut = archive.marker(b["plays"])
        h = b["header"].copy()
        h["competitions"] = [dict(h["competitions"][0], status=dict(period=2))]
        obs = dict(header=h, boxscore=b["boxscore"], plays=b["plays"][: end + 1])
        ids, z, bad = state(game, obs, parent, mapping)
        require(set(ids) == set(original), "different players")
        ix = [original[pid] for pid in ids]
        for name, v in z.items():
            np.testing.assert_array_equal(v, d[name][ix])
        issues.update(bad)
        counts.update(games=1, players=len(ids))
        first = cut - 145
        if not 2701 < first - g["tip"] < 5790:
            continue
        tracker = Tracker(game)
        for n, t in enumerate((first, cut - 20)):
            marker = Mark(
                n + 1, t - 1, t, format_datetime(datetime.fromtimestamp(t, UTC)), "test", obs
            )
            tracker.accept(marker, False)
        require(tracker.cut == cut and tracker.state(cut) == "ready", "wrong receipt cut")
        start = perf_counter()
        out = forecast(tracker, parent, mapping, models)
        times.append(perf_counter() - start)
        require(not out["lines"] and set(out["people"]) == set(ids), "missing price fallback")
        counts.update(handoffs=1, issued_players=len(ids))
    require(counts["players"] == len(d["event"]), "incomplete handoff")
    write(
        ROOT / "check.json",
        dict(export=checksum(HERE / "export.json"), coverage=counts, issues=issues),
    )
    print(counts, issues, "seconds median/p95/max", np.quantile(times, [0.5, 0.95, 1]))


if __name__ == "__main__":
    check()
