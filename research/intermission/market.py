"""W343–345. Exact-minute joins and payout scoring, conditional on first-half activity."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.combinations.source import write
from research.lateprops import pricing
from research.lateprops.grade import paired
from research.realtime.grade import revise

from .archive import HERE, PLAN, ROOT
from .model import MODELS, forecasts
from .sports import current, split

ARMS = ("market", *MODELS, "quarter", "full")
TESTS = [
    (k, "market") for k in ("prior", "half", "bayes", "history", "role", "quarter", "full")
] + [("role", "half")]


def link():
    d = current()
    raw = pricing.load()
    pos = {(e, p): i for i, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True))}
    index = np.array([pos.get(pair, -1) for pair in zip(raw["event"], raw["pid"], strict=True)])
    have = index >= 0
    lookup = index[have]
    tab = {
        k: raw[k][have]
        for k in (
            "event",
            "ticker",
            "pid",
            "stat",
            "strike",
            "paid",
            "actual",
            "t30",
            "W24",
            "known",
        )
    }
    require(
        tab["known"].all()
        and np.isfinite(tab["paid"]).all()
        and ((tab["paid"] >= 0) & (tab["paid"] <= 1)).all(),
        "payout panel",
    )
    np.testing.assert_array_equal(tab["t30"], d["cut"][lookup])
    for k in MODELS:
        tab[k] = np.full(len(lookup), np.nan)
    for j, stat in enumerate(STATS, 1):
        ix = np.flatnonzero(tab["stat"] == stat)
        strikes = tab["strike"][ix]
        pred = forecasts(d, stat)
        require(((strikes > 0) & (strikes < pred["prior"].shape[1])).all(), "outside support")
        np.testing.assert_array_equal(tab["actual"][ix], d["y"][lookup[ix], j] >= strikes)
        for name, p in pred.items():
            tail = p[:, ::-1].cumsum(1)[:, ::-1]
            tab[name][ix] = tail[lookup[ix], strikes]
    np.testing.assert_allclose(tab["prior"], tab["W24"], rtol=0, atol=1e-12)
    tab.update(
        cut=d["at"][lookup], foul=d["foul"][lookup], lead=d["lead"][lookup], participant=lookup
    )
    return raw, have, tab


def attach():
    raw, have, tab = link()
    ref = json.loads((HERE / "archive.json").read_text())
    require(
        ref["plan"] == PLAN
        and ref["file"] == checksum(ROOT / "book.npz")
        and ref["pins"] == checksum(HERE / "sources.json")
        and ref["cuts"] == checksum(HERE / "cuts.json")
        and ref["sports"] == checksum(pricing.HERE / "sports.json"),
        "market inputs changed",
    )
    with np.load(ROOT / "book.npz") as f:
        np.testing.assert_array_equal(f["ticker"], raw["ticker"])
        np.testing.assert_array_equal(f["at"][have], tab["cut"])
        bars = f["table"][have]
    cuts = json.loads((HERE / "cuts.json").read_text())
    tab["after"] = np.array([cuts[k]["after"] for k in tab["event"]])
    a = bars[:, 3, :2]
    tab["width"] = a.sum(1) - 1
    tab["market"] = (1 + a[:, 0] - a[:, 1]) / 2
    tab["first"] = split(tab["cut"])
    for k, w in (("quarter", 0.25), ("full", 1.0)):
        tab[k] = revise(tab["role"], tab["market"], w)
    return tab, bars


def choose(d, mask, key, player=False):
    """Best score, then lexical ticker, within an immutable decision group."""
    ix = np.flatnonzero(mask)
    group = d["participant"][ix]
    stat = np.zeros(len(ix), int) if player else d["stat"][ix]
    require(np.isfinite(key[ix]).all(), "invalid selection")
    order = np.lexsort((d["ticker"][ix], key[ix], stat, group))
    g, s = group[order], stat[order]
    keep = np.flatnonzero(np.r_[True, (g[1:] != g[:-1]) | (s[1:] != s[:-1])]) if len(ix) else []
    selected = np.zeros(len(mask), bool)
    selected[ix[order[keep]]] = True
    return selected


def pools(d):
    book = np.isfinite(d["market"])
    tight = book & (d["width"] <= 0.010000001)
    return dict(
        book=book,
        tight=tight,
        central=choose(d, tight, abs(d["market"] - 0.5)),
        pregame=choose(d, tight, abs(d["prior"] - 0.5)),
    )


def losses(y, p):
    require(np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all(), "invalid prediction")
    return {
        "brier": (p - y) ** 2,
        "log": -y * np.log(p.clip(1e-6)) - (1 - y) * np.log((1 - p).clip(1e-6)),
    }


def cohort(d, mask, label="paid", tests=False):
    y = d[label][mask]
    frame = {k: d[k][mask] for k in ("event", "cut")}
    scores = {k: losses(y, d[k][mask]) for k in ARMS}
    output = dict(
        n=len(y),
        games=len(set(frame["event"])),
        players=len(set(d["participant"][mask])),
        conflicts=int((d["paid"][mask] != d["actual"][mask]).sum()),
        fractional=int(((y > 0) & (y < 1)).sum()),
    )
    for m in ("brier", "log"):
        v = {k: a[m] for k, a in scores.items()}
        output[m] = dict(
            means={k: float(x.mean()) for k, x in v.items()} if len(y) else {},
            tests=paired(frame, v, TESTS) if tests else {},
        )
    return output


def favorable(r, k):
    return all(
        r["all"][m]["tests"][k + "_vs_market"][g]["interval"][1] < 0
        for m in ("brier", "log")
        for g in ("game", "week")
    ) and all(
        r[period][m]["means"][k] < r[period][m]["means"]["market"]
        for period in ("first", "last")
        for m in ("brier", "log")
    )


def run():
    d, bars = attach()
    result = {}
    for key, mask in pools(d).items():
        require(mask.any(), "no eligible prices")
        r = dict(
            all=cohort(d, mask, tests=key in ("tight", "book")),
            first=cohort(d, mask & d["first"]),
            last=cohort(d, mask & ~d["first"]),
            athletic=cohort(d, mask, "actual"),
            by_stat={k: cohort(d, mask & (d["stat"] == k)) for k in STATS},
        )
        if key in ("tight", "book"):
            r["forecast_pass"] = {k: favorable(r, k) for k in ("quarter", "full")}
        print(
            key,
            r["all"]["n"],
            r["all"]["games"],
            {k: round(v, 6) for k, v in r["all"]["brier"]["means"].items()},
            flush=True,
        )
        result[key] = r
    write(
        ROOT / "market.json",
        dict(
            sports=checksum(HERE / "sports.json"),
            source=checksum(HERE / "archive.json"),
            candidates=len(d["event"]),
            games=len(set(d["event"])),
            athletes=len(set(d["participant"])),
            counts=np.isfinite(bars[:, :, 0]).sum(0).tolist(),
            results=result,
        ),
    )


if __name__ == "__main__":
    run()
