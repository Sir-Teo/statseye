"""Who goes through after a level game in the German Cup: a lot, or the sides' strengths in half an hour more.

    python -m research.pokal.through develop
    python -m research.pokal.through test      # once, after through.md was committed

Games are told as ``home`` in :mod:`research.pokal.replay`. Of those that were level after 90 minutes:

    lot     half for each side, as the cup of the app has it
    extra   thirty minutes more from a level score by :func:`statseye.midgame.chances`, and a lot where
            that is level too
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from math import log
from statistics import mean

from research.pokal.replay import DATA, HALF, season, seasons
from statseye.midgame import chances


def extra(f):
    home, draw, _ = chances(f, 0, 2 / 3)  # Thirty minutes are a third of the game that was forecast.
    return home + draw / 2


def winners(year):
    """Who went through in each tie that was longer than 90 minutes, by day and the two club numbers."""
    out = {}
    for m in json.loads((DATA / f"dfb-{year}.json").read_bytes()):
        ends = {
            r["resultTypeKind"]: (r["pointsTeam1"], r["pointsTeam2"]) for r in m["matchResults"]
        }
        told = [
            ends[k] for k in ("AfterPenalties", "AfterExtraTime", "After90Minutes") if k in ends
        ]
        if {"AfterPenalties", "AfterExtraTime"} & ends.keys():
            if won := next((x for x in told if x[0] != x[1]), None):
                out[m["matchDateTime"][:10], m["team1"]["teamId"], m["team2"]["teamId"]] = (
                    won[0] > won[1]
                )
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("half", choices=HALF)
    years, every = HALF[parser.parse_args().half], seasons()
    names = {}
    for year in sorted(every):
        for m in json.loads((DATA / f"dfb-{year}.json").read_bytes()):
            names |= {m[t]["teamId"]: (m[t]["teamName"] or "").strip() for t in ("team1", "team2")}
    won = {(d, names[a], names[b]): w for y in years for (d, a, b), w in winners(y).items()}
    with ProcessPoolExecutor(4) as pool:
        told = {key: f for _, out in pool.map(season, [("home", y, {k: every[k] for k in range(y - 2, y + 1)}) for y in years])
                for key, f, came in out if came == 1}  # fmt: skip
    rows = [(extra(told[k]), w) for k, w in won.items() if k in told]
    print(f"{len(rows)} ties of {len(won)} found")
    loss = [-log(p if w else 1 - p) for p, w in rows]
    gain = [x - log(2) for x in loss]
    sd = (sum((g - mean(gain)) ** 2 for g in gain) / (len(gain) - 1)) ** 0.5 / len(gain) ** 0.5
    print(
        f"log loss: lot {log(2):.4f}, extra {mean(loss):.4f}, less {mean(gain):+.4f} ({mean(gain) - 1.96 * sd:+.4f} to {mean(gain) + 1.96 * sd:+.4f})"
    )
    better = [(max(p, 1 - p), w == (p > 0.5)) for p, w in rows]
    print(
        f"the better side went through in {sum(b for _, b in better)} of {len(better)}, told {sum(p for p, _ in better):.1f}"
    )
    print("each:", " ".join(f"{p:.2f}{'+' if b else '-'}" for p, b in sorted(better)))
    print("the home side", sum(w for _, w in rows))


if __name__ == "__main__":
    main()
