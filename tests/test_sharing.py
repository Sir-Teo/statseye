import numpy as np
import pytest

from statseye.sharing import SharedRidge


@pytest.mark.parametrize("chosen", [[True, False, True], [True] * 3, [False] * 3])
@pytest.mark.parametrize("control", [True, False])
def test_shared_fit_matches_direct_joint_least_squares(chosen, control):
    # Independently construct a stacked least squares problem with explicit
    # columns for every league's intercept, slopes and the common coefficients.
    rng = np.random.default_rng(934)
    ridge = SharedRidge(3)
    mask = np.array(chosen)
    n = 12 + mask.sum()
    xrows = []
    labels = []
    design = {}
    for i, name in enumerate(["nba", "nfl", "nhl"]):
        x = rng.normal(size=(10 + i, 3)) * (1 + i) + i
        if i == 1:
            x[:, 0] = 1
        y = rng.normal(size=len(x))
        for chunk in np.array_split(np.arange(len(x)), 3):
            ridge.update(name, x[chunk], y[chunk])
        local = np.eye(n)[4 * i : 4 * i + 3]
        a = (x - x.mean(0)) / np.sqrt(np.maximum(x.var(0), 1e-6))
        d = a @ local + np.eye(n)[4 * i + 3]
        design[name] = (x, d)
        delta = local[mask].copy()
        if not control:
            delta -= np.eye(n)[12:]
        xrows.extend([d, local * np.sqrt(2), delta * np.sqrt(5)])
        labels.extend([y, np.zeros(3), np.zeros(mask.sum())])
    xrows.append(np.eye(n)[12:] * np.sqrt(2))
    labels.append(np.zeros(mask.sum()))
    b = np.linalg.lstsq(np.vstack(xrows), np.concatenate(labels), rcond=None)[0]
    frozen = ridge.freeze(penalty=2, coupling=5, shared=mask, control=control)
    assert ridge.counts == {"nba": 10, "nfl": 11, "nhl": 12}
    ridge.update("nba", [[1, 3, 4]], [0.8])
    for name, (x, d) in design.items():
        np.testing.assert_allclose(frozen[name].predict(x), d @ b, atol=1e-12, rtol=0)


def test_partial_pooling_preserves_domain_means():
    m = SharedRidge(1)
    m.update("a", [[0], [1], [2]], [9, 10, 11])
    m.update("b", [[0], [1], [2]], [5, 5, 5])
    independent = m.freeze(coupling=0)
    coupled = m.freeze()
    assert independent["b"].slopes == (0.0,)
    assert 0 < coupled["b"].slopes[0] < coupled["a"].slopes[0] < independent["a"].slopes[0]
    assert coupled["a"].predict([[1]])[0] == pytest.approx(10)
    assert coupled["b"].predict([[1]])[0] == pytest.approx(5)


def test_validation_and_empty_domains():
    m = SharedRidge(2)
    m.update("empty", np.empty((0, 2)), [])
    assert m.counts == {}
    with pytest.raises(ValueError):
        m.freeze()
    for name, x, y in [
        ("a", [[1, 2]], []),
        ("b", [[1, 2]], [np.nan]),
        ("c", [[1]], [2]),
        ("", [[1, 2]], [1]),
    ]:
        with pytest.raises(ValueError):
            m.update(name, x, y)
    m.update("a", [[1, 2]], [3])
    for kw in [
        dict(shared=[True]),
        dict(shared=[1, 1]),
        dict(penalty=0),
        dict(coupling=np.inf),
        dict(control=1),
    ]:
        with pytest.raises(ValueError):
            m.freeze(**kw)
    with pytest.raises(ValueError):
        m.freeze()["a"].predict([[1, 2, 3]])
