"""W70. Integrate over latent extra time before a game, never at observed margin."""

import json
from pathlib import Path

import duckdb
import numpy as np

from research.arena.data import checksum, files, require
from research.margins.model import compare
from research.walkforward.clock import blocks, monday

from .data import HERE, ROOT, nba
from .model import configuration
from .replay import grade


def durations(d):
    paths = []
    for folder, pin in [("arena/earlier", "arena/early.sha256"), ("nba", "trials.sha256")]:
        for key, sha in files(HERE.parent / pin).items():
            if key.startswith("team_game_logs-"):
                path = Path(".data") / folder / key
                require(checksum(path) == sha, "team minutes drift")
                paths.append(str(path))
    with duckdb.connect(config={"threads": 1}) as db:
        db.read_parquet(paths, union_by_name=True).create_view("teams")
        rows = db.sql("""select game_id,count(distinct team_id),min(min),max(min),sum(pts),count(*)
                    from teams where game_id like '002%' group by 1""").fetchall()
    table = {k: (n, a, b, t, c) for k, n, a, b, t, c in rows}
    out = []
    for key, total in zip(d["event"], d["total"], strict=True):
        n, lo, hi, t, c = table[key]
        periods = round((lo - 48) / 5)
        require(
            n == c == 2
            and t == total
            and periods >= 0
            and max(abs(v - 48 - 5 * periods) for v in (lo, hi)) <= 0.5,
            "inconsistent duration " + key,
        )
        out.append(periods)
    return np.array(out)


def group(m):
    return np.clip((np.abs(m) - 1) // 3, 0, 5).astype(int)


def train(d, ot, lag=0):
    counts = np.full(6, 50.0)
    extra = np.full(6, 2.5)
    n = np.array([100.0, 10.0])
    sums = n * np.array([-1.0, 20.0])
    ss = n * np.array([17.0**2 + 1, 20.0**2 + 400])
    out = np.zeros((len(ot), 11))
    league = 5
    seen = 100
    for _, ix, past in blocks(d["cut"], d["ready"] + lag):
        for j in past:
            label = int(ot[j])
            k = group(d["margin"][j])
            counts[k] += 1
            extra[k] += label
            seen += 1
            league += label
            residual = d["total"][j] - d["mu"][j]
            n[label] += 1
            sums[label] += residual
            ss[label] += residual**2
        means = sums / n
        out[ix] = np.r_[means, np.sqrt(ss / n - means**2), league / seen, extra / counts]
    return out


def issue(g, p, mu, params):
    loc = params[:2] + mu
    regular, extra = [g.normal(p, x, s) for x, s in zip(loc, params[2:4], strict=True)]
    risk = params[5:][group(g.margins)]
    return (regular.mix(extra, params[4]), params[4]), (regular.mix(extra, risk), float(p @ risk))


def score(d, ot, params, late, test):
    path = ROOT / "nba.npz"
    old = json.loads((HERE / "report.json").read_text())["nba"]
    require(checksum(path) == old["forecast"], "W66 drift")
    with np.load(path) as f:
        sd = f["params"][:, 0]
        for k in ("event", "p", "mu", "cut"):
            np.testing.assert_array_equal(f[k], d[k])
    g, _, _ = configuration("nba")
    rows = []
    for j in np.flatnonzero(test):
        p = d["p"][j]
        mu = d["mu"][j]
        common, conditional = issue(g, p, mu, params[j])
        _, delayed = issue(g, p, mu, late[j])
        row = {}
        for k, (f, prob) in dict(
            base=(g.normal(p, mu, sd[j]), common[1]),
            common=common,
            conditional=conditional,
            delayed=delayed,
        ).items():
            m, t = int(d["margin"][j]), int(d["total"][j])
            require(np.max(np.abs(f.pmf("margin") - p)) < 1e-12, "margin drift")
            row[k] = dict(
                **grade(f, m, t, float(d["close_total"][j])), risk=prob, ot=(prob - int(ot[j])) ** 2
            )
        rows.append(row)
    scores = {
        k: {name: np.array([row[k][name] for row in rows]) for name in rows[0][k]} for k in rows[0]
    }
    for name, value in old["full"]["models"]["base"].items():
        require(
            abs(np.nanmean(scores["base"][name][d["year"][test] < 2027]) - value) < 1e-12,
            "W66 mismatch",
        )
    return scores


def summarize(scores, d, ot, test, mask):
    y = d["year"][test]
    w = monday(d["cut"][test])
    pairs = {}
    for k in ("base", "common"):
        for metric in ("exact", "total_rps", "ot") if k == "common" else ("exact", "total_rps"):
            pairs[k + "_" + metric] = compare(
                w[mask], scores[k][metric][mask], scores["conditional"][metric][mask], 5, y[mask]
            )
    x = np.abs(d["x"][test])
    groups = {}
    for name, part in [("under3", x < 3), ("3to7", (x >= 3) & (x < 7)), ("7plus", x >= 7)]:
        use = part & mask
        groups[name] = dict(
            n=int(use.sum()),
            actual=float(ot[test][use].mean()),
            predicted=float(scores["conditional"]["risk"][use].mean()),
        )
    return dict(
        pairs=pairs,
        groups=groups,
        n=int(mask.sum()),
        overtimes=int(ot[test][mask].sum()),
        means={
            k: {name: float(np.nanmean(v[mask])) for name, v in a.items()}
            for k, a in scores.items()
        },
        seasons={
            str(t): {
                name: float(
                    (scores["conditional"][name] - scores["base"][name])[mask & (y == t)].mean()
                )
                for name in ("ot", "total_rps", "exact")
            }
            for t in np.unique(y[mask])
        },
    )


def main():
    d = nba()
    periods = durations(d)
    ot = periods > 0
    params = train(d, ot)
    late = train(d, ot, 48 * 3600)
    pivot = np.sort(d["cut"])[len(ot) * 3 // 4]
    future = d["ready"] > pivot
    alt = train(
        dict(d, total=np.where(future, 1, d["total"]), margin=np.where(future, 1, d["margin"])),
        ot ^ future,
    )
    changed = np.any(params != alt, axis=1)
    past = d["cut"] <= pivot
    require(not changed[past].any() and changed.any(), "future input contamination")
    test = d["year"] >= 2020
    main = d["year"][test] < 2027
    scores = score(d, ot, params, late, test)
    out = dict(
        full=summarize(scores, d, ot, test, main),
        partial=summarize(scores, d, ot, test, ~main),
        plan=checksum(HERE / "overtime.md"),
        reference=checksum(HERE / "report.json"),
        audit=dict(
            earlier=int(past.sum()), pending=int((past & future).sum()), changed=int(changed.sum())
        ),
        last=params[-1].tolist(),
    )
    path = ROOT / "overtime.npz"
    np.savez(path, event=d["event"], cut=d["cut"], params=params)
    out["forecast"] = checksum(path)
    (ROOT / "overtime.json").write_text(
        json.dumps(out, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(out["full"]["pairs"], out["full"]["groups"], flush=True)


if __name__ == "__main__":
    main()
