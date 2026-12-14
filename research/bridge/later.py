"""Apply the frozen spread models to the next two recorded dates."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS
from research.flow.features import LEADS

from .evaluate import signals, simulate
from .freeze import apply
from .ladder import snapshot, task
from .meta import HERE, ROOT, save


def one(d, lead, delay, model):
    """Forecast a single decision. Require a prefix with no later observations."""
    require(lead in LEADS and d["spread"].shape[0] == len(d["cut"]) == 1, "wrong question")
    boundary = 30 - lead - delay
    for k in ("spread", "winner"):
        b = d[k][:, :, OFFSETS > boundary]
        require(
            not (b[..., 4] == 1).any() and not np.isfinite(b[..., :2]).any(), "future observations"
        )
    state = snapshot(d, delay)
    if not np.isfinite(state["start"][state["lead"] == lead, :-2]).any():
        return {}
    q, _ = task(d, state, False)
    use = q["lead"] == lead
    pred = apply(q, model)
    return {
        int(i): {k: float(v[j]) for k, v in pred.items()} for j, i in enumerate(q["i"]) if use[j]
    }


def parity(d, q, p, delay, model):
    n = 0
    worst = 0
    for i in range(len(d["cut"])):
        for lead in LEADS:
            short = {k: v[i : i + 1].copy() for k, v in d.items()}
            for k in ("paid", "win"):
                short[k].fill(np.nan)
            for k in ("spread", "winner"):
                short[k][:, :, OFFSETS > 30 - lead - delay] = np.nan
            row = one(short, lead, delay, model)
            ids = np.flatnonzero((q["lead"] == lead) & (q["game"] == i))
            require(len(row) == len(ids), "coverage mismatch")
            for j in ids:
                k = q["i"][j] % d["level"].shape[1]
                worst = max(worst, max(abs(p[a][j] - row[k][a]) for a in p))
                n += 1
    require(n == len(q["time"]) and worst < 1e-12, "live mismatch")
    return dict(n=n, max_error=float(worst))


def metrics(q, p, mask):
    y = q["future"][:, 0]
    use = mask & np.isfinite(y)
    return dict(
        n=int(use.sum()),
        missing=int((mask & ~use).sum()),
        mse={k: float(np.mean(((v[use] - y[use]) * 100) ** 2)) for k, v in p.items()},
    )


def outcomes(q, p, paid, mask):
    idx = mask & (q["lead"] == 30)
    y = paid[q["i"][idx], 0, 0]
    g = q["game"][idx]
    r = {}
    for k, v in p.items():
        errors = (v[idx] - y) ** 2
        r[k] = dict(
            brier=float(errors.mean()),
            equal_game=float(np.mean([errors[g == a].mean() for a in np.unique(g)])),
        )
    return dict(n=len(g), games=len(np.unique(g)), scores=r)


def main():
    ref = json.loads((HERE / "extra.json").read_text())
    for k, path in [
        ("panel", ROOT / "later.npz"),
        ("model", HERE / "frozen.json"),
        ("games", ROOT / "later_games.json"),
        ("raw", ROOT / "later_sources.json"),
    ]:
        require(checksum(path) == ref[k], "drift " + k)
    models = json.loads((HERE / "frozen.json").read_text())["models"]
    with np.load(ROOT / "later.npz") as f:
        d = dict(f)
    results = {}
    for key, model in models.items():
        delay = int(key)
        q, raw = task(d, snapshot(d, delay), False)
        p = apply(q, model)
        check = parity(d, q, p, delay, model)
        orders, best = signals(q, 0, p["linked"])
        out = dict(
            check=check,
            best=best,
            execution={
                f"lag{lag}_volume{int(v)}": simulate(raw, q, 0, orders, lag, v)
                for lag in (1, 3)
                for v in (False, True)
            },
        )
        for name, use in [("combined", np.ones(len(q["i"]), bool))] + [
            (str(dt), q["date"] == dt) for dt in np.unique(q["date"])
        ]:
            row = dict(
                all=metrics(q, p, use),
                tight=metrics(q, p, use & q["tight"]),
                exact=metrics(q, p, use & q["exact"]),
                outcome=outcomes(q, p, raw["paid"], use),
                outcome_tight=outcomes(q, p, raw["paid"], use & q["tight"]),
            )
            out[name] = row
            print(key, name, row["all"], len(orders))
        results[key] = out
    gate = all(
        row[str(dt)]["all"]["mse"]["linked"] < row[str(dt)]["all"]["mse"][k]
        for row in results.values()
        for dt in np.unique(q["date"])
        for k in ("own", "carry")
    )
    save("later", dict(pin=checksum(HERE / "extra.json"), gate=gate, results=results))


if __name__ == "__main__":
    main()
