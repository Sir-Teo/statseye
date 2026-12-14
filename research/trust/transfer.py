"""Frozen cross-division transfer. Fit earlier seasons in five source leagues only."""

import json

import numpy as np
from scipy.special import ndtr, ndtri

from research.arena.data import checksum, require
from research.arena.metrics import weeks

from .data import HERE, ROOT, save
from .pool import validate

NAMES = ("close_fit", "outcome_fit", "structure", "books", "power")
TARGETS = ("close", "outcome")


def normalize(a):
    return a / a.sum(axis=1, keepdims=True)


def price(a):
    use = np.isfinite(a).all(1) & (a > 1).all(1)
    out = np.full(a.shape, np.nan)
    out[use] = normalize(1 / a[use])
    return out


def design(d, q):
    draw = np.array([-1 / 3, 2 / 3, -1 / 3])
    side = np.array([-1.0, 0.0, 1.0])
    sharp = q * (np.log(q) - (q * np.log(q)).sum(1, keepdims=True))
    line = price(d["sides"])[:, 1]
    loc = ndtr(ndtri(line) - d["handicap"] / 1.65)
    offset = np.where(np.isfinite(loc), loc - (q[:, 2] + q[:, 1] / 2), 0)
    total = np.nan_to_num(price(d["goals"])[:, 0] - 0.5)
    base = np.stack(
        [sharp, np.broadcast_to(draw, q.shape), offset[:, None] * side, total[:, None] * draw],
        axis=2,
    )
    books = np.stack([np.nan_to_num(price(d[k]) - q) for k in ("B365", "BW", "PS", "Max")], axis=2)
    return dict(structure=base, books=books, full=np.concatenate((base, books), axis=2))


def ridge(x, y, penalty):
    m = x.reshape(-1, x.shape[-1])
    return np.linalg.solve(m.T @ m + penalty * np.eye(m.shape[1]), m.T @ y.ravel())


def forecast(d):
    q = price(d["Avg"])
    validate(q)
    x = design(d, q)
    end = price(d["AvgC"])
    targets = {"outcome_fit": np.eye(3)[d["y"]], "close_fit": end}
    out = {k: np.full_like(q, np.nan) for k in NAMES}
    audit = {}
    for year in range(2024, 2028):
        use = (d["year"] == year) & ~d["source"]
        train = (d["year"] < year) & d["source"]
        latest = int(d["tip"][train].max() + 43200)
        first = int(d["tip"][use].min() - 1800)
        require(latest < first, "overlapping seasons")
        audit[str(year)] = dict(
            issued=int(use.sum()),
            latest_release=latest,
            first_cut=first,
            training=int(train.sum()),
            training_close=int((train & np.isfinite(end[:, 0])).sum()),
            coef={},
        )
        for k in NAMES[:-1]:
            z = x.get(k, x["full"])
            target = targets.get(k, end)
            fit = train & np.isfinite(target[:, 0])
            beta = ridge(z[fit], target[fit] - q[fit], 20 if k == "outcome_fit" else 1)
            audit[str(year)]["coef"][k] = beta.tolist()
            shift = np.clip(z[use] @ beta, -0.05, 0.05)
            out[k][use] = normalize(np.maximum(1e-6, q[use] + shift))
        out["power"][use] = normalize(q[use] ** 1.05)
    return out, audit


def controls(d, base):
    alt = dict(d)
    use = ~d["source"]
    alt["AvgC"] = np.where(use[:, None], np.nan, d["AvgC"])
    alt["y"] = np.where(use, (d["y"] + 1) % 3, d["y"])
    other, _ = forecast(alt)
    reverse = {**d, "handicap": -d["handicap"], "y": 2 - d["y"]}
    for k in ("sides", "Avg", "AvgC", "PS", "Max", "B365", "BW"):
        reverse[k] = d[k][:, ::-1]
    mirror, _ = forecast(reverse)
    scored = use & (d["year"] >= 2024)
    errors = []
    for k, p in base.items():
        validate(p[scored])
        require(np.array_equal(p[scored], other[k][scored]), "holdout affected prediction")
        errors.append(float(abs(p[scored] - mirror[k][scored, ::-1]).max()))
    require(max(errors) < 1e-12, "side leak")
    return dict(unchanged=int(scored.sum()), mirror_max=max(errors))


def evaluate(d, mask, pred, kind):
    q = price(d["Avg"])
    end = price(d["AvgC"])
    valid = np.isfinite(end[:, 0])
    if kind == "close":
        mask = mask & valid
    target = (end if kind == "close" else np.eye(3)[d["y"]])[mask]

    def score(p):
        return 0.5 * ((p[mask] - target) ** 2).sum(1)

    scores = {k: score(p) for k, p in dict(pred, market=q).items()}
    year = d["year"][mask]
    league = d["league"][mask]
    group, w = weeks(year, d["tip"][mask] - 1800)
    n = np.bincount(group)
    tail = 0.025 / (len(NAMES) * len(TARGETS))
    result = dict(n=len(year), weeks=len(n), market=float(scores["market"].mean()), models={})
    if kind == "outcome":
        result.update(
            closing_on_matched=float(score(end)[valid[mask]].mean()),
            market_on_matched=float(scores["market"][valid[mask]].mean()),
        )
    for k in NAMES:
        diff = scores[k] - scores["market"]
        delta = w @ np.bincount(group, weights=diff) / (w @ n)
        by_league = {str(v): float(diff[league == v].mean()) for v in np.unique(league)}
        result["models"][k] = dict(
            score=float(scores[k].mean()),
            delta=float(diff.mean()),
            simultaneous=np.quantile(delta, [tail, 1 - tail]).tolist(),
            improved=sum(v < 0 for v in by_league.values()),
            by_league=by_league,
            by_season={str(v): float(diff[year == v].mean()) for v in np.unique(year)},
        )
    return result


def load():
    pin = json.loads((HERE / "fixtures.json").read_text())
    path = ROOT / "football.npz"
    require(
        checksum(path) == pin["file"]
        and pin["plan"] == checksum(HERE / "transfer.md")
        and checksum(HERE / "football.json") == pin["sources"],
        "fixture drift",
    )
    with np.load(path) as f:
        return dict(f)


def main():
    d = load()
    pred, audit = forecast(d)
    verify = controls(d, pred)
    result = {}
    for name, season in [
        ("main", (d["year"] >= 2024) & (d["year"] <= 2026)),
        ("partial", d["year"] == 2027),
    ]:
        mask = season & ~d["source"]
        require(len(np.unique(d["league"][mask])) == 17, "league coverage")
        result[name] = {k: evaluate(d, mask, pred, k) for k in TARGETS}
        for k, v in result[name].items():
            print(name, k, v["n"], v["market"], v["models"]["close_fit"], flush=True)
    gates = {
        k: result["main"][k]["models"]["close_fit"]["simultaneous"][1] < 0
        and result["partial"][k]["models"]["close_fit"]["delta"] < 0
        for k in TARGETS
    }
    save(
        "transfer",
        dict(
            inputs=checksum(HERE / "fixtures.json"),
            gates=gates,
            audit=audit,
            controls=verify,
            results=result,
        ),
    )


if __name__ == "__main__":
    main()
