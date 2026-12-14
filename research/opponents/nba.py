"""W554–564. Transfer dependence from all players to paired halftime prices."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.discovery import panel
from research.realtime.grade import revise
from research.stages.paired import compare
from research.walkforward.clock import monday
from research.workload.calendar import sample
from statseye.copula import ranks

from .source import HERE, ROOT

PLAN = "375441793c151d02a4eafc3fab022c240de782b3a161216c2caf07fd0dcefd83"
PAIRS = [
    (k + "_" + m, ref + "_" + m)
    for k, ref in (
        ("all", "base"),
        ("all", "binary"),
        ("frozen", "base"),
        ("binary", "base"),
        ("updated", "revision"),
    )
    for m in ("log", "both")
]
BINS = 6


def players(key, q, lag):
    d, read = sample(key)
    lookup = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    require(len(lookup) == len(d["pid"]), "duplicate participant")
    use = q["recent"] == (key == "recent")
    who = np.array([lookup[e, p] for e, p in zip(q["event"][use], q["pid"][use], strict=True)])
    np.testing.assert_array_equal(d["at"][who], q["cut"][use])
    ix = np.flatnonzero(use)
    full = []
    role = np.empty(len(ix))
    for j, stat in enumerate(panel.STATS):
        pred = read(d, stat)
        p = pred["delay" if lag else "role"]
        y = d["y"][:, j + 1].astype(int)
        span = p[np.arange(len(y)), y]
        full.append(ranks(np.maximum(0, p.cumsum(1)[np.arange(len(y)), y] - span), span))
        match = q["stat"][ix] == stat
        z = ix[match]
        pos = who[match]
        strike = q["strike"][z]
        np.testing.assert_array_equal(q["actual"][z], y[pos] >= strike)
        role[match] = p[:, ::-1].cumsum(1)[:, ::-1][pos, strike]
    if not lag:
        np.testing.assert_allclose(role, q["role"][use], atol=1e-12, rtol=0)
    return d, np.stack(full, 1), who, role


def select(q, who, stat, tight):
    order = np.lexsort((q["ticker"], q["width"], abs(q["market"] - 0.5)))
    chosen = {}
    for i in order:
        if not tight or q["width"][i] <= 0.010000001:
            chosen.setdefault((who[i], stat[i]), i)
    return np.array(sorted(chosen.values()), int)


def contribution(x, teams):
    """One observation per game per relationship and ordered pair of stats."""
    rows, stats, bins = x.shape
    a = x.reshape(rows, -1)
    same = teams[:, None] == teams[None, :]
    out = []
    for mask in (~same, same & ~np.eye(rows, dtype=bool)):
        v = (a.T @ (mask @ a)).reshape(stats, bins, stats, bins).transpose(0, 2, 1, 3)
        total = v.sum((-1, -2), keepdims=True)
        out.append(np.divide(v, total, out=np.zeros_like(v), where=total > 0))
    return np.stack(out)


def density(counts):
    p = counts + 50 / BINS**2
    for _ in range(100):
        p /= p.mean(-1, keepdims=True)
        p /= p.mean(-2, keepdims=True)
        if np.max(abs(p.mean(-1) - 1)) < 1e-12:
            return p
    raise ArithmeticError("grid balancing")


def observations(key, quotes, tight, lag):
    d, full, who, role = players(key, quotes, lag)
    q = {
        k: quotes[k][quotes["recent"] == (key == "recent")]
        for k in ("ticker", "width", "pid", "market", "paid", "actual", "event", "first", "stat")
    }
    stat = np.array([panel.STATS.index(v) for v in q["stat"]])
    chosen = select(q, who, stat, tight)
    paid = q["paid"]
    p = q["market"]
    updated = revise(role, p, 0.25)
    binary = np.zeros_like(full)
    binary[who[chosen], stat[chosen]] = ranks(
        np.where(paid[chosen], 1 - p[chosen], 0), np.where(paid[chosen], p[chosen], 1 - p[chosen])
    )
    rows = []
    for event in np.unique(d["event"]):
        ix = np.flatnonzero(d["event"] == event)
        ready = d["ready"][ix]
        at = d["at"][ix]
        require(
            ready.min() == ready.max() and at.min() == at.max() and ready[0] > at[0],
            "bad game clock",
        )
        clubs = d["team"][ix]
        z = chosen[q["event"][chosen] == event]
        row = dict(
            event=event,
            cut=at[0],
            ready=ready[0] + lag,
            recent=key == "recent",
            all=contribution(full[ix], clubs),
            binary=contribution(binary[ix], clubs),
        )
        if key == "recent":
            a, b = np.triu_indices(len(z), 1)
            keep = who[z[a]] != who[z[b]]
            i, j = z[a[keep]], z[b[keep]]
            if len(i):
                require((q["first"][z] == q["first"][z[0]]).all(), "split within game")
                side = (d["team"][who[i]] == d["team"][who[j]]).astype(int)
                row.update(
                    first=q["first"][z[0]],
                    group=(side, stat[i], stat[j]),
                    p=(p[i], p[j]),
                    update=(updated[i], updated[j]),
                    y=(paid[i], paid[j]),
                    lines=len(z),
                    conflicts=int((paid[z] != q["actual"][z]).sum()),
                )
        rows.append(row)
    return rows


def pools(rows):
    times = np.array([r["ready"] for r in rows])
    early = np.array([not r["recent"] for r in rows])
    evaluation = [r for r in rows if "group" in r]
    week = monday(np.array([r["cut"] for r in evaluation]))
    require(times[early].max() < week.min(), "warm overlap")
    tables = {k: np.stack([r[k] for r in rows]) for k in ("all", "binary")}
    frozen = density(tables["all"][early].sum(0))
    out = {}
    for t in np.unique(week):
        fit = times <= t
        out[t] = dict(frozen=frozen, **{k: density(v[fit].sum(0)) for k, v in tables.items()})
    return evaluation, week, out


def losses(x, y, density_grid=None, group=None):
    p, q = x
    a, b = y
    if density_grid is None:
        both = p * q
    else:

        def upper(prob):
            return np.clip(prob[:, None] * BINS - np.arange(BINS)[::-1], 0, 1) / BINS

        both = np.einsum("ni,nij,nj->n", upper(p), density_grid[group], upper(q))
    exact = np.where(a, np.where(b, both, p - both), np.where(b, q - both, 1 - p - q + both))
    require((exact > 0).all(), "zero probability")
    return dict(log=-np.log(exact), both=(a * b - both) ** 2)


def run(quotes, tight, lag):
    rows = observations("earlier", quotes, tight, lag) + observations("recent", quotes, tight, lag)
    games, week, models = pools(rows)
    if not lag:
        pivot = np.median(week)
        altered = [
            dict(r, all=r["all"][..., ::-1], binary=r["binary"][..., ::-1])
            if r["ready"] > pivot
            else r
            for r in rows
        ]
        changed = pools(altered)[2]
        for t in np.unique(week[week <= pivot]):
            for k in models[t]:
                np.testing.assert_array_equal(changed[t][k], models[t][k])
        for k in ("all", "binary"):
            require(
                (changed[week.max()][k] != models[week.max()][k]).any(), "inactive perturbation"
            )
    values = []
    count = np.zeros(2, int)
    changes = [[], []]
    for row, t in zip(games, week, strict=True):
        model = models[t]
        scores = {}
        for k, name, price in [
            ("base", None, "p"),
            ("all", "all", "p"),
            ("binary", "binary", "p"),
            ("frozen", "frozen", "p"),
            ("revision", None, "update"),
            ("updated", "all", "update"),
        ]:
            for metric, v in losses(row[price], row["y"], model.get(name), row["group"]).items():
                scores[k + "_" + metric] = v
        values.append({k: v.mean() for k, v in scores.items()})
        for s in (0, 1):
            mask = row["group"][0] == s
            count[s] += int(mask.sum())
            if mask.any():
                changes[s].append(float((scores["all_log"] - scores["base_log"])[mask].mean()))
    frame = {k: np.array([r[k] for r in games]) for k in ("event", "cut", "first")}
    info = dict(
        games=len(games),
        lines=sum(r["lines"] for r in games),
        conflicts=sum(r["conflicts"] for r in games),
        opponents=int(count[0]),
        teammates=int(count[1]),
        opponent_delta=np.mean(changes[0]),
        teammate_delta=np.mean(changes[1]),
    )
    return frame, {k: np.array([r[k] for r in values]) for k in values[0]}, info


def evaluate(quotes, tight):
    frame, normal, info = run(quotes, tight, 0)
    other, late, _ = run(quotes, tight, 172800)
    for k, v in frame.items():
        np.testing.assert_array_equal(v, other[k])
    tests = compare(
        frame, np.ones(len(frame["cut"]), bool), dict(normal=normal, delay=late), PAIRS, 20
    )
    print(tight, info, [k for k, r in tests.items() if r["passed"]], flush=True)
    return dict(coverage=info, means={k: v.mean() for k, v in normal.items()}, tests=tests)


if __name__ == "__main__":
    require(checksum(HERE / "nba.md") == PLAN, "plan drift")
    q = panel.load()
    write(
        ROOT / "nba.json",
        dict(
            plan=PLAN,
            source=checksum(panel.HERE / "panel.json"),
            all=evaluate(q, False),
            tight=evaluate(q, True),
        ),
    )
