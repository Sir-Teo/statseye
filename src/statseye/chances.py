"""Freeze, replay and query a release-aware model of chances and conversions."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from .conversion import ConversionHistory, conversion_joint
from .count_forest import CountForest


def _clock(t):
    if type(t) is not int or not -(1 << 63) <= t < 1 << 63:
        raise ValueError("expected an integer cutoff")
    return t


def _ids(values, n):
    v = np.asarray(values)
    if v.shape != (n,) or v.dtype.kind != "U" or not np.all(np.char.str_len(v) > 0):
        raise ValueError("expected nonempty string IDs")
    return v


def _context(values, n, features=None):
    if len(values) != n or not n or not all(isinstance(row, dict) for row in values):
        raise ValueError("expected one context map per row")
    names = tuple(sorted(values[0])) if features is None else features
    if any(not isinstance(k, str) or not k for k in names):
        raise ValueError("invalid feature name")
    if any(row.keys() != set(names) for row in values):
        raise ValueError("context schema changed")
    if any(type(x) not in (int, float) for row in values for x in row.values()):
        raise ValueError("expected numeric context")
    x = np.array([[row[k] for k in names] for row in values], float)
    if not np.isfinite(x).all():
        raise ValueError("nonfinite context")
    return names, x


def _opponents(rows, expected):
    if any(("opponent" in r) != expected for r in rows):
        raise ValueError("opponent schema changed")
    return _ids([r["opponent"] for r in rows], len(rows)) if expected else None


class Trainer:
    """Learn fixed partitions. Rebuild released histograms at any later cutoff."""

    def __init__(self, rows, *, size, fit_through):
        # Lazy training dependency. A serving process never imports the estimator.
        from sklearn.ensemble import ExtraTreesRegressor

        _clock(fit_through)
        if not rows or type(size) is not int or size < 2:
            raise ValueError("expected examples and at least two count bins")
        n = len(rows)
        self.size = size
        self.fit_through = fit_through
        self.who = _ids([r["entity"] for r in rows], n)
        event = _ids([r["event"] for r in rows], n)
        if len(set(zip(event, self.who, strict=True))) != n:
            raise ValueError("duplicate event and entity")
        self.features, x = _context([r["context"] for r in rows], n)
        self.paired = "opponent" in rows[0]
        opponent = _opponents(rows, self.paired)
        at = np.array([_clock(r["at"]) for r in rows])
        self.ready = np.array([_clock(r["released"]) for r in rows])
        if (at >= self.ready).any():
            raise ValueError("release must follow prediction")
        for r in rows:
            if (
                type(r["chances"]) is not int
                or type(r["successes"]) is not int
                or not 0 <= r["successes"] <= r["chances"] < size
            ):
                raise ValueError("invalid paired count")
        self.a = np.array([r["chances"] for r in rows])
        b = np.array([r["successes"] for r in rows])
        self.history = ConversionHistory(self.who, self.a, b, self.ready)
        design = [x, self.history.summary(self.who, at)]
        if self.paired:
            design.append(self.history.summary(opponent, at))
        features = np.column_stack(design)
        warm = self.ready <= fit_through
        if not warm.any():
            raise ValueError("no training labels released")
        self.forest = ExtraTreesRegressor(
            n_estimators=48, min_samples_leaf=80, max_features=0.7, n_jobs=1, random_state=338
        )
        self.forest.fit(features[warm], self.a[warm])
        self.cells = self.forest.apply(features)

    def freeze(self, through):
        if _clock(through) < self.fit_through:
            raise ValueError("partition trained after requested cutoff")
        use = self.ready <= through
        forest = CountForest.export(
            self.forest, self.cells[use], np.zeros(int(use.sum()), int), self.a[use], size=self.size
        )
        keys = np.asarray(np.unique(self.who[use]).tolist())
        stats = self.history.summary(keys, np.full(len(keys), through))
        # Apply exactly the same shrinkage arithmetic as an empty historical row.
        pooled = self.history.summary([""], [through])[0, -1]
        return ChanceModel(
            forest,
            self.features,
            self.paired,
            self.fit_through,
            through,
            keys,
            stats,
            float(pooled),
        )


class ChanceModel:
    """NumPy-only snapshot. All queries use the same frozen history."""

    def __init__(self, forest, features, paired, fit_through, through, keys, stats, pooled):
        if (
            type(paired) is not bool
            or _clock(through) < _clock(fit_through)
            or forest.n_features != len(features) + 6 * (1 + paired)
            or not all(type(k) is str and k for k in features)
            or tuple(sorted(set(features))) != tuple(features)
        ):
            raise ValueError("wrong model schema")
        self.forest = forest
        self.features = tuple(features)
        self.paired = paired
        self.fit_through = fit_through
        self.through = through
        self.keys = _ids(keys, len(keys)).copy()
        self.stats = np.array(stats, dtype=float, copy=True)
        if (
            not len(keys)
            or not np.array_equal(np.unique(keys), keys)
            or self.stats.shape != (len(keys), 6)
            or not np.isfinite(self.stats).all()
            or (self.stats < 0).any()
            or (self.stats[:, -1] > 1).any()
            or not 0 <= pooled <= 1
        ):
            raise ValueError("invalid history summary")
        self.keys.setflags(write=False)
        self.stats.setflags(write=False)
        self.pooled = pooled

    def _summary(self, keys):
        lookup = np.searchsorted(self.keys, keys).clip(max=len(self.keys) - 1)
        z = self.stats[lookup]
        z[self.keys[lookup] != keys] = [0, 0, 0, 0, 0, self.pooled]
        return z

    def predict(self, rows):
        """Return chance probabilities and rates. No realized future counts required."""
        if not rows or any(_clock(r["at"]) < self.through for r in rows):
            raise ValueError("empty request or future model")
        n = len(rows)
        who = _ids([r["entity"] for r in rows], n)
        opponent = _opponents(rows, self.paired)
        _, x = _context([r["context"] for r in rows], n, self.features)
        own = self._summary(who)
        parts = [x, own]
        if self.paired:
            parts.append(self._summary(opponent))
        p = self.forest.predict(np.column_stack(parts), np.zeros(n, int))
        return 0.999 * p + 0.001 / self.forest.size, own[:, -1]

    def joint(self, rows):
        return conversion_joint(*self.predict(rows))

    def save(self, path):
        meta = dict(
            version=1,
            features=self.features,
            paired=self.paired,
            fit_through=self.fit_through,
            through=self.through,
            pooled=self.pooled,
        )
        path = Path(path)
        with path.open("xb") as f:
            np.savez_compressed(
                f,
                meta=json.dumps(meta, sort_keys=True),
                keys=self.keys,
                stats=self.stats,
                **self.forest.arrays(),
            )
        return hashlib.sha256(path.read_bytes()).hexdigest()

    @classmethod
    def load(cls, path, expected):
        with Path(path).open("rb") as f:
            if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                raise ValueError("model digest mismatch")
            f.seek(0)
            with np.load(f, allow_pickle=False) as saved:
                data = dict(saved)
        meta = json.loads(data.pop("meta").item())
        if meta.pop("version") != 1:
            raise ValueError("unsupported model version")
        keys, stats = data.pop("keys"), data.pop("stats")
        return cls(CountForest(**data), keys=keys, stats=stats, **meta)


def replay(rows, *, size, fit_through, first):
    """Yield chronological (row index, chance PMF, rate) using inclusive batch cutoffs."""
    if _clock(first) < _clock(fit_through):
        raise ValueError("first evaluation precedes fit")
    trainer = Trainer(rows, size=size, fit_through=fit_through)
    groups = {}
    for i, row in enumerate(rows):
        if row["at"] >= first:
            groups.setdefault(row["at"], []).append(i)
    if not groups:
        raise ValueError("no rows to evaluate")
    for at, indices in sorted(groups.items()):
        model = trainer.freeze(at)
        p, r = model.predict([rows[i] for i in indices])
        yield from zip(indices, p, r, strict=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for mode in ("freeze", "predict", "replay"):
        command = commands.add_parser(mode)
        command.add_argument("input", type=Path, help="JSON Lines with integer times")
        if mode != "replay":
            command.add_argument("model", type=Path)
        if mode == "predict":
            command.add_argument("--sha256", required=True)
        else:
            command.add_argument("--size", type=int, required=True)
            command.add_argument("--fit-through", type=int, required=True)
            command.add_argument(
                "--first" if mode == "replay" else "--through", type=int, required=True
            )
        if mode != "freeze":
            command.add_argument("--joint", action="store_true")
    args = parser.parse_args(argv)
    try:
        with args.input.open(encoding="utf8") as f:
            rows = [json.loads(line) for line in f]
        if args.action == "freeze":
            model = Trainer(rows, size=args.size, fit_through=args.fit_through).freeze(args.through)
            print(model.save(args.model))
            return
        if args.action == "replay":
            predictions = replay(
                rows, size=args.size, fit_through=args.fit_through, first=args.first
            )
        else:
            model = ChanceModel.load(args.model, args.sha256)
            p, r = model.predict(rows)
            predictions = zip(range(len(rows)), p, r, strict=True)
        for i, p, rate in predictions:
            row = rows[i]
            table = conversion_joint(p[None, :], rate)[0]
            result = dict(
                event=row["event"],
                entity=row["entity"],
                at=row["at"],
                rate=float(rate),
                chances=p.tolist(),
                successes=table.sum(0).tolist(),
            )
            if args.joint:
                result["joint"] = table.tolist()
            print(json.dumps(result, allow_nan=False))
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
