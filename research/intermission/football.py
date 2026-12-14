"""W351. Transfer the halftime count machinery to NFL team play flags."""

import json

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.field import data
from research.field.states import team
from research.linked.data import compare
from research.walkforward.clock import monday
from statseye.remainder import replay_remainder

from .archive import HERE, ROOT
from .model import learn

PLAN = "b061ffd17bb79b9a97adb63bae157198a3e3aa485c916b513696f3852cb15daa"
STATS = ("rush_attempt", "complete_pass", "sack")
PAIRS = (("context", "counts"), ("counts", "pooled"), ("delay", "counts"))
QUERY = """
select game_id,home_team,away_team,posteam,qtr,total_home_score,total_away_score,
coalesce(rush_attempt,0),coalesce(complete_pass,0),coalesce(sack,0)
from read_parquet(?, file_row_number=true) order by file_row_number
"""


def build():
    games = data.schedule()
    ids = {k: i for i, k in enumerate(games)}
    refs = json.loads((data.HERE / "data.json").read_text())
    a = np.zeros((len(games), 2, 2, 3), int)
    lead = np.full((len(games), 2), -1, int)
    past = np.zeros(len(games), bool)
    reversals = set()
    with duckdb.connect(config={"threads": 1}) as db:
        for year in data.YEARS:
            path = data.source(year)
            require(checksum(path) == refs["files"][str(year)], "play file changed")
            for key, home, away, pos, q, h, v, *stats in db.execute(QUERY, [str(path)]).fetchall():
                if key not in ids:
                    continue
                i = ids[key]
                g = games[key]
                require(
                    (home, away) == (team(g["home"]), team(g["away"])) and q >= 1, "game identity"
                )
                second = int(q > 2)
                if past[i] and not second:
                    reversals.add(key)
                    second = 1
                past[i] = second
                if q == 2 and not second:
                    lead[i] = (h, v)
                if any(stats):
                    require(pos in (home, away) and set(stats) <= {0, 1}, "count flag " + key)
                    a[i, int(pos == away), second] += np.asarray(stats, int)
    require(reversals == {"2011_13_DET_NO"}, "new period reversal")
    require((lead >= 0).all() and past.all(), "missing half")
    first = a[:, :, 0].reshape(-1, 3)
    final = a.sum(2).reshape(-1, 3)
    margin = (lead - lead[:, ::-1]).ravel()
    total = lead.sum(1).repeat(2)
    x = np.column_stack((first, a[:, ::-1, 0].reshape(-1, 3), np.tile([1, 0], len(games))))
    context = np.column_stack((x, margin, abs(margin), total))
    return dict(
        event=np.repeat(list(games), 2),
        year=np.repeat([r["year"] for r in games.values()], 2),
        cut=np.repeat([r["tip"] for r in games.values()], 2),
        first=first,
        final=final,
        counts=x,
        context=context,
    )


def run():
    require(checksum(HERE / "football.md") == PLAN, "transfer plan changed")
    d = build()
    warm = d["year"] <= 2019
    test = ~warm
    t = monday(d["cut"])
    ready = d["cut"] + 43200
    require(ready[warm].max() + 172800 < t[test].min(), "warm outcomes")
    boundary = int(np.median(d["cut"][test]))
    early = d["cut"][test] <= boundary
    frame = {k: d[k][test] for k in ("event", "cut", "year")}
    groups = dict(all=test[test], early=frame["year"] <= 2022, late=frame["year"] >= 2023)
    groups.update({str(y): frame["year"] == y for y in range(2020, 2027)})
    arms = dict(rps={}, exact={})
    results = {}
    for j, stat in enumerate(STATS):
        seen = d["first"][:, j]
        y = d["final"][:, j]
        pred = {}
        for name in ("pooled", "counts", "context"):
            cells = (
                learn(d[name], seen, y, warm) if name != "pooled" else np.zeros((len(y), 1), int)
            )
            args = dict(size=96, decision=t, evaluate=test)
            p = replay_remainder(cells, seen, y, released=ready, **args)
            pred[name] = p
            if name == "context":
                pred["delay"] = replay_remainder(cells, seen, y, released=ready + 172800, **args)
                alt = np.where(ready > boundary, (y + 3) % 96, y)
                z = replay_remainder(cells, seen, alt, released=ready, **args)
                np.testing.assert_array_equal(p[early], z[early])
                require((p[~early] != z[~early]).any(), "inactive perturbation")
        losses = {}
        for name, p in pred.items():
            p = p * (1 - 1e-6) + 1e-6 / 96
            losses[name] = score(p, y[test]) | dict(mae=abs(p @ np.arange(96) - y[test]))
        for m, out in arms.items():
            for k, ref in PAIRS:
                out[stat + "_" + k] = (losses[ref][m], losses[k][m])
        results[stat] = {
            key: dict(
                games=int(ix.sum() // 2),
                repeat=abs(2 * seen[test] - y[test])[ix].mean(),
                **{
                    name: {m: v[ix].mean() for m, v in series.items()}
                    for name, series in losses.items()
                },
            )
            for key, ix in groups.items()
        }
        print(stat, results[stat]["all"], flush=True)
    tests = {m: compare(frame, out) for m, out in arms.items()}
    passed = {
        stat: all(
            tests[m][stat + "_context"][group]["interval"][1] < 0
            for m in tests
            for group in ("game", "week")
        )
        and all(
            results[stat][period]["context"][m] < results[stat][period]["counts"][m]
            for period in ("early", "late")
            for m in tests
        )
        for stat in STATS
    }
    print(passed)
    write(
        ROOT / "football.json",
        dict(
            plan=PLAN,
            data=checksum(data.HERE / "data.json"),
            audit=dict(
                early=int(early.sum()), pending=int((early & (ready[test] > boundary)).sum())
            ),
            passed=passed,
            tests=tests,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
