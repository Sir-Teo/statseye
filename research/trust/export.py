"""Verify the standard-library price forecaster against every W29 test row."""

import hashlib
import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from statseye import Scope
from statseye.consensus import Consensus
from statseye.core import canonical, stamp
from statseye.online import Key, Question

from .data import HERE, save
from .transfer import forecast, load

BOOKS = ("B365", "BW", "PS", "Max")
CLASSES = ("away", "draw", "home")


def source_id(d, year):
    """Only information entering this season's price fit contributes to its ID."""
    train = (d["year"] < year) & d["source"]
    tag = hashlib.sha256()
    for k in ("league", "year", "tip", "home", "away", "Avg", *BOOKS, "AvgC"):
        values = d[k][train]
        tag.update(canonical([k, values.shape]).encode())
        if values.dtype.kind == "U":
            tag.update(canonical(values.tolist()).encode())
        else:
            tag.update(values.astype("<f8").tobytes())
    return tag.hexdigest()


def main():
    d = load()
    model, audit = forecast(d)
    src = HERE / "transfer.json"
    pin = json.loads(src.read_text())
    require(
        audit == pin["audit"] and pin["inputs"] == checksum(HERE / "fixtures.json"), "fit drift"
    )
    result = {}
    for year, info in audit.items():
        fit = Consensus(
            "soccer",
            CLASSES,
            "Avg",
            tuple(zip(BOOKS, info["coef"]["books"], strict=True)),
            datetime.fromtimestamp(info["latest_release"], UTC),
            source_id(d, int(year)),
        )
        frozen = Consensus.from_json(canonical(fit.to_dict()))
        require(frozen.version == fit.version, "model encoding")
        error = 0.0
        rows = np.flatnonzero((d["year"] == int(year)) & ~d["source"])
        missing = dict.fromkeys(BOOKS, 0)
        for i in rows:
            cut = datetime.fromtimestamp(int(d["tip"][i]) - 1800, UTC)
            prices = {}
            for k in ("Avg", *BOOKS):
                odds = d[k][i]
                if np.isfinite(odds).all() and (odds > 1).all():
                    prices[k] = dict(
                        at=stamp(cut), decimal=dict(zip(CLASSES, odds.tolist(), strict=True))
                    )
                else:
                    missing[k] += 1
            key = Key(Scope("soccer", str(d["league"][i]), year), str(i), "closing")
            q = Question(key, cut, CLASSES, dict(prices=prices))
            p = frozen.predict(q)["closing"]
            error = max(error, float(abs(p - model["books"][i]).max()))
        require(error < 1e-12, "portable prediction mismatch")
        result[year] = dict(
            version=fit.version, questions=len(rows), max_error=error, missing=missing
        )
        if year == "2027":
            save("soccer", fit.to_dict())
    save("export", result)
    print(result)


if __name__ == "__main__":
    main()
