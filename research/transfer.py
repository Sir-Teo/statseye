"""Leave-one-league-out transfer test. Three outcomes per game including draws."""

import argparse
import csv
import hashlib
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from trials import (
    FunctionTransformer,
    LogisticRegression,
    StandardScaler,
    csr_matrix,
    make_pipeline,
    np,
    paired,
    threadpool_limits,
)

LEAGUES = ["E0", "SP1", "I1", "D1", "F1"]


def feed(folder):
    (folder / "soccer").mkdir(parents=True, exist_ok=True)
    for line in Path(__file__).with_name("soccer.sha256").read_text().splitlines():
        checksum, name = line.split()
        path = folder / name
        country, season = path.stem.split("-")
        if not path.exists():
            with urlopen(
                f"https://www.football-data.co.uk/mmz4281/{season}/{country}.csv", timeout=45
            ) as src:
                data = src.read()
            path.write_bytes(data)
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            print("Changed source", name)
        with path.open(encoding="utf-8-sig", errors="replace") as raw:
            for r in csv.DictReader(raw):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                day = datetime.strptime(r["Date"], "%d/%m/%Y").date()
                assert r["Div"] == country and "�" not in r["HomeTeam"] + r["AwayTeam"]
                odds = [r["AvgC" + s] for s in "HDA"]
                p = None
                if all(odds):
                    rawprob = 1 / np.asarray(odds, float)
                    assert np.all((rawprob > 0) & (rawprob < 1))
                    p = rawprob / rawprob.sum()
                yield (
                    country,
                    2000 + int(season[-2:]),
                    day,
                    r["HomeTeam"],
                    r["AwayTeam"],
                    "HDA".index(r["FTR"]),
                    int(r["FTHG"]) - int(r["FTAG"]),
                    p,
                )


def states(rows):
    # League seasons overlapped across Europe during the pandemic. Keep each team
    # in a single league here, never rolling the rating across a league boundary.
    output = []
    for index, league in enumerate(LEAGUES):
        strength = defaultdict(float)
        market = defaultdict(float)
        previous = None
        for _league, year, day, h, a, y, margin, p in sorted(
            (r for r in rows if r[0] == league), key=lambda r: r[2]
        ):
            if year != previous:
                for table in [strength, market]:
                    for t in table:
                        table[t] *= 0.5
                history = defaultdict(lambda: deque(maxlen=10))
                last = {}
                previous = year

            def stats(team,history=history,last=last,day=day):
                games = list(history[team])
                if team in last:
                    assert last[team] < day
                return np.array(
                    [
                        sum(games) / max(1, len(games)),
                        sum(games[-3:]) / max(1, len(games[-3:])),
                        min((day - last[team]).days, 10) if team in last else 10,
                    ]
                )

            rating = strength[h] - strength[a] + 0.3
            estimate = market[h] - market[a] + 0.12
            if p is not None:
                output.append(
                    [
                        index,
                        year,
                        day.toordinal(),
                        y,
                        *p,
                        rating,
                        abs(rating),
                        *(stats(h) - stats(a)),
                        estimate,
                        abs(estimate),
                    ]
                )
            for t, sign in ((h, 1), (a, -1)):
                history[t].append(sign * margin)
                last[t] = day
                strength[t] += sign * 0.06 * (margin - rating)
                if p is not None:
                    market[t] += sign * 0.20 * (p[0] - p[2] - estimate)
    return np.array(output)


def evaluate(folder):
    rows = list(feed(folder))
    data = states(rows)
    test = data[:, 1] >= 2024
    print(
        "Soccer source games",
        len(rows),
        "priced",
        len(data),
        "test eligible",
        sum(r[1] >= 2024 for r in rows),
        "test priced",
        test.sum(),
    )
    forecasts = {}
    for pool in ("held", "pooled"):
        for spec, cols in [("form", slice(7, 12)), ("past_odds", slice(7, 14))]:
            out = np.full((len(data), 3), np.nan)
            for end in (2024, 2025, 2026):
                for league in range(len(LEAGUES)):
                    fit = data[:, 1] < end
                    if pool == "held":
                        fit &= data[:, 0] != league
                    use = (data[:, 1] == end) & (data[:, 0] == league)
                    assert data[fit, 2].max() < data[use, 2].min()
                    engine = make_pipeline(
                        StandardScaler(),
                        FunctionTransformer(csr_matrix),
                        LogisticRegression(C=0.1, max_iter=500),
                    )
                    engine.fit(data[fit, cols], data[fit, 3])
                    out[use] = engine.predict_proba(data[use, cols])
            assert np.isfinite(out[test]).all() and np.allclose(out[test].sum(1), 1)
            forecasts[pool + "_" + spec] = out[test]
    forecasts["current_odds"] = data[test, 4:7]
    y = data[test, 3].astype(int)
    dates = data[test, 2]
    losses = {name: -np.log(v[np.arange(len(y)), y]) for name, v in forecasts.items()}
    print("Log loss", *losses.keys(), " paired delta adding past odds (held)")
    for i, name in enumerate(LEAGUES + ["All"]):
        sel = data[test, 0] == i if name != "All" else np.ones(len(y), bool)
        print(
            name,
            sel.sum(),
            *(f"{v[sel].mean():.5f}" for v in losses.values()),
            paired(dates[sel], (losses["held_past_odds"] - losses["held_form"])[sel]),
        )
    print("held - pooled", paired(dates, losses["held_past_odds"] - losses["pooled_past_odds"]))
    print("held - current", paired(dates, losses["held_past_odds"] - losses["current_odds"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, threadpool_limits(limits=1):
        evaluate(args.cache or Path(tmp))
