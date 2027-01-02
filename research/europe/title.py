"""Who gets how far in a European cup, told after six of the eight games of the league phase.

    python -m research.europe.title        # once, after title.md was committed

Each cup since the league phase began is told from what was known on 1 January, as ``home`` in
:mod:`research.europe.replay`, and played out by :func:`statseye.table.europe_out`. It is set beside the same
with all sides as strong as each other, which knows the table and the format but not who is good.
"""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from math import log
from statistics import mean

from research.europe.data import unified
from statseye import any_sport
from statseye.adapt import fit
from statseye.doubt import learn
from statseye.starter import settler
from statseye.table import europe_out

CASES = [("cl", 2024), ("el", 2024), ("cl", 2025)]
ROUNDS = (
    ("last 16", "03-01"),
    ("quarter-final", "04-01"),
    ("semi-final", "04-25"),
    ("final", "05-15"),
)
"""Each with a day after which only its sides, and those of later rounds, play."""


def told(case):
    cup, year = case
    every = unified()
    seasons = {y: every[y] for y in range(year - 2, year + 1)}
    now = f"{year + 1}-01-01"
    rows = [g for y in seasons for some in seasons[y] for g in some if g["date"] < now]
    phase = [
        g
        for g in seasons[year][0]
        if g["cup"] == cup and f"{year}-09-10" < g["date"] < f"{year + 1}-02-05"
    ]
    later = [g for g in seasons[year][0] if g["cup"] == cup and g["date"] >= f"{year + 1}-02-05"]
    sides = {g["home"] for g in phase}
    assert len(phase) == 144 and len(sides) == 36, (case, len(phase), len(sides))
    mark = {id(g) for g in phase}
    rows = sorted(rows, key=lambda g: (g["date"], g["home"]))
    ahead = [
        g | {"competition": "Europe", "home_score": "", "away_score": ""}
        for g in phase
        if g["date"] >= now
    ]
    file = any_sport.split(rows + ahead)
    found = fit(file.past, about="Europe")
    where = {(g["date"], g["home"], g["away"]) for g in rows if id(g) in mark}

    # The table is of this phase alone. Other games of the season keep what they taught, under another name.
    keys = [(g["date"], g["home"], g["away"]) for g in rows]
    past = [
        p if k in where else p._replace(contest=replace(p.contest, where="other"))
        for p, k in zip(file.past, keys, strict=True)
    ]
    coming = file.ahead
    wider, settle = learn(file.past, found.settings), settler(file.past, found)
    real = europe_out(past, coming, found, wider=wider, settle=settle)

    def same(c, f):
        g = settle(c, f) if settle else f
        return replace(g, mean=0.0 if c.neutral else 0.3)

    flat = europe_out(past, coming, found, wider=replace(wider, times=0.0), settle=same)
    came = {}
    for n, (_, day) in enumerate(ROUNDS):
        came[n] = {
            s for g in later if g["date"] >= f"{year + 1}-{day}" for s in (g["home"], g["away"])
        }
    return case, real, flat, came


def main():
    rows = {n: [] for n in range(len(ROUNDS))}
    with ProcessPoolExecutor(4) as pool:
        for (cup, year), real, flat, came in pool.map(told, CASES):
            print(
                f"{cup} {year}: "
                + ", ".join(
                    f"{s} {p[-1]:.0%}" for s, p in sorted(real.items(), key=lambda x: -x[1][-1])[:6]
                )
            )
            for n, (name, _) in enumerate(ROUNDS):
                assert len(came[n]) == 16 >> n, (cup, year, name, sorted(came[n]))
                rows[n] += [(real[s][n], flat[s][n], s in came[n], (cup, year)) for s in real]
            print(
                "  final:",
                ", ".join(
                    f"{s} {real[s][3]:.0%}, or {flat[s][3]:.0%} if all were as strong"
                    for s in sorted(came[3])
                ),
            )
    for n, (name, _) in enumerate(ROUNDS):
        some = rows[n]
        brier = [mean((r[k] - r[2]) ** 2 for r in some) for k in (0, 1)]
        loss = [mean(-log(max(1e-4, r[k] if r[2] else 1 - r[k])) for r in some) for k in (0, 1)]
        by = [
            mean((r[0] - r[2]) ** 2 - (r[1] - r[2]) ** 2 for r in some if r[3] == c) for c in CASES
        ]
        print(f"{name}: {len(some)} sides, Brier {brier[0]:.4f} against {brier[1]:.4f}, log loss {loss[0]:.4f} against {loss[1]:.4f}, "
              f"better in {sum(x < 0 for x in by)} of {len(by)} cups")  # fmt: skip
    print("last 16, told and came:")
    edges = 0, 0.2, 0.4, 0.6, 0.8, 1.01
    for low, high in zip(edges, edges[1:], strict=False):
        some = [r for r in rows[0] if low <= r[0] < high]
        if some:
            print(
                f"  {low:.1f}-{min(high, 1):.1f}: {len(some)} sides, {mean(r[0] for r in some):.2f} told, {mean(r[2] for r in some):.2f} came"
            )


if __name__ == "__main__":
    main()
