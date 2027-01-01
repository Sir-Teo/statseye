"""W124. Duplicate clusters deliberately to stress sequential inference."""

from datetime import UTC, datetime, timedelta

import numpy as np

from research.arena.data import checksum
from research.combinations.source import write
from statseye_lab.sequence import FRACTIONS, ScoreSequence, advantages

from .source import HERE, ROOT


def experiment(probabilities, rng, n=10000):
    p = np.asarray(probabilities)
    y = rng.random((n, len(p))) < p
    lo, hi = advantages(0.5, 0.55)
    increments = np.where(y, hi, lo)
    s = np.cumsum(increments, axis=1)
    expect = np.cumsum(p * hi + (1 - p) * lo)
    t = np.arange(1, len(p) + 1)
    v = t * ((hi - lo) / 2) ** 2
    log_e = np.full(s.shape, -np.inf)
    for f in FRACTIONS:
        part = np.cumsum(np.log1p(f * increments / -lo), axis=1)
        log_e = np.logaddexp(log_e, part)
    log_e -= np.log(len(FRACTIONS))
    report = {}
    for repeat in (1, 30):
        radius = (
            np.sqrt((0.1 + v * repeat) * (np.log1p(v * repeat / 0.1) - 2 * np.log(0.05))) / repeat
        )
        crossing = (np.abs(s - expect) > radius).any(1)
        positive = (s > radius).any(1)
        report[str(repeat)] = dict(any_miss=int(crossing.sum()), positive=int(positive.sum()))
        if repeat == 1:
            seq = ScoreSequence(rho=0.1)
            pred_a = dict.fromkeys(map(str, range(30)), 0.5)
            pred_b = dict.fromkeys(pred_a, 0.55)
            for i, outcome in enumerate(y[0]):
                issue = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=i)
                seq.issue(issue, pred_a, pred_b)
                result = seq.resolve(
                    issue + timedelta(hours=12), dict.fromkeys(pred_a, int(outcome))
                )
                np.testing.assert_allclose(
                    [result.mean_gain, result.lower, result.upper, result.log_e],
                    [
                        s[0, i] / t[i],
                        (s[0, i] - radius[i]) / t[i],
                        (s[0, i] + radius[i]) / t[i],
                        log_e[0, i],
                    ],
                    atol=1e-11,
                    rtol=0,
                )
    return dict(
        n=n, blocks=len(p), log_e_reject=int((log_e >= np.log(20)).any(1).sum()), intervals=report
    )


def run():
    rng = np.random.default_rng(12142026)
    profiles = dict(
        null=np.full(200, 0.525),
        small=np.full(200, 0.575),
        large=np.full(200, 0.675),
        drift=np.tile([0.425, 0.625], 100),
    )
    result = {k: experiment(v, rng) for k, v in profiles.items()}
    write(ROOT / "calibration.json", dict(plan=checksum(HERE / "sequence.md"), results=result))
    print(result)


if __name__ == "__main__":
    run()
