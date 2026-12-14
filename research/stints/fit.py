"""Starter forecasts and weekly conditional adjustments over the W11 anchor."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.followup import portable
from research.arena.players import boost
from research.redistribution.fit import rolling
from research.redistribution.score import load

from .source import HERE, ROOT, save

PRE = ("calibration", "starts", "rotation", "slots", "delayed")


def panel():
    d, mu = load()
    pin = json.loads((HERE / "history.json").read_text())
    require(
        checksum(ROOT / "features.npz") == pin["file"]
        and checksum(HERE / "design.md") == pin["design"]
        and checksum(HERE / "plan.md") == pin["plan"],
        "changed history",
    )
    d.update(dict(np.load(ROOT / "features.npz")))
    d["club"] = np.unique(
        np.char.add(np.char.add(d["event"], "/"), d["team"]), return_inverse=True
    )[1]
    return d, mu["pairs"], mu["W4"]


def slots(club, play, conditional):
    """Exact starting marginals under a five-slot, independent Bernoulli prior."""
    require(
        np.all((play >= 0) & (play <= 1) & (conditional >= 0) & (conditional <= 1)),
        "invalid chance",
    )
    _, group, n = np.unique(club, return_inverse=True, return_counts=True)
    raw = play * conditional
    order = np.argsort(group, kind="stable")
    pos = np.empty(len(group), int)
    pos[order] = np.arange(len(group)) - np.repeat(n.cumsum() - n, n)
    prior = np.zeros((len(n), int(n.max()) + 5))
    prior[group, pos] = np.clip(raw, 1e-8, 1 - 1e-8)
    prior[:, -5:] = 0.02
    others = prior[group]
    others[np.arange(len(group)), pos] = 0.0
    count = np.zeros((len(group), 6))
    count[:, 0] = 1
    for p in others.T:
        count[:, 1:] = count[:, 1:] * (1 - p[:, None]) + count[:, :-1] * p[:, None]
        count[:, 0] *= 1 - p

    def adjust(p):
        return p * count[:, 4] / (p * count[:, 4] + (1 - p) * count[:, 5])

    return adjust(raw), adjust(conditional)


def basic(base, play, club):
    m = base[:, 0]

    def others(v):
        return np.bincount(club, weights=v)[club] - v

    return np.column_stack(
        (
            base,
            play,
            play * m,
            m**2,
            np.maximum(0, m - 25),
            np.maximum(0, 12 - m),
            others(play),
            others(play * m),
            others((m >= 25) * play),
            others(play * (1 - play) * m**2),
        )
    )


def interactions(p, base, play):
    m = base[:, 0]
    return np.column_stack(
        (
            p,
            p * m,
            p * (1 - play),
            p * play,
            p * np.maximum(0, m - 25),
            p[:, None] * base[:, [1, 2, 3, 6, 7]],
        )
    )


def versions(core, base, play, role, stint, p, actual=None):
    single = np.column_stack((core, role, interactions(role[:, 0], base, play)))
    rotation = np.column_stack((single, stint))
    main = np.column_stack((rotation, interactions(p, base, play), p * (1 - p)))
    out = dict(calibration=core, starts=single, rotation=rotation, slots=main)
    if actual is not None:
        out["hindsight"] = np.column_stack((main, interactions(actual.astype(float), base, play)))
    return out


def predictions(d, base, core, prefix, *, export=False):
    role, stint = d[prefix + "role"], d[prefix + "stint"]
    z = np.column_stack((core, role, stint))
    p = np.zeros(len(z))
    log = {}
    for year in (2024, 2025, 2026, 2027):
        tr = (d["year"] < year) & (d["y"][:, 0] > 0)
        te = d["year"] == year
        require(d["ready"][tr].max() < d["cut"][te].min(), "starter training overlap")
        model = boost(True).fit(z[tr], d["starter"][tr])
        p[te] = model.predict_proba(z[te])[:, 1]
        log[year] = dict(
            n=int(tr.sum()), latest=int(d["ready"][tr].max()), first=int(d["cut"][te].min())
        )
        if export and year == 2027 and not prefix:
            save("starter", portable(model))
    marginal, conditional = slots(d["club"], d["play"], p)
    return dict(
        rate=role[:, 0] * d["play"],
        independent=p * d["play"],
        slots=marginal,
        conditional=conditional,
        raw_conditional=p,
    ), log


def run():
    d, base, _ = panel()
    core = basic(base, d["play"], d["club"])
    prob, log = predictions(d, base, core, "", export=True)
    delayed, _ = predictions(d, base, core, "delay_")
    arrays = dict(**prob, delayed=delayed["slots"])
    np.savez(ROOT / "start.npz", **arrays)
    use = d["year"] >= 2024
    args = [core[use], base[use], d["play"][use]]
    regular = versions(
        *args, d["role"][use], d["stint"][use], prob["conditional"][use], d["starter"][use]
    )
    regular["delayed"] = versions(
        *args, d["delay_role"][use], d["delay_stint"][use], delayed["conditional"][use]
    )["slots"]
    means = dict(W11=base)
    for key, x in regular.items():
        pred, windows = rolling(d["cut"][use], d["ready"][use], x, base[use], d["y"][use])
        means[key] = base.copy()
        means[key][use] = pred
        print(key, x.shape, flush=True)
    np.savez(ROOT / "means.npz", **means)
    save(
        "fit",
        dict(
            history=checksum(ROOT / "features.npz"),
            starter=checksum(ROOT / "starter.json"),
            start=checksum(ROOT / "start.npz"),
            fits=log,
            means=checksum(ROOT / "means.npz"),
            windows=windows,
        ),
    )


if __name__ == "__main__":
    run()
