"""W87–88. Compare against informed references and measure overlap explicitly."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import ROOT as W42
from research.bridge.transfer import build
from research.calibration.props import inputs
from research.flow.features import mid
from research.joint.quoted import surfaces
from research.walkforward.clock import monday

from .data import HERE, ROOT, compare, load, save, subset
from .ladder import features
from .movement import diagnostics, interact, issue
from .space import groups, vector


def select(d):
    best = {}
    for i, k in enumerate(zip(d["event"], d["pid"], d["stat"], strict=True)):
        rank = (round(abs(d["midpoint"][i] - 0.5), 10), d["strike"][i], d["ticker"][i], i)
        if k not in best or rank < best[k]:
            best[k] = rank
    return np.array([v[-1] for v in best.values()])


def score_vectors(d, old, surface):
    used = select(d)
    q = subset(d, used)
    q.update(archive=np.ones(len(used), bool), ready=q["scheduled"])
    overlap = set(zip(old["event"], old["pid"], strict=True))
    rows = []
    skipped = 0
    for i in groups(q):
        if len(i) < 2:
            continue
        j = i[0]
        game = q["event"][j]
        cut = q["cut"][j]
        idx = np.searchsorted(surface["cut"], cut, side="right") - 1
        require(idx >= 0 and surface["cut"][idx] <= cut, "surface clock")
        tables = {k: v[idx] for k, v in surface.items() if k != "cut"}
        p = q["midpoint"][i]
        market, removed = vector(q["stat"][i], q["strike"][i], p, tables)
        sports, _ = vector(q["stat"][i], q["strike"][i], q["sports"][i], tables)
        outcomes = q["actual"][i]
        if not np.isfinite(outcomes).all():
            skipped += 1
            continue
        require(surface["cut"][idx] == cut, "missing graded surface")
        state = int(outcomes @ (2 ** np.arange(len(i))))
        choices = dict(
            base=market["base"],
            feasible=market["feasible"],
            market=market["tree"],
            sports=sports["tree"],
        )
        require(all(model.mass[state] > 0 for model in choices.values()), "impossible realization")
        rows.append(
            dict(
                event=game,
                cut=cut,
                fresh=(game, q["pid"][j]) not in overlap,
                removed=removed[0],
                tree_removed=removed[1],
                drift=abs(choices["market"].marginal() - p).mean(),
                **{k: -np.log(v.mass[state]) for k, v in choices.items()},
            )
        )
    frame = {k: np.array([row[k] for row in rows]) for k in rows[0]}
    out = dict(selected=len(used), skipped=skipped)
    for name, mask in (("all", np.ones(len(rows), bool)), ("outside", frame["fresh"])):
        s = subset(frame, mask)
        refs = [(k, b) for k in ("sports", "market") for b in ("base", "feasible")] + [
            ("sports", "market")
        ]
        arms = {k + "_vs_" + b: (s[b], s[k]) for k, b in refs}
        out[name] = dict(
            n=len(s["cut"]),
            games=len(set(s["event"])),
            scores=compare(s, arms),
            mean={
                k: float(s[k].mean())
                for k in (
                    "base",
                    "feasible",
                    "market",
                    "sports",
                    "removed",
                    "tree_removed",
                    "drift",
                )
            },
        )
    return out


def contribution(d, y, base, p):
    delta = np.where(np.isfinite(y), (p - y) ** 2 - (base - y) ** 2, 0)

    def totals(key):
        _, idx = np.unique(key, return_inverse=True)
        return np.bincount(idx, weights=delta)

    weeks = totals(monday(d["cut"]))
    games = totals(d["event"])
    return dict(
        weeks=len(weeks),
        better=int((weeks < 0).sum()),
        largest_gain=float(-games.min()),
        total_gain=float(-games.sum()),
        gain_without_best=float(games.min() - games.sum()),
    )


def movement(old):
    d = subset(old, old["archive"])
    del d["archive"]
    a = build(True)
    q, x, i, j = features(a, 10, a["cut"])
    with np.load(W42 / "players.npz") as f:
        keys = f["tickers"][i, j]
    lookup = {k: n for n, k in enumerate(keys)}
    require(len(lookup) == len(keys), "duplicate price")
    idx = np.array([lookup[k] for k in d["ticker"]])
    for k in ("event", "cut"):
        np.testing.assert_array_equal(q[k][idx], d[k])
    np.testing.assert_allclose(q["midpoint"][idx], d["midpoint"], rtol=0, atol=1e-12)
    np.testing.assert_array_equal(q["age"][idx] * 60, d["age"])
    z = interact(d["stat"], d["sports"] - d["midpoint"])
    ladder = x["ladder"][idx]
    design = dict(
        ladder=ladder,
        sports=np.column_stack((x["price"][idx], z)),
        both=np.column_stack((ladder, z)),
    )
    y = mid(d["close"][:, 4])
    p, audit = issue(d, design, y, 5)
    loss = {k: (v - y) ** 2 for k, v in dict(carry=d["midpoint"], **p).items()}
    pairs = [(k, "carry") for k in p] + [("both", "ladder"), ("both", "sports")]
    stats = compare(d, {k + "_vs_" + b: (loss[b], loss[k]) for k, b in pairs})
    check = {
        k: contribution(d, y, base, p["both"])
        for k, base in dict(carry=d["midpoint"], ladder=p["ladder"]).items()
    }
    passed = all(
        stats["both_vs_" + k][g]["interval"][1] < 0 for k in check for g in ("game", "week")
    )
    return dict(
        scores=stats, audit=audit, coverage=diagnostics(d, y, p), contribution=check, passed=passed
    )


def run():
    pin = json.loads((HERE / "history.json").read_text())
    path = ROOT / "history10.npz"
    require(
        checksum(path) == pin["results"]["30"]["file"]
        and checksum(HERE / "history.md") == pin["protocol"],
        "history drift",
    )
    with np.load(path) as f:
        d = dict(f)
    old = load()
    mark = movement(old)
    print("movement", mark["passed"], mark["contribution"], flush=True)
    exact = score_vectors(d, old, surfaces(*inputs()))
    save(
        "replication",
        protocol=checksum(HERE / "replication.md"),
        w86=checksum(HERE / "history.json"),
        movement=mark,
        exact=exact,
    )
    print(exact["all"]["mean"], exact["outside"]["mean"])


if __name__ == "__main__":
    run()
