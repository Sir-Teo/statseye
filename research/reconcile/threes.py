"""W461–465. Frozen NBA forecasts joined to original halftime prices."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.discovery import panel
from research.edge.execution import intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.stages.paired import compare
from research.walkforward.clock import monday
from research.workload.calendar import sample
from statseye.remainder import _shift
from statseye_lab.efficiency import workload_joint
from statseye_lab.reconcile import reconcile_counts

from .grade import blend
from .source import HERE, ROOT, load

PLAN = "b2526a70fc7603c7858fa88f59ace4959ca2387e41bb4f1c04ae26e15ba4d9ac"
ARMS = ("role", "direct", "workload", "mix")
PAIRS = [(k, "market") for k in ARMS] + [(k, "role") for k in ARMS[1:]]


def distributions(d, f, role, lag):
    prefix = "lag_" if lag else ""
    x, y, z = (f[prefix + k] for k in ("a", "b", "curve"))
    masses = [[], []]
    margins = [[], []]
    for start in range(0, len(x), 512):
        ix = slice(start, start + 512)
        p = workload_joint(x[ix], z[ix])
        for j, v in enumerate((p, reconcile_counts(p, y[ix]))):
            masses[j].append(v[np.arange(len(v)), d["a"][ix], d["b"][ix]])
            margins[j].append(v.sum(1))
    weight = blend(*map(np.concatenate, masses), monday(d["cut"]), d["ready"] + lag)
    base, second = map(np.vstack, margins)
    out = dict(role=role)
    for k, m in dict(
        direct=y, workload=base, mix=(1 - weight[:, None]) * base + weight[:, None] * second
    ).items():
        shifted = _shift(m, d["observed"], 0, role.shape[1])
        out[k] = (1 - 1e-6) * shifted + 1e-6 / role.shape[1]
    return out


def join(name):
    data, f, _ = load(name)
    tab, read = sample(name)
    np.testing.assert_array_equal(data["index"], tab["index"])
    role = read(tab, "fg3m")
    book = panel.load()
    keep = (book["recent"] == (name == "recent")) & (book["stat"] == "fg3m")
    d = {k: v[keep] for k, v in book.items()}
    mapping = {
        (e, p, t): i
        for i, (e, p, t) in enumerate(zip(data["event"], data["who"], data["cut"], strict=True))
    }
    require(len(mapping) == len(data["a"]), "duplicate issue")
    loc = np.array([mapping[key] for key in zip(d["event"], d["pid"], d["cut"], strict=True)])
    np.testing.assert_array_equal(d["seen"], data["observed"][loc])
    np.testing.assert_array_equal(d["actual"], data["official"][loc] >= d["strike"])

    def forecasts(lag):
        sports = distributions(data, f, role["delay" if lag else "role"], lag)
        est = {k: v[:, ::-1].cumsum(1)[:, ::-1][loc, d["strike"]] for k, v in sports.items()}
        return dict(
            market=d["market"],
            **{k: revise(p, d["market"], 0.25) for k, p in est.items()},
            **{"raw_" + k: p for k, p in est.items()},
        )

    now = forecasts(0)
    np.testing.assert_allclose(now["raw_role"], d["role"], rtol=0, atol=1e-12)
    return d, now, forecasts(172800)


def paper(d, mask, now, infer):
    frame = {k: d[k][mask] for k in ("event", "cut")}
    output = {}
    for k in ARMS:
        take, side, edge = intents(now[k], d["bars"][:, 3, :2], mask)
        use = market.choose(d, take, -edge, player=True)
        for h in (1, 3, 5):
            key = k + str(h)
            output[key], net = execution.outcomes(d, d["bars"], use, side, h)
            frame[key] = net[mask]
    if infer:
        for g, draws, n in resample(frame, lambda tab: (tab[k] for k in output)):
            for j, r in enumerate(output.values()):
                r[g] = dict(n=n, interval=interval(draws[:, j], len(output)))
    for r in output.values():
        r["passed"] = bool(
            infer
            and r["close"]["matches"]
            and min(r[k]["interval"][0] for k in ("game", "week")) > 0
            and min(r["close"][k] for k in ("first", "last", "without_best")) > 0
            and r["worst"]["net"] > 0
        )
    return output


def run(name):
    d, now, later = join(name)

    def loss(arm):
        return {
            k + "_" + m: v for k, p in arm.items() for m, v in market.losses(d["paid"], p).items()
        }

    values = dict(normal=loss(now), delay=loss(later))
    pairs = [(k + "_" + m, ref + "_" + m) for m in ("brier", "log") for k, ref in PAIRS]
    out = {}
    for group, mask in (
        ("book", np.ones(len(d["cut"]), bool)),
        ("tight", d["width"] <= 0.010000001),
    ):
        n = int(mask.sum())
        games = len(set(d["event"][mask]))
        weeks = len(set(monday(d["cut"][mask])))
        infer = games >= 20 and weeks >= 4 and d["first"][mask].any() and (~d["first"][mask]).any()
        tests = compare(d, mask, values, pairs, len(pairs)) if infer else {}
        scores = {k: v[mask].mean() for k, v in values["normal"].items()} if n else {}
        trials = paper(d, mask, now, infer) if n else {}
        out[group] = dict(
            n=n,
            games=games,
            weeks=weeks,
            scores=scores,
            tests=tests,
            paper=trials,
            conflicts=int(((d["paid"] != d["actual"]) & mask).sum()),
        )
        print(
            name,
            group,
            n,
            [k for k, v in tests.items() if v["passed"]],
            [k for k, v in trials.items() if v["passed"]],
            flush=True,
        )
    return out


if __name__ == "__main__":
    require(checksum(HERE / "threes.md") == PLAN, "question drift")
    write(
        ROOT / "threes.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "source.json"),
            quotes=checksum(panel.HERE / "panel.json"),
            results={k: run(k) for k in ("earlier", "recent")},
        ),
    )
