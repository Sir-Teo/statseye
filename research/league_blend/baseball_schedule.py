"""Baseball season strength and earlier opponents. See baseball_schedule.md."""

from collections import defaultdict
from math import exp, fsum, log

from statseye.adaptive import Chances
from statseye.any_sport import names
from statseye.league_blend import _clip

from .baseball_load import control
from .close import replay, run
from .paired import VerifyTrial
from .rematches import SPLIT
from .sports import VERSIONS, inputs

Baseline, Current = VERSIONS["v36"]


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.seasons = []
        self.records = defaultdict(list)

    def learn_day(self, games):
        super().learn_day(games)
        if self._baseball is None:
            return
        for result in games:
            c = result.contest
            if self.seasons[-1:] != [c.season]:
                self.seasons.append(c.season)
            home, away = names(c)
            venue = 0 if c.neutral else 0.16
            margin = result.margin
            score = (margin > 0) - (margin < 0) - venue
            self.records[c.season, home].append((away, score, margin))
            self.records[c.season, away].append((home, -score, -margin))

    def target(self, game):
        scale = self._adaptive._scale
        if self._baseball is None or not scale:
            return None
        seasons = self.seasons[-2:] if self.seasons[-1:] == [game.season] else self.seasons[-1:]

        def games(name):
            for season in seasons:
                weight = 1 if game.season == season else 1 / 3
                for rival, score, margin in self.records.get((season, name), ()):
                    yield weight, rival, score + margin / scale

        def rating(name, opponents):
            past = list(games(name))
            if not past:
                return None
            total = fsum(w * (v + opponents.get(t, 0)) for w, t, v in past)
            return total / (60 + fsum(w for w, _, _ in past))

        teams = names(game)
        rivals = {t for name in teams for _, t, _ in games(name)}
        initial = {t: rating(t, {}) for t in rivals}
        home, away = (rating(t, initial) for t in teams)
        if home is None or away is None:
            return None
        return home - away + (0 if game.neutral else 0.16)

    def components(self, game):
        q, a, p = super().components(game)
        target = self.target(game)
        if target is None or p.home == p.away:
            return q, a, p
        z = log(p.home / p.away)
        shift = _clip((target - z) / 8, min(0.20, abs(z) / 2))
        win = p.home / (p.home + p.away * exp(-shift))
        new = Chances((1 - p.draw) * win, p.draw, (1 - p.draw) * (1 - win))
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            return q, a, p
        return q, a, new


class Verified(VerifyTrial, Current):
    trial = Trial


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("mlb", cutoff if restart else first, last)
    return replay(seasons, cutoff, restart, models=(Baseline, Verified), limit=0.20)


if __name__ == "__main__":
    run(
        evaluate, __file__, expected=True, preserve_picks=True, control=control, description=__doc__
    )
