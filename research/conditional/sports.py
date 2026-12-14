"""W187–188. Reconstruct team scores from aggregate markets in three sports."""

import csv
from collections import defaultdict

import duckdb
import numpy as np
from scipy.special import gammaln, ndtr, pdtr

from research.arena.data import checksum, require
from research.calibration.props import score
from research.combinations.source import write
from research.linked.data import interval, resample
from research.universal.data import FIRST, basketball, football, soccer, sources
from research.walkforward.clock import blocks
from statseye.conditioning import adjust_mass, location_scale

from .forecast import HERE, ROOT

# League score, home margin, individual score SD (Poisson where absent), grid size.
RULES = {
    "nba": (110.0, 2.0, 12.0, 256),
    "nfl": (22.0, 2.0, 10.0, 112),
    "soccer": (1.35, 0.3, None, 24),
}
ARMS = ("margin", "total", "both")
PAIRS = [(k, "prior") for k in ARMS] + [("both", "direct")]


def price(row, keys):
    if not all(row.get(k) for k in keys):
        return np.nan
    odds = np.array([float(row[k]) for k in keys])
    require((odds > 1).all(), "invalid decimal odds")
    return (1 / odds[0]) / (1 / odds).sum()


def lines(sport):
    # W20 loaders have verified each file before this additional read.
    if sport == "nba":
        files = [
            str(ROOT.parent / "nba" / name)
            for line in (HERE.parents[1] / "src/statseye/nba.sha256").read_text().splitlines()
            for name in [line.split()[1]]
            if name.startswith(("team_game_logs-", "betting_lines-"))
        ]
        with duckdb.connect(config={"threads": 1}) as db:
            for name in ("team_game_logs", "betting_lines"):
                db.read_parquet([p for p in files if name in p], union_by_name=True).create_view(
                    name
                )
            values = db.sql("""select g.game_id,sum(g.pts),b.close_total
            from team_game_logs g left join betting_lines b on g.game_id=b.game_id and b.provider_id='odds_api_consensus'
            where g.game_id like '002%' group by 1,3 having count(*)=2""").fetchall()
        return {event: (total, np.nan if line is None else line) for event, total, line in values}
    if sport == "nfl":
        with (ROOT.parent / "nfl.csv").open() as f:
            return {
                r["game_id"]: (int(r["total"]), float(r["total_line"] or "nan"))
                for r in csv.DictReader(f)
                if r["game_type"] == "REG" and 2012 <= int(r["season"]) <= 2025
            }
    out = {}
    for _, path, league, season in sources():
        with path.open(encoding="utf-8-sig", errors="replace") as f:
            for r in csv.DictReader(f):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                key = (league, f"{season}-{r['HomeTeam']}-{r['AwayTeam']}")
                require(key not in out, "duplicate fixture")
                out[key] = (
                    int(r["FTHG"]) + int(r["FTAG"]),
                    price(r, ["AvgH", "AvgD", "AvgA"]),
                    price(r, ["Avg>2.5", "Avg<2.5"]),
                )
    return out


def panel(sport):
    games = sorted(
        {"nba": basketball, "nfl": football, "soccer": soccer}[sport](),
        key=lambda g: (g.tip, g.key.event),
    )
    data = lines(sport)
    rows = []
    for g in games:
        league = g.key.scope.competition
        key = g.key.event
        if sport == "soccer":
            total, x, y = data[league, key]
        else:
            total, y = data[key]
            x = np.nan if g.expected is None else g.expected
        home = (total + g.margin) / 2
        require(home == int(home) and 0 <= home <= total, "invalid team totals")
        rows.append(
            dict(
                cut=int(g.tip.timestamp()) - 1800,
                event=league + "/" + key,
                league=league,
                home=g.home,
                away=g.away,
                neutral=g.neutral,
                score=[int(home), total - int(home)],
                line=[x, y],
                test=int(g.key.scope.season) >= FIRST[league],
            )
        )
    d = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    require(len(set(d["event"])) == len(rows), "duplicate game")
    return d


def replay(d, sport, delay=0):
    base, boost, _, _ = RULES[sport]
    avg = defaultdict(lambda: base)
    attack = defaultdict(float)
    defense = defaultdict(float)
    mu = np.zeros((len(d["cut"]), 2))
    level = np.zeros(len(mu))

    def teams(i):
        league = d["league"][i]
        return league, (league, d["home"][i]), (league, d["away"][i])

    for _, ix, past in blocks(d["cut"], d["cut"] + 45000 + delay):
        for i in past:
            league, h, a = teams(i)
            y, z = d["score"][i]
            b = boost * (not d["neutral"][i]) / 2
            u, v = y - avg[league] - b, z - avg[league] + b
            attack[h] += 0.08 * (u - attack[h])
            defense[a] += 0.08 * (u - defense[a])
            attack[a] += 0.08 * (v - attack[a])
            defense[h] += 0.08 * (v - defense[h])
            avg[league] += 0.01 * ((y + z) / 2 - avg[league])
        for i in ix:
            league, h, a = teams(i)
            b = boost * (not d["neutral"][i]) / 2
            level[i] = avg[league]
            mu[i] = [level[i] + b + attack[h] + defense[a], level[i] - b + attack[a] + defense[h]]
    return np.clip(mu, 0.15 * base, 3.5 * base), level


def poisson(mean, n):
    k = np.arange(n)
    p = np.exp(k * np.log(mean[..., None]) - mean[..., None] - gammaln(k + 1))
    return p / p.sum(-1, keepdims=True)


def home_win(mu):
    h = poisson(mu[:, 0], 32)
    a = poisson(mu[:, 1], 32)
    return (h[:, 1:] * a.cumsum(1)[:, :-1]).sum(1)


def invert(q):
    """Recover total intensity, then split it by home-win probability."""
    lo = np.zeros(len(q))
    hi = np.full(len(q), 12.0)
    for _ in range(42):
        t = (lo + hi) / 2
        use = 1 - pdtr(2, t) < q[:, 1]
        lo, hi = np.where(use, t, lo), np.where(use, hi, t)
    lo, hi = np.zeros(len(t)), t
    for _ in range(42):
        h = (lo + hi) / 2
        use = home_win(np.column_stack((h, t - h))) < q[:, 0]
        lo, hi = np.where(use, h, lo), np.where(use, hi, h)
    result = np.column_stack((h, t - h))
    np.testing.assert_allclose(home_win(result), q[:, 0], atol=1e-9, rtol=0)
    np.testing.assert_allclose(1 - pdtr(2, t), q[:, 1], atol=1e-9, rtol=0)
    return result


def mass(mu, sport):
    _, _, sd, n = RULES[sport]
    if sd is None:
        p = poisson(mu, n)
    else:
        cdf = ndtr((np.arange(n - 1) + 0.5 - mu[..., None]) / sd)
        p = np.diff(cdf, axis=-1, prepend=0.0, append=1.0)
    return p * (1 - 1e-8) + 1e-8 / n


def features(mu, level, line, sport):
    _, _, sd, _ = RULES[sport]
    if sd is None:
        p = np.column_stack((home_win(mu), 1 - pdtr(2, mu.sum(1))))
        return p, line, invert(line), np.sqrt(mu)

    def probability(margin, total):
        return ndtr(np.column_stack((margin, total - 2 * level)) / (np.sqrt(2) * sd))

    direct = (line[:, 1, None] + line[:, 0, None] * np.array([1, -1])) / 2
    return (
        probability(mu[:, 0] - mu[:, 1], mu.sum(1)),
        probability(*line.T),
        direct,
        np.full_like(mu, sd),
    )


def correlation(std):
    h, a = std
    design = np.array([[1.0, 0], [0, 1], [h, -a], [h, a]])
    design /= np.linalg.norm(design, axis=1, keepdims=True)
    return design @ design.T


def losses(d, mu, level, sport, arms):
    p, q, direct, std = features(mu, level, d["line"], sport)
    prior = mass(mu, sport)
    result = {}

    def grade(matrix):
        y = d["score"].reshape(-1)
        stats = score(matrix.reshape(len(y), -1), y)
        return {k: v.reshape(-1, 2).mean(1) for k, v in stats.items()}

    result["prior"] = grade(prior)
    result["direct"] = grade(mass(direct, sport))
    for arm in arms:
        pred = prior.copy()
        mask = {"both": [True, True], "margin": [True, False], "total": [False, True]}[arm]
        for i in range(len(p)):
            change = location_scale(
                p[i], [2, 3], np.where(mask, q[i], np.nan), 0.01, correlation(std[i])
            )
            for j in range(2):
                pred[i, j] = adjust_mass(prior[i, j], *change[j])
        result[arm] = grade(pred)
    return result


def compare(d, loss, metric):
    values = {k: v[metric] for k, v in loss.items()}
    changes = {k + "_vs_" + ref: values[k] - values[ref] for k, ref in PAIRS}
    require(all(np.isfinite(v).all() for v in values.values()), "invalid score")
    result = {k: dict(delta=v.mean()) for k, v in changes.items()}
    frame = dict(event=d["event"], cut=d["cut"], **changes)
    for group, draws, n in resample(frame, lambda part: (part[k] for k in changes)):
        for k, v in zip(changes, draws.T, strict=True):
            result[k][group] = dict(
                clusters=n, interval=interval(v / len(d["cut"]), len(PAIRS) * len(RULES))
            )
    return dict(
        means={k: v.mean() for k, v in values.items()},
        tests=result,
        by_league={
            str(g): {k: v[d["league"] == g].mean() for k, v in values.items()}
            for g in np.unique(d["league"])
        },
    )


def evaluate(sport):
    d = panel(sport)
    test = d["test"]
    eligible = test & np.isfinite(d["line"]).all(1)
    frame = {k: v[eligible] for k, v in d.items()}
    mu, level = replay(d, sport)
    pivot = np.median(d["cut"][test])
    early = d["cut"] <= pivot
    changed = np.where((d["cut"] + 45000 > pivot)[:, None], d["score"] + 1, d["score"])
    alt, other = replay(dict(d, score=changed), sport)
    np.testing.assert_array_equal(alt[early], mu[early])
    np.testing.assert_array_equal(other[early], level[early])
    later = int((mu != alt).any(1).sum())
    require(later > 0, "inert result audit")
    out = dict(
        history=len(mu),
        test=int(test.sum()),
        paired=int(eligible.sum()),
        early=int(early.sum()),
        changed=later,
    )
    loss = losses(frame, mu[eligible], level[eligible], sport, ARMS)
    delayed, avg = replay(d, sport, 48 * 3600)
    lag = losses(frame, delayed[eligible], avg[eligible], sport, ["both"])
    for metric in ("rps", "exact"):
        out[metric] = compare(frame, loss, metric)
        out[metric]["delayed"] = {k: lag[k][metric].mean() for k in ("prior", "both")}
    return out


def run():
    results = {}
    for sport in RULES:
        r = results[sport] = evaluate(sport)
        print(sport, r["paired"], r["rps"]["means"], r["exact"]["means"], flush=True)
    write(
        ROOT / "sports.json",
        dict(
            plan=checksum(HERE / "sports.md"),
            distribution=checksum(HERE / "distribution.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
