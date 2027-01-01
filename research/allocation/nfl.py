"""W164. Cross-sport transfer to two NFL units. No current rosters or play counts."""

import csv
import hashlib
import os
from collections import defaultdict, deque
from datetime import datetime
from math import fsum
from urllib.request import urlopen
from zoneinfo import ZoneInfo

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.combinations.source import write
from research.walkforward.clock import blocks
from statseye_lab.allocation import Workload, allocate

from .data import HERE, ROOT
from .minutes import covered, first, total
from .transfer import protect

SOURCE = "https://github.com/nflverse/nflverse-data/releases/download/snap_counts/"
UNITS = ("offense", "defense")
ARMS = ("fixed", "learned", "proportional")
CAP = 100.0


def sources():
    ROOT.mkdir(exist_ok=True, parents=True)
    for line in (HERE / "nfl.sha256").read_text().splitlines():
        sha, name = line.split()
        file = ROOT / name
        if not file.exists() and not os.getenv("STATSEYE_OFFLINE"):
            with urlopen(SOURCE + name, timeout=45) as response:
                data = response.read()

            require(hashlib.sha256(data).hexdigest() == sha, "unexpected snap source")
            file.write_bytes(data)
        require(checksum(file) == sha, "snap drift")
        yield file


def load():
    schedule = ROOT.parent / "nfl.csv"
    require(
        checksum(schedule)
        == next(
            line.split()[0]
            for line in (HERE.parent / "trials.sha256").read_text().splitlines()
            if line.endswith(" nfl.csv")
        ),
        "schedule drift",
    )
    with schedule.open() as f:
        games = {
            r["game_id"]: r
            for r in csv.DictReader(f)
            if r["game_type"] == "REG" and 2018 <= int(r["season"]) <= 2025 and r["result"]
        }
    data = defaultdict(dict)
    for file in sources():
        with file.open() as f:
            for row in csv.DictReader(f):
                if row["game_type"] != "REG":
                    continue
                game = row["game_id"]
                r = games[game]
                key = (game, row["team"])
                pid = row["pfr_player_id"]
                require(
                    pid
                    and pid != "NA"
                    and pid not in data[key]
                    and r["season"] == row["season"]
                    and {row["team"], row["opponent"]} == {r["home_team"], r["away_team"]},
                    "invalid player",
                )
                data[key][pid] = tuple(int(row[u + "_snaps"]) for u in UNITS)
    require(len(data) == 2 * len(games) == 4254, "game coverage")
    out = []
    for (game, team), v in sorted(data.items()):
        r = games[game]
        tip = datetime.fromisoformat(r["gameday"] + "T" + r["gametime"]).replace(
            tzinfo=ZoneInfo("America/New_York")
        )
        out.append((int(tip.timestamp()), int(r["season"]), game, team, v))
    return out


def panel(rows, unit, hours):
    history = defaultdict(lambda: deque(maxlen=6))
    tip = np.array([v[0] for v in rows])
    release = tip + hours * 3600
    c = []
    features = []
    lags = []
    actual = []
    ids = []
    for t, ix, past in blocks(tip - 1800, release):
        for j in past:
            _, y, _, team, snaps = rows[j]
            history[y, team].append({k: a[unit] for k, a in snaps.items() if a[unit] > 0})
        for j in ix:
            _, y, game, team, current = rows[j]
            prior = history[y, team]
            if len(prior) < 3:
                continue
            players = sorted(set().union(*prior))
            v = np.array([[r.get(k, 0) for r in prior] for k in players], float)
            a = 0.5 ** (np.arange(len(prior) - 1, -1, -1) / 2)
            a /= a.sum()
            p = (v > 0) @ a
            m = np.minimum(CAP, v @ a / p)
            lags.append(np.pad(v, ((0, 0), (6 - v.shape[1], 0)), constant_values=-1))
            features.append(np.column_stack((p, m, v[:, -1], v.mean(1), (v > 0).sum(1))))
            ids.extend(players)
            actual.extend(current.get(k, (0, 0))[unit] for k in players)
            c.append(
                (t, release[j], y, game, team, sum(v[unit] for v in current.values()), len(players))
            )
    group = np.repeat(np.arange(len(c)), [v[-1] for v in c])
    d = {
        k: np.asarray(v)[group]
        for k, v in zip(
            ("cut", "ready", "year", "game", "team", "volume", "n"),
            zip(*c, strict=True),
            strict=True,
        )
    }
    p, m, last, average, appearances = np.vstack(features).T
    d.update(
        lags=np.vstack(lags),
        c=group,
        p=np.minimum(1, p),
        m=m,
        last=last,
        average=average,
        pid=np.array(ids),
        y=np.array(actual),
        appearances=appearances,
    )
    return d


def predict(d):
    c, p, m = d["c"], d["p"], d["m"]
    ix = first(c)

    def s(z):
        return total(c, z)

    volume = s(p * m)
    x = np.column_stack(
        (
            d["n"][ix],
            s(p),
            s(p > 0.6),
            volume,
            np.maximum(0, 715 - volume),
            s(p * m * m),
            s(p * (1 - p) * m * m),
            s(p * (m >= 50)),
            s(p * (d["appearances"] <= 2)),
            s(d["last"]),
            s(p * (d["last"] > 0)),
        )
    )
    est = covered(x, s(d["y"]), d["cut"][ix], d["ready"][ix], prior=715, lower=440, upper=990)
    pred = dict(weighted=p * m, average=d["average"], last=d["last"])
    short = {}
    for k in ARMS:
        f = m if k == "proportional" else protect(m, CAP)
        out = np.empty(len(m))
        short[k] = 0
        for j, rows in enumerate(np.split(np.arange(len(c)), ix[1:])):
            roster = {d["pid"][i]: Workload(p[i], m[i], CAP, f[i]) for i in rows}
            target = 715 if k == "fixed" else est[j]
            maximum = fsum(v.participation * CAP for v in roster.values())
            short[k] += int(maximum < target)
            result = allocate(roster, min(maximum, target))
            out[rows] = [v.expected for v in result.values()]
        pred[k] = out
    return pred, short


def evaluate(d, p):
    main = d["year"] >= 2022
    c = d["c"]
    ix = first(c)
    out = {}
    groups = dict(primary=main, regular=main & (d["m"] >= 50))
    groups.update({str(y): d["year"] == y for y in range(2022, 2026)})
    for name, m in groups.items():
        r = out[name] = dict(n=int(m.sum()), games=len(set(d["game"][m])), mse={}, mae={})
        for k, a in p.items():
            err = a - d["y"]
            r["mse"][k] = (err[m] ** 2).mean()
            r["mae"][k] = abs(err[m]).mean()
            if name != "regular":
                r.setdefault("team_mse", {})[k] = (total(c, err)[m[ix]] ** 2).mean()
        if name != "regular":
            r["teams"] = int(m[ix].sum())
            r["coverage"] = float(d["y"][m].sum() / d["volume"][ix][m[ix]].sum())
    group, w = weeks(d["year"][main], d["cut"][main])
    sizes = w @ np.bincount(group)
    paired = {}
    for k in ARMS:
        diff = ((p[k] - d["y"]) ** 2 - (p["weighted"] - d["y"]) ** 2)[main]
        boot = w @ np.bincount(group, weights=diff) / sizes
        paired[k] = dict(
            delta=diff.mean(),
            simultaneous=np.quantile(boot, [0.025 / 6, 1 - 0.025 / 6]).tolist(),
            each_season=all(
                out[str(y)]["mse"][k] < out[str(y)]["mse"]["weighted"] for y in range(2022, 2026)
            ),
        )
    return dict(results=out, tests=paired, weeks=w.shape[1])


def run():
    data = load()
    at = int(datetime.fromisoformat("2024-10-15T00:00:00+00:00").timestamp())
    altered = [
        (
            t,
            y,
            g,
            k,
            v if t + 48 * 3600 <= at else {pid: (a // 2, b // 2) for pid, (a, b) in v.items()},
        )
        for t, y, g, k, v in data
    ]
    reports = {}
    for unit, name in enumerate(UNITS):
        d = panel(data, unit, 48)
        p, short = predict(d)
        other = panel(altered, unit, 48)
        alt, _ = predict(other)
        before = d["cut"] <= at
        prior = other["cut"] <= at
        for key in ("game", "team", "pid", "cut"):
            np.testing.assert_array_equal(d[key][before], other[key][prior])
        for k, a in p.items():
            np.testing.assert_array_equal(a[before], alt[k][prior])
        require(
            p["weighted"][~before].mean() > alt["weighted"][~prior].mean(), "inert perturbation"
        )
        late = panel(data, unit, 96)
        delayed, late_short = predict(late)
        reports[name] = dict(
            **evaluate(d, p),
            short=short,
            unchanged=int(before.sum()),
            delay=evaluate(late, delayed),
            late_short=late_short,
        )
        print(name, reports[name]["tests"], flush=True)
    write(
        ROOT / "nfl.json",
        dict(
            plan=checksum(HERE / "transfer.md"),
            source=checksum(HERE / "nfl.sha256"),
            schedule=checksum(ROOT.parent / "nfl.csv"),
            family=6,
            reports=reports,
        ),
    )


if __name__ == "__main__":
    run()
