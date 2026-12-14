"""W228. Reconcile result and goal prices with a rolling soccer score forecast."""

import csv
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

import numpy as np
from scipy.special import gammainccinv

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.teamplay.transfer import GRID, PIN, fixtures, forecast, poisson
from statseye.evidence import reconcile_events

from .roles import HERE, ROOT

H, A = np.meshgrid(GRID, GRID, indexing="ij")
MASK = np.stack([H > A, H == A, H < A, H + A > 2])
SIGN = np.sign(H - A)


def prices():
    out = {}
    for line in PIN.read_text().splitlines():
        digest, name = line.split()
        path = Path(".data/universal") / name
        require(checksum(path) == digest, "price source drift")
        if path.stem.split("-")[1] < "2324":
            continue
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                raw = [r["Avg" + k] for k in ("H", "D", "A", ">2.5", "<2.5")]
                if not all(raw):
                    continue
                odds = np.asarray(raw, float)
                require((odds > 1).all() and np.isfinite(odds).all(), "invalid decimal price")
                p = 1 / odds
                day = (datetime.strptime(r["Date"], "%d/%m/%Y").date() - date(1970, 1, 1)).days
                key = f"{r['Div']}/{day}/{r['HomeTeam']}/{r['AwayTeam']}"
                require(key not in out, "duplicate price")
                out[key] = np.r_[p[:3] / p[:3].sum(), p[3] / p[3:].sum()]
    return out


def simple(q):
    # Solve P(Poisson(rate) <= 2) = 1-q[3] and P(H>A)-P(A>H)=q[0]-q[2].
    rate = gammainccinv(3, 1 - q[3])
    low, high = 0.0, rate
    for _ in range(36):
        mu = (low + high) / 2
        mass = np.outer(poisson(mu), poisson(rate - mu))
        if (mass * SIGN).sum() < q[0] - q[2]:
            low = mu
        else:
            high = mu
    return mass


def grade(p, q, y):
    h, a = y
    label = 0 if h > a else 1 if h == a else 2
    out = dict(result=-np.log(q[label]), over=(q[3] - int(h + a > 2)) ** 2)
    if p is not None:
        cdf = np.stack([p.sum(1), p.sum(0)]).cumsum(1)
        out.update(exact=-np.log(p[h, a]), team=((cdf - (GRID >= y[:, None])) ** 2).sum() / 2)
    return out


def run():
    d, missing = fixtures()
    book = prices()
    eligible = d["season"] >= "2324"
    use = eligible & np.isin(d["event"], list(book))
    base = forecast(d)[use, :, 2]
    late = forecast(d, 4)[use, :, 2]
    panel = {k: v[use] for k, v in d.items()}
    panel["cut"] = panel["day"] * 86400
    losses = defaultdict(lambda: defaultdict(list))
    worst = 0.0
    for event, goals, rates, delayed in zip(
        panel["event"], panel["goals"], base, late, strict=True
    ):
        y = goals.sum(1)
        q = book[event]
        prior = np.outer(*map(poisson, rates))
        alt = np.outer(*map(poisson, delayed))
        implied = simple(q)
        worst = max(
            worst, abs((implied * SIGN).sum() - (q[0] - q[2])), abs(implied[MASK[3]].sum() - q[3])
        )
        models = dict(raw=None, prior=prior, simple=implied)
        for k, p, keep in (
            ("all", prior, slice(None)),
            ("result", prior, slice(3)),
            ("total", prior, slice(3, None)),
            ("market_fit", implied, slice(None)),
            ("delayed", alt, slice(None)),
        ):
            models[k] = reconcile_events(p, MASK[keep], q[keep], 0.01).mass
        for k, p in models.items():
            prob = q if p is None else (MASK * p).sum((1, 2))
            for metric, value in grade(p, prob, y).items():
                losses[metric][k].append(value)
    require(worst < 1e-7, "infeasible market locations")
    results = {}
    for metric, arms in losses.items():
        v = {k: np.array(vals) for k, vals in arms.items()}
        pairs = [("all", k) for k in v if k != "all"] + [
            ("market_fit", "simple"),
            ("delayed", "prior"),
        ]
        if "raw" in v:
            pairs.append(("market_fit", "raw"))
        means = {k: a.mean() for k, a in v.items()}
        print(metric, means, flush=True)
        splits = {}
        if metric == "exact":
            for group in ("season", "league"):
                for name in np.unique(panel[group]):
                    ix = panel[group] == name
                    splits[name] = dict(
                        n=int(ix.sum()), means={k: a[ix].mean() for k, a in v.items()}
                    )
        results[metric] = dict(means=means, tests=paired(panel, v, pairs), splits=splits)
    write(
        ROOT / "transfer.json",
        dict(
            plan=checksum(HERE / "transfer.md"),
            source=checksum(PIN),
            missing_halves=missing,
            eligible=int(eligible.sum()),
            n=int(use.sum()),
            max_residual=worst,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
