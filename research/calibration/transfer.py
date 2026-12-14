"""W65. Independent league histories, identical W62 settings, two reference models."""

import json
from datetime import UTC, datetime
from statistics import NormalDist

import numpy as np

from research.arena.data import checksum, require
from research.margins.condition import generate
from research.margins.model import compare
from research.margins.transfer import brier, grade, law_for
from research.trust.transfer import price
from research.universal.adaptive import NAMES, Mixture
from research.universal.data import RULES, SOCCER
from research.walkforward.clock import blocks, monday
from statseye import Scope
from statseye.core import canonical, digest
from statseye.online import Key, Question, Resolution, evaluate

from .common import HERE, ROOT, save
from .soccer import W29, fixtures
from .teams import calibrate, distributions

RULE = RULES[SOCCER[0]]
LAW = law_for(SOCCER[0])


def when(ts):
    return datetime.fromtimestamp(int(ts), UTC)


def ratings(d):
    league = d["league"]
    records = []
    keys = []
    issued = {}
    for i, t in enumerate(d["cut"]):
        home, away = str(d["home"][i]), str(d["away"][i])
        key = Key(Scope("soccer", league, str(d["year"][i])), f"{t}-{home}-{away}", "winner-30m")
        keys.append(key)
        records.append(
            Question(
                key,
                when(t),
                RULE.classes,
                dict(participants=[home, away], neutral=False),
                ordered=True,
            )
        )
        y = int(d["margin"][i])
        end = d["closing"][i]
        expected = (
            (RULE.scale * NormalDist().inv_cdf(end[2] + end[1] / 2))
            if np.isfinite(end).all()
            else None
        )
        records.append(
            Resolution(
                key,
                when(d["ready"][i]),
                RULE.classes[int(np.sign(y)) + 1],
                1,
                dict(margin=y, expected_margin=expected),
            )
        )
    run = evaluate(
        sorted(records, key=lambda r: r.at),
        lambda: Mixture(league, issued, rules=RULE),
        models=NAMES,
        version="w65-" + league,
    )
    d["x"] = np.array([issued[k][2] * RULE.scale for k in keys])
    d["original"] = np.array([run.forecasts[k].probabilities["price"] for k in keys])
    return digest(canonical([run.forecasts[k].forecast_id for k in keys]))


def expanding(d, nominal):
    # Equivalent to the expanding branch of ErrorModel with 100 prior errors.
    ss = 100.0 * nominal**2
    n = 100
    scales = np.empty(len(d["x"]))
    for _, ix, past in blocks(d["cut"], d["ready"]):
        for i in past:
            ss += (float(d["margin"][i]) - float(d["x"][i])) ** 2
            n += 1
        scales[ix] = np.sqrt(ss / n)
    return scales


def study(d):
    pin = ratings(d)
    p = distributions(d, LAW, expanding(d, LAW.scale))
    q, extra = calibrate(d, p)
    extra.update(forecasts=pin)
    year = d["year"]
    test = year >= 2024
    y = d["margin"]
    alt = np.empty_like(p)
    for t in np.unique(year[test]):
        use = year == t
        old = (year < t) & (d["ready"] < min(d["cut"][use]))
        forecast, _ = generate(LAW, d["x"][old], y[old], d["x"][use], d["original"][use])
        alt[use] = forecast["learned"]
    score = dict(
        year=year[test], week=monday(d["cut"][test]), league=np.full(test.sum(), d["league"])
    )
    for name, m in (("expanding", p), ("rank", q), ("conditional", alt)):
        for k, v in grade(m[test], y[test], True).items():
            score[name + "_" + k] = v
    for name in ("opening", "closing", "original"):
        score[name + "_brier"] = brier(d[name][test], y[test])
    np.testing.assert_allclose(
        score["conditional_brier"], score["original_brier"], atol=1e-12, rtol=0
    )
    return score, extra


def summary(d, use):
    pairs = {}
    for k in ("exact", "rps"):
        for control in ("expanding", "conditional"):
            pairs[control + "_" + k] = compare(
                d["week"][use], d[control + "_" + k][use], d["rank_" + k][use], 4, d["year"][use]
            )
    matched = use & np.isfinite(d["closing_brier"])
    scores = {
        k: float(d[k + "_brier"][matched].mean())
        for k in ("original", "opening", "closing", "expanding", "rank")
    }

    def detail(mask):
        return {k: float((d["rank_" + k.split("_")[1]] - d[k])[mask].mean()) for k in pairs}

    return dict(
        pairs=pairs,
        brier=scores,
        matched=int(matched.sum()),
        n=int(use.sum()),
        seasons={str(s): detail(use & (d["year"] == s)) for s in np.unique(d["year"][use])},
        leagues={str(k): detail(use & (d["league"] == k)) for k in np.unique(d["league"][use])},
        passed=bool(all(v["interval"][1] < 0 for v in pairs.values())),
    )


def main():
    pin = json.loads((HERE / "goals.json").read_text())
    path = ROOT / "goals.npy"
    require(
        pin["file"] == checksum(path) and pin["inputs"] == checksum(W29 / "fixtures.json"),
        "input drift",
    )
    raw = fixtures()
    margin = np.load(path)
    studies = []
    audits = {}
    for league in np.unique(raw["league"][~raw["source"]]):
        i = np.flatnonzero(raw["league"] == league)
        i = i[np.argsort(raw["tip"][i], kind="stable")]
        d = dict(
            league=str(league),
            cut=raw["tip"][i] - 1800,
            ready=raw["tip"][i] + 43200,
            year=raw["year"][i],
            margin=margin[i],
            home=raw["home"][i],
            away=raw["away"][i],
            closing=price(raw["AvgC"][i]),
            opening=price(raw["Avg"][i]),
        )
        scores, extra = study(d)
        studies.append(scores)
        audits[str(league)] = extra
        print(league, len(i), flush=True)
    require(len(studies) == 17, "wrong division count")
    pooled = {k: np.concatenate([s[k] for s in studies]) for k in studies[0]}
    reports = {
        k: summary(pooled, mask)
        for k, mask in [("full", pooled["year"] <= 2026), ("partial", pooled["year"] == 2027)]
    }
    for k, r in reports.items():
        print(k, r["pairs"], r["brier"], r["passed"])
    save("transfer", audits=audits, protocol=checksum(HERE / "transfer.md"), **reports)


if __name__ == "__main__":
    main()
