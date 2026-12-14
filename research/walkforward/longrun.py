"""Ten-season NBA game and player replay. No current prices enter the predictors."""

import json
from pathlib import Path

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, load, require
from research.arena.metrics import intervals

from .clock import HERE, ROOT, Ridge, blocks


def sample():
    data = []
    manifest = json.loads(Path("research/frontier/results.json").read_text())
    for key in ("older", "nba"):
        d = load(Path(".data/arena"), key)
        file = Path(".data/frontier") / f"team-{key}.npz"
        require(checksum(file) == manifest["evidence"][file.name], "team file drift")
        with np.load(file) as team:
            require(np.array_equal(d["event"], team["event"]), "misaligned games")
            d["total"] = team["totals"]
            d["strength"] = team["features"][:, :5]
            d["close_total"] = team["lines"]
        data.append(d)
    data[1]["pg"] += len(data[0]["cut"])
    combined = {
        k: np.concatenate([s[k] for s in data])
        for k in (
            "event",
            "year",
            "cut",
            "ready",
            "margin",
            "total",
            "gx",
            "px",
            "py",
            "pg",
            "home",
            "away",
            "pids",
            "close",
            "bonus",
            "strength",
            "close_total",
            "spread",
        )
    }
    require(
        len(set(combined["event"])) == len(combined["event"])
        and np.all(np.diff(combined["cut"]) >= 0),
        "event order",
    )
    return combined


def lagged(ids, cut, ready, errors):
    # One row per entity for players, and two signed team states for games.
    n, m = errors.shape
    state = {}
    x = np.zeros((n, ids.shape[1] * 2 * m))
    for t, ix, released in blocks(cut, ready):
        for i in released:
            for side, key in enumerate(ids[i]):
                prev = state.get(key)
                old = prev[1] if prev and t - prev[0] <= 90 * 86400 else np.zeros(2 * m)
                e = errors[i].copy()
                if side:
                    e[0] *= -1
                state[key] = (cut[i], np.concatenate((e, 0.75 * old[m:] + 0.25 * e)))
        for i in ix:
            for j, key in enumerate(ids[i]):
                prev = state.get(key)
                if prev and t - prev[0] <= 90 * 86400:
                    x[i, j * 2 * m : (j + 1) * 2 * m] = prev[1]
    return x


def predict(x, y, cut, ready, weekly=False):
    out = np.full(y.shape, np.nan)
    model = Ridge(x.shape[1], y.shape[1])
    last = np.full(len(y), -1.0)
    latest = -1
    for _t, ix, train in blocks(cut, ready, weekly):
        if len(train):
            model.add(x[train], y[train])
            latest = ready[train[-1]]
        if model.n >= 100:
            out[ix] = model.predict(x[ix])
            last[ix] = latest
    return out, last


def run_case(d, player=False, strong=False):
    # Produce forecasts even for DNPs. The minutes flag only becomes known at release.
    if player:
        events = d["pg"]
        ids = d["pids"][:, None]
        x = d["px"]
        y = d["py"]
        played = y[:, 0] > 0
        names = ["minutes", "points", "rebounds", "assists", "threes", "pra"]
    else:
        events = np.arange(len(d["cut"]))
        ids = np.column_stack((d["home"], d["away"]))
        x = np.column_stack((d["gx"][:, :-1], d["bonus"]))
        y = np.column_stack((d["margin"], d["total"]))
        played = np.ones(len(y), bool)
        names = ["margin", "total"]
    offset = np.zeros_like(y)
    if strong:
        x = np.column_stack((x, d["strength"][:, 1:]))
        offset[:, 1] = d["strength"][:, 0]
    cut = d["cut"][events]
    year = d["year"][events]
    ready = np.where(played, d["ready"][events], np.inf)
    preds = {}
    logs = {}
    for k in ("weekly", "online"):
        preds[k], logs[k] = predict(x, y - offset, cut, ready, k == "weekly")
        preds[k] += offset
    valid = np.isfinite(preds["online"]).all(axis=1)
    innovations = np.where(valid[:, None], y - preds["online"], 0.0)
    lag = lagged(ids, cut, np.where(valid, ready, np.inf), innovations)
    preds["autoregressive"], logs["autoregressive"] = predict(
        np.column_stack((x, lag)), y - offset, cut, ready
    )
    preds["autoregressive"] += offset
    require(all((times <= cut).all() for times in logs.values()), "future training")
    use = (year >= 2018) & np.isfinite(ready)
    require(all(np.isfinite(p[use]).all() for p in preds.values()), "incomplete forecast")
    group = "player" if player else "strong" if strong else "game"
    dest = ROOT / (group + ".npz")
    np.savez(dest, cut=cut, events=events, **preds, **{"last_" + k: v for k, v in logs.items()})
    losses = {
        name: {k: abs(p[:, j] - y[:, j]) for k, p in preds.items()} for j, name in enumerate(names)
    }
    if not player:
        # Fixed margin-to-win link, same for all challengers.
        losses["win"] = {k: (ndtr(p[:, 0] / 13) - (y[:, 0] > 0)) ** 2 for k, p in preds.items()}

    def summarize(b):
        return dict(
            n=int(b.sum()),
            scores={
                name: {k: float(v[b].mean()) for k, v in rows.items()}
                for name, rows in losses.items()
            },
        )

    results = dict(
        all=summarize(use),
        season={str(int(s)): summarize(use & (year == s)) for s in np.unique(year[use])},
        forecast_hash=checksum(dest),
        releases=int(len(np.unique(logs["online"][use]))),
        weekly_releases=int(len(np.unique(logs["weekly"][use]))),
        groups=len(np.unique(cut[use])),
    )
    results["comparisons"] = {
        name: intervals(
            year[use],
            cut[use],
            v["weekly"][use],
            {k: value[use] for k, value in v.items() if k != "weekly"},
        )
        for name, v in losses.items()
    }
    if not player:
        b = use & np.isfinite(d["close"])
        results["closing"] = dict(
            n=int(b.sum()),
            market=float(np.mean((d["close"][b] - (y[b, 0] > 0)) ** 2)),
            **{k: float(v[b].mean()) for k, v in losses["win"].items()},
        )
        for target, line in [("total", "close_total"), ("margin", "spread")]:
            b = use & np.isfinite(d[line])
            results["closing_" + target] = dict(
                n=int(b.sum()),
                market=float(np.mean(abs(d[line][b] - d[target][b]))),
                **{k: float(v[b].mean()) for k, v in losses[target].items()},
            )
    return results


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    data = sample()
    result = dict(plan=checksum(HERE / "plan.md"))
    for tag in ("game", "player", "strong"):
        result[tag] = run_case(data, tag == "player", tag == "strong")
        print(tag, result[tag]["all"], flush=True)
    (ROOT / "longrun.json").write_text(
        json.dumps(result, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )
