"""Numerical experiment. Probabilities under a synthetic model, no real predictions."""

from itertools import product
from time import perf_counter

import numpy as np
from scipy.special import ndtr
from scipy.stats import qmc


def enumerate_outcomes(base, play, impact, sd):
    states = np.array(list(product([0, 1], repeat=play.shape[1])))
    chance = np.prod(np.where(states[None, :, :], play[:, None, :], 1 - play[:, None, :]), axis=2)
    assert np.allclose(chance.sum(axis=1), 1)
    margin = base[:, None] + np.einsum("ij,kj->ik", impact, states)
    return np.sum(chance * ndtr(margin / sd[:, None]), axis=1)


def approximate(base, play, impact, sd, n, method, seed):
    # Each batch reuses uniforms across matchups for speed. Each case still has n draws.
    if method.startswith("sobol"):
        u = qmc.Sobol(4, scramble=True, seed=seed).random_base2(int(np.log2(n)))
    else:
        u = np.random.default_rng(seed).random((n, 4))
    margin = np.broadcast_to(base[:, None], (len(base), n)).copy()
    for j in range(3):
        margin += (u[None, :, j] < play[:, j, None]) * impact[:, j, None]
    p = ndtr(margin / sd[:, None])
    return p.mean(1) if method.endswith("conditional") else (u[None, :, 3] < p).mean(1)


def run():
    rng = np.random.default_rng(17)
    cases = 128
    data = (
        rng.uniform(-10, 10, cases),
        rng.uniform(0.1, 0.9, (cases, 3)),
        rng.uniform(1, 7, (cases, 3)) * [1, 1, -1],
        rng.uniform(10, 16, cases),
    )
    truth = enumerate_outcomes(*data)
    print("Synthetic game win probabilities. 128 cases, 12 seeds; errors in percentage points")
    print("Method | states or draws per game | RMSE | p95 absolute error | median ms per 128 cases")
    for method in ("exact", "random", "random_conditional", "sobol", "sobol_conditional"):
        for n in ([8] if method == "exact" else [64, 512, 4096]):
            errors = []
            times = []
            for seed in range(12):
                start = perf_counter()
                p = (
                    enumerate_outcomes(*data)
                    if method == "exact"
                    else approximate(*data, n, method, seed)
                )
                times.append((perf_counter() - start) * 1000)
                errors.extend(100 * (p - truth))
            print(
                f"{method} | {n} | {np.mean(np.square(errors))**.5:.4f} | "
                f"{np.quantile(np.abs(errors),.95):.4f} | {np.median(times):.3f}"
            )
    # Compare noisy vs common draws for changes under a forced absence.
    absent = data[1].copy()
    absent[:, 0] = 0
    other = (data[0], absent, *data[2:])
    effect = enumerate_outcomes(*other) - truth
    for shared in (False, True):
        errs = []
        for seed in range(12):
            regular = approximate(*data, 512, "random", seed)
            out = approximate(*other, 512, "random", seed if shared else seed + 100)
            errs.extend((out - regular - effect) * 100)
        print(
            "Shock delta RMSE, 512 random draws, shared",
            shared,
            round(np.mean(np.square(errs)) ** 0.5, 4),
        )


if __name__ == "__main__":
    run()
