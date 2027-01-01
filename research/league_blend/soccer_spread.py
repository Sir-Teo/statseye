"""Score the relative size of previous soccer margins. See soccer_spread.md."""

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _clip

from .paired import VerifyTrial
from .soccer_curve import run
from .sports import VERSIONS

Baseline, Current = VERSIONS["v44"]


class Margins:
    def __init__(self):
        self.season = None
        self.current = {}
        self.previous = {}

    def learn_day(self, games):
        for result in games:
            game = result.contest
            if self.season != game.season:
                self.previous, self.current = self.current, {}
                self.season = game.season
            for team in (None, *names(game)):
                n, ss = self.current.get(team, (0, 0.0))
                self.current[team] = (n + 1, ss + result.margin**2)

    def difference(self, game):
        same = self.season == game.season
        previous = self.previous if same else self.current

        def counts(team):
            n, s = self.current.get(team, (0, 0.0)) if same else (0, 0.0)
            k, t = previous.get(team, (0, 0.0))
            return n + k / 2, s + t / 2

        matches, squares = counts(None)
        if not squares:
            return 0.0

        def ratio(team):
            n, total = counts(team)
            return (total / squares * matches + 20) / (n + 20)

        home, away = names(game)
        return ratio(away) - ratio(home)


def adjust(p, difference):
    if not difference or p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
        return p
    gap = (p.home - p.away) / (p.home + p.away)
    shift = p.draw * _clip(0.10 * gap * difference, 0.25)
    draw = p.draw + min(_clip(shift, 0.025), (1 / 3 - p.draw) / 2)
    ratio = (1 - draw) / (p.home + p.away)
    return Chances(p.home * ratio, draw, p.away * ratio)


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        self.margins = Margins() if sport == "soccer" and options.get("draws") != "never" else None
        super().__init__(sport=sport, **options)

    def learn_day(self, games):
        super().learn_day(games)
        if self.margins is not None:
            self.margins.learn_day(games)

    def components(self, game):
        q, a, p = super().components(game)
        if (
            self.margins is None
            or game.neutral
            or not self.draws
            or not min(self._match(game).seen)
        ):
            return q, a, p
        return q, a, adjust(p, self.margins.difference(game))


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    run((Baseline, Verified), __file__, __doc__, expected=[])
