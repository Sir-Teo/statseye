"""W275. Reconstruct unit competition from released positions only."""

import csv
import json

import numpy as np

from research.allocation import nfl
from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.data import interval, resample
from research.memory.snaps import adjusted, signals
from research.walkforward.clock import blocks
from statseye_lab.peers import peer_totals

from .data import HERE, ROOT

TRANSFER = "ae439d23a9ebeca84bf8dfc76ed90a33d8687648ea299c937e7a75824b813c68"
ROLES = "C CB DB DE DT FB FS G LB NT QB RB S SS T TE WR".split()


def positions():
    pos = {}
    for file in nfl.sources():
        with file.open() as f:
            for r in csv.DictReader(f):
                if r["game_type"] == "REG":
                    pos[r["game_id"], r["team"], r["pfr_player_id"]] = r["position"]
    return pos


def history(d, records, pos, unit, hours, *, mutate_after=np.inf):
    # Reconstruct the identical clock and player ordering to W164.
    t = np.array([r[0] for r in records])
    ready = t + 3600 * hours
    latest = {}
    roles = []
    for cut, _, past in blocks(t - 1800, ready):
        for i in past:
            _, year, game, team, snaps = records[i]
            for p, value in snaps.items():
                if value[unit] > 0:
                    role = pos[game, team, p] if ready[i] <= mutate_after else "MUTATED"
                    latest[year, team, p] = role, ready[i]
        # Panel omits the first three team games and sorts IDs within a group.
        lo, hi = np.searchsorted(d["cut"], [cut, cut + 1])
        for i in range(lo, hi):
            role, release = latest[d["year"][i], d["team"][i], d["pid"][i]]
            require(release <= cut, "late position")
            roles.append(role)
    require(len(roles) == len(d["y"]), "position mismatch")
    return np.asarray(roles)


def competition(d, role):
    encoded = np.where(np.isin(role, ROLES), role, "other")
    own = encoded[:, None] == np.array([*ROLES, "other"])
    # Keep uncommon positions separate even when they share an indicator.
    _, group = np.unique(np.rec.fromarrays([d["c"], role]), return_inverse=True)
    p, m = d["p"], d["m"]
    z = np.column_stack(
        (
            np.ones(len(p)),
            p,
            p * m,
            d["last"],
            p * m - d["average"],
            p * (1 - p) * m**2,
            p * (m >= 50),
            p * (d["last"] == 0),
        )
    )
    return own, peer_totals(group, z)


def compare(d, pred, years_to_score=range(2022, 2026)):
    use = np.isin(d["year"], list(years_to_score))
    losses = {k: (v - d["y"]) ** 2 for k, v in pred.items()}
    refs = ("W214", "position")
    years = {
        str(y): {k: v[d["year"] == y].mean() for k, v in losses.items()} for y in years_to_score
    }
    out = {k: dict(delta=(losses["peers"] - losses[k])[use].mean()) for k in refs}
    data = dict(event=d["game"][use], cut=d["cut"][use], **{k: v[use] for k, v in losses.items()})

    def metrics(a):
        yield np.ones(len(a["cut"]))
        for k in refs:
            yield a["peers"] - a[k]

    for key, draws, n in resample(data, metrics):
        for i, k in enumerate(refs):
            out[k][key] = dict(clusters=n, interval=interval(draws[:, i + 1] / draws[:, 0], 8))
    passed = all(
        all(r["peers"] < r[k] for r in years.values())
        and all(out[k][key]["interval"][1] < 0 for key in ("game", "week"))
        for k in refs
    )
    return dict(
        n=int(use.sum()),
        years=years,
        means={k: v[use].mean() for k, v in losses.items()},
        tests=out,
        passed=bool(passed),
    )


def run():
    require(checksum(HERE / "transfer.md") == TRANSFER, "protocol drift")
    ROOT.mkdir(parents=True, exist_ok=True)
    path = HERE.parent / "memory/units.json"
    pins = json.loads(path.read_text())["results"]
    records = nfl.load()
    pos = positions()
    results = {}
    for unit, name in enumerate(nfl.UNITS):
        for lag in (48, 96):
            key = name + str(lag)
            d = nfl.panel(records, unit, lag)
            role = history(d, records, pos, unit, lag)
            pivot = np.median(d["cut"][d["year"] == 2024])
            alt = history(d, records, pos, unit, lag, mutate_after=pivot)
            early = d["cut"] <= pivot
            np.testing.assert_array_equal(alt[early], role[early])
            require((alt != role).any(), "ineffective position test")
            own, x = competition(d, role)
            base = np.split(signals(d), 2, axis=1)[0]
            ref, _ = nfl.predict(d)
            pred = {}
            for arm, features in dict(
                W214=base,
                position=np.column_stack((base, own)),
                peers=np.column_stack((base, own, x)),
            ).items():
                pred[arm] = adjusted(d, ref, features)
                print(key, arm, flush=True)
            r = compare(d, pred)
            require(r["means"]["W214"] == pins[key]["player"]["primary"]["model"], "W214 drift")
            r.update(unchanged=int(early.sum()), changed=int((alt != role).sum()))
            results[key] = r
            print(key, r["means"], r["passed"], flush=True)
    write(ROOT / "nfl.json", dict(plan=TRANSFER, baseline=checksum(path), results=results))


if __name__ == "__main__":
    run()
