"""Controlled joint PRA test using the same neighbors for both methods."""

from time import perf_counter

import numpy as np
from scipy.fft import rfft, irfft
from scipy.spatial import cKDTree


def distributions(sample):
    # sample has shape (players, neighbors, 3). The sum fits exactly in 256 support points.
    m, k, _ = sample.shape
    offset = 256 * np.arange(m)[:, None]

    def hist(v):
        return np.bincount((offset + v).ravel(), minlength=256 * m).reshape(m, 256) / k

    joint = hist(sample.sum(axis=2))
    spectrum = rfft(hist(sample[:, :, 0]))
    for j in (1, 2):
        spectrum *= rfft(hist(sample[:, :, j]))
    independent = irfft(spectrum, n=256)
    assert np.all(sample.max(axis=1).sum(1) < 256)
    assert independent.min() > -1e-9
    assert np.allclose((independent * np.arange(256)).sum(1), (joint * np.arange(256)).sum(1))
    return joint, independent


def grade(pmf, y):
    cdf = np.cumsum(pmf, axis=1)
    crps = np.sum((cdf - (np.arange(pmf.shape[1]) >= y[:, None])) ** 2, axis=1)
    lo = np.argmax(cdf >= 0.10, axis=1)
    hi = np.argmax(cdf >= 0.90, axis=1)
    return np.column_stack([crps, (lo <= y) & (y <= hi), hi - lo])


def compare(df, predictions, days, paired, lookup_class):
    cols = ["pts", "reb", "ast"]
    actual = np.column_stack([df[c] for c in cols]).astype(int)
    seasons = df["season"]
    test_days = days[(seasons == 2025) | (seasons == 2026)]
    methods = ["direct", "blend", "neighbors", "independent"]
    scores = {k: [] for k in methods}
    start = perf_counter()
    for end in (2025, 2026):
        prev = seasons == end - 1
        this = seasons == end

        def projections(yr):
            return np.column_stack([predictions[yr][c]["roles"] for c in cols])

        ref = projections(end - 1)
        scale = ref.std(axis=0)
        tree = cKDTree(ref / scale)
        test = projections(end) / scale
        past = actual[prev]
        y = actual[this].sum(axis=1)
        tables = {
            m: lookup_class(predictions[end - 1]["pra"][m], past.sum(axis=1))
            for m in ("roles", "role_blend")
        }
        for pos in range(0, len(test), 256):
            section = slice(pos, pos + 256)
            _, idx = tree.query(test[section], k=256, workers=1)
            joint, ind = distributions(past[idx])
            scores["neighbors"].append(grade(joint, y[section]))
            scores["independent"].append(grade(ind, y[section]))
            for key, m in [("direct", "roles"), ("blend", "role_blend")]:
                tab = tables[m]
                ids = tab.ids(predictions[end]["pra"][m][section])
                scores[key].append(grade(tab.freq[ids], y[section]))
    print(
        "PRA distribution study, observations",
        len(test_days),
        "seconds",
        round(perf_counter() - start, 3),
    )
    print("method | CRPS | central 80% inclusive coverage | width")
    combined = {k: np.vstack(v) for k, v in scores.items()}
    for name, s in combined.items():
        print(name, *(f"{v:.5f}" for v in s.mean(0)), sep=" | ")
    for other in ("independent", "direct", "blend"):
        print(
            "CRPS neighbors minus",
            other,
            paired(test_days, combined["neighbors"][:, 0] - combined[other][:, 0]),
        )
