"""What the rule says of a forecast that could not be better. Invented leagues only. See ``plan.md``.

    python -m research.owned.ideal

Each season is new: 16 sides, everybody twice against everybody. The forecaster here knows how good
every side is and the law every game is drawn from. It is held to the two plain guesses the way the
count holds the application, and what comes of it is what luck does to the words.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from research.owned import evaluate

SEASONS, SIDES, DRAWS = 60, 16, 1000
WORTH = (3, 1, 0)


def _margins(gap, rng):
    return np.rint(rng.normal(gap, 1.7)).astype(int)


def _season(rng) -> tuple[list[dict], dict[str, float]]:
    good = {f"T{k:02}": float(x) for k, x in enumerate(rng.normal(0, 0.6, SIDES))}
    pairs = [(a, b) for a in good for b in good if a != b]
    rows = []
    for i, k in enumerate(rng.permutation(len(pairs))):
        a, b = pairs[k]
        m = int(_margins(good[a] - good[b] + 0.3, rng))
        rows.append({"date": str(date(2001, 1, 1) + timedelta(days=i)), "season": "1", "home": a,
                     "away": b, "home_score": str(max(m, 0)), "away_score": str(max(-m, 0)),
                     "neutral": ""})  # fmt: skip
    return rows, good


def _knows(rows, good, rng) -> dict:
    """The forecast of somebody who knows the truth, in the shape of ``evaluate.told``."""
    names = sorted(good)
    at = {t: k for k, t in enumerate(names)}
    total, size = np.zeros((DRAWS, SIDES), int), np.zeros((DRAWS, SIDES), int)
    ends = {}
    for r in rows:
        a, b = at[r["home"]], at[r["away"]]
        if r["home_score"]:
            m = np.full(DRAWS, int(r["home_score"]) - int(r["away_score"]))
        else:
            m = _margins(np.full(DRAWS, good[r["home"]] - good[r["away"]] + 0.3), rng)
            ends[r["date"], r["home"], r["away"]] = evaluate._shares(m)
        for k, x in ((a, m), (b, -m)):
            total[:, k] += np.select([x > 0, x == 0], WORTH[:2], WORTH[2])
            size[:, k] += x
    return evaluate._ended(names, total, size, rng) | {"games": ends, "refused": ""}


def main() -> None:
    found: dict[tuple, dict] = {}
    for n in range(SEASONS):
        rng = np.random.default_rng([7, n])
        rows, good = _season(rng)

        def told(held, *_, good=good, rng=rng, **__):
            last = max(r["date"] for r in held if r["home_score"])
            return _knows(held, good, rng) | {
                "cutoff": str(date.fromisoformat(last) + timedelta(days=1))}  # fmt: skip

        evaluate.told, kept = told, evaluate.told
        try:
            body = evaluate.season(rows, "1", "3-1-0", draws=DRAWS)
        finally:
            evaluate.told = kept
        for one in body["moments"]:
            for what in evaluate.QUESTIONS:
                if c := evaluate.cell(one, what, body):
                    found.setdefault((what, one["share"]), {})["invented", n] = c
    for (what, share), cells in sorted(found.items(), key=lambda x: (list(evaluate.QUESTIONS).index(x[0][0]), x[0][1])):
        x = evaluate.line(cells, what, DRAWS, lambda key: key)
        far = ", ".join(f"{a:+.4f} [{b:+.4f}, {c:+.4f}]" for a, b, c in x["apart"].values())
        print(f"{what} {share:.0%}: {x['word']}, nearer in {x['nearer']} of {len(cells)}. "
              f"{x['score']:.4f} beside {x['beside']['alike']:.4f} and {x['beside']['carried']:.4f}. "
              f"Less {far}")  # fmt: skip


if __name__ == "__main__":
    main()
