"""W212. Weight past production by today's role with shrinkage to the current forecast."""

import json

import numpy as np

from research.allocation.minutes import subsets
from research.arena.data import checksum, require
from research.combinations.source import write
from research.redistribution.score import distributions

from .data import DAY, HERE, ROOT, boxes, features, flatten, history, load
from .fit import SPECS, adjust
from .score import compare

VARIANTS = ("personal", "club", "interaction")


def innovations(d, base, keys, lag):
    y = d["y"]
    m = y[:, 0]
    exposure = np.column_stack([m > 0, np.repeat(m[:, None], 7, axis=1)])
    h = history(
        keys,
        d["cut"] + 900,
        d["ready"] + lag,
        d["cut"] + 1800,
        y[:, :8],
        exposure,
        np.array([8, 60, 365]) * DAY,
    )
    return shrink(base, h)


def shrink(base, h):
    # Algebraically equivalent to centering the rate prior at each
    # current baseline and then multiplying by projected exposure.
    role = np.column_stack([np.ones(len(base)), np.repeat(base[:, :1], 7, axis=1)])
    delta = h.numerator * role[:, None, :] - h.exposure * base[:, None, :8]
    return flatten(delta / (h.exposure + np.array([5] + [120] * 7)))


def predict(d, base, v, lag=0, only_last=False):
    fields = features(d, base, v, lag)
    x = np.column_stack([fields[k] for k in SPECS["full"]])
    del fields
    person = innovations(d, base, d["pid"], lag)
    club = innovations(d, base, np.char.add(np.char.add(d["team"], "/"), d["pid"]), lag)
    means = {}
    if not only_last:
        means["personal"] = adjust(d, base, np.column_stack([x, person]), lag)[0]
    design = np.column_stack([x, person, club])
    if not only_last:
        means["club"] = adjust(d, base, design, lag)[0]
    weight = (base[:, 0] - 22) / 12
    means["interaction"] = adjust(
        d, base, np.column_stack([design, design * weight[:, None]]), lag
    )[0]
    return means


def evaluate(d, w4, models):
    scores = distributions(d, dict(W4=w4, **models))
    previous = json.loads((HERE / "score.json").read_text())["results"]
    masks = subsets(d)
    masks["bench"] = masks["primary"] & ~masks["regular"]
    results = {}
    for name in previous:
        use = masks[name]
        played = use & (d["y"][:, 0] > 0)
        rows = {}
        for k, v in models.items():
            rps = scores[k][played].mean(0)
            if k in ("W166", "full"):
                np.testing.assert_array_equal(rps, previous[name]["models"][k]["rps"])
            rows[k] = dict(
                rps=rps.tolist(),
                minutes_mse=((v[use, 0] * d["15"][use] - d["y"][use, 0]) ** 2).mean(),
            )
        result = dict(models=rows, played=int(played.sum()))
        for control in ("W166", "full"):
            result[control] = compare(d, scores, played, (control, *VARIANTS), ref=control)
        result["delay"] = compare(d, scores, played, ("W166", "delayed"))
        results[name] = result
    passed = {}
    for k in VARIANTS:
        primary = results["primary"]
        passed[k] = bool(
            primary["W166"]["pairs"][k]["delta"] <= -0.001
            and all(
                primary[ref]["pairs"][k]["simultaneous"][1] < 0
                and all(results[y][ref]["pairs"][k]["delta"] < 0 for y in ("2025", "2026"))
                for ref in ("W166", "full")
            )
        )
    return results, passed


def saved(d):
    pin = json.loads((HERE / "personal.json").read_text())
    path = ROOT / "personal.npz"
    require(
        pin["file"] == checksum(path)
        and pin["plan"] == checksum(HERE / "followup.md")
        and pin["score"] == checksum(HERE / "score.json"),
        "changed personal forecasts",
    )
    with np.load(path) as f:
        for k in ("pid", "event", "cut"):
            np.testing.assert_array_equal(f[k], d[k])
        return {k: f[k] for k in VARIANTS}


def run():
    d, w4, prev = load()
    v, _ = boxes(d)
    base = prev["W166"]
    means = predict(d, base, v)
    pivot = np.median(np.unique(d["cut"][d["year"] == 2026] + 900))
    pending = d["ready"] > pivot
    early = d["cut"] + 900 <= pivot
    fake = dict(d, y=np.where(pending[:, None], 0, d["y"]))
    mutated = predict(fake, base, np.where(pending[:, None], 0, v), only_last=True)["interaction"]
    np.testing.assert_array_equal(mutated[early], means["interaction"][early])
    changed = int((mutated != means["interaction"]).any(1).sum())
    require(changed > 0, "mutation inactive")
    late = predict(d, base, v, lag=2 * DAY, only_last=True)["interaction"]
    path = ROOT / "personal.npz"
    np.savez_compressed(path, **means, **{k: d[k] for k in ("event", "pid", "cut")})
    results, passed = evaluate(d, w4, dict(W166=base, full=prev["full"], **means, delayed=late))
    print(results["primary"]["W166"], passed)
    write(
        ROOT / "personal.json",
        dict(
            plan=checksum(HERE / "followup.md"),
            score=checksum(HERE / "score.json"),
            file=checksum(path),
            passed=passed,
            results=results,
            early=int(early.sum()),
            changed=changed,
        ),
    )


if __name__ == "__main__":
    run()
