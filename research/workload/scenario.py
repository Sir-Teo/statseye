"""W369. Standalone conditional forecasts on the complete recent panel."""

import base64
import json
import zlib

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.combinations.source import write
from research.intermission import explorer

from .calendar import HERE, ROOT, sample


def compact(p):
    # Round cumulative mass so the display probabilities always sum to one.
    cdf = np.rint(p.cumsum(1) * 1e10).astype(int)
    rows = np.diff(cdf, axis=1, prepend=0)
    require((rows >= 0).all() and (rows.sum(1) == 10_000_000_000).all(), "display mass")
    return [np.trim_zeros(row, "b").tolist() for row in rows]


def build():
    d, reader = sample("recent")
    entries = explorer.build()
    rows = entries["rows"]
    times = compact(d["work"])
    for i, r in enumerate(rows):
        require(r["game"] == d["event"][i], "game drift")
        del r["quotes"], r["rest"]
        r["work"] = times[i]
    for k in STATS:
        laws = compact(reader(d, k)["role"])
        for i, r in enumerate(rows):
            seen, actual, _, _ = r["stats"][k]
            require(seen == d[k][i], "count drift")
            r["stats"][k] = [seen, actual, laws[i]]
    return entries


def run():
    entries = build()
    raw = json.dumps(entries, ensure_ascii=False, separators=(",", ":")).encode()
    packed = base64.b64encode(zlib.compress(raw, 9)).decode()
    html = (HERE / "template.html").read_text()
    js = (HERE / "scenario.js").read_text()
    require(html.count("__DATA__") == html.count("__JS__") == 1, "template slots")
    path = ROOT / "scenario.html"
    path.write_text(html.replace("__DATA__", packed).replace("__JS__", js))
    write(
        ROOT / "scenario.json",
        dict(
            calendar=checksum(HERE / "calendar.json"),
            template=checksum(HERE / "template.html"),
            script=checksum(HERE / "scenario.js"),
            file=checksum(path),
            games=len(entries["calendar"]),
            players=len(entries["rows"]),
            bytes=path.stat().st_size,
        ),
    )
    print(path.stat().st_size)


if __name__ == "__main__":
    run()
