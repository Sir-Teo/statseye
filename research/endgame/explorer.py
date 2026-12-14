"""W309. Build a portable regulation-only scenario table from released games."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write

from .clock import CAP, SHIFT
from .context import Context, reconstruct
from .data import CLOCKS, HERE, ROOT, load

ASOF = int(datetime(2026, 12, 14, tzinfo=UTC).timestamp())


def describe(lead, margin, total):
    final = lead + SHIFT
    buckets = np.bincount(np.clip(final, -6, 6) + 6, weights=margin, minlength=13)
    state = np.array([margin[final > 0].sum(), margin[final == 0].sum(), margin[final < 0].sum()])
    np.testing.assert_allclose(state.sum(), 1, atol=1e-12)
    np.testing.assert_allclose(buckets.sum(), 1, atol=1e-12)
    return dict(
        state=state.tolist(),
        hist=buckets.tolist(),
        margin=float(margin @ final),
        points=float(total @ np.arange(len(total))),
    )


def build(d, lead, side):
    keep = d["valid"] & (d["ready"] <= ASOF)
    result = {}
    for j, sec in enumerate(CLOCKS):
        model = Context()
        m, s = lead[keep, j], side[keep, j]
        model.update(m, s, *d["last"][keep, j].T)
        for prev in (-1, 0, 1):
            grid = np.arange(-20, 21)
            margin, total = model.predict(grid, np.full_like(grid, prev))["previous"]
            for k, h in enumerate(grid):
                group = np.clip(m * s if prev else abs(m), -CAP, CAP) == np.clip(
                    h * prev if prev else abs(h), -CAP, CAP
                )
                if prev:
                    group &= s != 0
                result[f"{sec}/{h}/{prev}"] = dict(
                    support=int(group.sum()), **describe(h, margin[k], total[k])
                )
    return dict(
        games=int(keep.sum()),
        release=datetime.fromtimestamp(int(d["ready"][keep].max()), UTC).isoformat(),
        rows=result,
    )


def run():
    d = load()
    out = build(d, *reconstruct(d))
    path = ROOT / "explorer.html"
    page = (HERE / "explorer.html").read_text()
    require(page.count("__DATA__") == 1, "template drift")
    path.write_text(
        page.replace("__DATA__", json.dumps(out, separators=(",", ":"), allow_nan=False))
    )
    write(
        ROOT / "explorer.json",
        dict(
            data=checksum(HERE / "data.json"),
            report=checksum(path),
            games=out["games"],
            cut=ASOF,
            latest=out["release"],
            states=len(out["rows"]),
        ),
    )
    print(out["games"], out["release"], out["rows"]["60/2/1"], flush=True)


if __name__ == "__main__":
    run()
