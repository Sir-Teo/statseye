"""W56. Reuse the portable scale forecaster in six other competitions."""

import numpy as np

from research.margins.transfer import team
from research.universal.data import FIRST, NFL, SOCCER, load
from research.walkforward.clock import monday

from .replay import masses, replay, save, score, summarize


def study(rows):
    d = team(rows)
    d.update(
        ids=[str(g.key.scope.season) + "/" + g.key.event for g in rows],
        sides=[(g.home, g.away) for g in rows],
    )
    test = d["year"] >= FIRST[d["league"]]
    scales, _ = replay(d)
    scores = {}
    for k, v in zip(("expanding", "recent", "portable"), scales.T, strict=True):
        scores[k] = score(masses(d, v, test), d["margin"][test], True)
    return scores, d["year"][test], monday(d["cut"][test])


def run():
    rows = load()
    reports = {}
    pool = []
    for league in (NFL, *SOCCER):
        part = study(rows[league])
        reports[league] = summarize(*part, ("portable",))
        if league in SOCCER:
            pool.append(part)
    scores = {
        k: {m: np.concatenate([s[k][m] for s, _, _ in pool]) for m in metrics}
        for k, metrics in pool[0][0].items()
    }
    reports["soccer"] = summarize(
        scores,
        np.concatenate([y for _, y, _ in pool]),
        np.concatenate([w for _, _, w in pool]),
        ("portable",),
    )
    save("transfer", dict(reports=reports))
    for k in (NFL, "soccer"):
        print(k, reports[k]["pairs"])


if __name__ == "__main__":
    run()
