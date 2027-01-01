"""W284–286. Forecast the first joint change on each side before tip."""

import json
from collections import defaultdict

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.memory.data import load
from research.memory.personal import saved
from research.stints.source import YEARS, file
from statseye_lab.choice import ConditionalChoice
from statseye_lab.substitutions import substitutions

from .data import HERE, ROOT, archive, check
from .links import streams

PROTOCOL = "f6bc4698e04913d6350bc93f7b92f63d3a4344877bb604c36e292394fe34cbab"
ARMS = ("role", "history", "links")


def raw():
    check()
    records = archive()
    valid = {(r["event"], r["team"]) for r in records}
    first = {}
    with duckdb.connect(config={"threads": 1}) as db:
        for year in YEARS[2:]:
            groups = defaultdict(list)
            for event, team, p, a, b in db.execute(
                """select game_id,team_id,player_id,in_time,out_time
                from read_parquet(?) where game_id like '002%' order by game_id,team_id,player_id,in_time""",
                [str(file("game_rotations", year))],
            ).fetchall():
                groups[event, team].append((p, a, b))
            for key, rows in groups.items():
                if key in valid:
                    seq = substitutions(rows, slots=5, end=2880, breaks=(720, 1440, 2160))
                    if seq:
                        first[key] = seq[0]
    return records, first


def role(p, start, base):
    m = base[:, 0] / 36
    x = np.column_stack(
        (
            p,
            start,
            p * start,
            p * (1 - start),
            m,
            m * m,
            base[:, 6] / 20,
            np.log(0.01 + p),
            np.log(0.01 + start),
            np.log(1.01 - start),
            m * start,
        )
    )
    return np.column_stack((np.vstack((x, np.zeros(x.shape[1]))), np.r_[np.zeros(len(x)), 1.0]))


def target(ids, change):
    index = {k: i for i, k in enumerate(ids)}

    def observed(players):
        return np.bincount([index.get(k, len(ids)) for k in players], minlength=len(ids) + 1) / len(
            players
        )

    return np.column_stack((observed(change.leaving), observed(change.entering)))


def design(p, start, base, all_counts, entries, opening_counts, incoming):
    v = role(p, start, base)
    counts = np.column_stack(
        (
            np.r_[all_counts.sum(1), 0.0],
            entries,
            np.r_[opening_counts.sum(1), 0.0],
            incoming,
        )
    )
    x = np.column_stack((v, np.log1p(counts), np.sqrt(counts)))
    n = len(p) + 1
    valid = ~np.eye(n, dtype=bool)
    valid[-1, -1] = True
    left, right = np.nonzero(valid)
    z = np.log1p(
        np.column_stack(
            [np.vstack((M, np.zeros(n)))[left, right] for M in (all_counts, opening_counts)]
        )
    )
    return x, z, left, right


def sample(d, b, late, records, first, delay, *, remove_after=np.inf):
    group = defaultdict(list)
    for ix in np.split(
        np.argsort(d["club"], kind="stable"), np.cumsum(np.bincount(d["club"]))[:-1]
    ):
        if d["year"][ix[0]] >= 2024:
            group[d["year"][ix[0]], d["team"][ix[0]]].append(ix)
    histories = defaultdict(list)
    opens = defaultdict(list)
    for r in records:
        if r["year"] < 2024 or r["ready"] > remove_after:
            continue
        k = r["year"], r["team"]
        histories[k].append(r)
        change = first.get((r["event"], r["team"]))
        edges = [] if change is None else list(change.credits())
        opens[k].append(dict(r, links=edges))
    rows = []
    cut = d["cut"] + 900
    for key, teams in group.items():
        teams.sort(key=lambda ix: cut[ix[0]])

        def build_stream(history, teams=teams):
            return streams(
                teams, sorted(history, key=lambda r: (r["ready"], r["event"])), d["pid"], cut, delay
            )

        for a, c in zip(build_stream(histories[key]), build_stream(opens[key]), strict=True):
            ix, all_counts, entries, _ = a
            _, opening_counts, incoming, _ = c
            i = ix[0]
            x, z, left, right = design(
                d["15"][ix], late[ix], b[ix], all_counts, entries, opening_counts, incoming
            )
            # Only after features are fixed, attach a target for replay.
            label = first.get((d["event"][i], key[1]))
            if label is not None:
                y = target(d["pid"][ix], label)
                rows.append((i, len(label.leaving), x, y, z, left, right))
    rows.sort(key=lambda r: r[0])
    ix = np.array([r[0] for r in rows])
    sizes = np.array([len(r[2]) for r in rows])
    shift = np.repeat(np.r_[0, np.cumsum(sizes[:-1])], sizes * sizes - sizes + 1)
    left, right = (np.concatenate([r[j] for r in rows]) + shift for j in (5, 6))
    return dict(
        event=d["event"][ix],
        team=d["team"][ix],
        cut=cut[ix],
        ready=d["ready"][ix] + delay,
        year=d["year"][ix],
        batch=np.array([r[1] for r in rows]),
        sizes=sizes,
        x=np.vstack([r[2] for r in rows]),
        y=np.vstack([r[3] for r in rows]),
        z=np.vstack([r[4] for r in rows]),
        left=left,
        right=right,
        role=role(d["15"][:1], late[:1], b[:1]).shape[1],
    )


def predict(s):
    n = s["sizes"]
    g = np.repeat(np.arange(len(n)), n)
    m = n * n - n + 1
    h = np.repeat(np.arange(len(m)), m)
    u, v = s["left"], s["right"]
    require(np.array_equal(g[u], h) and np.array_equal(g[v], h), "pair crosses team")
    y = s["y"][u, 0] * s["y"][v, 1]
    require((s["ready"] > s["cut"]).all(), "invalid releases")
    out = {k: np.zeros(len(y)) for k in ARMS}
    fits = {}
    for season in (2025, 2026, 2027):
        test = s["year"] == season
        train = (s["year"] < season) & (s["ready"] < s["cut"][test].min())
        tr = train[g]
        a, b = train[h], test[h]
        for name, x in (("role", s["x"][:, : s["role"]]), ("history", s["x"])):
            laws = []
            for j in (0, 1):
                fit = ConditionalChoice.fit(n[train], x[tr], s["y"][tr, j])
                laws.append(fit.log_probabilities(n, x))
            offset = laws[0][u] + laws[1][v]
            # Remove named self-pairs and normalize again.
            normalizer = np.add.reduceat(np.exp(offset), np.r_[0, np.cumsum(m[:-1])])
            out[name][b] = offset[b] - np.log(normalizer[h[b]])
        link = ConditionalChoice.fit(m[train], s["z"][a], y[a], offset=offset[a])
        out["links"][b] = link.log_probabilities(m[test], s["z"][b], offset=offset[b])
        fits[str(season)] = dict(
            train=int(train.sum()),
            latest=int(s["ready"][train].max()),
            first=int(s["cut"][test].min()),
            slopes=list(link.slopes),
        )
    return out, fits


def metrics(s, pred):
    n = s["sizes"]
    m = n * n - n + 1
    g = np.repeat(np.arange(len(n)), n)
    h = np.repeat(np.arange(len(m)), m)
    u, v = s["left"], s["right"]
    y = s["y"][u, 0] * s["y"][v, 1]

    def reduce(x):
        return np.bincount(h, weights=x)

    valid = s["year"] >= 2025
    np.testing.assert_allclose(reduce(y), 1.0, atol=1e-12)
    out = {}
    pairs = [("links", "role"), ("links", "history"), ("history", "role")]
    loss = defaultdict(dict)
    for name, lp in pred.items():
        q = np.exp(lp)
        np.testing.assert_allclose(reduce(q)[valid], 1.0, atol=1e-12)
        loss["joint"][name] = -reduce(lp * y)
        for j, (label, idx) in enumerate((("leaving", u), ("entering", v))):
            r = np.bincount(idx, weights=q)
            actual = s["y"][:, j]
            loss[label][name] = -np.bincount(g, weights=actual * np.log(r))
            best = np.maximum.reduceat(r, np.r_[0, np.cumsum(n[:-1])])
            chosen = np.minimum.reduceat(
                np.where(r == best[g], np.arange(len(r)), len(r)), np.r_[0, np.cumsum(n[:-1])]
            )
            loss[label + "_hit"][name] = (actual[chosen] > 0).astype(float)
    for year in (2025, 2026, 2027):
        use = s["year"] == year
        last = np.cumsum(n) - 1
        stats = dict(
            n=int(use.sum()),
            games=len(set(s["event"][use])),
            outside=(s["y"][last][use] > 0).mean(0).tolist(),
        )
        for label in (*loss, "single"):
            mask = use if label != "single" else use & (s["batch"] == 1)
            frame = {k: s[k][mask] for k in ("cut", "event")}
            values = {k: v[mask] for k, v in loss[label if label != "single" else "joint"].items()}
            stats[label] = dict(n=int(mask.sum()), means={k: v.mean() for k, v in values.items()})
            if not label.endswith("_hit"):
                stats[label]["tests"] = paired(frame, values, pairs)
        stats["passed"] = all(
            stats["joint"]["tests"]["links_vs_" + k][unit]["interval"][1] < 0
            for k in ("role", "history")
            for unit in ("game", "week")
        )
        out[str(year)] = stats
        print(
            year,
            stats["joint"]["means"],
            stats["entering_hit"]["means"],
            stats["passed"],
            flush=True,
        )
    return out


def run():
    require(checksum(HERE / "opening.md") == PROTOCOL, "plan drift")
    d, _, _ = load()
    b = saved(d)["personal"]
    path = ROOT.parent / "teammates/lineup.npz"
    require(
        checksum(path) == json.loads((HERE.parent / "teammates/roles.json").read_text())["file"],
        "W218 drift",
    )
    with np.load(path) as f:
        for k in ("pid", "event"):
            np.testing.assert_array_equal(d[k], f[k])
        late = f["late"]
    records, first = raw()
    results = {}
    for delay in (0, 172800):
        args = d, b, late, records, first, delay
        s = sample(*args)
        pred, fits = predict(s)
        if not delay:
            pivot = np.median(s["cut"][s["year"] == 2026])
            early = s["cut"] <= pivot
            alt = sample(*args, remove_after=pivot)
            xmask = np.repeat(early, s["sizes"])
            zmask = np.repeat(early, s["sizes"] ** 2 - s["sizes"] + 1)
            for k, m in [("x", xmask), ("z", zmask)]:
                np.testing.assert_allclose(alt[k][m], s[k][m], atol=1e-10, rtol=0)
            alt["y"][np.repeat(s["ready"] > pivot, s["sizes"])] = s["y"][
                np.repeat(s["ready"] > pivot, s["sizes"])
            ][:, ::-1]
            other, _ = predict(alt)
            for k in ARMS:
                np.testing.assert_allclose(pred[k][zmask], other[k][zmask], atol=1e-9, rtol=0)
            changed = int((abs(pred["links"] - other["links"]) > 1e-8).sum())
            require(changed > 0, "inactive mutation")
            audit = dict(
                early=int((early & (s["year"] >= 2025)).sum()), changed_pair_scores=changed
            )
        results[str(delay)] = dict(fits=fits, scores=metrics(s, pred))
    write(
        ROOT / "opening.json",
        dict(
            plan=PROTOCOL,
            results=results,
            source=checksum(HERE / "data.json"),
            starter=checksum(path),
            audit=audit,
            valid=len(first),
        ),
    )


if __name__ == "__main__":
    run()
