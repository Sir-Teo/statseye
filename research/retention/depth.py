"""W156. Compare bars with fixed, independently recorded two-sided book snapshots."""

import argparse
import json
import os
import time
import traceback

import numpy as np

from research.arena.data import checksum, require
from research.bridge import paper
from research.combinations.source import Cache, write
from research.execution.bars import parse
from statseye.core import canonical, digest

from .archive import agreement
from .books import HERE, ROOT
from .limits import LAGS, alternatives


def identity():
    trial, games, _ = paper.load()
    files = [
        HERE / name for name in ("depth.md", "depth.py", "books.py", "limits.py", "archive.py")
    ]
    files.extend(HERE.parent / name for name in ("execution/bars.py", "combinations/source.py"))
    return dict(
        trial=trial,
        version=digest(canonical([checksum(k) for k in files])),
        games=len(games),
        contracts=sum(len(g["contracts"]) - 2 for g in games.values()),
        ready=max(g["tip"] for g in games.values()) + 900,
    )


def candles(fetch, g):
    contracts = {r["key"]: r["reverse"] for r in g["contracts"][:-2]}
    require(len(contracts) == len(g["contracts"]) - 2 and 0 < len(contracts) <= 55, "bad slate")
    start, end = g["tip"] - 80 * 60, g["tip"] - 5 * 60
    rows = fetch.read(
        "/candlesticks",
        market_tickers=",".join(sorted(contracts)),
        start_ts=start,
        end_ts=end,
        period_interval=1,
    )["markets"]
    require(
        len(rows) == len(contracts) and {v["market_ticker"] for v in rows} == set(contracts),
        "different market set",
    )
    output = {}
    for r in rows:
        key = r["market_ticker"]
        series = {}
        for bar in r["candlesticks"]:
            t = bar["end_period_ts"]
            require(start <= t <= end and t % 60 == 0 and t not in series, "bar clock drift")
            ask, _, vol = parse(bar)
            if contracts[key]:
                ask = ask[::-1]
            series[t] = (*ask, np.nan, vol, 1)
        output[key] = series
    return output


def rows(event, tip, initial, lead, observations, history):
    t = tip - 60 * lead
    for key, bars in history.items():
        ask = initial["offers"].get(key)
        if not ask or abs(sum(ask) - 1.01) > 1e-8:
            continue
        start = bars.get(t)
        aligned = start is not None and np.allclose(start[:2], ask, rtol=0, atol=1e-8)
        path = np.full((5, 5), np.nan)
        path[:, 4] = 0
        for minute in range(1, 6):
            if t + minute * 60 in bars:
                path[minute - 1] = bars[t + minute * 60]
        for lag in LAGS:
            obs = observations[lead - lag]
            seen = obs["status"] == "observed"
            pair = obs["offers"].get(key)
            if seen:
                require(
                    initial["at"] < obs["at"] < tip and obs["at"] >= obs["source"], "backward clock"
                )
            books = alternatives(np.array([ask]), np.zeros(1), path[None], lag)
            yield dict(
                event=event,
                ticker=key,
                lead=lead,
                lag=lag,
                aligned=bool(aligned),
                seen=seen,
                absent=seen and pair is None,
                offset=obs["at"] - t - lag * 60 if seen else None,
                local=[False, False]
                if pair is None
                else (np.array(pair) <= np.array(ask) + 1e-9).tolist(),
                **{k: (v[0] <= np.array(ask) + 1e-9).tolist() for k, v in books.items()},
            )


def summarize(data):
    result = {}
    for scope in ("30", "all"):
        for lag in LAGS:
            subset = [r for r in data if r["lag"] == lag and (scope == "all" or r["lead"] == 30)]
            for group in ("all", "received", "aligned"):
                selected = [
                    r
                    for r in subset
                    if group == "all" or (r["seen"] and (group == "received" or r["aligned"]))
                ]
                key = f"{scope}/{lag}/{group}"
                offsets = [v["offset"] for v in selected if v["seen"]]
                r = dict(
                    contracts=len(selected),
                    games=len({v["event"] for v in selected}),
                    missing_book=sum(not v["seen"] for v in selected),
                    absent_ticker=sum(v["absent"] for v in selected),
                    receipt_range=[min(offsets), max(offsets)] if offsets else None,
                )
                y = np.array([v["local"] for v in selected], bool)
                r["matches"] = int(y.sum())
                for method in ("exact", "short", "carry"):
                    r[method] = agreement(np.array([v[method] for v in selected], bool), y)
                result[key] = r
    return result


def audit(pin):
    require(time.time() >= pin["ready"] and identity() == pin, "premature or changed audit")
    trial, games, model = paper.load()
    report = paper.replay(trial, games, model, paper.FOLDER)
    require(not report["counts"].get("upcoming"), "unfinished inputs")
    fetch = Cache()
    fetch.folder = ROOT / "spread_bars"
    fetch.folder.mkdir(exist_ok=True)
    slots = {(s["event"], s["lead"]): s for s in paper.requests(trial, games) if not s["mark"]}
    results = []
    evidence = {}
    for event, g in games.items():
        leads = [
            lead
            for lead in paper.DECISIONS
            if (paper.FOLDER / (digest(canonical(slots[event, lead])) + ".issued")).exists()
        ]
        require(len(leads) == report["games"][event]["decisions"], "W41 decision drift")
        if not leads:
            continue
        obs = {k: paper.observe(s, g, paper.FOLDER) for (e, k), s in slots.items() if e == event}
        bars = candles(fetch, g)
        evidence[event] = dict(issued=leads, receipts=digest(canonical(obs)))
        for lead in leads:
            results.extend(rows(event, g["tip"], obs[lead], lead, obs, bars))
    return dict(
        pin=pin,
        requests=fetch.hashes,
        source=evidence,
        counts=report["counts"],
        attempts=report["slots"],
        rows=digest(canonical(results)),
        results=summarize(results),
    )


def run(wait):
    pin = json.loads((HERE / "depth.json").read_text())
    require(identity() == pin, "audit drift")
    status = ROOT / "depth-status.json"
    if wait:
        require(os.getenv("STATSEYE_OFFLINE") == "0" and time.time() < paper.END, "closed window")
        write(status, dict(pid=os.getpid(), pin=pin, state="waiting"))
        while time.time() < pin["ready"]:
            time.sleep(max(0, min(600, pin["ready"] - time.time())))
        require(time.time() < paper.END, "window elapsed")
    result = audit(pin)
    if wait:
        write(ROOT / "depth-results.json", result)
        write(
            status, dict(pid=os.getpid(), state="graded" if result["source"] else "empty", pin=pin)
        )
    else:
        require(result == json.loads((ROOT / "depth-results.json").read_text()), "replay drift")
    print(result["results"]["30/5/received"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", action="store_true")
    args = parser.parse_args()
    try:
        run(args.wait)
    except Exception as exc:
        if args.wait:
            write(
                ROOT / "depth-status.json",
                dict(pid=os.getpid(), state="error", error=str(exc)[:240]),
            )
        traceback.print_exc()
        raise
