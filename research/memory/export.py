"""W217. Export NumPy-only parameters and decayed history for the T−15 adjustment."""

import json

import numpy as np
from scipy.special import expit

from research.allocation.minutes import reconcile, total
from research.allocation.transfer import protect
from research.arena.data import checksum, require
from research.arena.players import rps
from research.combinations.source import write
from research.frontier.counts import STATS5, context, fit_threshold
from research.redistribution.export import distributions, fit, project
from research.redistribution.score import combine
from research.walkforward.clock import blocks, monday
from statseye.core import instant
from statseye.memory import DecayBank, History

from .data import DAY, HERE, ROOT, assemble, boxes, features, increments, load, team_key
from .fit import SPECS
from .personal import innovations, saved, shrink

FREEZE = int(instant("2026-12-14T00:00:00Z").timestamp())
PATH = ROOT / "personal_model.npz"
INPUTS = ("pid", "team", "base", "30", "15", "status15")


def rates(a, name, keys, at):
    """Look up a frozen history. New players and player-team pairs have zero exposure."""
    labels = a[name + "_keys"]
    pos = np.searchsorted(labels, keys)
    safe = np.minimum(pos, len(labels) - 1)
    valid = labels[safe] == keys
    age = at - float(a["at"])
    require(np.isfinite(age) and age >= 0, "history snapshot is in the future")
    decay = np.exp2(-age / a[name + "_half_lives"])
    factor = valid[:, None, None] * decay[None, :, None]
    return History(a[name + "_sum"][safe] * factor, a[name + "_weight"][safe] * factor)


def predict(a, d, base, at):
    """Score a single cutoff with complete team candidate lists and T−15 inputs."""
    n = len(d["pid"])
    require(
        n > 0
        and base.shape == (n, 9)
        and d["base"].shape == (n, 9)
        and d["status15"].shape == (n, 5)
        and all(d[k].shape == (n,) for k in ("pid", "team", "15", "30"))
        and len(set(d["pid"])) == n
        and all(d[k].dtype.kind == "U" and (d[k] != "").all() for k in ("pid", "team")),
        "invalid or repeated roster",
    )
    require(
        all(np.isfinite(d[k]).all() for k in ("15", "30", "status15", "base"))
        and np.isfinite(base).all()
        and (base >= 0).all()
        and (base[:, 0] <= 48).all()
        and all(((d[k] >= 0) & (d[k] <= 1)).all() for k in ("15", "30")),
        "invalid pregame inputs",
    )
    c = np.unique(d["team"], return_inverse=True)[1]
    p = d["15"]
    fields = assemble(
        dict(d, club=c), base, rates(a, "err", team_key(d), at), rates(a, "box", d["pid"], at)
    )
    person = shrink(base, rates(a, "rate", d["pid"], at))
    z = np.column_stack([*(fields[k] for k in SPECS["full"]), person])
    v = project(a, base, z)
    flex = protect(d["base"][:, 0]) * expit((25 - d["base"][:, 0]) / 4)
    v[:, 0] = reconcile(c, p, v[:, 0], flex, total(c, p * base[:, 0]))
    require(np.isfinite(v).all(), "nonfinite projection")
    return v


class State:
    """Build one snapshot per cutoff from released historical increments only."""

    def __init__(self, d, base, v):
        x, counts, exposure = increments(d, base, v)
        y = d["y"]
        e = np.column_stack([y[:, 0] > 0, np.repeat(y[:, :1], 7, axis=1)])
        self.observed = d["cut"] + 1800
        self.ready = d["ready"]
        self.sources = {}
        self.used = np.zeros(len(y), bool)
        self.last = -np.inf
        for key, ids, times, num, weight in (
            ("err", team_key(d), [8, 60], x, np.ones_like(x)),
            ("box", d["pid"], [8, 60, 365], counts, exposure),
            ("rate", d["pid"], [8, 60, 365], y[:, :8], e),
        ):
            labels, code = np.unique(ids, return_inverse=True)
            half = np.array(times) * DAY
            bank = DecayBank(len(labels), num.shape[1], half)
            self.sources[key] = (labels, code, half, bank, num, weight)

    def snapshot(self, at, past):
        past = np.asarray(past)
        require(
            np.isfinite(at)
            and at >= self.last
            and past.ndim == 1
            and np.issubdtype(past.dtype, np.integer)
            and (past >= 0).all()
            and (past < len(self.used)).all()
            and (self.ready[past] <= at).all()
            and not self.used[past].any()
            and len(np.unique(past)) == len(past),
            "duplicate or unreleased results",
        )
        self.last = at
        self.used[past] = True
        out = dict(at=np.array(at))
        for key, (labels, code, half, bank, num, weight) in self.sources.items():
            if len(past):
                bank.release(
                    code[past],
                    num[past],
                    exposure=weight[past],
                    observed_at=self.observed[past],
                    at=at,
                )
            # Exclude names that appear only after this forecast.
            idx = np.unique(code[self.used])
            require(len(idx) > 0, "no released history")
            h = bank.snapshot(idx, at=at)
            out[key + "_keys"] = labels[idx]
            out[key + "_half_lives"] = half
            out[key + "_sum"] = h.numerator
            out[key + "_weight"] = h.exposure
        return out


def calibration(d, w4, expected):
    a, idx, means = combine(d, dict(W4=w4, personal=expected))
    g = a["pg"]
    year = a["year"][g]
    first = a["cut"][g[year == 2027]].min()
    train = (year >= 2018) & (year < 2027) & (a["ready"][g] < first) & (a["py"][:, 0] > 0)
    out = {}
    for j, k in enumerate(STATS5, 1):
        fit_k = fit_threshold(
            means["personal"][train, j], a["py"][train, j], context(a["px"][train], k)
        )
        out.update({k + "_" + name: v for name, v in fit_k.items()})
    return out, a["px"][idx]


def read():
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(PATH) == pin["artifact"] and checksum(HERE / "personal.json") == pin["personal"],
        "changed frozen model",
    )
    with np.load(PATH, allow_pickle=False) as f:
        return dict(f)


def run():
    d, w4, previous = load()
    base = previous["W166"]
    expected = saved(d)["personal"]
    v, _ = boxes(d)
    fields = features(d, base, v)
    z = np.column_stack([*(fields[k] for k in SPECS["full"]), innovations(d, base, d["pid"], 0)])
    del fields
    cut = d["cut"] + 900
    test = d["year"] == 2027
    state = State(d, base, v)

    def coefficients(t):
        mask = (d["ready"] <= monday(t)) & (d["y"][:, 0] > 0)
        beta, bias = fit(z, d["y"], base, mask)
        return dict(beta=beta, bias=bias)

    means = np.empty_like(base)
    last = None
    steps = 0
    for t, ix, _ in blocks(cut[test], d["ready"][test]):
        if last != monday(t):
            last = monday(t)
            model = coefficients(t)
        past = np.flatnonzero((d["ready"] <= t) & ~state.used)
        snap = state.snapshot(t, past)
        rows = np.flatnonzero(test)[ix]
        row = {k: d[k][rows] for k in INPUTS}
        means[rows] = predict(dict(snap, **model), row, base[rows], t)
        steps += 1
    drift = abs(means[test] - expected[test]).max()
    require(drift < 1e-8, "frozen projection drift")
    calibration_model, px = calibration(d, w4, expected)
    played = test & (d["y"][:, 0] > 0)
    pmf = distributions(calibration_model, px[played], means[played])
    reference = distributions(calibration_model, px[played], expected[played])
    error = max(
        float(np.max(abs(rps(pmf[k], d["y"][played, j]) - rps(reference[k], d["y"][played, j]))))
        for j, k in enumerate(STATS5, 1)
    )
    require(error < 1e-8, "distribution score drift")
    check = np.array([rps(pmf[k], d["y"][played, j]).mean() for j, k in enumerate(STATS5, 1)])
    prior = json.loads((HERE / "personal.json").read_text())["results"]["2027"]["models"][
        "personal"
    ]
    np.testing.assert_allclose(check, prior["rps"], atol=1e-10, rtol=0)
    final = state.snapshot(FREEZE, np.flatnonzero(~state.used))
    frozen = dict(final, **coefficients(FREEZE), **calibration_model)
    np.savez_compressed(PATH, **frozen)
    with np.load(PATH, allow_pickle=False) as f:
        restored = dict(f)
    for k in frozen:
        np.testing.assert_array_equal(frozen[k], restored[k])
    # Exercise a cold identity and a later decision without reading any future game.
    row["pid"] = row["pid"].astype("U20")
    row["pid"][0] = "unseen"
    new = FREEZE + 1800
    np.testing.assert_array_equal(
        predict(restored, row, base[rows], new), predict(frozen, row, base[rows], new)
    )
    require(not rates(restored, "rate", row["pid"][:1], new).exposure.any(), "unknown identity")
    report = dict(
        artifact=checksum(PATH),
        personal=checksum(HERE / "personal.json"),
        plan=checksum(HERE / "export.md"),
        size=PATH.stat().st_size,
        through=FREEZE,
        latest=int(d["ready"].max()),
        cutoffs=steps,
        rows=int(test.sum()),
        scores=int(played.sum() * 5),
        max_error=drift,
        max_score_error=error,
    )
    write(ROOT / "export.json", report)
    print(report, flush=True)


if __name__ == "__main__":
    run()
