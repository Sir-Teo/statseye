"""Inspect paired hypothetical paths for a historical roster at T−15."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import numpy as np

from research.arena.data import require
from research.teamplay.data import load

from .data import read
from .engine import FIELDS, compile_engine, simulate


def labels():
    with duckdb.connect(config={"threads": 1}) as db:
        names = dict(
            db.sql("select player_id,name from '.data/nba/player_seasons-2027.parquet'").fetchall()
        )
        clubs = dict(
            db.sql("select team_id,full_name from '.data/nba/team_seasons-2027.parquet'").fetchall()
        )
    return names, clubs


def assignment(keys, changes):
    lookup = {pid: (j, i) for j, side in enumerate(keys) for i, pid in enumerate(side)}
    require(len(lookup) == sum(map(len, keys)), "ambiguous player")
    overrides = {}
    for pid, p in changes:
        require(
            pid in lookup and lookup[pid] not in overrides and 0 <= p <= 1,
            "unknown or duplicate player or invalid probability",
        )
        overrides[lookup[pid]] = p
    return overrides


def inspect(event, changes, draws=8192, seed=290, *, historical_finish=False):
    a = read("pregame")
    g, d, _ = load()
    np.testing.assert_array_equal(a["event"], g["event"])
    found = np.flatnonzero(g["event"] == event)
    require(len(found) == 1 and 2 <= draws <= 65536, "event outside sample or invalid draw count")
    i = found[0]
    keys = [list(d["pid"][d["club"] == 2 * i + j]) for j in (0, 1)]
    overrides = assignment(keys, changes)
    if historical_finish:
        from functools import partial

        from research.endgame import sampler
        from research.walkforward.clock import monday

        sampler.compile_sampler()
        bank = sampler.history(sampler.load(), monday(g["cut"][i] + 900))
        simulate_game = partial(sampler.simulate, bank=bank)
    else:
        compile_engine()
        simulate_game = simulate
    runs = {}
    wins = {}
    for name, version in (("baseline", None), ("scenario", overrides)):
        args = dict(seed=seed, overrides=version)
        m, b, _ = simulate_game(a, [i], draws=draws, **args)
        meta, box, timeline = simulate_game(a, [i], draws=1, trace=True, **args)
        np.testing.assert_array_equal(meta, m[:, :1])
        np.testing.assert_array_equal(box, b[:, :1])
        score = m[0, :, 4:6].astype(int)
        wins[name] = (score[:, 0] > score[:, 1]).astype(float)
        runs[name] = dict(
            home_win=wins[name].mean(),
            score=score.mean(0).tolist(),
            overtime=(m[0, :, 0] > 0).mean(),
            mean_box=b[0].mean(0).tolist(),
            trace=timeline.tolist(),
            example_box=box[0, 0].tolist(),
        )
    names, teams = labels()
    ids = [g["home"][i], g["away"][i]]
    rosters = []
    for j, keys_j in enumerate(keys):
        rows = []
        for ix, pid in enumerate([*keys_j, *[f"reserve-{slot + 1}" for slot in range(5)]]):
            play = a["x"][1, 2 * i + j, ix, 0] if ix < len(keys_j) else None
            rows.append(
                dict(
                    pid=str(pid),
                    name=names.get(pid, str(pid)),
                    play=play,
                    override=overrides.get((j, ix)),
                )
            )
        rosters.append(rows)
    delta = wins["scenario"] - wins["baseline"]
    return dict(
        event=event,
        model="W305" if historical_finish else "W290",
        asof=datetime.fromtimestamp(int(g["cut"][i]) + 900, UTC).isoformat(),
        seed=seed,
        draws=draws,
        teams=[teams.get(t, str(t)) for t in ids],
        rosters=rosters,
        fields=FIELDS,
        runs=runs,
        win_delta=delta.mean(),
        simulation_se=delta.std(ddof=1) / np.sqrt(draws),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event")
    parser.add_argument("--set", action="append", default=[], metavar="PLAYER=PROBABILITY")
    parser.add_argument("--draws", type=int, default=8192)
    parser.add_argument("--seed", type=int, default=290)
    parser.add_argument("--html", type=Path)
    parser.add_argument(
        "--historical-finish",
        action="store_true",
        help="Sample the final two regulation minutes from earlier games with similar leads",
    )
    args = parser.parse_args()
    try:
        changes = [(k, float(v)) for k, v in (s.split("=") for s in args.set)]
        result = inspect(
            args.event, changes, args.draws, args.seed, historical_finish=args.historical_finish
        )
        if args.html:
            from .report import render

            with args.html.open("x") as f:
                f.write(render(result))
        else:
            print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, FileExistsError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    main()
