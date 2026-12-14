"""W229–230. Compare exact scores with identical quoted marginals."""

import json
from collections import defaultdict

import numpy as np
from scipy.special import softmax

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.model import configuration
from research.lateprops.grade import paired
from research.teamplay.data import load
from research.teamplay.games import grade, team
from research.teamplay.transfer import fixtures
from research.walkforward.clock import blocks
from statseye.evidence import match_partitions, reconcile_events
from statseye.joint import JointScore

from . import transfer as soccer
from .control import controls
from .gamebook import records, revise
from .roles import HERE, ROOT

POWERS = np.array([0.85, 0.925, 1.0, 1.075, 1.15])


def weights(cut, ready, scores):
    state = np.zeros(len(POWERS))
    out = np.empty_like(scores)
    for _, ix, past in blocks(cut, ready):
        state += scores[past].sum(0)
        out[ix] = softmax(state)
    return out


def soccer_grade(m, y):
    q = (m * soccer.MASK).sum((1, 2))
    loss = soccer.grade(m, q, y)
    h, a = y
    same = (soccer.SIGN == np.sign(h - a)) & (soccer.MASK[3] == (h + a > 2))
    joint = -np.log(m[same].sum())
    loss["over_given_result"] = joint - loss["result"]
    loss["within"] = loss["exact"] - joint
    return loss


def evaluate(d, prepare, score, pairs, reference):
    cut, ready = d["cut"], d["ready"]
    logs = np.full((len(cut), len(POWERS)), np.nan)
    alt = np.empty_like(logs)
    w = np.empty_like(logs)
    slow = np.empty_like(logs)
    state = np.zeros(len(POWERS))
    delayed = state.copy()
    lag = blocks(cut, ready + 172800)
    losses = defaultdict(lambda: defaultdict(lambda: np.empty(len(cut))))
    largest = 0.0
    for _, ix, past in blocks(cut, ready):
        _, ix2, other = next(lag)
        np.testing.assert_array_equal(ix, ix2)
        state += logs[past].sum(0)
        delayed += logs[other].sum(0)
        w[ix] = softmax(state)
        slow[ix] = softmax(delayed)
        for i in ix:
            p, parts, models, actual, changed = prepare(i)
            stack = []
            for power in POWERS:
                v = p**power
                stack.append(match_partitions(v / v.sum(), parts))
            experts = np.stack(stack)
            models.update(
                locked=experts[2],
                adaptive=np.einsum("i,i...->...", w[i], experts),
                delayed=np.einsum("i,i...->...", slow[i], experts),
            )
            for key, m in models.items():
                if key not in ("simple", "market_fit", "all"):
                    for labels, target in parts:
                        marginal = np.bincount(
                            labels.ravel(), weights=m.ravel(), minlength=len(target)
                        )
                        largest = max(largest, max(abs(marginal - target)))
                for metric, value in score(m, actual).items():
                    losses[metric][key][i] = value
            logs[i] = [-score(m, actual)["exact"] for m in experts]
            alt[i] = [-score(m, changed)["exact"] for m in experts]
    require(largest < 1e-9, "locked probabilities moved")
    np.testing.assert_array_equal(w, weights(cut, ready, logs))
    np.testing.assert_array_equal(slow, weights(cut, ready + 172800, logs))
    pivot = np.median(cut)
    new = weights(cut, ready, np.where((ready > pivot)[:, None], alt, logs))
    np.testing.assert_array_equal(new[cut <= pivot], w[cut <= pivot])
    changed = int((w != new).any(1).sum())
    require(changed > 0, "inactive outcome perturbation")
    results = {}
    for metric, v in losses.items():
        means = {k: x.mean() for k, x in v.items()}
        if metric in reference:
            for k, val in means.items():
                if k in ("all", "market_fit", "simple") and k in reference[metric]["means"]:
                    np.testing.assert_allclose(
                        val, reference[metric]["means"][k], atol=1e-12, rtol=0
                    )
        results[metric] = dict(means=means)
        if metric in ("exact", "team", "total"):
            results[metric]["tests"] = paired(d, v, pairs)
        print(metric, means, flush=True)
    return dict(
        n=len(cut),
        mean_weights=w.mean(0).tolist(),
        early=int((cut <= pivot).sum()),
        changed=changed,
        max_error=largest,
        results=results,
    )


def football():
    d, _ = fixtures()
    book = soccer.prices()
    use = (d["season"] >= "2324") & np.isin(d["event"], list(book))
    data = {k: v[use] for k, v in d.items()}
    data["cut"] = data["day"] * 86400
    data["ready"] = data["cut"] + 172800
    labels = np.argmax(soccer.MASK[:3], axis=0)
    over = soccer.MASK[3].astype(int)

    def prepare(i):
        q = book[data["event"][i]]
        parts = [(labels, q[:3]), (over, np.array([1 - q[3], q[3]]))]
        p = soccer.simple(q)
        soft = reconcile_events(p, soccer.MASK, q, 0.01).mass
        y = data["goals"][i].sum(1)
        return p, parts, dict(simple=p, market_fit=soft), y, (y + 1) % 5

    ref = json.loads((HERE / "transfer.json").read_text())["results"]
    pairs = [(k, b) for k in ("adaptive", "locked") for b in ("simple", "market_fit")] + [
        ("adaptive", "locked"),
        ("delayed", "locked"),
    ]
    return evaluate(data, prepare, soccer_grade, pairs, ref)


def basketball():
    g, _, _ = load()
    d = {k: v[g["year"] == 2027] for k, v in g.items()}
    grid = configuration("nba")[0]
    book = records(d)
    labels = (grid.home > grid.away).astype(int)

    def prepare(i):
        quotes = book[d["event"][i]]
        (raw,) = [v[3] for v in quotes if v[0] == "winner"]
        parts = [(labels, np.array([1 - raw, raw]))]
        base = team(grid, d, i)
        simple, tilt = controls(base, quotes)
        full = revise(base, quotes, "all")[0].mass
        models = dict(all=full)
        for k, law in dict(
            locked_simple=simple, locked_tilt=tilt, locked_fit=revise(simple, quotes, "all")[0]
        ).items():
            models[k] = match_partitions(law.mass, parts)
        y = int((d["total"][i] + d["margin"][i]) / 2), int((d["total"][i] - d["margin"][i]) / 2)
        return full, parts, models, y, (100, 98)

    def score(p, y):
        return grade(JointScore(grid, p), y)[1]

    ref = json.loads((HERE / "control.json").read_text())["results"]
    pairs = [
        (k, "all")
        for k in ("locked", "locked_simple", "locked_tilt", "locked_fit", "adaptive", "delayed")
    ] + [("adaptive", "locked"), ("adaptive", "locked_simple")]
    return evaluate(d, prepare, score, pairs, ref)


if __name__ == "__main__":
    write(
        ROOT / "locked.json",
        dict(
            plan=checksum(HERE / "locked.md"),
            control=checksum(HERE / "control.json"),
            transfer=checksum(HERE / "transfer.json"),
            soccer=football(),
            nba=basketball(),
        ),
    )
