"""Paired joint losses with a common correction across panels."""

import numpy as np

from research.linked.data import interval, resample


def compare(a, use, loss, pairs, family):
    tab = dict(event=a["event"][use], cut=a["cut"][use])
    early = a["first"][use]
    _, ids = np.unique(tab["event"], return_inverse=True)
    results = {}
    for k, ref in pairs:
        name = k + "_vs_" + ref

        def gap(arm, k=k, ref=ref):
            return (arm[k] - arm[ref])[use]

        delta = tab[name] = gap(loss["normal"])
        leave = (delta.sum() - np.bincount(ids, weights=delta)) / (len(ids) - np.bincount(ids))
        results[name] = dict(
            delta=delta.mean(),
            first=delta[early].mean(),
            last=delta[~early].mean(),
            without_best=leave.max(),
            delay=gap(loss["delay"]).mean(),
            games_better=int((np.bincount(ids, weights=delta) < 0).sum()),
        )

    def metrics(frame):
        yield np.ones(len(frame["event"]))
        for key in results:
            yield frame[key]

    for group, draws, n in resample(tab, metrics):
        for j, r in enumerate(results.values(), 1):
            r[group] = dict(n=n, interval=interval(draws[:, j] / draws[:, 0], family))
    for r in results.values():
        r["passed"] = bool(
            max(r[k] for k in ("first", "last", "without_best", "delay")) < 0
            and max(r[k]["interval"][1] for k in ("game", "week")) < 0
        )
    return results
