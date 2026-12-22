"""One filter, any sport. Invented teams, no data and no network.

    python examples/skill_tour.py
"""

import random

from statseye.presets import untuned
from statseye.skill import Contest, Kind, Skill

DAY = 86400
TRUE = {"Reds": 9, "Blues": 5, "Greens": 1, "Golds": -3, "Grays": -12}
STAR = 8
"""What the invented star is worth to the Reds, in points. The filter is never told."""


def main():
    # A sport nobody has tuned: margins spread by about 12 points, and people matter.
    model = Skill(untuned(12, kinds={"team": Kind(0.43, 0.0144, 0.55),
                                     "player": Kind(0.4, 0.0, 0.95)}))
    rng = random.Random(7)
    names = list(TRUE)
    for day in range(160):
        home, away = rng.sample(names, 2)
        hurt = rng.random() < 0.3
        sides = [{f"team:{t}": 1.0} for t in (home, away)]
        gap = TRUE[home] - TRUE[away] + 2.5
        for t, side, sign in ((home, sides[0], 1), (away, sides[1], -1)):
            if t == "Reds":
                side["player:bench" if hurt else "player:star"] = 1.0
                gap += sign * (STAR / 2 if not hurt else -STAR / 2)
        game = Contest(f"g{day}", day * DAY, "2026", *sides)
        model.learn(game, round(gap + rng.gauss(0, 11)) or 1)

    game = Contest("final", 161 * DAY, "2026", {"team:Reds": 1.0, "player:star": 1.0},
                   {"team:Blues": 1.0})
    told = model.forecast(game)
    low, high = told.range(0.8)
    print(f"Reds beat Blues: {told.home:.0%}, by {told.mean:+.1f} (80%: {low:+.0f} to {high:+.0f})")
    print(f"By more than 6.5: {told.above(6.5):.0%}")
    print("Why:", ", ".join(f"{k} {v:+.1f}" for k, v in told.why()))
    without = model.forecast(game.without("player:star", instead={"player:bench": 1.0}))
    print(f"Without the star: {without.home:.0%}, worth {told.mean - without.mean:+.1f} points")
    print("Strengths:", ", ".join(f"{k[5:]} {v:+.1f}±{e:.1f}"
                                  for k, (v, e) in model.strengths("team").items()))


if __name__ == "__main__":
    main()
