"""W288. Portable snapshot and one-team pregame probability tables."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from statseye.core import identifier
from statseye_lab.choice import ConditionalChoice

from .balance import PLAN, project, rebalance, sources
from .data import HERE, ROOT
from .links import HALF
from .opening import design, predict, sample

FREEZE = 1797206400


def train(s, asof):
    n = s["sizes"]
    use = s["ready"] <= asof
    g = np.repeat(use, n)
    m = n * n - n + 1
    h = np.repeat(use, m)
    x = s["x"][g]
    y = s["y"]
    fits = [ConditionalChoice.fit(n[use], x, y[g, j]) for j in (0, 1)]
    a, b = (fit.log_probabilities(n, s["x"]) for fit in fits)
    i, j = s["left"][h], s["right"][h]
    model = ConditionalChoice.fit(m[use], s["z"][h], y[i, 0] * y[j, 1], offset=a[i] + b[j])
    return dict(
        asof=int(asof),
        latest=int(s["ready"][use].max()),
        teams=int(use.sum()),
        slopes=[list(f.slopes) for f in (*fits, model)],
    )


def histories(records, first, year):
    groups = defaultdict(list)
    for r in records:
        if r["year"] != year:
            continue
        sub = first.get((r["event"], r["team"]))
        edges = [] if sub is None else list(sub.credits())
        groups[r["team"]].append((r["ready"], r["event"], r["links"], edges))
    return {k: sorted(v) for k, v in groups.items()}


def state(history, cut):
    rows = [r for r in history if r[0] <= cut][-30:]
    weights = defaultdict(lambda: [0.0, 0.0])
    for lag, (_, _, all_edges, opening) in enumerate(reversed(rows)):
        for j, edges in enumerate((all_edges, opening)):
            for u, v, w in edges:
                weights[u, v][j] += HALF**lag * w
    return dict(
        latest=rows[-1][0] if rows else None,
        games=len(rows),
        weights=[[u, v, *w] for (u, v), w in sorted(weights.items())],
    )


def panel(ids, p, starter, minutes, shots, summary):
    n = len(ids)
    index = {identifier(k): i for i, k in enumerate(ids)}
    require(n > 0 and len(index) == n, "empty or ambiguous candidates")
    p, start, m, f = (np.asarray(v, dtype=float) for v in (p, starter, minutes, shots))
    require(
        all(v.shape == (n,) and np.isfinite(v).all() and (v >= 0).all() for v in (p, start, m, f))
        and (p <= 1).all()
        and (start <= 1).all()
        and (m <= 48).all(),
        "invalid projections",
    )
    base = np.zeros((n, 7))
    base[:, 0] = m
    base[:, 6] = f
    links = np.zeros((2, n + 1, n + 1))
    for u, v, a, b in summary["weights"]:
        links[:, index.get(u, n), index.get(v, n)] += (a, b)
    return design(p, start, base, links[0, :n], links[0].sum(0), links[1, :n], links[1].sum(0))


def score(model, *, at, team, ids, play, start_if_playing, minutes, attempts):
    """Return history, pair and balanced laws. Final row and column are outside."""
    require(np.isfinite(at) and model["latest"] <= model["asof"] <= at, "model from the future")
    require(identifier(team) in model["clubs"], "unknown team")
    summary = model["clubs"][team]
    require(summary["latest"] is None or summary["latest"] <= at, "late rotation")
    x, z, i, j = panel(ids, play, start_if_playing, minutes, attempts, summary)
    n = len(ids) + 1
    a, b, c = (ConditionalChoice(tuple(v)) for v in model["slopes"])
    allowed = np.r_[np.asarray(play) > 0, True]
    keep = allowed[i] & allowed[j]
    i, j = i[keep], j[keep]
    offset = a.log_probabilities([n], x)[i] + b.log_probabilities([n], x)[j]
    prior = np.exp(offset - offset.max())
    prior /= prior.sum()
    coupled = np.exp(c.log_probabilities([len(i)], z[keep], offset=offset))
    result = {}
    for k, v in (
        ("history", prior),
        ("links", coupled),
        ("balanced", project(prior, coupled, i, j)),
    ):
        q = np.zeros((n, n))
        q[i, j] = v
        result[k] = q
    return result


def read():
    file = ROOT / "model.json"
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(file) == pin["model"] and checksum(HERE / "balance.md") == PLAN, "snapshot drift"
    )
    return json.loads(file.read_text())


def verify(s, d, base, late, history):
    year = 2027
    use = s["year"] == year
    asof = s["cut"][use].min() - 1
    fit = train(s, asof)
    forecast, _ = predict(s)
    forecast["balanced"], _ = rebalance(s, forecast)
    valid = {
        (e, t): ix
        for ix in np.split(
            np.argsort(d["club"], kind="stable"), np.cumsum(np.bincount(d["club"]))[:-1]
        )
        for e, t in [(d["event"][ix[0]], d["team"][ix[0]])]
    }
    checked = 0
    worst = 0.0
    left = 0
    start = 0
    for k, n in enumerate(s["sizes"]):
        stop = start + n * n - n + 1
        if use[k]:
            ix = valid[s["event"][k], s["team"][k]]
            club = s["team"][k]
            at = s["cut"][k]
            model = dict(fit, clubs={club: state(history[club], at)})
            laws = score(
                model,
                at=at,
                team=club,
                ids=d["pid"][ix],
                play=d["15"][ix],
                start_if_playing=late[ix],
                minutes=base[ix, 0],
                attempts=base[ix, 6],
            )
            for name, q in laws.items():
                target = np.exp(forecast[name][start:stop])
                actual = q[s["left"][start:stop] - left, s["right"][start:stop] - left]
                worst = max(worst, float(abs(target - actual).max()))
            checked += 1
        start = stop
        left += n
    require(checked == int(use.sum()) > 0 and worst < 1e-9, "parity failure")
    return dict(checked=checked, worst=worst)


def run():
    d, b, late, records, first = sources()
    s = sample(d, b, late, records, first, 0)
    histories_27 = histories(records, first, 2027)
    audit = verify(s, d, b, late, histories_27)
    model = train(s, FREEZE)
    model["clubs"] = {k: state(v, FREEZE) for k, v in histories_27.items()}
    path = ROOT / "model.json"
    write(path, model)
    write(
        ROOT / "export.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "balance.json"),
            model=checksum(path),
            bytes=path.stat().st_size,
            clubs=len(model["clubs"]),
            asof=FREEZE,
            latest=model["latest"],
            audit=audit,
        ),
    )
    print(audit)


if __name__ == "__main__":
    run()
