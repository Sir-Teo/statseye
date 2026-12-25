"""Whether scores that are played out look like real ones, and whether finished tables are the published ones.

    python -m research.scored.check tables    # the last table of past seasons against the published order
    python -m research.scored.check looks     # the second half of past seasons, played out and as it was

A check of sense on seasons that earlier studies here have read already. It is no count of how good a
forecast is. The seasons are those of ``research.owned``, read from its folder and never changed. A
published table is only read where that study kept the page.
"""

from __future__ import annotations

import re
import sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from research.owned import data
from statseye.engine.season import own
from statseye.engine.season.simulate import run

SOCCER = ("en.1", "de.1", "fr.1", "nl.1", "en.3", "en.4")
OTHERS = ("hbl", "nfl", "afl", "wnba", "nba")
DRAWS = 1000


def order(key: str, year: int) -> dict[str, int] | None:
    """All sides in the order of the published table, each with the points it has there that no game
    gave, or None where the table was not found."""
    if not (data.root() / "tables" / f"{key}-{year}.html").exists():
        return None
    held = data.record(data.games(key, year))
    want = {tuple(map(str, x)): side for side, x in held.items()}
    worth, found = [int(x) for x in data.LEAGUES[key].points.split("-")], {}
    for r in data._rows(data._page(key, year)):
        for i in range(len(r)):
            side = want.get(tuple(r[i : i + 5]))
            # In a league table a row begins with the place. Other tables of a page have such records too.
            if side and side not in found and re.match(r"\d+$", r[0]):
                won = sum(int(n) * w for n, w in zip(r[i : i + 3], worth, strict=True))
                found[side] = int(re.match(r"\d+", r[i + 6])[0]) - won
    return found if len(found) == len(held) else None


def tables() -> None:
    right, of, missing = 0, 0, []
    for key in SOCCER:
        # Also those the count left out, as points were taken away.
        for year in (y for y in data.LEAGUES[key].seasons if {y - 1, y - 2} <= set(data.LEAGUES[key].seasons)):
            told = order(key, year)
            if told is None:
                missing.append(f"{key} {year}")
                continue
            given = [f"{side} {n:+}" for side, n in told.items() if n]
            league = data.LEAGUES[key]
            made = {}
            for level in ("margin", "margin, scored"):
                place = own.place(data.file(key, year), points=league.points, season=str(year), level=level,
                                  adjust=given)  # fmt: skip
                season = place.read(place.end).season
                names = {t.id: t.name for t in season.competition.teams}
                stood = season.standings()
                made[level] = [[names[t] for t in tied] for tied in next(iter(stood.orders.values()))]
            of += 1
            same = [[t] for t in told] == made["margin, scored"]
            right += same
            parted = [t for t in made["margin"] if len(t) > 1]
            if parted or given or not same:
                print(f"{key} {year}: {'as published' if same else 'NOT as published'}", end="")
                print("".join(f"; {x}" for x in given), end="")
                print("".join(f"; level by points and margin: {', '.join(t)}" for t in parted))
                if not same:
                    print("   published", told, "\n   here", made["margin, scored"])
    print(f"{right} of {of} finished tables are the published ones, from the first place to the last")
    print("No published table was kept, or it has other results, of", ", ".join(missing))


def half(at: tuple[str, int]) -> dict:
    """One season from the day half of its games were played: what came, and what is played out."""
    key, year = at
    rows, league = data.file(key, year), data.LEAGUES[key]
    day = next(d for share, d in data.moments(rows, str(year)) if share == 0.5)
    place = own.place(data.then(rows, day), points=league.points, season=str(year), level="margin, scored")
    season = place.read(place.end).season
    future = season.simulate(DRAWS, seed=1, provider=place.chances(season))
    plan, held = future.plan, run(future.plan, 0, DRAWS, detail=True)
    home, gap = held["goals"].astype(int), held["gap"].astype(int)
    real = {(r["date"], r["home"], r["away"]): (int(r["home_score"]), int(r["away_score"])) for r in rows}
    names = {t.id: t.name for t in season.competition.teams}
    came = np.array([real[str(season.day(f)), names[f.home], names[f.away]] for f in plan.games])
    sides = np.zeros((len(plan.games), len(plan.teams), 2))
    for k, f in enumerate(plan.games):
        sides[k, plan.at[f.home], 0] = sides[k, plan.at[f.away], 1] = 1
    end = lambda h, a: h @ sides[..., 0] + a @ sides[..., 1]  # noqa: E731
    made, was = end(home, home - gap), end(came[None, :, 0], came[None, :, 1])[0]
    low, high = np.quantile(made, (0.1, 0.9), axis=0)
    final = {k: v[None] for k, v in final_table(rows, year, league.points, plan.teams, names).items()}
    base = plan.base[3]
    points = np.stack([future.columns["team", t, "points"] for t in plan.teams], 1)
    drawn = {"points": points, "margin": held["margin"], "scored": base + made}
    return {"key": key, "year": year, "came": came, "home": home, "away": home - gap,
            "inside": float(((was >= low) & (was <= high)).mean()),
            "off": ((was - made.mean(0)) / made.std(0)).tolist(),
            "level": level(final), "drawn": level(drawn)}  # fmt: skip


def final_table(rows, year: int, points: str, teams, names) -> dict[str, np.ndarray]:
    held = data.record(r for r in rows if r["season"] == str(year))
    worth = [int(x) for x in points.split("-")]
    of = np.array([held[names[t]] for t in teams])
    return {"points": of[:, :3] @ worth, "margin": of[:, 3] - of[:, 4], "scored": of[:, 3]}


def level(table) -> tuple[float, float, float]:
    """In a season, how many pairs are level on points, on margin too, and then parted by what was scored."""
    same = lambda x: x[:, :, None] == x[:, None, :]  # noqa: E731
    points = np.triu(np.ones((table["points"].shape[1],) * 2, bool), 1) & same(table["points"])
    margin = points & same(table["margin"])
    return tuple(float(x.sum((1, 2)).mean()) for x in (points, margin, margin & ~same(table["scored"])))


def looks() -> None:
    print("            games  scored a game  its spread    0 for a side  corr. of both  sides in their 80%  spread of misses")
    with ProcessPoolExecutor(2) as pool:
        for key in (*SOCCER, *OTHERS):
            seasons = list(pool.map(half, [(key, y) for y in data.counted(key)]))
            came = np.concatenate([s["came"] for s in seasons])
            real = came[:, 0], came[:, 1]
            made = [np.concatenate([s[x].ravel() for s in seasons]) for x in ("home", "away")]
            assert min(x.min() for x in made) >= 0
            for name, (h, a) in (("real", real), ("made", made)):
                more = "" if name == "real" else (
                    f"{np.mean([s['inside'] for s in seasons]):16.2f}"
                    f"{np.std([x for s in seasons for x in s['off']]):18.2f}")  # fmt: skip
                print(f"{key:6} {name} {len(came):6} {(h + a).mean():12.2f} {(h + a).std():12.2f}"
                      f" {np.mean([h == 0, a == 0]):14.3f} {np.corrcoef(h, a)[0, 1]:14.2f}{more}")  # fmt: skip
            for name in ("level", "drawn"):
                points, margin, parted = np.sum([s[name] for s in seasons], 0)
                print(f"       {'real' if name == 'level' else 'made'}: pairs level on points {points:.1f}, on "
                      f"margin too {margin:.1f}, of them parted by scored {parted:.1f}", flush=True)  # fmt: skip


if __name__ == "__main__":
    {"tables": tables, "looks": looks}[sys.argv[1]]()
