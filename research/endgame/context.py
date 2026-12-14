"""W306–307. Independent clock reconstruction and possession context."""

import json

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.possessions.data import YEARS, source
from research.prior.select import catalog
from research.walkforward.clock import blocks, monday
from statseye.finish import Finish

from .clock import CAP, LIMIT, SHIFT
from .data import CLOCKS, HERE, ROOT, load

DESIGN = "6a002c77cb4213b4c88de3755704827958bad6178b87acaf4e4e3e474c920c47"


def prefix(rows, clock):
    total = 0
    last = None
    side = 0
    for period, tick, team, pts in rows:
        if period > 4 or (period == 4 and tick <= clock * 100):
            continue
        total += team * pts
        if period != 4:
            continue
        if last is None or tick < last:
            last, side = tick, team
        elif tick == last:
            side = 0
    return total, side


def reconstruct(d):
    index = {e: i for i, e in enumerate(d["event"])}
    names = {v: k for k, v in catalog().teams.items()}
    n = len(index)
    leads = np.zeros((n, 3), int)
    side = np.zeros_like(leads)
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet([str(source(y, False)) for y in YEARS]).create_view("games")
        db.sql("""create table plays as select game_id,period::int as period,
           (split_part(end_time,':',1)::int*6000+round(100*split_part(end_time,':',2)::double))::int tick,
           team_poss,pts_poss::int pts from games where period<=4""")
        for restrict in (False, True):
            for j, sec in enumerate(CLOCKS):
                cond = f"where period<4 or tick>{sec * 100}" if restrict else ""
                rows = db.sql(f"""select game_id,period,case when period=4 then tick else 0 end as stamp,
                       team_poss,sum(pts)::int from plays {cond}
                       group by game_id,period,stamp,team_poss""")
                buffers = [[] for _ in range(n)]
                while batch := rows.fetchmany(30000):
                    for event, period, tick, off, points in batch:
                        i = index[event]
                        require(off in (names[d["home"][i]], names[d["away"][i]]), "unknown team")
                        buffers[i].append(
                            (period, tick, 1 if off == names[d["home"][i]] else -1, points)
                        )
                for i, buf in enumerate(buffers):
                    require(len(buf) > 0, "missing prefix")
                    lead, team = prefix(buf, sec)
                    if restrict:
                        require((lead, team) == (leads[i, j], side[i, j]), "prefix changed")
                    else:
                        leads[i, j], side[i, j] = lead, team
    np.testing.assert_array_equal(leads[d["valid"]], d["lead"][d["valid"]])
    return leads, side


def band(m):
    return np.sign(m) * np.minimum((abs(m) + 2) // 3, 4)


class Context:
    def __init__(self):
        self.simple = Finish(LIMIT, 4)
        self.lead = Finish(LIMIT, CAP)
        self.margin = np.zeros((2 * CAP + 1, len(SHIFT)))
        self.total = np.zeros_like(self.margin)

    def update(self, m, side, a, b):
        self.simple.update(band(m), a, b)
        self.lead.update(m, a, b)
        use = side != 0
        ix = np.clip((m * side)[use], -CAP, CAP) + CAP
        np.add.at(self.margin, (ix, ((a - b) * side)[use] + LIMIT), 1)
        np.add.at(self.total, (ix, (a + b)[use]), 1)

    def predict(self, m, side):
        base = self.lead.distributions(m, conditional=False)[:2]
        simple = self.simple.distributions(band(m))[:2]
        parent = self.lead.distributions(m)[:2]
        ix = np.clip(m * side, -CAP, CAP) + CAP
        child = []
        for j, rows in enumerate((self.margin, self.total)):
            v = rows[ix].copy()
            if not j:
                v[side == -1] = v[side == -1, ::-1]
            v[side == 0] = 0
            child.append((v + 40 * parent[j]) / (40 + v.sum(1, keepdims=True)))
        return dict(base=base, bands=simple, lead=parent, previous=child)


def evaluate(d, j, m, side, delay, admit, swap=None):
    model = Context()
    ready = d["ready"] + 3600 * delay
    loss = {
        k + "_" + name: np.zeros(len(m))
        for k in ("base", "bands", "lead", "previous")
        for name in ("margin", "total")
    }
    a, b = d["last"][:, j].copy().T
    if swap is not None:
        a[ready > swap] = 15
        b[ready > swap] = 1
    for t, now, past in blocks(monday(d["cut"]), ready):
        use = past[admit[past]]
        if len(use):
            require(ready[use].max() <= t, "late feedback")
            model.update(m[use], side[use], a[use], b[use])
        ix = now[admit[now] & (d["year"][now] >= 2025)]
        if not len(ix):
            continue
        for k, (pm, pt) in model.predict(m[ix], side[ix]).items():
            for name, p, z in (("margin", pm, a[ix] - b[ix]), ("total", pt, a[ix] + b[ix] - LIMIT)):
                # Always grade against unchanged labels in the mutation test.
                if swap is not None:
                    h, v = d["last"][ix, j].T
                    z = h - v if name == "margin" else h + v - LIMIT
                loss[k + "_" + name][ix] = ((p.cumsum(1) - (SHIFT >= z[:, None])) ** 2).sum(1)
    return loss


def run():
    require(checksum(HERE / "context.md") == DESIGN, "design drift")
    d = load()
    lead, side = reconstruct(d)
    pivot = np.median(d["cut"][d["year"] == 2026])
    old = json.loads((HERE / "clock.json").read_text())["results"]
    results = {}
    pairs = [
        (k + "_" + name, b + "_" + name)
        for name in ("total", "margin")
        for k, b in (
            ("bands", "base"),
            ("lead", "bands"),
            ("previous", "bands"),
            ("previous", "lead"),
        )
    ]
    for j, clock in enumerate(CLOCKS):
        for sample, admit in (("clean", d["valid"]), ("all", np.ones(len(lead), bool))):
            for delay in (0, 48):
                args = d, j, lead[:, j], side[:, j], delay, admit
                loss = evaluate(*args)
                fake = evaluate(*args, swap=pivot)
                early = d["cut"] <= pivot
                for k, v in loss.items():
                    np.testing.assert_array_equal(v[early], fake[k][early])
                    require((v != fake[k]).any(), "ineffective label mutation")
                for year in (2025, 2026, 2027):
                    mask = (d["year"] == year) & admit
                    frame = {k: d[k][mask] for k in ("cut", "event")}
                    values = {k: v[mask] for k, v in loss.items()}
                    means = {k: v.mean() for k, v in values.items()}
                    key = f"{clock}_{delay}_{year}"
                    if sample == "clean":
                        for k in ("base_total", "lead_total", "base_margin", "lead_margin"):
                            np.testing.assert_allclose(
                                means[k], old[key]["means"][k], atol=1e-12, rtol=0
                            )
                    tests = paired(frame, values, pairs)
                    results[sample + "_" + key] = dict(
                        n=int(mask.sum()),
                        missing=int((side[mask, j] == 0).sum()),
                        means=means,
                        tests=tests,
                    )
                    if not delay and sample == "clean":
                        print(clock, year, means, flush=True)
    write(
        ROOT / "context.json",
        dict(design=DESIGN, data=checksum(HERE / "data.json"), results=results),
    )


if __name__ == "__main__":
    run()
