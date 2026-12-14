"""W299–300. Fit the same four-outcome question in three scoring systems."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint import data as joint
from research.joint.model import configuration
from research.lateprops.grade import paired
from research.teamplay.transfer import GRID, PIN, fixtures, forecast, poisson
from research.walkforward.clock import blocks, monday
from statseye.association import JointMixture, binary_joint

from .data import HERE, ROOT
from .pairs import pooled

PROTOCOL = "f71ab5a166a4f988336046e60bdd5022e6b834cdaded93347dbf2ce48ebea004"


def cells(pmf, home, won, mass):
    tail = pmf[::-1].cumsum()[::-1]
    line = 2 + np.abs(tail[2:] - 0.5).argmin()
    code = 2 * won.astype(int) + (home >= line)
    table = np.bincount(code.ravel(), weights=mass.ravel(), minlength=4)
    return line, table


def scores(league):
    factory = joint.nba if league == "nba" else joint.nfl
    path = joint.ROOT / (league + ".npz")
    record = json.loads((joint.HERE / "report.json").read_text())[league]
    require(checksum(path) == record["forecast"], "score source drift")
    d = factory()
    with np.load(path) as f:
        for k in ("event", "cut", "year", "ready", "mu", "p"):
            np.testing.assert_array_equal(f[k], d[k])
        scale = f["params"][:, 0]
    grid = configuration(league)[0]
    won = grid.home > grid.away

    def issue(i):
        f = grid.normal(d["p"][i], d["mu"][i], scale[i])
        return cells(f.pmf("home"), grid.home, won, f.mass)

    line, tab = zip(*(issue(i) for i in range(len(scale))), strict=True)
    out = {k: d[k] for k in ("event", "year", "ready", "cut")}
    use = (d["year"] >= (2020 if league == "nba" else 2021)) & (d["year"] < 2027)
    return dict(
        out,
        use=use,
        line=np.array(line),
        table=np.stack(tab),
        y=d["margin"] > 0,
        z=(d["total"] + d["margin"]) >= 2 * np.array(line),
    )


def soccer():
    d, _ = fixtures()
    rates = forecast(d)[:, :, 2]
    home, away = np.meshgrid(GRID, GRID, indexing="ij")
    won = home > away

    def issue(h, a):
        p = poisson(h)
        return cells(p, home, won, np.outer(p, poisson(a)))

    line, tab = zip(*(issue(h, a) for h, a in rates), strict=True)
    h, a = d["goals"].sum(2).T
    cut = d["day"] * 86400
    return dict(
        event=d["event"],
        year=d["season"],
        ready=cut + 172800,
        cut=cut,
        use=d["season"] >= "2324",
        line=np.array(line),
        table=np.stack(tab),
        y=h > a,
        z=h >= line,
    )


def blend(cut, ready, experts, target):
    require((ready > cut).all() and (experts > 0).all(), "bad release or zero support")
    result = np.empty((len(cut), 4))
    model = JointMixture(experts.shape[1])
    tables = experts.reshape(len(cut), experts.shape[1], 2, 2)
    for t, rows, past in blocks(monday(cut), ready):
        if len(past):
            require(ready[past].max() <= t, "future scores")
            model.update(tables[past], target[past] // 2, target[past] % 2)
        result[rows] = model.predict(tables[rows]).reshape(-1, 4)
    return result


def compare(d):
    table = d["table"]
    require(
        (table > 0).all() and len(set(d["event"])) == len(table),
        "bad support or duplicate fixtures",
    )
    p = table[:, 2:].sum(1)
    q = table[:, 1::2].sum(1)
    odds = np.log(table) @ np.array([1, -1, -1, 1])
    np.testing.assert_allclose(binary_joint(p, q, odds).reshape(-1, 4), table, atol=2e-13)
    candidates = {}
    for k, z in (
        ("constant", np.linspace(0, 5, 21)),
        ("scaled", np.linspace(0, 2, 21) * odds[:, None]),
    ):
        candidates[k] = binary_joint(p[:, None], q[:, None], z).reshape(-1, 21, 4)
    cut, y, z = d["cut"], d["y"], d["z"]
    test = d["use"]
    pivot = np.median(monday(cut[test]))
    early = monday(cut) <= pivot
    results = {}
    label = 2 * y.astype(int) + z
    for delay in (0, 48):
        ready = d["ready"] + 3600 * delay

        def fit(actual, ready=ready):
            return dict(
                pooled=pooled(cut, ready, p, q, actual, z).reshape(-1, 4),
                **{
                    k: blend(cut, ready, v, 2 * actual.astype(int) + z)
                    for k, v in candidates.items()
                },
            )

        fitted = fit(y)
        altered = fit(np.where(ready > pivot, ~y, y))
        for k, v in fitted.items():
            np.testing.assert_array_equal(v[early], altered[k][early])
            require(np.any(v != altered[k]), "ineffective audit")
        predictions = dict(fitted, grid=table, independent=candidates["constant"][:, 0])
        loss = {}
        for k, v in predictions.items():
            np.testing.assert_allclose(v[:, 2:].sum(1), p, atol=1e-12)
            np.testing.assert_allclose(v[:, 1::2].sum(1), q, atol=1e-12)
            loss[k] = -np.log(v[np.arange(len(v)), label])[test]
        refs = ("independent", "pooled", "constant")
        models = ("grid", "scaled")
        tests = paired(
            dict(event=d["event"][test], cut=cut[test]),
            loss,
            [(k, b) for k in models for b in refs]
            + [("constant", "independent"), ("pooled", "independent"), ("scaled", "grid")],
        )
        passed = {
            k: all(
                tests[k + "_vs_" + b][g]["interval"][1] < 0 for g in ("game", "week") for b in refs
            )
            for k in models
        }
        years = d["year"][test]
        means = {k: v.mean() for k, v in loss.items()}
        results[str(delay)] = dict(
            means=means,
            tests=tests,
            passed=passed,
            seasons={
                str(t): dict(
                    games=int((years == t).sum()),
                    means={k: v[years == t].mean() for k, v in loss.items()},
                )
                for t in np.unique(years)
            },
        )
        print(delay, means, passed, flush=True)
    return dict(
        games=int(test.sum()),
        audit=int(early.sum()),
        mean_line=d["line"][test].mean(),
        results=results,
    )


def run():
    require(checksum(HERE / "sports.md") == PROTOCOL, "design drift")
    results = {}
    for k in ("nfl", "nba", "soccer"):
        print(k, flush=True)
        results[k] = compare(soccer() if k == "soccer" else scores(k))
    write(
        ROOT / "sports.json",
        dict(
            protocol=PROTOCOL,
            joint=checksum(joint.HERE / "report.json"),
            soccer=checksum(PIN),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
