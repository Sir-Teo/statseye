"""The reference: W21's adaptive mixture, the best cross-sport model before this study."""

from datetime import UTC, datetime

import numpy as np

from research.universal.adaptive import NAMES, Mixture
from research.universal.data import RULES
from research.universal.tour import RULE
from statseye import Scope
from statseye.online import Key, Question, Resolution, evaluate


def adaptive(rows, league, names=("price", "history")):
    rules = RULE if league in ("atp", "wta") else RULES[league]
    stream, keys = [], []
    for m in rows:
        key = Key(Scope("s", league, str(m.season)), m.event, "winner-30m")
        side = [s[0][0] for s in (m.home, m.away)]
        tip = datetime.fromtimestamp(m.cut, UTC)
        stream.append(Question(key, tip, rules.classes,
                               dict(participants=side, neutral=bool(m.neutral)), ordered=True))
        what = "home" if m.margin > 0 else "away" if m.margin < 0 else "draw"
        line = None if np.isnan(m.line) else float(m.line)
        stream.append(Resolution(key, datetime.fromtimestamp(m.ready, UTC), what, 1,
                                 dict(margin=float(m.margin), expected_margin=line)))
        keys.append(key)
    done = evaluate(sorted(stream, key=lambda r: r.at), lambda: Mixture(league, {}, rules),
                    models=NAMES, version="climb")
    return {n: [done.forecasts[k].probabilities[n] for k in keys] for n in names}
