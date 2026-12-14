"""Read-only count distributions on tree partitions, with NumPy-only inference."""

import numpy as np

from .remainder import _mass, _observed, _shift


class CountForest:
    """Flat tree traversal and signed remaining-count histograms.

    Export fitted scikit-learn-style binary trees using only released examples.
    The fit and release clock belong to the caller. No Python objects or
    estimator code are deserialized. Each tree gets equal weight.
    """

    def __init__(self, *, schema, roots, feature, threshold, left, right, leaf, counts):
        schema, roots, feature, threshold, left, right, leaf, counts = (
            np.array(v, copy=True)
            for v in (schema, roots, feature, threshold, left, right, leaf, counts)
        )
        if any(a.dtype.kind != "i" for a in (schema, roots, feature, left, right, leaf, counts)):
            raise ValueError("expected signed integer indices and histograms")
        if schema.shape != (3,) or schema[0] != 1 or schema[1] < 1 or schema[2] < 2:
            raise ValueError("unsupported count forest schema")
        self.size = int(schema[2])
        self.n_features = int(schema[1])
        if (
            feature.ndim != 1
            or not feature.size
            or any(a.shape != feature.shape for a in (threshold, left, right, leaf))
        ):
            raise ValueError("invalid node arrays")
        if threshold.dtype.kind != "f" or not np.isfinite(threshold).all():
            raise ValueError("nonfinite or invalid split")
        if (
            roots.ndim != 1
            or not roots.size
            or roots[0] != 0
            or np.any(roots[1:] <= roots[:-1])
            or roots[-1] >= len(feature)
        ):
            raise ValueError("invalid tree roots")
        terminal = leaf >= 0
        branch = ~terminal
        if (
            counts.ndim != 2
            or counts.shape != (int(terminal.sum()), 2 * self.size - 1)
            or np.any(counts < 0)
            or not np.array_equal(leaf[terminal], np.arange(len(counts)))
        ):
            raise ValueError("invalid leaf histograms")
        if (
            np.any(feature[branch] < 0)
            or np.any(feature[branch] >= self.n_features)
            or np.any(leaf[branch] != -1)
            or np.any(left[terminal] != -1)
            or np.any(right[terminal] != -1)
        ):
            raise ValueError("invalid feature or terminal")
        ids = np.flatnonzero(branch)
        end = np.r_[roots[1:], len(feature)][np.searchsorted(roots, ids, side="right") - 1]
        for children in (left[branch], right[branch]):
            if np.any(children <= ids) or np.any(children >= end):
                raise ValueError("cycle or out-of-tree edge")
        if not np.array_equal(
            np.sort(np.concatenate((roots, left[branch], right[branch]))), np.arange(len(feature))
        ):
            raise ValueError("disconnected or repeated child")
        self._arrays = dict(
            schema=schema,
            roots=roots,
            feature=feature,
            threshold=threshold,
            left=left,
            right=right,
            leaf=leaf,
            counts=counts,
        )
        for v in self._arrays.values():
            v.setflags(write=False)

    def arrays(self):
        """Return named numerical arrays suitable for np.savez_compressed."""
        return self._arrays.copy()

    @classmethod
    def export(cls, forest, assignments, observed, final, *, size):
        """Freeze a forest given the local leaf IDs of the released history."""
        cells = np.asarray(assignments)
        if (
            type(size) is not int
            or size < 2
            or cells.ndim != 2
            or cells.dtype.kind not in "iu"
            or cells.shape[1] != len(forest.estimators_)
            or not cells.shape[1]
        ):
            raise ValueError("invalid forest assignments")
        shift = (
            _observed(final, len(cells), size) - _observed(observed, len(cells), size) + size - 1
        )
        roots = []
        columns = {k: [] for k in ("feature", "threshold", "left", "right", "leaf", "counts")}
        offset = leaves = 0
        for tree, ids in zip(forest.estimators_, cells.T, strict=True):
            a = tree.tree_
            roots.append(offset)
            terminal = np.asarray(a.children_left) == -1
            index = np.full(len(terminal), -1, dtype=np.int64)
            n = int(terminal.sum())
            index[terminal] = np.arange(n) + leaves
            if np.any(ids < 0) or np.any(ids >= len(index)) or not terminal[ids].all():
                raise ValueError("expected local leaf IDs")
            width = 2 * size - 1
            hist = np.bincount((index[ids] - leaves) * width + shift, minlength=n * width).reshape(
                n, width
            )
            columns["counts"].append(hist)
            columns["leaf"].append(index)
            for name in ("left", "right"):
                v = np.asarray(getattr(a, "children_" + name))
                columns[name].append(np.where(v < 0, -1, v + offset))
            columns["feature"].append(a.feature)
            columns["threshold"].append(a.threshold)
            offset += len(index)
            leaves += n
        return cls(
            schema=[1, forest.n_features_in_, size],
            roots=roots,
            **{k: np.concatenate(v) for k, v in columns.items()},
        )

    def _indices(self, x):
        a = self._arrays
        x = np.asarray(x, dtype=np.float32)
        if x.ndim != 2 or x.shape[1] != self.n_features or not np.isfinite(x).all():
            raise ValueError("expected a finite feature matrix of the fitted width")
        nodes = np.broadcast_to(a["roots"], (len(x), len(a["roots"]))).copy()
        while True:
            rows, trees = np.nonzero(a["leaf"][nodes] < 0)
            if not len(rows):
                return a["leaf"][nodes]
            ids = nodes[rows, trees]
            low = x[rows, a["feature"][ids]] <= a["threshold"][ids]
            nodes[rows, trees] = np.where(low, a["left"][ids], a["right"][ids])

    def predict(self, x, observed, *, fallback=None):
        ids = self._indices(x)
        seen = _observed(observed, len(ids), self.size)
        hist = np.zeros((len(ids), 2 * self.size - 1))
        for col in ids.T:
            counts = self._arrays["counts"][col]
            hist += counts / np.maximum(1, counts.sum(axis=1, keepdims=True, dtype=float))
        weight = hist.sum(1, keepdims=True)
        result = _shift(hist / np.maximum(1, weight), seen, self.size - 1, self.size)
        missing = weight[:, 0] == 0
        if fallback is not None:
            base = _mass(fallback)
            if base.shape != result.shape:
                raise ValueError("unaligned fallback")
            result[missing] = base[missing]
        elif missing.any():
            raise ValueError("no released history for this state")
        return result
