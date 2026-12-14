"""Damped Newton fit for a finite exponential family with soft moment targets."""

import numpy as np


def fit_moments(log_prior, features, target, penalty, *, tolerance=1e-9, max_iter=80):
    """Solve the regularized dual. Rows are scenarios, columns are moments."""
    beta = np.zeros(features.shape[1])
    diagonal = np.broadcast_to(penalty, beta.shape)

    def evaluate(b):
        scores = log_prior + features @ b
        peak = scores.max()
        raw = np.exp(scores - peak)
        total = raw.sum()
        mass = raw / total
        mean = mass @ features
        gradient = mean - target + diagonal * b
        cost = peak + np.log(total) + b @ (0.5 * diagonal * b - target)
        return cost, mass, mean, gradient

    cost, mass, mean, grad = evaluate(beta)
    for i in range(max_iter + 1):
        residual = float(np.max(np.abs(grad)))
        if residual <= tolerance:
            return mass, i, residual
        if i == max_iter:
            break
        centered = features - mean
        hessian = centered.T @ (mass[:, None] * centered)
        hessian.flat[:: len(beta) + 1] += diagonal
        direction = np.linalg.solve(hessian, grad)
        decrease = grad @ direction
        scale = 1.0
        for _ in range(48):
            proposal = beta - scale * direction
            trial = evaluate(proposal)
            # When a large common logit cancels the linear term, the
            # predicted decrease can be smaller than objective roundoff.
            # Accept a contracting gradient in this regime only. Still
            # require the original gradient tolerance for termination.
            noise = 32 * np.finfo(float).eps * (1 + abs(cost) + np.linalg.norm(beta, 1))
            if (
                trial[0] <= cost - 1e-4 * scale * decrease
                and trial[0] < cost
                or (
                    scale * decrease <= noise
                    and trial[0] <= cost + noise
                    and np.max(np.abs(trial[3])) <= max(tolerance, 0.75 * residual)
                )
            ):
                beta = proposal
                cost, mass, mean, grad = trial
                break
            scale *= 0.5
        else:
            raise ArithmeticError("moment fit line search failed")
    raise ArithmeticError("moment fit did not converge")
