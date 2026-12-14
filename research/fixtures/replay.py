"""Chronological team histories and annual, held-out-division scores."""

import json
from dataclasses import replace

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.trust.transfer import load, normalize, price, ridge

from .archive import HERE, ROOT, TRUST, save
from .teams import DAY, PROVIDERS, Form, Game, correct, probabilities, regressors

PIVOT = 1735689600
SPEC = dict(
    books=[0, 1, 2, 3],
    goals=list(range(6)),
    history=[0, 1, 2, 3, 6, 7, 8],
    full=list(range(9)),
    outcome_fit=list(range(9)),
)


def archive():
    pin = json.loads((HERE / "archive.json").read_text())
    file = ROOT / "scores.jsonl"
    require(
        pin["file"] == checksum(file) and pin["fixtures"] == checksum(TRUST / "fixtures.json"),
        "archive drift",
    )
    return [Game(**json.loads(row)) for row in file.read_text().splitlines()]


def design(d, games, days=7, frozen=False):
    require(days > 0, "feedback lag")
    form = Form()
    x = np.empty((len(d["tip"]), 3, 9))
    independent = np.empty((len(x), 3))
    cursor = 0
    start = {yr: int(d["tip"][d["year"] == yr].min()) for yr in np.unique(d["year"])}
    for i in np.argsort(d["tip"], kind="stable"):
        t = int(d["tip"][i])
        boundary = (start[d["year"][i]] if frozen else t) - days * DAY
        while cursor < len(games) and games[cursor].tip <= boundary:
            form.learn(games[cursor])
            cursor += 1
        require(cursor == 0 or games[cursor - 1].tip <= boundary, "future state")
        f = form.features(d["league"][i], d["home"][i], d["away"][i], t)
        q = probabilities(d["Avg"][i])
        quotes = {s: probabilities(d[s][i]) for s in PROVIDERS}
        x[i] = np.array(regressors(q, quotes, f)).T
        independent[i] = np.mean(f["goals"], axis=0)
    return x, independent


def predict(d, x, independent):
    q = price(d["Avg"])
    close = price(d["AvgC"])
    actual = np.eye(3)[d["y"]]
    output = {k: np.full_like(q, np.nan) for k in SPEC}
    output["independent"] = independent
    audit = {}
    for year in range(2024, 2028):
        fit = (d["year"] < year) & d["source"]
        use = (d["year"] == year) & ~d["source"]
        require(d["tip"][fit].max() + 14 * DAY < d["tip"][use].min() - 1800, "season overlap")
        terms = {}
        for name, cols in SPEC.items():
            target = actual if name == "outcome_fit" else close
            z = x[:, :, cols]
            valid = fit & np.isfinite(target[:, 0])
            beta = ridge(z[valid], target[valid] - q[valid], 20 if name == "outcome_fit" else 1)
            terms[name] = beta.tolist()
            delta = np.clip(z[use] @ beta, -0.05, 0.05)
            output[name][use] = normalize(np.maximum(1e-6, q[use] + delta))
        audit[str(year)] = dict(
            train=int(fit.sum()), cut=int(d["tip"][fit].max() + 7 * DAY), coef=terms
        )
    return output, audit


def control(d, games, x, pred):
    altered = [
        replace(g, hg=g.ag + 1, ag=0, early=(0.20, 0.15, 0.65), close=(0.25, 0.25, 0.50))
        if g.tip + 7 * DAY > PIVOT
        else g
        for g in games
    ]
    alt, independent = design(d, altered)
    prev = d["tip"] <= PIVOT
    require(np.array_equal(x[prev], alt[prev]), "history leak")
    other = {
        **d,
        "y": np.where(d["tip"] + 7 * DAY > PIVOT, (d["y"] + 1) % 3, d["y"]),
        "AvgC": np.where((d["tip"] + 7 * DAY > PIVOT)[:, None], d["AvgC"][:, ::-1], d["AvgC"]),
    }
    stress, _ = predict(other, alt, independent)
    test = (d["year"] >= 2024) & ~d["source"]
    earlier = prev & test
    for k, v in pred.items():
        require(np.array_equal(stress[k][earlier], v[earlier]), "forecast leak")
    changed = int(((np.max(abs(stress["full"] - pred["full"]), axis=1) > 1e-12) & test).sum())
    require(changed > 0, "weak perturbation")
    return dict(
        prior=int(earlier.sum()),
        pending=int((earlier & (d["tip"] + 7 * DAY > PIVOT)).sum()),
        changed=changed,
    )


def evaluate(d, mask, pred, kind):
    target = price(d["AvgC"]) if kind == "close" else np.eye(3)[d["y"]]
    use = mask & np.isfinite(target).all(1)
    y = target[use]
    year = d["year"][use]
    league = d["league"][use]
    group, w = weeks(year, d["tip"][use] - 1800)
    n = np.bincount(group)
    v = {k: p[use] for k, p in pred.items()}
    require(
        all(
            np.isfinite(p).all() and (p > 0).all() and np.allclose(p.sum(1), 1) for p in v.values()
        ),
        "invalid forecast",
    )
    sq = {k: 0.5 * ((p - y) ** 2).sum(1) for k, p in v.items()}
    logloss = (
        {k: float(-np.mean((np.log(p) * y).sum(1))) for k, p in v.items()}
        if kind == "outcome"
        else None
    )
    rows = {}
    for k, value in sq.items():
        if k == "books":
            continue
        diff = value - sq["books"]
        boot = w @ np.bincount(group, weights=diff) / (w @ n)
        by_league = {str(item): float(diff[league == item].mean()) for item in np.unique(league)}
        rows[k] = dict(
            mean=float(value.mean()),
            delta=float(diff.mean()),
            simultaneous=np.quantile(boot, [0.0025, 0.9975]).tolist(),
            by_league=by_league,
            improved=sum(x < 0 for x in by_league.values()),
            by_season={str(item): float(diff[year == item].mean()) for item in np.unique(year)},
        )
    return dict(
        n=len(y), weeks=len(n), books=float(sq["books"].mean()), log_loss=logloss, models=rows
    )


def main():
    d = load()
    games = archive()
    ref = json.loads((TRUST / "transfer.json").read_text())
    x, ind = design(d, games)
    pred, fits = predict(d, x, ind)
    verify = control(d, games, x, pred)
    eligible = (d["year"] >= 2024) & ~d["source"]
    q = price(d["Avg"])
    for name in ("full", "outcome_fit"):
        portable = np.stack(
            [
                correct(q[i], x[i].T, fits[str(d["year"][i])]["coef"][name])
                for i in np.flatnonzero(eligible)
            ]
        )
        err = float(np.max(abs(portable - pred[name][eligible])))
        require(err < 1e-12, "portable mismatch")
        verify[name + "_max_error"] = err
    for k, args in [("delayed", dict(days=14)), ("frozen", dict(frozen=True))]:
        pred[k] = predict(d, *design(d, games, **args))[0]["full"]
    reports = {}
    for name, mask in [("main", d["year"] <= 2026), ("partial", d["year"] == 2027)]:
        reports[name] = {}
        for kind in ("close", "outcome"):
            row = evaluate(d, eligible & mask, pred, kind)
            target = ref["results"][name][kind]
            require(
                row["n"] == target["n"]
                and abs(row["books"] - target["models"]["books"]["score"]) < 1e-12,
                "W29 baseline",
            )
            reports[name][kind] = row
            print(
                name,
                kind,
                row["books"],
                {k: round(v["delta"], 8) for k, v in row["models"].items()},
                flush=True,
            )
    passed = all(
        reports["main"][k]["models"][m]["simultaneous"][1] < 0
        and reports["partial"][k]["models"][m]["delta"] < 0
        for k in ("close", "outcome")
        for m in ("full", "delayed")
    )
    save(
        "replay",
        dict(
            plan=checksum(HERE / "plan.md"),
            reference=checksum(TRUST / "transfer.json"),
            archive=checksum(HERE / "archive.json"),
            audit=verify,
            fits=fits,
            results=reports,
            gate=passed,
        ),
    )


if __name__ == "__main__":
    main()
