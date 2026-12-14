"""W205. Pre-match first- and second-half soccer goal distributions."""

import csv
from datetime import date, datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.walkforward.clock import blocks
from statseye.sums import SumBridge

HERE = Path(__file__).parent
PIN = HERE.parent / "soccer.sha256"
GRID = np.arange(21)
NAMES = ("halves", "anchored", "league")


def fixtures():
    rows = []
    missing = []
    for line in PIN.read_text().splitlines():
        digest, name = line.split()
        path = Path(".data/universal") / name
        require(checksum(path) == digest, "source drift")
        league, season = path.stem.split("-")
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("FTR") not in {"H", "D", "A"}:
                    continue
                day = (datetime.strptime(r["Date"], "%d/%m/%Y").date() - date(1970, 1, 1)).days
                teams = (r["HomeTeam"], r["AwayTeam"])
                require(r["Div"] == league and "�" not in "".join(teams), "club identity")
                key = f"{league}/{day}/{teams[0]}/{teams[1]}"
                if not r["HTHG"] or not r["HTAG"]:
                    missing.append(key)
                    continue
                ht = np.array([int(r["HT" + s + "G"]) for s in "HA"])
                ft = np.array([int(r["FT" + s + "G"]) for s in "HA"])
                require(((ht >= 0) & (ft >= ht) & (ft <= 20)).all(), "goal support")
                rows.append((key, day, league, season, teams, np.column_stack((ht, ft - ht))))
    require(len(missing) == 1 and len({r[0] for r in rows}) == len(rows), "unexpected coverage")
    return {
        k: np.asarray(v)
        for k, v in zip(
            ("event", "day", "league", "season", "teams", "goals"),
            zip(*rows, strict=True),
            strict=True,
        )
    }, missing


def forecast(d, delay=2):
    # State is per league. Index team-specific attack and concession counts
    # by historical venue so the baseline expectation adjusts for home games.
    day = d["day"]
    result = np.empty((len(day), 2, 5))
    for league in np.unique(d["league"]):
        ids = np.flatnonzero(d["league"] == league)
        clubs, indices = np.unique(d["teams"][ids], return_inverse=True)
        indices = indices.reshape(-1, 2)
        goals = d["goals"][ids]
        state = np.zeros((len(clubs), 2, 2, 3))
        total = np.zeros((2, 2))
        n = 0
        last = day[ids].min()
        for t, ix, past in blocks(day[ids], day[ids] + delay):
            decay = 0.5 ** ((t - last) / 365)
            state *= decay
            total *= decay
            n *= decay
            last = t
            for j in past:
                weight = 0.5 ** ((t - day[ids[j]]) / 365)
                total += weight * goals[j]
                n += weight
                for s in (0, 1):
                    stats = np.r_[goals[j, s], 1] * weight
                    state[indices[j, s], 0, s] += stats
                    state[indices[j, 1 - s], 1, s] += stats
            base = (total + 13) / (n + 20)
            observed = state[:, :, :, :2].sum(2)
            expected = state[:, :, :, 2] @ base
            halves = (observed + 5) / (expected + 5)
            match = (observed.sum(2) + 10) / (expected.sum(2) + 10)
            for s in (0, 1):
                a, b = indices[ix, s], indices[ix, 1 - s]
                result[ids[ix], s, :2] = base[s] * halves[a, 0] * halves[b, 1]
                result[ids[ix], s, 2] = base[s].sum() * match[a, 0] * match[b, 1]
                result[ids[ix], s, 3:] = base[s] / base[s].sum()
    return result


def poisson(rate):
    p = np.r_[1, np.cumprod(rate / GRID[1:])]
    return p / p.sum()


def grade(params, actual):
    full = poisson(params[2])
    direct = SumBridge([poisson(x) for x in params[:2]], limit=20)
    simple = SumBridge([poisson(x) for x in params[3:] * params[2]], limit=20)
    out = []
    error = 0
    for model, q in ((direct, direct.prior), (direct, full), (simple, full)):
        halves = np.stack(model.marginals(q))
        if model is direct:
            error = max(
                error, abs(halves @ GRID - (q @ GRID) * params[:2] / params[:2].sum()).max()
            )
        rps = ((halves.cumsum(1) - (GRID >= actual[:, None])) ** 2).sum(1).mean()
        out.append([-np.log(model.probability(actual, q)), rps, -np.log(q[actual.sum()])])
    return out, error


def run():
    d, missing = fixtures()
    use = d["season"] >= "2324"
    pred = forecast(d)
    delayed = forecast(d, 4)
    boundary = np.median(d["day"][use])
    future = d["day"] + 2 > boundary
    other = forecast(
        dict(d, goals=np.where(future[:, None, None], (d["goals"] + 1) % 4, d["goals"]))
    )
    early = d["day"] <= boundary
    np.testing.assert_array_equal(pred[early], other[early])
    changed = int((pred != other).any((1, 2)).sum())
    require(changed > 0, "mutation inactive")
    loss = []
    err = 0
    for p in (pred, delayed):
        rows = []
        for x, y in zip(p[use].reshape(-1, 5), d["goals"][use].reshape(-1, 2), strict=True):
            v, e = grade(x, y)
            rows.append(v)
            err = max(err, e)
        loss.append(np.array(rows).reshape(-1, 2, 3, 3).mean(1))
    require(err < 1e-10 and np.isfinite(loss).all(), "invalid probability")
    frame = dict(event=d["event"][use], cut=d["day"][use] * 86400)

    def means(x):
        return dict(n=len(x), **dict(zip(NAMES, x.mean(0).tolist(), strict=True)))

    def breakdown(k):
        group = d[k][use]
        return {str(v): means(loss[0][group == v, :, 0]) for v in np.unique(group)}

    results = {}
    for j, key in enumerate(("pair", "rps", "total")):
        data = {name: loss[0][:, i, j] for i, name in enumerate(NAMES)}
        results[key] = dict(
            means=means(loss[0][:, :, j]),
            delayed=means(loss[1][:, :, j]),
            tests=paired(frame, data, [("anchored", "halves"), ("anchored", "league")]),
        )
    audit = dict(
        missing=missing, rows=len(pred), changed=changed, early=int(early.sum()), max_error=err
    )
    report = dict(
        sources=checksum(PIN),
        plan=checksum(HERE / "transfer.md"),
        audit=audit,
        results=results,
        leagues=breakdown("league"),
        seasons=breakdown("season"),
    )
    root = Path(".data/teamplay")
    root.mkdir(parents=True, exist_ok=True)
    write(root / "transfer.json", report)
    print(results["pair"], report["leagues"], flush=True)


if __name__ == "__main__":
    run()
