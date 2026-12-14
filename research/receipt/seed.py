"""Portable weekly ridge state and previous game reports, exported before the trial."""

import json
from collections import defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.frontier.counts import get
from research.participation.data import NAMES
from research.participation.fit import panel
from research.race.models import WARM
from research.walkforward.clock import Ridge, blocks
from statseye.core import instant

from .transport import CACHE, ROOT, W9, save


class Trend:
    def __init__(self, state=None):
        self.model = Ridge(5 + len(NAMES), 1, lam=500)
        self.values = [{} for _ in range(3)]
        if state:
            self.model.n = state["n"]
            for k in ("xx", "xy", "x", "y"):
                setattr(self.model, k, np.asarray(state[k], float))
            self.values = [dict(v) for v in state["values"]]

    def export(self):
        return dict(
            n=int(self.model.n),
            values=self.values,
            **{k: getattr(self.model, k).tolist() for k in ("xx", "xy", "x", "y")},
        )

    def design(self, ids, teams, prob, flags):
        h = np.array(
            [
                [table.get(key, 0.0) for key, table in zip(keys, self.values, strict=True)]
                for keys in identity(ids, teams, flags)
            ]
        )
        return np.column_stack((h, prob, prob**2, flags))

    def forecast(self, z):
        p = z[:, 3]
        if self.model.n < 100:
            return p.copy()
        delta = np.clip(self.model.predict(z)[:, 0], -0.05, 0.05)
        return np.clip(p + 4 * p * (1 - p) * delta, 0, 1)

    def update(self, ids, teams, games, z, y):
        err = y - z[:, 3]
        self.model.add(z, err[:, None])
        groups = defaultdict(list)
        for keys, game, e in zip(identity(ids, teams, z[:, 5:]), games, err, strict=True):
            for table, key in zip(self.values[:2], keys[:2], strict=True):
                table[key] = 0.75 * table.get(key, 0.0) + 0.25 * float(e)
            groups[(keys[2], game)].append(float(e))
        table = self.values[2]
        for (team, _), errors in groups.items():
            table[team] = 0.75 * table.get(team, 0.0) + 0.25 * sum(errors) / len(errors)


def identity(ids, teams, flags):
    codes = flags @ np.arange(1, len(NAMES) + 1)
    for pid, team, code in zip(ids, teams, codes, strict=True):
        yield str(pid), f"{pid}:{int(code)}", str(team)


def seed(d, p, expected):
    g = d["pg"]
    teams = np.where(get(d["px"], "home"), d["home"][g], d["away"][g])
    flags = np.column_stack([get(d["px"], k.lower()) for k in NAMES])
    ids = d["pids"]
    y = (d["py"][:, 0] > 0).astype(float)
    ready = np.where(np.isfinite(p), d["ready"][g], np.inf)
    require(np.all(ready[np.isfinite(p)] <= instant(WARM).timestamp()), "future seed")
    state = Trend()
    design = np.full((len(g), 5 + len(NAMES)), np.nan)
    done = np.zeros(len(g), bool)
    checked = 0

    def add(ix):
        if len(ix):
            require(
                np.isfinite(design[ix]).all() and not done[ix].any(),
                "unreleased or duplicate label",
            )
            state.update(ids[ix], teams[ix], g[ix], design[ix], y[ix])
            done[ix] = True

    for _, ix, added in blocks(d["cut"][g], ready, weekly=True):
        add(added)
        valid = ix[np.isfinite(p[ix])]
        if not len(valid):
            continue
        z = state.design(ids[valid], teams[valid], p[valid], flags[valid])
        design[valid] = z
        require(np.allclose(state.forecast(z), expected[valid], atol=1e-11, rtol=0), "weekly drift")
        checked += len(z)
    tail = np.flatnonzero(np.isfinite(p) & ~done)
    add(tail[np.argsort(ready[tail], kind="stable")])
    require(state.model.n == checked == np.isfinite(p).sum(), "training count")
    return state


def previous():
    with read_db(".data/dec13.sqlite") as db:
        games = {}
        for event, ts, body in db.execute(
            """SELECT event,available,body FROM facts WHERE
         source='nba-archive-v1' AND kind='result' AND event LIKE '00226%' AND available<=?
         ORDER BY available,event""",
            (WARM,),
        ):
            r = json.loads(body)
            require(
                instant(ts).timestamp() - instant(r["effective_at"]).timestamp() == 43200, "release"
            )
            games[event] = (instant(ts).timestamp() - 45000, {})
        for event, ts, body in db.execute(
            """SELECT event,available,body FROM facts WHERE
         source='nba-archive-v1' AND kind='availability' AND event LIKE '00226%' AND available<=?
         ORDER BY available,revision""",
            (WARM,),
        ):
            if event in games and instant(ts).timestamp() <= games[event][0]:
                r = json.loads(body)
                games[event] = (
                    games[event][0],
                    {}
                    if r["withdrawn"]
                    else {p: [v["team_id"], v["status"]] for p, v in r["value"]["players"].items()},
                )
        return {k: v[1] for k, v in games.items()}


def run():
    fit = json.loads((W9 / "fit.json").read_text())
    file = CACHE / "forecasts.npz"
    require(checksum(file) == fit["file"], "W9 drift")
    with np.load(file) as f:
        state = seed(panel(), f["30_full"], f["30_memory"])
    old = previous()
    save("initial", dict(trend=state.export(), prior=old))
    pin = dict(
        training=state.model.n,
        archived=len(old),
        through=WARM,
        input=fit["file"],
        initial=checksum(ROOT / "initial.json"),
    )
    save("seed", pin)
    print(pin)


if __name__ == "__main__":
    run()
