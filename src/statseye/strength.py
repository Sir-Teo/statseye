"""CPU baseline for paired contests. Model state is separate by sport and competition."""

from dataclasses import dataclass
from math import erfc, isfinite, sqrt

from .core import identifier
from .online import Forecast, Question, Resolution

MODELS = ("venue", "scores", "history", "filter")


@dataclass(frozen=True, slots=True)
class Rules:
    scale: float
    home: float = 0.0
    draw_band: float = 0.0

    def __post_init__(self):
        if (
            not all(isfinite(v) for v in (self.scale, self.home, self.draw_band))
            or self.scale <= 0
            or self.draw_band < 0
        ):
            raise ValueError("invalid contest scale or draw band")

    @property
    def classes(self):
        return ("away", "draw", "home") if self.draw_band else ("away", "home")

    def probabilities(self, mean, variance=0.0):
        """Mean and variance in normalized margin units, ordered away to home."""
        if not (isfinite(mean) and isfinite(variance) and variance >= 0):
            raise ValueError("invalid margin distribution")
        scale = sqrt(2 * (1 + variance))
        away = 0.5 * erfc((self.draw_band + mean) / scale)
        home = 0.5 * erfc((self.draw_band - mean) / scale)
        raw = (away, max(0.0, 1 - away - home), home) if self.draw_band else (away, home)
        clipped = [max(1e-12, v) for v in raw]
        return tuple(v / sum(clipped) for v in clipped)


@dataclass(frozen=True, slots=True)
class Rating:
    season: str
    score: float = 0.0
    history: float = 0.0
    mean: float = 0.0
    variance: float = 0.16

    def for_season(self, season):
        if self.season == season:
            return self
        return Rating(
            season,
            self.score * 0.5,
            self.history * 0.5,
            self.mean * 0.5,
            0.12 + 0.25 * self.variance,
        )


class Strength:
    """One forecast per matchup. Learn only from the final margin and optional past line."""

    def __init__(self, rules: Rules):
        self.rules = rules
        self.ratings = {}

    def _pair(self, q: Question):
        if q.classes != self.rules.classes:
            raise ValueError("unexpected outcome order")
        scope = q.key.scope
        data = q.data
        sides = data.get("participants")
        neutral = data.get("neutral", False)
        if (
            not isinstance(sides, list)
            or len(sides) != 2
            or sides[0] == sides[1]
            or type(neutral) is not bool
        ):
            raise ValueError(
                "expected distinct home and away participants and a boolean venue flag"
            )
        keys = [(scope.sport, scope.competition, identifier(side)) for side in sides]
        a, b = [self.ratings.get(k, Rating(scope.season)).for_season(scope.season) for k in keys]
        return keys, a, b, 0.0 if neutral else self.rules.home / self.rules.scale

    def predict(self, question: Question):
        _, a, b, bonus = self._pair(question)
        prob = self.rules.probabilities
        return dict(
            venue=prob(bonus),
            scores=prob(bonus + a.score - b.score),
            history=prob(bonus + a.history - b.history),
            filter=prob(bonus + a.mean - b.mean, a.variance + b.variance),
        )

    def learn(self, forecast: Forecast, result: Resolution):
        q = forecast.question
        keys, a, b, bonus = self._pair(q)
        info = result.data
        margin = info.get("margin")
        expected = info.get("expected_margin")
        for v in (margin,) if expected is None else (margin, expected):
            if type(v) not in (float, int) or not isfinite(v):
                raise ValueError("invalid margin")
        label = "home" if margin > 0 else "away" if margin < 0 else "draw"
        if result.key != q.key or result.outcome != label or label not in q.classes:
            raise ValueError("margin and outcome disagree")
        score = margin / self.rules.scale
        obs = score if expected is None else expected / self.rules.scale
        noise = 1.0 if expected is None else 0.09
        rate = 0.06 if expected is None else 0.20
        total = a.variance + b.variance + noise
        for key, old, sign in zip(keys, (a, b), (1, -1), strict=True):
            gain = old.variance / total
            self.ratings[key] = Rating(
                q.key.scope.season,
                old.score + 0.06 * sign * (score - bonus - a.score + b.score),
                old.history + rate * sign * (obs - bonus - a.history + b.history),
                old.mean + gain * sign * (obs - bonus - a.mean + b.mean),
                old.variance * (1 - gain) + 0.004,
            )
