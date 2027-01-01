"""W521–530. Incremental game forecast from coupled opportunity and success counts."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.conversion import tennis
from research.reconcile import fixtures, outcome, transfer
from research.stages.paired import compare
from research.trust.margins import anchors
from research.universal import tour
from research.walkforward.clock import monday
from statseye.offset import OddsUpdate
from statseye_lab.orderstats import likelihood_ratios, order_laws, superiority

from .grade import convert, weights
from .source import HERE, ROOT, inputs

PLAN = "68bb699478179d2bf63896d0afe2ee50b487d1df8c801d07abc0b644a05ab093"
PAIRS = [
    ("coupled_" + m, k + "_" + m)
    for k in ("opening", "price", "independent")
    for m in ("brier", "log")
]


def join(name, d):
    if name == "extra":
        raw, _ = fixtures.load()
        use = raw["valid"] & (raw["year"] > 2023)
        frame = {k: v[use] for k, v in raw.items()}
        for k in ("event", "cut", "ready", "year"):
            np.testing.assert_array_equal(frame[k], d[k])
        np.testing.assert_array_equal(frame["shots"], np.stack((d["a"], d["b"]), axis=2))
        prices = []
        for col in ("Avg", "AvgC"):
            ok = outcome.valid(frame[col])
            p = np.full((len(ok), 3), np.nan)
            p[ok] = anchors(frame[col][ok])["average"]
            prices.append(p)
        return dict(
            d,
            opening=prices[0],
            close=prices[1],
            y=frame["y"],
            B365=frame["B365"],
            B365C=frame["B365C"],
        )
    rows = {q.key.event: (q, r, op, cl, ret) for q, r, op, cl, ret in tour.read(name)}
    raw, _ = tennis.load(name)
    who = raw["who"][raw["test"]].reshape(-1, 2)
    op, cl, y, retired = [], [], [], []
    for i, key in enumerate(d["event"]):
        q, r, open_p, close_p, ret = rows[key]
        require(
            q.data["participants"] == who[i].tolist()
            and q.at.timestamp() == d["cut"][i]
            and int(r.at.timestamp()) == d["ready"][i]
            and r.outcome in ("home", "away"),
            "unmatched tennis",
        )
        y.append(int(r.outcome == "home"))
        retired.append(ret)
        op.append(open_p)
        cl.append(close_p)

    def pair(values):
        p = np.array(values, dtype=float)
        return np.column_stack((1 - p, p))

    return dict(d, opening=pair(op), close=pair(cl), y=np.array(y), retired=np.array(retired))


def features(d, f, lag, negative):
    pre = "lag_" if lag else ""
    x = f[pre + "a"].transpose(1, 0, 2)
    curves = f[pre + "curve"].transpose(1, 0, 2)
    laws = [order_laws(p) for p in x]
    after = [convert(law, 1 - r if negative else r) for law, r in zip(laws, curves, strict=True)]
    w = weights(likelihood_ratios(*laws, *d["a"].T), monday(d["cut"]), d["ready"] + lag)

    def design(weight):
        return (-1 if negative else 1) * np.column_stack(
            [superiority(*v, weight) for v in (laws, after)]
        )

    return dict(independent=design(0), coupled=design(w))


def forecast(base, y, x, week, ready, limit=0.25):
    require((ready > week).all(), "premature result")
    last = base.shape[1] - 1
    decisive = (y == 0) | (y == last)
    mass = base[:, 0] + base[:, last]
    prior = base[:, last] / mass
    balance = (2 * prior - 1)[:, None]
    design = dict(
        price=balance,
        independent=np.hstack((balance, x["independent"])),
        coupled=np.hstack((balance, x["coupled"])),
        counts=x["coupled"],
    )
    pred = {"opening": base}
    for k, features in design.items():
        p = prior if k != "counts" else np.full(len(base), 0.5)
        q = base.copy()
        for t in np.unique(week):
            train = (ready <= t) & decisive
            ix = week == t
            model = OddsUpdate.fit(
                p[train],
                features[train],
                y[train] == last,
                penalty=25,
                limit=limit if k != "counts" else 3.0,
            )
            z = model.predict(p[ix], features[ix])
            q[ix, 0] = mass[ix] * (1 - z)
            q[ix, last] = mass[ix] * z
        np.testing.assert_allclose(q.sum(1), 1, atol=1e-12, rtol=0)
        pred[k] = q
    return pred


def losses(y, p):
    return dict(
        brier=0.5 * ((np.eye(p.shape[1])[y] - p) ** 2).sum(1), log=-np.log(p[np.arange(len(y)), y])
    )


def run(name):
    print(name, flush=True)
    raw, f = inputs(name)
    joined = join(name, raw)
    use = np.isfinite(joined["opening"]).all(1)
    d = {k: v[use] for k, v in joined.items() if k != "unpaired"}
    base = d["opening"]
    y = d["y"]
    week = monday(d["cut"])
    predictions = {}
    for lag, key in ((0, "normal"), (172800, "delay")):
        x = {k: v[use] for k, v in features(raw, f, lag, name != "extra").items()}
        pred = forecast(base, y, x, week, d["ready"] + lag)
        if not lag:
            pivot = np.median(week)
            future = d["ready"] > pivot
            altered = forecast(
                base, np.where(future, (y + 1) % base.shape[1], y), x, week, d["ready"]
            )
            other = forecast(
                base[:, ::-1],
                base.shape[1] - 1 - y,
                {k: -v for k, v in x.items()},
                week,
                d["ready"],
            )
            for k, v in pred.items():
                np.testing.assert_allclose(v, other[k][:, ::-1], atol=1e-10, rtol=0)
                np.testing.assert_array_equal(v[week <= pivot], altered[k][week <= pivot])
                if k != "opening":
                    require((v != altered[k]).any(), "inactive outcome perturbation")
        predictions[key] = pred
    values = {
        arm: {k + "_" + m: v for k, p in pred.items() for m, v in losses(y, p).items()}
        for arm, pred in predictions.items()
    }

    def summary(mask):
        return dict(
            n=int(mask.sum()),
            scores={k: float(v[mask].mean()) for k, v in values["normal"].items()},
        )

    out = {}
    pools = transfer.windows(d) if name == "extra" else [("all", np.ones(len(y), bool), d)]
    for k, mask, frame in pools:
        seen = mask & np.isfinite(d["close"]).all(1)
        balance = base[:, -1] / (base[:, 0] + base[:, -1])
        tests = compare(frame, mask, values, PAIRS, 24)
        subset = summary(mask)
        out[k] = dict(
            all=subset,
            tests=tests,
            balanced=summary(mask & (balance >= 0.4) & (balance <= 0.6)),
            matched=summary(seen),
            closing={j: float(v.mean()) for j, v in losses(y[seen], d["close"][seen]).items()},
        )
        if name == "extra":
            out[k]["paper"] = outcome.paper(d, mask, predictions["normal"])
        else:
            out[k]["completed"] = summary(mask & ~d["retired"])
        print(k, subset["n"], [j for j, v in tests.items() if v["passed"]], flush=True)
    return dict(no_open=int((~use).sum()), samples=out)


if __name__ == "__main__":
    require(checksum(HERE / "winner.md") == PLAN, "plan drift")
    write(
        ROOT / "winner.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "grade.json"),
            results={k: run(k) for k in ("atp", "wta", "extra")},
        ),
    )
