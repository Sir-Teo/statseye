"""The strength filter behind :mod:`statseye.online`, so any ledger can be replayed with it."""

from collections.abc import Mapping

from .online import Forecast, Question, Resolution
from .skill import Contest, Settings, Skill

NAME = "skill"


class SkillModel:
    """One filter for each sport and competition.

    A question needs ``participants``. It may also have ``parts``, a mapping of named weights
    for each side, ``factors`` and ``long``, all as known at its deadline. A result needs a
    ``margin``. It may have ``expected_margin``, the closing line of that past contest,
    ``measures``, and ``parts`` and ``factors`` as they turned out.
    """

    def __init__(self, settings: Settings):
        self.settings = settings
        self.models: dict[tuple[str, str], Skill] = {}
        want = ("away", "draw", "home") if settings.draws else ("away", "home")
        self.classes = want

    def _model(self, q: Question) -> Skill:
        key = (q.key.scope.sport, q.key.scope.competition)
        return self.models.setdefault(key, Skill(self.settings))

    def contest(self, q: Question, came: Mapping | None = None) -> Contest:
        if q.classes != self.classes:
            raise ValueError(f"the settings give {self.classes}, and the question asks {q.classes}")
        data = {**q.data, **{k: v for k, v in (came or {}).items() if k in ("parts", "factors")}}
        sides = data.get("participants")
        if not isinstance(sides, list) or len(sides) != 2 or sides[0] == sides[1]:
            raise ValueError("expected two distinct participants, the home side first")
        parts = data.get("parts") or [{f"team:{s}": 1.0} for s in sides]
        neutral = data.get("neutral", False)
        if type(neutral) is not bool:
            raise ValueError("expected a boolean venue flag")
        return Contest(q.key.event, q.at.timestamp(), q.key.scope.season, *parts, neutral=neutral,
                       factors=data.get("factors") or {}, long=bool(data.get("long", False)))

    def predict(self, question: Question) -> dict[str, tuple[float, ...]]:
        return {NAME: self._model(question).forecast(self.contest(question)).chances}

    def learn(self, forecast: Forecast, result: Resolution) -> None:
        q, info = forecast.question, result.data
        margin = info["margin"]
        came = "home" if margin > 0 else "away" if margin < 0 else "draw"
        if came != result.outcome or came not in q.classes:
            raise ValueError("margin and outcome disagree")
        self._model(q).learn(self.contest(q, info), margin, info.get("expected_margin"),
                             info.get("measures"))


class Beside:
    """Several learners asked the same questions, so they can be compared on equal terms."""

    def __init__(self, *learners):
        self.learners = learners

    def predict(self, question: Question) -> dict:
        return {k: v for one in self.learners for k, v in one.predict(question).items()}

    def learn(self, forecast: Forecast, result: Resolution) -> None:
        for one in self.learners:
            one.learn(forecast, result)
