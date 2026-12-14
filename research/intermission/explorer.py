"""Build a self-contained lookup for every W342 prediction and matched price."""

import base64
import json
import zlib
from datetime import datetime

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from statseye.nba_feeds import ET

from .archive import HERE, ROOT, acquire
from .market import attach, pools
from .model import forecasts
from .plays import names
from .sports import current


def tails(p):
    v = np.rint(p[:, :0:-1].cumsum(1)[:, ::-1] * 10000).astype(int)
    return [np.trim_zeros(row, "b").tolist() for row in v]


def build():
    d = current()
    teams = {v: k for k, v in names("").teams.items()}
    with duckdb.connect(config={"threads": 1}) as db:
        players = {
            str(k): v
            for k, v in db.execute(
                "select player_id,min(name) from '.data/nba/player_seasons-2027.parquet' group by player_id"
            ).fetchall()
        }
    games = json.loads((acquire.HERE / "games.json").read_text())["rows"]
    path = ROOT / "minutes.npz"
    require(
        checksum(path) == json.loads((HERE / "opportunity.json").read_text())["file"],
        "minutes changed",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(d["index"], f["index"])
        minutes = f["mean"]
    tab, bars = attach()
    odds = [{} for _ in d["event"]]
    for i in np.flatnonzero(pools(tab)["book"]):
        row = odds[tab["participant"][i]].setdefault(tab["stat"][i], {})
        strike = int(tab["strike"][i])
        require(strike not in row, "duplicate quote")
        row[strike] = [
            round(10000 * v) for v in [*bars[i, 3, :2], tab["quarter"][i], tab["paid"][i]]
        ]
    rows = []
    calendar = {}
    for i, k in enumerate(d["event"]):
        g = games[k]
        stamp = datetime.fromtimestamp(int(d["at"][i]), ET)
        calendar[k] = [g["day"], g["away"], g["home"], stamp.strftime("%b %d · %I:%M %p ET")]
        rows.append(
            dict(
                game=k,
                name=players[d["pid"][i]],
                team=teams[d["team"][i]],
                minutes=round(float(d["minutes"][i]), 1),
                rest=round(float(minutes[i]), 1),
                lead=int(d["lead"][i]),
                fouls=int(d["foul"][i]),
                flag=bool(d["broken"][i]),
                quotes=odds[i],
                stats={},
            )
        )
    for j, k in enumerate(STATS, 1):
        p = forecasts(d, k)
        a, b = tails(p["prior"]), tails(p["role"])
        for i, r in enumerate(rows):
            r["stats"][k] = [int(d[k][i]), int(d["y"][i, j]), a[i], b[i]]
    return dict(calendar=calendar, rows=rows)


def run():
    raw = json.dumps(build(), ensure_ascii=False, separators=(",", ":")).encode()
    packed = base64.b64encode(zlib.compress(raw, 9)).decode()
    template = (HERE / "template.html").read_text()
    require(template.count("__PANEL__") == 1, "data slot")
    (ROOT / "explorer.html").write_text(template.replace("__PANEL__", packed))
    print(len(raw), len(packed))


if __name__ == "__main__":
    run()
