"""W255. Replicate sparse local histories without inflating the test sample."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.crossclock.totals import features
from research.lateprops.grade import paired

from .evaluate import PAIRS, later
from .walk import ARMS, HERE, ROOT, history, panels, predict, replay


class Scores:
    def __init__(self, a):
        self.a = a
        self.sums = {}
        self.records = []

    def add(self, p, games):
        a = self.a
        use = np.isfinite(p["carry"]) & np.isfinite(a["future"][:, 0])
        if self.records:
            np.testing.assert_array_equal(use, self.use)
        self.use = use
        losses = {k: ((v[use] - a["future"][use, 0]) * 100) ** 2 for k, v in p.items()}
        for k, v in losses.items():
            self.sums[k] = self.sums.get(k, 0) + v
        self.records.append(
            dict(training_games=games, mse={k: v.mean() for k, v in losses.items()})
        )

    def report(self, late, reference):
        require(len(self.records) == 10, "missing partition")
        for k, v in self.records[0]["mse"].items():
            np.testing.assert_allclose(v, reference["mse"][k], atol=1e-12, rtol=0)
        frame = dict(event=self.a["game"][self.use], cut=self.a["time"][self.use])
        _, ix, count = np.unique(frame["event"], return_inverse=True, return_counts=True)
        loss = {k: v / 10 for k, v in self.sums.items()}
        tests = paired(frame, loss, PAIRS)
        if late:
            for t in tests.values():
                t.pop("week")
        wins = {
            k: {
                ref: sum(bool(r["mse"][k] < r["mse"][ref]) for r in self.records)
                for ref in ("local", k + "_control", "carry")
            }
            for k in ARMS
        }
        return dict(
            n=int(self.use.sum()),
            games=len(count),
            partitions=self.records,
            mse={k: v.mean() for k, v in loss.items()},
            game_mean={k: (np.bincount(ix, weights=v) / count).mean() for k, v in loss.items()},
            tests=tests,
            wins=wins,
        )


def run():
    ref = json.loads((HERE / "evaluate.json").read_text())
    early, late = history(), later()
    first = max(d["cut"].min() + 1800 for d in early.values())
    results = {}
    for delay in (0, 1):
        table = panels(early, delay)
        for s, a in table.items():
            b = features(late[s], delay)
            past, future = Scores(a), Scores(b)
            for bucket in range(10):
                p, audit, model = replay(table, s, bucket, first)
                past.add(p, [v["games"] for v in audit.values()])
                future.add(predict(b, model, slice(None)), model["games"])
            key = f"{delay}_{s}_limited"
            result = dict(
                earlier=past.report(False, ref["earlier"][key]["all"]),
                later=future.report(True, ref["later"][key]["all"]),
            )
            results[key] = result
            print(key, result["earlier"]["wins"], result["later"]["wins"], flush=True)
    write(
        ROOT / "sensitivity.json",
        dict(
            reference=checksum(HERE / "evaluate.json"),
            plan=checksum(HERE / "sensitivity.md"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
