"""W505–507. Exact payout join for recalibrated NBA attempts."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.reconcile.source import load
from research.reconcile.threes import join
from research.stages.paired import compare
from research.walkforward.clock import monday
from research.workload.calendar import sample
from statseye.remainder import _shift
from statseye_lab.efficiency import workload_joint

from .grade import HERE, INPUT, ROOT
from .tilt import replay

PLAN = "a3e917fc36b5de9b183672cd8cd222c347f8807e9df7be589623534cbe12db06"
BASES = ("market", "role", "direct", "workload")


def add(name):
    d, now, delay = join(name)
    data, f, _ = load(name)
    tab, read = sample(name)
    width = read(tab, "fg3m")["role"].shape[1]
    mapping = {
        (e, p, t): i
        for i, (e, p, t) in enumerate(zip(data["event"], data["who"], data["cut"], strict=True))
    }
    loc = np.array([mapping[key] for key in zip(d["event"], d["pid"], d["cut"], strict=True)])
    for prefix, lag, arm in (("", 0, now), ("lag_", 172800, delay)):
        p, curve = f[prefix + "a"], f[prefix + "curve"]
        tilt = replay(p, data["a"], monday(data["cut"]), data["ready"] + lag)["tilt"]
        for k, x in (("workload", p), ("tilt", tilt)):
            pmf = np.vstack(
                [
                    workload_joint(x[i : i + 512], curve[i : i + 512]).sum(1)
                    for i in range(0, len(x), 512)
                ]
            )
            final = _shift(pmf, data["observed"], 0, width) * (1 - 1e-6) + 1e-6 / width
            raw = final[:, ::-1].cumsum(1)[:, ::-1][loc, d["strike"]]
            if k == "workload":
                np.testing.assert_allclose(arm["raw_workload"], raw, rtol=0, atol=1e-12)
            else:
                arm["raw_tilt"] = raw
                arm["tilt"] = revise(raw, d["market"], 0.25)
    return d, now, delay


def paper(d, mask, p, infer):
    frame = {k: d[k][mask] for k in ("event", "cut")}
    take, side, edge = intents(p, d["bars"][:, 3, :2], mask)
    use = market.choose(d, take, -edge, player=True)
    out = {}
    for h in ("1", "3", "5"):
        out[h], net = execution.outcomes(d, d["bars"], use, side, int(h))
        frame[h] = net[mask]
    if infer:
        for g, draws, n in resample(frame, lambda tab: (tab[k] for k in out)):
            for j, r in enumerate(out.values()):
                r[g] = dict(n=n, interval=interval(draws[:, j], 12))
    for r in out.values():
        r["passed"] = bool(
            infer
            and r["close"]["matches"]
            and min(r[k]["interval"][0] for k in ("game", "week")) > 0
            and min(r["close"][k] for k in ("first", "last", "without_best")) > 0
            and r["worst"]["net"] > 0
        )
    return out


def run(name):
    d, now, later = add(name)

    def loss(arm):
        return {
            k + "_" + m: v
            for k in (*BASES, "tilt", "raw_tilt")
            for m, v in market.losses(d["paid"], arm[k]).items()
        }

    scores = dict(normal=loss(now), delay=loss(later))
    pairs = [("tilt_" + m, k + "_" + m) for k in BASES for m in ("brier", "log")]
    results = {}
    for group, mask in (
        ("book", np.ones(len(d["paid"]), bool)),
        ("tight", d["width"] <= 0.010000001),
    ):
        games = len(set(d["event"][mask]))
        weeks = len(set(monday(d["cut"][mask])))
        infer = games >= 20 and weeks >= 4 and d["first"][mask].any() and (~d["first"][mask]).any()
        tests = compare(d, mask, scores, pairs, 32) if infer else {}
        sim = paper(d, mask, now["tilt"], infer)
        results[group] = dict(
            n=int(mask.sum()),
            games=games,
            weeks=weeks,
            conflicts=int(((d["paid"] != d["actual"]) & mask).sum()),
            scores={k: v[mask].mean() for k, v in scores["normal"].items()},
            tests=tests,
            paper=sim,
        )
        print(
            name,
            group,
            [k for k, r in tests.items() if r["passed"]],
            [k for k, r in sim.items() if r["passed"]],
            flush=True,
        )
    return results


if __name__ == "__main__":
    require(checksum(HERE / "market.md") == PLAN, "plan drift")
    write(
        ROOT / "market.json",
        dict(
            plan=PLAN,
            source=checksum(INPUT / "threes.json"),
            results={name: run(name) for name in ("earlier", "recent")},
        ),
    )
