"""W311. Isolate game-clock staleness from wall-clock reporting delays."""

import json

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.endgame.context import evaluate
from research.endgame.data import HERE as OLD
from research.endgame.data import load
from research.lateprops.grade import paired
from research.possessions.data import YEARS, source
from research.prior.select import catalog

from .acquire import DESIGN, HERE, ROOT

LAGS = (0, 1, 3, 5, 10, 15)
CLOCKS = np.unique(np.r_[np.arange(5, 121, 5), [s + j for s in (30, 60, 120) for j in LAGS]])


def panel(d):
    codes = {v: k for k, v in catalog().teams.items()}
    index = {e: i for i, e in enumerate(d["event"])}
    home = np.array([codes[t] for t in d["home"]])
    away = np.array([codes[t] for t in d["away"]])
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet([str(source(y, False)) for y in YEARS]).create_view("p")
        tab = db.sql("""select game_id,team_poss,case when period=4 then
        (split_part(end_time,':',1)::int*6000+round(100*split_part(end_time,':',2)::double))::int
        else 100000 end tick, sum(pts_poss)::int as points from p where period<=4
        group by game_id,team_poss,tick order by game_id,tick desc,team_poss""").fetchnumpy()
    i = np.array([index[x] for x in tab["game_id"]])
    team = tab["team_poss"]
    require(((home[i] == team) ^ (away[i] == team)).all(), "wrong participant")
    s = np.where(home[i] == team, 1, -1)
    t = tab["tick"]
    leads = []
    previous = []
    for clock in CLOCKS:
        keep = t > clock * 100
        j = i[keep]
        lead = np.bincount(j, weights=(s * tab["points"])[keep], minlength=len(index)).astype(int)
        last = np.full(len(index), 100000)
        np.minimum.at(last, j, t[keep])
        selected = keep & (last[i] == t) & (t < 100000)
        side = np.bincount(i[selected], weights=s[selected], minlength=len(index)).astype(int)
        require((abs(side) <= 1).all(), "ambiguous side")
        # Scores are computed from completed plays only. Verify by independent
        # summation of the withheld suffix against the official regulation score.
        late = np.bincount(i[~keep], weights=(s * tab["points"])[~keep], minlength=len(index))
        ok = d["valid"]
        np.testing.assert_array_equal((lead + late)[ok], (d["reg"][:, 0] - d["reg"][:, 1])[ok])
        leads.append(lead)
        previous.append(side)
    return np.stack(leads, axis=1), np.stack(previous, axis=1)


def compare(d, m, s, j, sec):
    labels = d["last"][:, j]
    prev = json.loads((OLD / "context.json").read_text())["results"]
    rows = {}

    def fit(a, b):
        return evaluate(d, j, a, b, 0, d["valid"])

    i = np.searchsorted(CLOCKS, sec)
    lead = m[:, i]
    np.testing.assert_array_equal(lead[d["valid"]], d["lead"][d["valid"], j])
    base = fit(lead, s[:, i])
    loss = dict(lead=base["lead_margin"], current=base["previous_margin"])
    for lag in LAGS[1:]:
        k = np.searchsorted(CLOCKS, sec + lag)
        stale = fit(lead, s[:, k])
        loss[f"side_{lag}"] = stale["previous_margin"]
        # The scoring target is always the same regulation margin. Recenter
        # each observation using all scoring since the last available cutoff.
        x = d["last"].copy()
        delta = m[:, i] - m[:, k]
        x[:, j, 0] = labels[:, 0] + np.maximum(delta, 0)
        x[:, j, 1] = labels[:, 1] + np.maximum(-delta, 0)
        v = evaluate(dict(d, last=x), j, m[:, k], s[:, k], 0, d["valid"])
        loss[f"both_{lag}"] = v["previous_margin"]
        loss[f"score_{lag}"] = v["lead_margin"]
    tests = [(k, "lead") for k in loss if k != "lead"] + [
        (f"both_{lag}", f"score_{lag}") for lag in LAGS[1:]
    ]
    for y in (2025, 2026, 2027):
        mask = d["valid"] & (d["year"] == y)
        frame = {k: d[k][mask] for k in ("event", "cut")}
        v = {k: q[mask] for k, q in loss.items()}
        means = {k: p.mean() for k, p in v.items()}
        a = prev[f"clean_{sec}_0_{y}"]["means"]
        np.testing.assert_allclose(
            [means["lead"], means["current"]],
            [a["lead_margin"], a["previous_margin"]],
            atol=1e-12,
            rtol=0,
        )
        rows[str(y)] = dict(n=int(mask.sum()), means=means, tests=paired(frame, v, tests))
        print(
            sec,
            y,
            [
                (k, round(x, 5))
                for k, x in means.items()
                if k in ("lead", "current", "both_1", "side_5", "both_5")
            ],
            flush=True,
        )
    return rows


def run():
    require(checksum(HERE / "plan.md") == DESIGN, "plan drift")
    d = load()
    m, s = panel(d)
    path = ROOT / "clocks.npz"
    np.savez_compressed(path, lead=m, side=s, event=d["event"], clock=CLOCKS)
    results = {str(sec): compare(d, m, s, j, sec) for j, sec in enumerate((120, 60, 30))}
    write(
        ROOT / "lag.json",
        dict(
            plan=DESIGN, upstream=checksum(OLD / "data.json"), panel=checksum(path), results=results
        ),
    )


if __name__ == "__main__":
    run()
