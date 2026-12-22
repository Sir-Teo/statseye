"""Games of every sport put to the shipped filter, ``statseye.skill``."""

from statseye.skill import Contest, Kind, Settings, Skill


def settings(v):
    """The flat numbers a search moves, as the filter's settings."""
    kinds = {k: Kind(v.get(k + "_sd", 0.0), v.get(k + "_drift", 0.0), v.get(k + "_carry", 1.0),
                     v.get(k + "_new", 0.0))
             for k in ("team", "edge", "qb", "player", "surface", "pool")}
    factors = {k[2:]: x for k, x in v.items() if k.startswith("f_")}
    if v.get("rates"):
        factors["r_*"] = v["rates"]
    return Settings(
        scale=v["scale"], draws=v["classes"] == 3, band=v.get("band", 0.0), noise=v["noise"],
        line=v.get("line", 0.0), cap=v["cap"], out=v["out"], stray=v.get("stray", v["out"]), home=v["home"],
        home_sd=v["home_sd"], home_drift=v.get("home_drift", 0.0), long=v.get("long", 1.0),
        kinds=kinds, factors=factors,
        measures={k[2:]: (v["g_" + k[2:]], x) for k, x in v.items() if k.startswith("s_")})


def _part(name, kind):
    return (name if name.startswith(kind + ":") else
            "player:" + name[2:] if kind == "player" else f"{kind}:{name}")


def _contest(m, home, away, factors):
    sides = [{_part(n, k): float(w) for n, k, w in side} for side in (home, away)]
    return Contest(m.event, float(m.cut), str(m.season), *sides,
                   bool(m.neutral), {k: float(x) for k, x in factors.items()}, m.long)


def prepared(rows):
    """Each game as asked beforehand, and as it turned out."""
    out = []
    for m in rows:
        ask = _contest(m, m.home, m.away, m.factors)
        out.append((m, ask, _contest(m, *m.then) if m.then else ask))
    return out


def forecasts(rows, v):
    """Forecast every game in time order, learning only from results already out."""
    if rows and not isinstance(rows[0], tuple):
        rows = prepared(rows)
    model = Skill(settings(v))
    waiting = sorted(rows, key=lambda r: (r[0].ready, r[0].event))
    out, cursor = [], 0
    for m, ask, _ in rows:
        while waiting[cursor][0].ready <= m.cut:
            r, _, came = waiting[cursor]
            model.learn(came, r.margin, None if r.line != r.line else r.line, r.measures)
            cursor += 1
        out.append(model.forecast(ask))
    return out


def run(rows, v):
    return [f.chances for f in forecasts(rows, v)]
