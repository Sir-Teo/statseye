"""W250–252. Share selected effects with per-sport scaling and explicit release clocks."""

import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.crossclock.archive import HERE as PREVIOUS
from research.crossclock.archive import ROOT as ARCHIVE
from research.crossclock.hockey import verify
from research.crossclock.totals import data, features, forecasts
from research.walkforward.clock import monday
from statseye.sharing import LinearForecast, SharedRidge

HERE = Path(__file__).parent
ROOT = Path(".data/sharing")
PLAN = "157dad0e3e7bcc67094ef7065b5b5bd2fb53f7e960011b16e14aec61ce334a44"
FREEZE = 1797012000
ARMS = ("all", "moves")
MODELS = ("own", "local", "pooled", "all", "moves", "all_control", "moves_control")


def history():
    require(checksum(HERE / "plan.md") == PLAN, "protocol drift")
    verify()
    raw = data()
    path = ARCHIVE / "hockey.npz"
    require(
        checksum(path) == json.loads((PREVIOUS / "hockey.json").read_text())["panel"], "NHL drift"
    )
    with np.load(path) as f:
        raw["nhl"] = dict(f)
    return raw


def subset(league, events):
    return np.array(
        [int(hashlib.sha256(f"{league}:{e}".encode()).hexdigest(), 16) % 10 for e in events]
    )


def panels(raw, delay):
    out = {}
    for s, d in raw.items():
        a = features(d, delay)
        a["bucket"] = subset(s, d["event"])[a["game"]]
        out[s] = a
    return out


class Fit:
    def __init__(self, table, target, bucket):
        k = table[target]["linked"].shape[1]
        require(k == 46, "schema drift")
        self.target = target
        self.bucket = bucket
        self.joint = SharedRidge(k)
        self.pool = SharedRidge(k)
        self.own = SharedRidge(10)
        self.movement = np.isin(np.arange(k), [4, 5, 6, 16, 17, 18])
        self.previous = -1
        self.games = set()

    def advance(self, table, boundary):
        require(boundary > self.previous, "repeated update")
        for s, a in table.items():
            use = (
                (a["release"] > self.previous)
                & (a["release"] <= boundary)
                & np.isfinite(a["future"][:, 0])
            )
            if s == self.target and self.bucket is not None:
                use &= a["bucket"] == self.bucket
            require((a["time"][use] < a["release"][use]).all(), "invalid label clock")
            x = a["linked"][use]
            y = a["future"][use, 0] - a["base"][use]
            self.joint.update(s, x, y)
            self.pool.update("pool", x, y)
            if s == self.target:
                self.own.update(s, a["own"][use], y)
                self.games.update(a["game"][use].tolist())
        self.previous = boundary

    def export(self):
        s = self.target
        models = dict(
            pooled=self.pool.freeze(coupling=0)["pool"],
            own=self.own.freeze(coupling=0)[s],
            local=self.joint.freeze(coupling=0)[s],
        )
        for k, mask in (("all", None), ("moves", self.movement)):
            for flag in (False, True):
                models[k + ("_control" if flag else "")] = self.joint.freeze(
                    shared=mask, control=flag
                )[s]
        return dict(
            domain=s,
            boundary=int(self.previous),
            counts=self.joint.counts,
            games=len(self.games),
            models={k: asdict(v) for k, v in models.items()},
        )


def predict(a, model, ix):
    require((a["time"][ix] >= model["boundary"]).all(), "fit after issue")
    q = a["base"][ix]
    p = dict(carry=q.copy())
    for k, m in model["models"].items():
        x = a["own" if k == "own" else "linked"][ix]
        delta = LinearForecast(m["intercept"], tuple(m["slopes"])).predict(x)
        p[k] = np.clip(q + np.clip(delta, -0.05, 0.05), 0, 1)
    return p


def replay(table, s, bucket, first):
    fit = Fit(table, s, bucket)
    a = table[s]
    weeks = monday(a["time"])
    test = weeks >= first + 14 * 86400
    p = {k: np.full_like(a["base"], np.nan) for k in ("carry", *MODELS)}
    audit = {}
    for boundary in np.unique(weeks[test]):
        use = weeks == boundary
        fit.advance(table, boundary)
        require(not fit.games.intersection(a["game"][use]), "same game leakage")
        model = fit.export()
        audit[str(boundary)] = {k: model[k] for k in ("counts", "games")}
        for k, v in predict(a, model, use).items():
            p[k][use] = v
    require(all(np.array_equal(np.isfinite(v), test) for v in p.values()), "missing forecast")
    fit.advance(table, FREEZE)
    return p, audit, fit.export()


def freeze():
    raw = history()
    first = max(d["cut"].min() + 1800 for d in raw.values())
    models = {}
    controls = {}
    for delay in (0, 1):
        table = panels(raw, delay)
        base, _ = forecasts(table, first)
        require(all(a["release"].max() <= FREEZE for a in table.values()), "unreleased training")
        pivot = np.median(np.unique(np.concatenate([a["time"] for a in table.values()])))
        changed = {}
        for s, a in table.items():
            future = a["future"].copy()
            future[a["release"] > pivot] = 0.79
            changed[s] = dict(a, future=future)
        for s, a in table.items():
            for tag, bucket in (("full", None), ("limited", 0)):
                p, audit, model = replay(table, s, bucket, first)
                check, _, _ = replay(changed, s, bucket, first)
                before = a["time"] <= pivot
                for k, v in p.items():
                    np.testing.assert_array_equal(v[before], check[k][before])
                    if k != "carry":
                        require((abs(v - check[k]) > 1e-9).any(), "ineffective label flip")
                    if tag == "full" and k in base[s]:
                        np.testing.assert_allclose(v, base[s][k], rtol=0, atol=1e-11)
                key = f"{delay}_{s}_{tag}"
                path = ROOT / (key + ".npz")
                np.savez_compressed(path, **p)
                models[key] = model
                controls[key] = dict(
                    audit=audit,
                    pivot=pivot,
                    unchanged=int((before & np.isfinite(p["local"])).sum()),
                    predictions=checksum(path),
                )
                print(key, model["games"], model["counts"][s], flush=True)
    source = {
        f: checksum(PREVIOUS / (f + ".json"))
        for f in ("archive", "football", "hockey", "replication")
    }
    path = ROOT / "coefficients.json"
    write(path, models)
    write(
        ROOT / "freeze.json",
        dict(
            plan=PLAN,
            source=source,
            coefficients=checksum(path),
            controls=controls,
            code={
                str(p.resolve().relative_to(Path.cwd())): checksum(p)
                for p in (HERE / "walk.py", Path("src/statseye/sharing.py"), PREVIOUS / "totals.py")
            },
        ),
    )


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    freeze()
