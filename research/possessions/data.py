"""Group possessions with identical lineups without changing the ridge equations."""

import argparse
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.dispersion.risk import panel
from research.impact.data import history
from research.prior.select import catalog

ROOT = Path(".data/possessions")
HERE = Path(__file__).parent
URL = "https://github.com/ramirobentes/nba_data/releases/download/possessions/"
YEARS = range(2022, 2028)


def save(name, value):
    (ROOT / (name + ".json")).write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def source(year, download):
    name = f"possessions_regular_{year}.parquet"
    dest = ROOT / name
    expected = json.loads((HERE / "sources.json").read_text())[name]
    if not dest.exists() and download:
        with TemporaryDirectory(dir=ROOT) as tmp:
            f = Path(tmp) / name
            with urlopen(URL + name, timeout=60) as res:
                f.write_bytes(res.read(32 << 20))
            require(checksum(f) == expected, "possession vintage changed")
            dest.hardlink_to(f)
    require(checksum(dest) == expected, "possession drift")
    return dest


@lru_cache(maxsize=60000)
def lineup(text):
    ids = tuple(re.findall(r"(?:^|, )(\d+) ", text or ""))
    return ids if len(ids) == len(set(ids)) == 5 else ()


def groups(c, f, year):
    total, distinct, valid = c.execute(f"""
        select count(*),count(distinct(game_id,period,team_poss,poss_num_team)),
        count(*) filter(where season={year} and season_type='regular' and period>=1 and period=floor(period)
        and pts_poss>=0 and pts_poss<=10 and pts_poss=floor(pts_poss) and poss_num_team>=1)
        from '{f}'""").fetchone()
    require(total == distinct == valid, "duplicate or malformed possessions")
    rows = defaultdict(list)
    for game, *line in c.execute(f"""
        select game_id,team_poss,opp,lineup_team,lineup_opp,
               count(*),sum(pts_poss),max(period),min(period),
               sum((contains(coalesce(events_seq,''),'turnover'))::int),
               sum(length(regexp_extract_all(coalesce(events_seq,''),'fg[23]'))),
               sum(length(regexp_extract_all(coalesce(events_seq,''),'fg3')))
        from '{f}' group by all order by 1,2,3,4,5""").fetchall():
        rows[game].append(line)
    return rows, total


def validate(rows, teams, rosters, people, expected):
    counts = np.zeros(2, int)
    points = np.zeros(2)
    cells = []
    for off, opp, a, b, n, y, _last, _first, tov, fga, fg3 in rows:
        if (off, opp) not in (teams, teams[::-1]):
            return "team", None
        side = int(off == teams[1])
        counts[side] += n
        points[side] += y
        p, q = lineup(a), lineup(b)
        if not p or not q or fga is None or fg3 is None:
            return "lineup", None
        if not set(p) <= rosters[side] or not set(q) <= rosters[1 - side] or set(p) & set(q):
            return "identity", None
        cells.append(([people[k] for k in p + q], side, n, [y, tov, fga, fg3]))
    if not rows or min(r[7] for r in rows) != 1 or max(r[6] for r in rows) < 4 or counts.min() < 60:
        return "period", None
    extra = max(r[6] for r in rows) - 4
    pace = counts.mean() * 48 / (48 + 5 * extra)
    delta = np.abs(points - expected).sum()
    if delta > 3:
        return "score", None
    return "exact" if delta == 0 else "relaxed", (cells, pace)


def run(download=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    d, g, ix, _ = panel()
    pg = g["pg"][ix]
    people = {p: i for i, p in enumerate(np.unique(d["pid"]))}
    boxes, _, _ = history(g, people)
    ids = list(people)
    names = {v: k for k, v in catalog().teams.items()}
    weights = d["play"] * np.clip(d["mu"][:, 0], 0, 48)
    away = d["team"] == g["away"][pg]
    require(
        (away | (d["team"] == g["home"][pg])).all() and np.all(np.diff(pg) >= 0), "projection team"
    )
    group = 2 * pg + away
    total = np.bincount(group, weights=weights)[group]
    w = np.divide(5 * weights, total, out=np.zeros_like(weights), where=total > 0)
    audit = {}
    pace = np.full(len(g["cut"]), np.nan)
    exact = np.zeros(len(pace), bool)
    cells = []
    with duckdb.connect(config={"threads": 1}) as c:
        for year in YEARS:
            games = np.flatnonzero((g["year"] == year) & np.isfinite(g["ready"]))
            src, n = groups(c, source(year, download), year)
            stats = Counter(games=len(games), possessions=n)
            require(set(g["event"][games]) <= set(src), "missing event")
            stats["additional"] = len(src) - len(games)
            for i in games:
                teams = tuple(names[g[k][i]] for k in ("home", "away"))
                rosters = [{ids[k] for k in players} for _, players, _ in boxes[i]]
                expected = (g["total"][i] + np.array([1, -1]) * g["margin"][i]) / 2
                kind, game = validate(src[g["event"][i]], teams, rosters, people, expected)
                stats[kind] += 1
                if game is not None:
                    data, pace[i] = game
                    exact[i] = kind == "exact"
                    cells.extend((i, *row) for row in data)
                    stats[kind + "_possessions"] += sum(row[2] for row in data)
            audit[str(year)] = dict(stats)
            print(year, stats, flush=True)
    file = ROOT / "design.npz"
    gi, p, side, n, y = zip(*cells, strict=True)
    np.savez(
        file,
        event=g["event"],
        cut=g["cut"],
        ready=g["ready"],
        person=np.array(ids),
        home=g["home"],
        away=g["away"],
        bonus=g["bonus"],
        exact=exact,
        pace=pace,
        gi=np.array(gi),
        players=np.array(p, dtype=np.int32),
        side=np.array(side),
        n=np.array(n),
        y=np.array(y),
        pg=pg,
        player=np.array([people[v] for v in d["pid"]]),
        club=group,
        w=w,
        news=d["changed"],
    )
    save(
        "design",
        dict(
            plan=checksum(HERE / "plan.md"),
            sources=checksum(HERE / "sources.json"),
            file=checksum(file),
            audit=audit,
            groups=len(cells),
            people=len(ids),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    run(parser.parse_args().download)
