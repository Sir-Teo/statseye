"""Select markets and construct stale and updated reports before observing prices."""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import epoch, read_db
from research.frontier.counts import get
from research.prior.archive import ROOT as OLD
from research.prior.select import catalog, parse
from research.tight.fetch import D1
from research.walkforward.longrun import sample
from statseye.learn import ROLE
from statseye.nba_features import ABSENCE
from statseye.nba_feeds import ET, Catalog

ROOT = Path(".data/revisions")
HERE = Path(__file__).parent


def save(file, obj):
    path = ROOT / (file + ".json")
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n")
    return checksum(path)


def definitions(year):
    old = year == 2026
    if old:
        cat = catalog()
        manifest = json.loads((OLD / "metadata.json").read_text())
        folder = OLD / "metadata"
    else:
        cat = Catalog(Path(".data/nba"), year)
        manifest = json.loads((D1 / "archive.json").read_text())["raw"]
        folder = D1 / "raw"
    seen = set()
    for key, h in sorted(manifest.items()):
        body = gzip.decompress((folder / (key + ".gz")).read_bytes())
        require(hashlib.sha256(body).hexdigest() == h, "market metadata drift")
        for r in json.loads(body)["markets"]:
            if "event_ticker" not in r:
                continue
            info = parse(r, cat)
            if not info:
                continue
            tag, team, pid, stat, k = info
            if not pid:
                continue
            ticker = r["ticker"]
            require(ticker not in seen, "duplicate contract")
            seen.add(ticker)
            paid = r.get("settlement_value_dollars")
            yield (
                tag,
                team,
                pid,
                stat,
                k,
                ticker,
                epoch(r["open_time"]),
                float(paid) if r["status"] == "finalized" and paid is not None else None,
            )


def reports():
    last = {}
    with closing(read_db(".data/dec13.sqlite")) as db:
        for (
            event,
            at,
            body,
        ) in db.execute("""SELECT event,available,body FROM facts WHERE kind='availability'
          AND source='nba-archive-v1' AND (event LIKE '00225%' OR event LIKE '00226%')
          ORDER BY available, revision, event"""):
            raw = json.loads(body)
            require(
                not raw["withdrawn"] and epoch(raw["published_at"]) <= epoch(at), "report clock"
            )
            current = raw["value"]["players"]
            if event in last:
                prior, old = last[event]
                require(prior < epoch(at), "duplicate report")
                yield event, epoch(at), old, current
            last[event] = (epoch(at), current)


def team_report(report, club):
    return {p: v["status"] for p, v in report.items() if v["team_id"] == club}


def shock(roles, old, new):
    changed = sorted(p for p in old.keys() & new.keys() if old[p] != new[p])
    delta = sum(
        (ABSENCE.get(new[p], 0) - ABSENCE.get(old[p], 0)) * roles.get(p, 0) for p in changed
    )
    return changed, delta


def lookup(d):
    codes = {v: k for k, v in catalog().teams.items()}
    games = {}
    for i in np.flatnonzero((d["year"] >= 2026) & np.isfinite(d["ready"])):
        t = datetime.fromtimestamp(d["cut"][i] + 1800, ET)
        key = f"{t:%y%b%d}{codes[d['away'][i]]}{codes[d['home'][i]]}".upper()
        require(key not in games, "ambiguous game")
        games[key] = i
    markets = defaultdict(lambda: defaultdict(list))
    for year in (2026, 2027):
        for tag, club, pid, stat, k, ticker, start, paid in definitions(year):
            i = games.get(tag)
            if i is not None:
                require(d["year"][i] == year, "year mismatch")
                markets[i, club][pid, stat].append((k, ticker, start, paid))
    return markets


def choose(markets, roles, x, old, new, t):
    options = []
    for (p, s), strikes in sorted(markets.items()):
        if p not in roles or old.get(p) != new.get(p) or new.get(p) in ("Out", "Doubtful"):
            continue
        i = roles[p]
        if x[i, ROLE.index("role_min")] < 10:
            continue
        mu = x[i, ROLE.index(s + "_10")]
        choice = min(
            (
                (abs(k - 0.5 - mu), ticker, k, paid)
                for k, ticker, start, paid in strikes
                if start <= t - 660
            ),
            default=None,
        )
        if choice is not None:
            _, ticker, k, paid = choice
            options.append(dict(pid=p, stat=s, ticker=ticker, k=k, i=i, paid=paid))
    best = sorted(
        (r for r in options if r["stat"] == "pts"),
        key=lambda r: (-x[r["i"], ROLE.index("pts_10")], r["pid"]),
    )[:2]
    for r in options:
        yield dict(r, common=r in best)


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    d = sample()
    markets = lookup(d)
    games = {g: i for i, g in enumerate(d["event"])}
    released = np.sort(d["ready"])
    teams = defaultdict(dict)
    for i in np.flatnonzero(d["year"][d["pg"]] >= 2026):
        j = d["pg"][i]
        club = d["home" if d["px"][i, ROLE.index("home")] else "away"][j]
        teams[j, club][str(d["pids"][i])] = int(i)
    rows = []
    broadcasts = []
    counts = Counter()
    minutes = get(d["px"], "role_min")
    for event, ts, before, after in reports():
        if event not in games:
            counts["outside_frozen_schedule"] += 1
            continue
        j = games[event]
        tip = d["cut"][j] + 1800
        if not np.isfinite(d["ready"][j]) or not 900 <= tip - ts <= 5400:
            continue
        require(
            ts % 60 == 0
            and np.searchsorted(released, d["cut"][j], side="right")
            == np.searchsorted(released, ts, side="right"),
            "role timing",
        )
        for club in (d["home"][j], d["away"][j]):
            roles = teams[j, club]
            old, new = team_report(before, club), team_report(after, club)
            changed, delta = shock({p: minutes[i] for p, i in roles.items()}, old, new)
            if not changed:
                continue
            counts["team_changes"] += 1
            if abs(delta) < 5:
                continue
            counts["large_enough"] += 1
            year = int(d["year"][j])
            candidates = [
                r
                for r in choose(markets[j, club], roles, d["px"], old, new, ts)
                if r["common"] or year == 2027
            ]
            if not candidates:
                counts["no_candidate"] += 1
                continue
            b = len(broadcasts)
            broadcasts.append(
                dict(
                    event=event,
                    club=str(club),
                    ts=int(ts),
                    tip=int(tip),
                    old=old,
                    new=new,
                    delta=float(delta),
                    changed=changed,
                    year=year,
                    roles=roles,
                )
            )
            rows.extend(dict(r, b=b) for r in candidates)
    output = dict(
        plan=checksum(HERE / "plan.md"),
        selections=save("picks", dict(reports=broadcasts, rows=rows)),
        counts=counts,
    )
    for year in (2026, 2027):
        items = [r for r in rows if broadcasts[r["b"]]["year"] == year]
        output[str(year)] = dict(
            n=len(items),
            reports=len({r["b"] for r in items}),
            games=len({broadcasts[r["b"]]["event"] for r in items}),
            common=sum(r["common"] for r in items),
            tickers=len({r["ticker"] for r in items}),
        )
    save("selection", output)
    print(output)


if __name__ == "__main__":
    run()
