"""W279. Forecast an entrant distribution before observing the departing player."""

from collections import defaultdict, deque

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.lateprops.grade import paired
from research.memory.data import load
from research.memory.personal import saved

from .data import HERE, PLAN, ROOT, archive

HALF = 0.5 ** (1 / 8)
ARMS = ("pooled", "directed", "symmetric")


def probabilities(links, entries, p):
    # The final column carries entry mass outside today's candidate list.
    n = len(p)
    require(
        links.shape == (n, n + 1)
        and entries.shape == (n + 1,)
        and np.all((p >= 0) & (p <= 1))
        and (links >= 0).all()
        and (entries >= 0).all()
        and not links[np.arange(n), np.arange(n)].any(),
        "invalid roster",
    )
    available = np.r_[0.02 + 0.98 * p, 1.0]
    weights = np.broadcast_to(entries + 1.0, links.shape).copy()
    np.fill_diagonal(weights, 0.0)

    def normalize(v):
        return v / v.sum(1, keepdims=True)

    prior = normalize(weights)
    sym = links.copy()
    sym[:, :n] = (links[:, :n] + links[:, :n].T) / 2
    return {
        k: normalize(v * available)
        for k, v in (
            ("pooled", prior),
            ("directed", links + 4 * prior),
            ("symmetric", sym + 4 * prior),
        )
    }


def vectors(probs, entries, departures, role, base, p):
    minutes, shots = role.T
    missing = role - p[:, None] * base[:, [0, 6]]
    x = np.column_stack(
        (
            role,
            base[:, :8],
            p,
            entries,
            departures,
            missing,
            np.maximum(missing, 0).sum(0) - np.maximum(missing, 0),
        )
    )
    primary = minutes * (p < 0.1)
    x = np.column_stack((x, primary.sum() - primary))
    # Keep the personal utilization and the volume of available work
    # common. Only the mapping from exiting player to recipient changes.
    shock = np.column_stack((missing, np.maximum(missing, 0), primary, minutes * (1 - p)))
    for k, q in probs.items():
        flow = q[:, : len(p)].T @ shock
        if k == "pooled":
            x = np.column_stack((x, flow))
    outputs = {}
    for k in ("directed", "symmetric"):
        extra = (probs[k] - probs["pooled"])[:, : len(p)].T @ shock
        outputs[k] = np.column_stack((extra, extra * base[:, :1] / 30))
    outputs["wrong"] = np.roll(outputs["directed"], 1, axis=0)
    return dict(context=x, role=role, **outputs)


def streams(rows, history, ids, cut, lag):
    # Allocate storage for indices only. Neither candidate mass nor
    # smoothing depends on the number of IDs seen in the full season.
    people = sorted({p for r in history for p in r["role"]} | set(ids[np.concatenate(rows)]))
    index = {p: i for i, p in enumerate(people)}
    n = len(people)
    active = np.zeros((n, n))
    recent = deque(maxlen=10)
    queue = deque()
    times = [r["ready"] + lag for r in history]
    j = 0
    for ix in rows:
        t = cut[ix[0]]
        while j < len(times) and times[j] <= t:
            r = history[j]
            links = np.zeros_like(active)
            personal = np.zeros((n, 2))
            for u, v, w in r["links"]:
                links[index[u], index[v]] = w
            for u, v in r["role"].items():
                personal[index[u]] = v
            recent.append(personal)
            active *= HALF
            active += links
            queue.append(links)
            if len(queue) > 30:
                active -= queue.popleft() * HALF**30
            j += 1
        require((not j or times[j - 1] <= t) and (j == len(times) or times[j] > t), "release error")
        if j:
            # Clear roundoff left by a contribution leaving the window.
            active[abs(active) < 1e-12] = 0.0
        own = np.array([index[p] for p in ids[ix]])
        outside = np.ones(n, bool)
        outside[own] = False
        matrix = np.column_stack((active[np.ix_(own, own)], active[own][:, outside].sum(1)))
        incoming = active.sum(0)
        entries = np.r_[incoming[own], incoming[outside].sum()]
        role = np.mean(recent, axis=0)[own] if recent else np.zeros((len(ix), 2))
        yield ix, matrix, entries, role


def build(d, b, archive_rows, lag=0, score=True):
    groups = defaultdict(list)
    histories = defaultdict(list)
    truth = {}
    cut = d["cut"] + 900
    for r in archive_rows:
        histories[r["year"], r["team"]].append(r)
        truth[r["event"], r["team"]] = r
    for rows in np.split(
        np.argsort(d["club"], kind="stable"), np.cumsum(np.bincount(d["club"]))[:-1]
    ):
        i = rows[0]
        require(
            len(set(d["pid"][rows])) == len(rows)
            and np.all(cut[rows] == cut[i])
            and np.all(d["event"][rows] == d["event"][i])
            and np.all(d["team"][rows] == d["team"][i]),
            "unmatched roster",
        )
        groups[d["year"][i], d["team"][i]].append(rows)
    features = {}
    observations = []
    misses = 0
    covered = np.zeros(len(cut), bool)
    for key, teams in groups.items():
        hist = sorted(histories[key], key=lambda r: (r["ready"], r["event"]))
        teams.sort(key=lambda ix: cut[ix[0]])
        for ix, L, e, role in streams(teams, hist, d["pid"], cut, lag):
            p = d["15"][ix]
            probs = probabilities(L, e, p)
            v = vectors(probs, e[:-1], L.sum(1), role, b[ix], p)
            for k, x in v.items():
                if k not in features:
                    features[k] = np.empty((len(cut), x.shape[1]))
                features[k][ix] = x
            covered[ix] = True
            if not score or key[0] < 2025:
                continue
            i = ix[0]
            r = truth.get((d["event"][i], key[1]))
            if r is None:
                continue
            require(r["ready"] == d["ready"][i] > cut[i], "target timing")
            lookup = {p: j for j, p in enumerate(d["pid"][ix])}
            for u, w in r["single"]:
                if u not in lookup:
                    misses += 1
                    continue
                target = lookup.get(w, len(ix))
                values = []
                for arm in ARMS:
                    q = probs[arm][lookup[u]]
                    values.extend(
                        (-np.log(q[target]), float(q.argmax() == target), q @ q + 1 - 2 * q[target])
                    )
                observations.append([i, int(target == len(ix)), *values])
    require(covered.all(), "missing features")
    return features, np.asarray(observations), misses


def grade(d, z):
    ix = z[:, 0].astype(int)
    results = {}
    for y in (2025, 2026, 2027):
        m = d["year"][ix] == y
        s = ix[m]
        f = dict(event=d["event"][s], cut=d["cut"][s] + 900)
        r = dict(n=len(s), outside=int(z[m, 1].sum()), games=len(set(f["event"])))
        for j, k in enumerate(("log", "accuracy", "brier")):
            values = {arm: z[m, 2 + 3 * i + j] for i, arm in enumerate(ARMS)}
            r[k] = {a: v.mean() for a, v in values.items()}
            if k == "log":
                r["tests"] = paired(f, values, [(name, "pooled") for name in ARMS[1:]])
        results[str(y)] = r
        print(y, r["log"], r["accuracy"], flush=True)
    return results


def run():
    d, _, _ = load()
    b = saved(d)["personal"]
    a = archive()
    fresh, z, miss = build(d, b, a)
    delayed, w, _ = build(d, b, a, lag=172800)
    np.testing.assert_array_equal(z[:, :2], w[:, :2])
    pivot = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
    early = d["cut"] + 900 <= pivot
    changed, _, _ = build(d, b, [r for r in a if r["ready"] <= pivot], score=False)
    for k in fresh:
        np.testing.assert_allclose(fresh[k][early], changed[k][early], rtol=0, atol=1e-10)
    n = int((np.abs(fresh["directed"] - changed["directed"]) > 1e-8).any(1).sum())
    require(n > 0, "ineffective change")
    path = ROOT / "links.npz"
    np.savez_compressed(
        path,
        **fresh,
        **{"delay_" + k: v for k, v in delayed.items()},
        **{k: d[k] for k in ("event", "pid", "cut")},
    )
    write(
        ROOT / "links.json",
        dict(
            file=checksum(path),
            plan=PLAN,
            data=checksum(HERE / "data.json"),
            base=checksum(HERE.parent / "memory/personal.json"),
            missed_departures=miss,
            early=int(early.sum()),
            changed=n,
            results=grade(d, z),
            delayed=grade(d, w),
        ),
    )


if __name__ == "__main__":
    run()
