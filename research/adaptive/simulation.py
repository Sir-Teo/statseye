"""Paired walk-forward comparison on invented leagues with known changes in strength.

    python -m research.adaptive.simulation             # development, seeds 0–47
    python -m research.adaptive.simulation --seeds 6   # quick check
    python -m research.adaptive.simulation --start 600 # validation, seeds 600–647

Each block of six balances weaker, ordinary and stronger newcomers with and without
midseason changes. Groups overlap. Both forecasts see only results from earlier dates.
"""

import argparse
from collections import Counter, defaultdict
from datetime import date, timedelta
from math import fsum, log, sqrt
from random import Random

from statseye.gui.history import Checked, _error, replay


def league(seed: int) -> tuple[list[dict], set[tuple[str, str]]]:
    """Return match rows and separate labels for the first five games after a jump."""
    rng = Random(seed)
    entrant_mean = (-0.7, 0.0, 0.7)[seed // 2 % 3]
    teams = [f"Club {i}" for i in range(16)]
    strength = {t: rng.gauss(0, 0.7) for t in teams}
    rows, recent = [], set()
    for year in range(3):
        if year:
            rng.shuffle(teams)
            teams[:4] = [f"Club {i}" for i in range(12 + 4 * year, 16 + 4 * year)]
            strength.update({t: rng.gauss(entrant_mean, 0.7) for t in teams[:4]})
        rng.shuffle(teams)
        days = [(date(2020 + year, 1, 1) + timedelta(weeks=2 * i)).isoformat() for i in range(15)]
        for week, day in enumerate(days):
            if seed % 2 and year == 1 and week == 7:
                for i, team in enumerate(rng.sample(teams, 4)):
                    strength[team] += 1.4 if i < 2 else -1.4
                    recent.update((d, team) for d in days[week : week + 5])
            # Circle schedule. Each pair meets once a season, with 7 or 8 home games.
            for i in range(8):
                home, away = teams[i], teams[-1 - i]
                if (i or week) % 2:
                    home, away = away, home
                margin = round(rng.gauss(strength[home] - strength[away] + 0.25, 1.4))
                shared = int(rng.expovariate(1))
                rows.append(dict(
                    date=day, season=str(2020 + year), home=home, away=away,
                    home_score=str(shared + max(0, margin)), away_score=str(shared + max(0, -margin)),
                ))  # fmt: skip
            teams.insert(1, teams.pop())
    return rows, recent


def losses(game: Checked) -> tuple[float, float]:
    return _error(game.prediction, game.outcome), -log(max(1e-9, game.prediction[game.outcome]))


def compare(
    rows: list[dict],
    recent: set[tuple[str, str]],
    *,
    historical: bool = False,
    promotion: bool = False,
):
    counts = Counter()
    before = replay(rows, appearances=counts)
    after = replay(rows, adaptive=True, promotion=promotion)
    groups = defaultdict(list)
    for old, new in zip(before, after, strict=True):
        if old[:4] != new[:4] or old.outcome != new.outcome:
            raise ValueError("Replays disagree on the match, history or outcome")
        pair = losses(old), losses(new)
        groups["all"].append(pair)
        if 20 <= old.prior < 100:
            groups["20–99 prior"].append(pair)
        few, many = sorted((counts[old.home], counts[old.away]))
        if few < 5 <= many:
            groups["0 vs 5+" if not few else "1–4 vs 5+"].append(pair)
        elif few >= 5:
            groups["both 5+"].append(pair)
        if not historical and not recent:
            groups["stable"].append(pair)
        elif (old.date, old.home) in recent or (old.date, old.away) in recent:
            groups["first 5 returning" if historical else "first 5 after jump"].append(pair)
    return groups


def summary(leagues, metric):
    """Game-weighted means and paired standard error clustered by independent league."""
    n = sum(map(len, leagues))
    old = fsum(a[metric] for games in leagues for a, _ in games) / n
    new = fsum(b[metric] for games in leagues for _, b in games) / n
    differences = [fsum(b[metric] - a[metric] for a, b in games) for games in leagues]
    delta = fsum(differences) / n
    k = len(leagues)
    se = "n/a"
    if k > 1:
        residuals = [d - len(g) * delta for d, g in zip(differences, leagues, strict=True)]
        se = f"{sqrt(k / (k - 1) * fsum(r * r for r in residuals)) / n:.6f}"
    return f"{old:.6f} {new:.6f} {delta:+.6f} {se:>8}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--seeds", type=int, default=48)
    args = parser.parse_args()
    if args.start < 0 or args.seeds < 1:
        parser.error("Use a nonnegative start and at least one seed")
    groups = defaultdict(list)
    for seed in range(args.start, args.start + args.seeds):
        for name, games in compare(*league(seed)).items():
            groups[name].append(games)
    print(f"Synthetic leagues, seeds {args.start}–{args.start + args.seeds - 1}. Lower is better.")
    report(groups)


def report(groups):
    print("Half Brier then log loss, each with original, adaptive, change and paired SE.")
    for name, leagues in groups.items():
        print(
            f"{name:18} {sum(map(len, leagues)):6}   {summary(leagues, 0)}   {summary(leagues, 1)}"
        )


if __name__ == "__main__":
    main()
