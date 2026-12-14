"""Frozen, CPU-only sports models and paired market corrections for the E1 trial."""

import json
from collections import defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, load, require
from research.arena.games import no_report
from research.arena.metrics import fold_indices
from research.frontier.robustness import train_model
from statseye.core import canonical, digest, instant
from statseye.learn import GAME_KEYS, GAMES, _fit, scores

HERE = Path(__file__).parent
ROOT = Path(".data/race")
BUNDLE = ROOT / "frozen"
LIVE = Path(".data/live/observations.sqlite")
WARM = "2026-12-13T05:00:00Z"
PROTOCOL = "e6bde9917f72e1aac49f4d02c7d9fa1fd552b1ae28d7c3ce694fbdd4f3804bac"
KINDS = {"independent": "sports", "fallback": "results"}


class Strength:
    """Online equivalent of D1 team history, with all prices removed."""

    def __init__(self):
        self.average = 220.0
        self.year = None
        self.teams = defaultdict(lambda: np.zeros(2))
        self.recent = defaultdict(lambda: deque(maxlen=15))

    def season(self, year):
        if year != self.year:
            self.year = year
            self.recent.clear()
            for v in self.teams.values():
                v *= 0.5

    def add(self, home, away, margin, total, bonus):
        h, a = self.teams[home], self.teams[away]
        x = (total - self.average + margin - bonus) * 0.5
        y = (total - self.average - margin + bonus) * 0.5
        self.recent[home].append([x, y])
        self.recent[away].append([y, x])
        dh, da = x - h[0] - a[1], y - a[0] - h[1]
        h += 0.05 * np.array([dh, da])
        a += 0.05 * np.array([da, dh])
        h *= 0.995
        a *= 0.995
        self.average += (total - self.average) / 150

    def features(self, home, away):
        def recent(team):
            games = self.recent[team]
            return np.sum(games, axis=0) / (len(games) + 3) if games else np.zeros(2)

        rh, ra = recent(home), recent(away)
        h, a = self.teams[home], self.teams[away]
        return [
            self.average,
            rh.sum() + ra.sum(),
            rh[0] + ra[1] - rh[1] - ra[0],
            h[0] + a[1] + a[0] + h[1],
            h[0] + a[1] - a[0] - h[1],
        ]


def training():
    frontier = Path(".data/frontier")
    ref = json.loads((HERE.parent / "frontier/results.json").read_text())
    require(checksum(HERE / "plan.md") == PROTOCOL, "E1 protocol drift")
    require(
        checksum(Path(".data/arena/nba.npz")) == ref["inputs"]["nba"], "changed training matrix"
    )
    for name in ("kalshi.npz", "team-nba.npz", "game-archive.json"):
        require(checksum(frontier / name) == ref["evidence"][name], "changed " + name)
    d = load(Path(".data/arena"), "nba")
    with np.load(frontier / "team-nba.npz") as data:
        require(np.array_equal(d["event"], data["event"]), "event mismatch")
        d["totals"] = data["totals"]
        d["team"] = data["features"][:, :5]
    return d


def history(d):
    order = np.argsort(d["ready"], kind="stable")
    state = Strength()
    recorded = []
    n = 0
    for i, cut in enumerate(d["cut"]):
        while n < len(order) and d["ready"][order[n]] <= cut:
            j = order[n]
            record = [d[k][j].item() for k in ("home", "away", "margin", "totals", "bonus")]
            recorded.append([int(d["year"][j]), *record])
            state.add(*record)
            n += 1
        state.season(d["year"][i])
        require(
            np.allclose(
                state.features(d["home"][i], d["away"][i]), d["team"][i], atol=1e-9, rtol=0
            ),
            "live scoring feature drift",
        )
    require(n == np.isfinite(d["margin"]).sum(), "unprocessed scores")
    return recorded


def team_fit(d, kind):
    keys = GAMES[KINDS[kind]]
    cols = [GAME_KEYS.index(k) for k in keys]
    sports = d["gx"][:, cols]
    z = np.column_stack((sports, d["team"][:, 1:]))
    names = (*keys, "rolling_total", "rolling_margin", "dynamic_total", "dynamic_margin")
    y = np.column_stack((d["margin"], d["totals"] - d["team"][:, 0]))
    residuals = []
    for year in (2025, 2026, 2027):
        a, b = fold_indices(d, year)
        line = _fit(z[a], y[a], names, 50)
        preds = np.column_stack([scores(m, z[b], names) for m in line])
        if year < 2027:
            residuals.append(y[b] - preds)
    residual = np.vstack(residuals)
    result = dict(
        margin=line[0],
        total=line[1],
        margin_errors=np.sort(residual[:, 0]).tolist(),
        total_errors=np.sort(residual[:, 1]).tolist(),
    )
    winner = _fit(sports[a], d["margin"][a] > 0, keys, 10, binary=True)[0]
    result["winner"] = winner
    return result, dict(
        home=expit(scores(winner, sports[b], keys)),
        margin=preds[:, 0],
        total=preds[:, 1] + d["team"][b, 0],
        event=d["event"][b],
    )


def over(mu, line, residual):
    # Remove mass on exact pushes from both numerator and denominator.
    values = np.asarray(residual) + mu
    above = (values > line + 1e-9).sum()
    below = (values < line - 1e-9).sum()
    return float((above + 0.5) / (above + below + 1))


def moments(q, p, y):
    x = np.column_stack((np.ones(len(y)), q - 0.5, p - q))
    return x.T @ x, x.T @ (y - q)


def correction(gram, rhs, size=3):
    return np.linalg.solve(gram[:size, :size] + 25 * np.eye(size), rhs[:size]).tolist()


def apply(coef, q, p):
    return float(np.clip(q + np.dot(coef, [1.0, q - 0.5, p - q][: len(coef)]), 0.01, 0.99))


def build():
    d = training()
    source = Path(".data/frontier")
    a, _ = fold_indices(d, 2027)
    keep = a[d["pg"]] & (d["py"][:, 0] > 0)
    blind = train_model(no_report(d["px"][keep]), d["py"][keep, 1:])
    require(
        np.max(d["ready"][np.isfinite(d["margin"])]) <= instant(WARM).timestamp(), "future history"
    )
    spec = dict(
        plan=PROTOCOL,
        through=WARM,
        year=2027,
        history=history(d),
        teams={k: team_fit(d, k)[0] for k in KINDS},
    )
    with np.load(source / "kalshi.npz") as p:
        require(np.max(p["cut"]) + 45000 <= instant(WARM).timestamp(), "unreleased training labels")
        for key in ("market", "midpoint"):
            gram, rhs = moments(p[key], p["opportunity"], p["y"])
            spec[key] = dict(
                gram=gram.tolist(),
                rhs=rhs.tolist(),
                n=len(p["y"]),
                coefficients=correction(gram, rhs),
                calibration=correction(gram, rhs, 2),
            )
    frozen = json.loads((HERE.parent / "frontier/results.json").read_text())
    opp = source / "opportunity-2027.npz"
    require(
        checksum(opp) == frozen["scores"]["robustness"]["costs"]["2027"]["sha256"],
        "opportunity drift",
    )
    ROOT.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=ROOT) as tmp:
        folder = Path(tmp) / "model"
        folder.mkdir()
        np.savez(folder / "blind.npz", **blind)
        for path in (
            opp,
            Path(".data/models/nba-2027.json"),
            Path(".data/arena/minutes-2027.json"),
        ):
            (folder / path.name).write_bytes(path.read_bytes())
        (folder / "settings.json").write_text(canonical(spec))
        files = {p.name: checksum(p) for p in folder.iterdir()}
        manifest = canonical(dict(files=files, model=digest(canonical(files))))
        (folder / "manifest.json").write_text(manifest)
        if BUNDLE.exists():
            require((BUNDLE / "manifest.json").read_text() == manifest, "different bundle exists")
        else:
            folder.rename(BUNDLE)
    print(verify_bundle())


def verify_bundle():
    meta = json.loads((BUNDLE / "manifest.json").read_text())
    require(checksum(HERE / "plan.md") == PROTOCOL, "protocol mismatch")
    require(meta["model"] == digest(canonical(meta["files"])), "invalid model")
    for name, sha in meta["files"].items():
        require(checksum(BUNDLE / name) == sha, "changed " + name)
    return meta["model"]


if __name__ == "__main__":
    build()
