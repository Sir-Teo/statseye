"""Secondary checks on holdout games, isolated from the prospective scoring log."""

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.arena.games import no_report
from research.frontier.archive import Fetch, contracts, quote
from research.frontier.grade import central
from research.frontier.robustness import predict
from statseye import Ledger
from statseye.core import instant, stamp
from statseye.nba import scope
from statseye.nba_feeds import ET, SOURCE, Catalog

from .models import BUNDLE, LIVE, ROOT, apply, training, verify_bundle
from .width import FILE, correct, fit


class Window(Fetch):
    def __init__(self):
        super().__init__()
        self.folder = ROOT / "dec12-raw"
        self.folder.mkdir(exist_ok=True)

    def get(self, path="", **params):
        if not path:
            params.update(min_close_ts=1797102000, max_close_ts=1797177600)
        return super().get(path, **params)


def candles(d, test):
    catalog = Catalog(Path(".data/nba"), 2027)
    codes = {v: k for k, v in catalog.teams.items()}
    schedule = {}
    for i in np.flatnonzero(test):
        tip = datetime.fromtimestamp(d["cut"][i] + 1800, ET)
        tag = f"{tip:%y%b%d}{codes[d['away'][i]]}{codes[d['home'][i]]}".upper()
        schedule[tag] = (str(d["event"][i]), int(d["cut"][i]))
    require(len(schedule) == 8, "day")
    counts = Counter()
    fetch = Window()
    groups = contracts(fetch, catalog, schedule, counts)
    rows = []
    for cut, index in sorted(groups.items()):
        for first in range(0, len(index), 90):
            keys = sorted(index)[first : first + 90]
            bars = fetch.get(
                "/candlesticks",
                market_tickers=",".join(keys),
                start_ts=cut - 600,
                end_ts=cut,
                period_interval=1,
            )["markets"]
            require(len({b["market_ticker"] for b in bars}) == len(bars), "duplicate")
            for bar in bars:
                k = bar["market_ticker"]
                require(k in keys, "unknown ticker")
                pair = quote(bar["candlesticks"], cut)
                if pair:
                    rows.append([*index[k], k, cut, *pair])
    (ROOT / "dec12-archive.json").write_text(json.dumps(fetch.hashes, sort_keys=True))
    return central(rows), counts


def summarize(probs, y, mask):
    out = dict(n=int(mask.sum()))
    if out["n"]:
        out["brier"] = {k: float(np.mean((v[mask] - y[mask]) ** 2)) for k, v in probs.items()}
    return out


def stress():
    with np.load(".data/frontier/kalshi.npz") as data:
        q, p, w, y, cut = (data[k] for k in ("market", "opportunity", "width", "y", "cut"))
        probs = dict(market=q, midpoint=data["midpoint"])
    test = np.zeros(len(q), bool)
    weeks = (cut + 259200) // 604800
    for week in np.unique(weeks):
        start = week * 604800 - 259200
        if start < min(cut) + 21 * 86400:
            continue
        a = cut + 45000 <= start
        b = weeks == week
        settings = fit(q[a], p[a], w[a], y[a])
        for k, v in correct(settings, q[b], p[b], w[b]).items():
            probs.setdefault(k, np.full(len(q), np.nan))[b] = v
        test |= b
    with np.load(ROOT / "development.npz") as prior:
        np.testing.assert_allclose(
            probs["width_model"][test], prior["width"][test], atol=1e-12, rtol=0
        )
    return {str(t): summarize(probs, y, test & (w <= t + 1e-12)) for t in (0.05, 0.10, 0.20, 1.0)}


def run():
    model = verify_bundle()
    settings = json.loads(FILE.read_text())
    spec = json.loads((BUNDLE / "settings.json").read_text())
    d = training()
    test = (d["year"] == 2027) & ~np.isfinite(d["margin"])
    require(min(d["cut"][test]) > settings["released"], "overlap")
    lines, counts = candles(d, test)
    b = test[d["pg"]]
    x = d["px"][b]
    index = {key: i for i, key in enumerate(zip(d["event"][d["pg"][b]], d["pids"][b], strict=True))}
    with np.load(BUNDLE / "opportunity-2027.npz") as a, np.load(BUNDLE / "blind.npz") as f:
        models = dict(independent=predict(dict(a), x), fallback=predict(dict(f), no_report(x)))
    asof = instant("2026-12-13T17:30:00Z")
    with Ledger(LIVE) as db:
        view = db.view(scope(2027))
        results = {f.event_id: f for f in view.at(asof, kind="result") if f.source == SOURCE}
        schedule = {
            f.event_id: f.data for f in view.at(asof, kind="schedule") if f.source == SOURCE
        }
    records = []
    for event, pid, stat, k, _key, cut, q, w, _age, mid in lines:
        require(
            instant(schedule[event]["starts_at"]).timestamp() == cut + 1800
            and results[event].available_at.timestamp() > cut,
            "unmatched",
        )
        i = index.get((event, pid))
        if i is None:
            counts["no_candidate"] += 1
            continue
        player = results[event].data["players"].get(pid)
        if not player or player["min"] <= 0:
            counts["no_minutes"] += 1
            continue
        v = {key: float(model[stat][i, k:].sum()) for key, model in models.items()}
        p = v["independent"]
        v.update(
            market=q,
            midpoint=mid,
            informed=apply(spec["market"]["coefficients"], q, p),
            **correct(settings, q, p, w),
        )
        records.append((event, int(player[stat] >= k), w, v))
    y = np.array([r[1] for r in records])
    games = np.array([r[0] for r in records])
    widths = np.array([r[2] for r in records])
    probs = {k: np.array([r[3][k] for r in records]) for k in records[0][3]}
    return dict(
        model=model,
        as_of=stamp(asof),
        archive=checksum(ROOT / "dec12-archive.json"),
        training=settings["training"],
        central=len(lines),
        counts=counts,
        by_game={g: summarize(probs, y, games == g) for g in np.unique(games)},
        all=summarize(probs, y, widths <= 1),
        tight=summarize(probs, y, widths <= 0.05 + 1e-12),
        development=stress(),
    )


if __name__ == "__main__":
    report = run()
    text = json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    (ROOT / "holdout.json").write_text(text)
    ref = Path(__file__).with_suffix(".json")
    if ref.exists():
        require(text == ref.read_text(), "holdout drift")
    print(report["all"])
