"""Verify the shared scorer against frozen W17 and W19 player distributions."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from statseye import Scope
from statseye.online import Key, Question, Resolution, evaluate

from .fetch import HERE, ROOT

STATS = ("pts", "reb", "ast", "fg3m", "pra")
MODELS = ("W17", "W19")


class Frozen:
    """Only immutable forecast lookup is safe to split across independent batches."""

    def __init__(self, vectors):
        self.vectors = vectors

    def predict(self, question):
        return self.vectors[question.key]

    def learn(self, forecast, result):
        pass


def grade(d, indices, year, stat, masses, size=1024):
    scope = Scope("basketball", "nba", str(year))
    classes = tuple(map(str, range(masses[0].shape[1])))
    totals = dict.fromkeys(MODELS, 0.0)
    zeros = dict.fromkeys(MODELS, 0)
    paired = withdrawn = 0
    seen = set()
    for start in range(0, len(indices), size):
        rows, vectors = [], {}
        for i in indices[start : start + size]:
            key = Key(scope, str(d["event"][i]), stat, str(d["pid"][i]))
            require(key not in seen, "duplicate player question")
            seen.add(key)
            vectors[key] = {k: v[i] for k, v in zip(MODELS, masses, strict=True)}
            cut = datetime.fromtimestamp(d["cut"][i], UTC)
            ready = datetime.fromtimestamp(d["ready"][i], UTC)
            rows.append(Question(key, cut, classes, {}, ordered=True))
            minutes = d["y"][i, 0]
            require(np.isfinite(minutes) and minutes >= 0, "invalid minutes")
            value = float(d["y"][i, 1 + STATS.index(stat)])
            outcome = None
            if minutes > 0:
                require(value.is_integer() and 0 <= value < len(classes), "invalid count")
                outcome = str(int(value))
            rows.append(Resolution(key, ready, outcome, 1))
        report = evaluate(
            sorted(rows, key=lambda r: r.at),
            lambda vectors=vectors: Frozen(vectors),
            models=MODELS,
            version="frozen-v1",
        ).report()
        require(not report["pending"] and not any(report["missing"].values()), "coverage loss")
        paired += report["paired"]
        withdrawn += report["withdrawn"]
        for k, score in report["scores"].items():
            zeros[k] += score["zero_probability"]
            if report["paired"]:
                totals[k] += score["rps"] * report["paired"]
    require(paired and paired + withdrawn == len(indices), "incomplete player scoring")
    return dict(
        questions=len(indices),
        paired=paired,
        withdrawn=withdrawn,
        zero_probability=zeros,
        rps={k: v / paired for k, v in totals.items()},
    )


def main():
    src, data = HERE.parent / "matchups", ROOT.parent / "matchups"
    state = json.loads((src / "state.json").read_text())
    reference = json.loads((src / "replay.json").read_text())
    require(
        checksum(src / "state.json") == reference["state"]
        and checksum(data / "state.npz") == state["file"],
        "state drift",
    )
    with np.load(data / "state.npz") as s:
        mask = s["year"] >= 2026
        d = {k: s[k][mask] for k in ("year", "event", "pid", "cut", "ready", "y")}
    require(set(d["year"]) == {2026, 2027}, "unexpected seasons")
    results = {}
    errors = []
    for j, stat in enumerate(STATS):
        base, full = data / f"{stat}-base.npy", data / f"{stat}.npz"
        require(
            checksum(base) == state["bases"][stat] and checksum(full) == reference["mass"][stat],
            "mass drift",
        )
        with np.load(full) as archive:
            masses = np.load(base, mmap_mode="r")[mask], archive["full"]
        require(masses[0].shape == masses[1].shape and len(masses[0]) == len(d["y"]), "row drift")
        for year, sample in [(2026, "later"), (2027, "partial")]:
            report = grade(d, np.flatnonzero(d["year"] == year), year, stat, masses)
            target = reference["reports"][sample]
            require(report["paired"] == target["n"], "appearance count drift")
            for k, name in zip(MODELS, ("W17", "full"), strict=True):
                errors.append(abs(report["rps"][k] - target["scores"][name][j]))
            require(max(errors) <= 1e-10, "RPS drift")
            results.setdefault(sample, {})[stat] = report
        print(stat, max(errors), flush=True)
    output = dict(
        reference=checksum(src / "replay.json"),
        comparisons=len(errors),
        maximum_absolute_error=max(errors),
        results=results,
    )
    ROOT.mkdir(exist_ok=True, parents=True)
    (ROOT / "props.json").write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
