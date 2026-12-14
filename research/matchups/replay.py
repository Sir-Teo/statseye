"""Weekly distribution adjustments for volume and style against different opponents."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments, weekly
from research.dispersion.forecasts import cumulative
from research.frontier.counts import STATS5
from research.redistribution.score import comparison

from .state import END, EXTRA, HERE, ROOT, W17, save


def features(d, j, variant):
    ratings = d["ratings"]
    style = d["rotated"] if variant == "placebo" else d["style"]
    hist = d["main" if variant == "placebo" else variant][:, :, j]
    similar = d["placebo"][:, j] if variant == "placebo" else hist[:, 2]
    # Forecast size interacts with pace and both sides of the lineup ratings.
    centered = np.sqrt(1 + d["centers"][:, j]) - np.sqrt(1 + [11, 4, 2.5, 1.3, 17.5][j])
    # Modulate defense by scoring, rebounding, playmaking and shooting tendencies.
    defense = ratings[:, [5, 6, 7, 8]]
    profile = (style[:, :, None] * defense[:, None, :]).reshape(len(style), -1)
    return np.column_stack(
        (
            np.ones(len(hist)),
            centered[:, None] * ratings,
            profile,
            hist[:, 0],
            hist[:, 1],
            similar - hist[:, 1],
            hist[:, 3],
        )
    )


def estimate(d, f, j, variant="main"):
    y = d["altered"] if variant == "stress" else d["y"]
    release = np.where(y[:, 0] > 0, d["ready"] + (EXTRA if variant == "delayed" else 0), np.inf)
    x = features(d, j, variant)
    require(x.shape[1] == 34, "unexpected input size")
    ix = np.arange(x.shape[1])
    groups = (
        dict(
            level=ix[:1],
            volume=ix[:10],
            interactions=ix[:26],
            teams=np.r_[0, 26:30],
            similar=np.r_[0, 26:32],
            meetings=np.r_[0, 32:34],
            full=ix,
        )
        if variant == "main"
        else {variant: ix}
    )
    g, h = moments(f, y[:, j + 1])
    return weekly(d["cut"], release, x, g, h, {k: (ids, (0,)) for k, ids in groups.items()})[0]


def evaluate(d, scores):
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    main = use & (d["year"] <= 2026)
    reports = {}
    for k, m in dict(
        primary=main,
        prior=use & (d["year"] == 2025),
        later=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
        news=main & d["changed"],
    ).items():
        require(all(np.isfinite(v[m]).all() for v in scores.values()), "missing forecasts")
        reports[k] = dict(
            n=int(m.sum()),
            games=len(set(d["event"][m])),
            scores={key: v[m].mean(0).tolist() for key, v in scores.items()},
            **{key: comparison(d, scores, m, key, True) for key in ("W17", "full")},
        )
        print(k, {key: round(100 * v["delta"], 5) for key, v in reports[k]["W17"]["pairs"].items()})

    def row(k):
        return reports[k]["W17"]["pairs"]["full"]

    passed = (
        row("primary")["delta"] <= -0.001
        and row("primary")["simultaneous"][1] < 0
        and max(row("prior")["delta"], row("later")["delta"]) < 0
        and row("partial")["delta"] <= 0.001
    )
    return reports, passed


def run():
    pin = json.loads((HERE / "state.json").read_text())
    require(
        pin["file"] == checksum(ROOT / "state.npz")
        and pin["plan"] == checksum(HERE / "plan.md")
        and pin["W17"] == checksum(W17 / "players.json"),
        "state drift",
    )
    d = dict(np.load(ROOT / "state.npz"))
    scores = dict(W17=d["scores"])
    prior = d["cut"] <= END
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    priced = d["year"] >= 2026
    changes = {}
    hashes = {}
    for j, stat in enumerate(STATS5):
        path = ROOT / (stat + "-base.npy")
        require(checksum(path) == pin["bases"][stat], "baseline drift")
        f = cumulative(np.load(path))
        params = estimate(d, f, j)
        for variant in ("delayed", "placebo", "stress"):
            params.update(estimate(d, f, j, variant))
        stress = params.pop("stress")
        require(
            np.allclose(stress[prior], params["full"][prior], rtol=0, atol=1e-10), "future feedback"
        )
        changes[stat] = int(np.any(abs(stress - params["full"]) > 1e-10, axis=1).sum())
        require(changes[stat] > 0, "ineffective stress")
        for k, v in params.items():
            if k not in scores:
                scores[k] = np.full_like(scores["W17"], np.nan)
            for start in range(0, len(f), 8192):
                b = np.arange(start, min(start + 8192, len(f)))
                m = b[use[b]]
                if len(m):
                    scores[k][m, j] = rps(apply(f[m], v[m]), d["y"][m, j + 1])
            if k == "full":
                path = ROOT / (stat + ".npz")
                np.savez(path, full=apply(f[priced], v[priced]))
                hashes[stat] = checksum(path)
        print(stat, changes[stat], flush=True)
        del f
    reports, gate = evaluate(d, scores)
    save(
        "replay",
        dict(
            plan=pin["plan"],
            state=checksum(HERE / "state.json"),
            W17=pin["W17"],
            mass=hashes,
            changes=changes,
            reports=reports,
            gate=gate,
        ),
    )


if __name__ == "__main__":
    run()
