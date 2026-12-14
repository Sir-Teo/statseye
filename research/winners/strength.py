"""NBA team and player state updated only on label release."""

import json
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, load, require
from research.arena.metrics import binary, intervals
from research.frontier.counts import get
from research.walkforward.clock import blocks
from research.walkforward.longrun import predict, sample
from statseye.learn import GAME_KEYS
from statseye.nba_features import ABSENCE

from .archive import HERE, ROOT


def exposure(x, pg, minutes):
    availability = 1 - sum(w * get(x, k.lower()) for k, w in ABSENCE.items())
    chance = (0.15 + 0.85 * get(x, "fraction")) * availability
    weights = chance * np.clip(np.where(np.isfinite(minutes), minutes, get(x, "role_min")), 0, 44)
    home = get(x, "home") == 1
    club = pg * 2 + (~home).astype(int)
    totals = np.bincount(club, weights=weights)[club]
    require((weights >= 0).all(), "invalid availability")
    return np.divide(
        np.where(home, 5.0, -5.0) * weights, totals, out=np.zeros_like(weights), where=totals > 0
    )


def lineups(d, minutes):
    teams, team = np.unique(np.stack([d["home"], d["away"]]), return_inverse=True)
    people, person = np.unique(d["pids"], return_inverse=True)
    team = team.reshape(2, -1)
    person += len(teams)
    w = exposure(d["px"], d["pg"], minutes)
    require(np.all(np.diff(d["pg"]) >= 0), "player order")
    offset = np.searchsorted(d["pg"], np.arange(len(d["cut"]) + 1))
    lineup = []
    for i, (a, b) in enumerate(zip(offset[:-1], offset[1:], strict=True)):
        ix = np.r_[team[:, i], person[a:b]]
        require(len(ix) == len(np.unique(ix)), "duplicate participant")
        lineup.append((ix, np.r_[1.0, -1.0, w[a:b]]))
    return lineup, len(teams), len(teams) + len(people)


def filter_margin(cut, release, target, baseline, design, noise):
    lineup, nteams, n = design
    prior = np.where(np.arange(n) < nteams, 16.0, 4.0)
    scale = np.where(np.arange(n) < nteams, 60.0, 180.0) * 86400
    last = np.full(n, float(np.min(cut)))
    mean = np.zeros(n)
    var = prior.copy()
    out = np.full(len(cut), np.nan)

    def advance(i, t):
        ix, w = lineup[i]
        rho = np.exp((last[ix] - t) / scale[ix])
        mean[ix] *= rho
        var[ix] = prior[ix] + rho**2 * (var[ix] - prior[ix])
        last[ix] = t
        return ix, w

    for t, rows, added in blocks(cut, release):
        for i in added:
            ix, w = advance(i, release[i])
            cov = w * var[ix]
            gain = cov / (noise**2 + w @ cov)
            mean[ix] += gain * (target[i] - out[i])
            var[ix] -= gain * cov
        for i in rows:
            ix, w = advance(i, t)
            out[i] = baseline[i] + mean[ix] @ w
    require(np.isfinite(out).all(), "failed state fit")
    return out


def reference(file, key, report):
    path = Path(".data/dynamic") / (file + ".npz")
    pin = json.loads((HERE.parent / "dynamic" / (report + ".json")).read_text())[key]
    require(checksum(path) == pin, "different W2 forecasts")
    return dict(np.load(path))


def spread_release(d):
    raw = [load(Path(".data/arena"), k) for k in ("older", "nba")]
    require(np.array_equal(np.concatenate([r["event"] for r in raw]), d["event"]), "price join")
    released = np.concatenate([r["released"] for r in raw])
    return np.where(np.isfinite(d["spread"]), np.maximum(released, d["ready"]), np.inf)


def forecast(d):
    release = spread_release(d)
    design = lineups(d, reference("means", "means", "players")["combined"][:, 0])
    baseline = d["bonus"] - 1.5 * d["gx"][:, GAME_KEYS.index("back_to_back")]
    prev = reference("games", "forecast", "games")
    p = {k: prev[k][:, 0] for k in ("W1", "combined", "prices", "combined_prices")}
    p["result_filter"] = filter_margin(d["cut"], d["ready"], d["margin"], baseline, design, 13)
    p["spread_filter"] = filter_margin(d["cut"], release, d["spread"], baseline, design, 2.5)
    x = np.column_stack((d["gx"], d["bonus"], d["strength"][:, 1:]))
    aux, last = predict(x, d["spread"][:, None], d["cut"], release)
    require((last <= d["cut"]).all(), "premature close")
    p["spread_ridge"] = aux[:, 0]
    p["ensemble"] = (p["spread_filter"] + p["spread_ridge"] + p["combined_prices"]) / 3
    return p


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    d = sample()
    margins = forecast(d)
    np.savez(ROOT / "strength.npz", event=d["event"], **margins)
    mask = (d["year"] >= 2018) & np.isfinite(d["ready"])
    y = d["margin"][mask]
    scores = {}
    for k, m in margins.items():
        p = ndtr(m[mask] / 13)
        scores[k] = dict(binary(p, y > 0), mae=np.mean(np.abs(m[mask] - y)))
    loss = {k: (ndtr(m[mask] / 13) - (y > 0)) ** 2 for k, m in margins.items()}
    paired = intervals(d["year"][mask], d["cut"][mask], loss.pop("W1"), loss)
    previous = intervals(
        d["year"][mask],
        d["cut"][mask],
        loss["prices"],
        {k: loss[k] for k in ("spread_filter", "spread_ridge", "ensemble")},
    )
    yearly = {}
    for s in np.unique(d["year"][mask]):
        ix = mask & (d["year"] == s)
        yearly[str(s)] = {
            k: np.mean((ndtr(m[ix] / 13) - (d["margin"][ix] > 0)) ** 2) for k, m in margins.items()
        }
    m = mask & np.isfinite(d["spread"])
    diagnostic = dict(n=int(m.sum()), **binary(ndtr(d["spread"][m] / 13), d["margin"][m] > 0))
    result = dict(
        plan=checksum(HERE / "models.md"),
        file=checksum(ROOT / "strength.npz"),
        n=len(y),
        scores=scores,
        paired=paired,
        vs_prior_price_model=previous,
        yearly_brier=yearly,
        unavailable_same_game_spread=diagnostic,
    )
    (ROOT / "strength.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    for k, v in scores.items():
        print(k, round(v["brier"], 6), round(v["mae"], 3), flush=True)


if __name__ == "__main__":
    run()
