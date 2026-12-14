"""Fixed secondary comparison using only the already saved W32 inputs."""

import json
from pathlib import Path
from statistics import fmean
from tempfile import TemporaryDirectory

from statseye import Ledger
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .audit import rebuild
from .feed import LEAD, SCOPE
from .record import DB, FOLDER
from .teams import correct
from .trial import HERE, NAME, grade, sha, state


def adjust(output):
    move = output["features"]["history"][2]
    return correct(output["models"]["anchor"], [[-move / 2, 0, move / 2]], [0.1])


def paired(rows, target):
    sample = [r for r in rows if r.get(target) is not None]
    out = dict(n=len(sample))
    if sample:
        for k in ("anchor", "movement"):
            out[k] = fmean(
                0.5 * sum((p - y) ** 2 for p, y in zip(r["models"][k], r[target], strict=True))
                for r in sample
            )
        out["delta"] = out["movement"] - out["anchor"]
    return out


def compare(db, model, at, prefix, lock=None):
    report = grade(db, model, at)
    outputs = {
        f.event_id: f.data["output"]
        for f in db.view(SCOPE).changes(at, kind="prediction")
        if f.subject == NAME
    }
    with_first = db.view(SCOPE, watermark=prefix["watermark"])
    first = {
        f.event_id: adjust(f.data["output"])
        for f in with_first.changes(at, kind="prediction")
        if f.subject == NAME
    }
    if len(first) != prefix["predictions"] or not first:
        raise ValueError("first predictions missing")
    pin = dict(
        first=prefix["chain"],
        probabilities=digest(canonical(first)),
        rule=sha(HERE / "shadow.py"),
        plan=sha(HERE / "shadow.md"),
    )
    if lock is not None and (lock["pin"] != pin or instant(lock["at"]) > at):
        raise ValueError("locked comparison changed")
    for row in report["rows"]:
        event = row["event"]
        if event in first:
            checkpoint = at if lock is None else instant(lock["at"])
            if not instant(row["issued"]) <= checkpoint <= instant(row["starts_at"]) - LEAD:
                raise ValueError("initial freeze outside window")
            if lock is None and row["state"] != "pending":
                raise ValueError("cannot freeze after results")
        row["models"]["movement"] = adjust(outputs[event])
    for k, transfer in (("source", False), ("transfer", True)):
        rows = [r for r in report["rows"] if r["transfer"] == transfer]
        for key in ("close", "outcome"):
            report["groups"][k][key] = paired(rows, key)
    report["receipt"] = dict(at=stamp(at) if lock is None else lock["at"], pin=pin)
    return report


def main():
    model = state()
    if not DB.is_file() or (FOLDER / "frozen.txt").read_text().strip() != model.id:
        raise ValueError("no matching trial")
    prefix = json.loads((HERE / "first.json").read_text())
    lock = json.loads((HERE / "shadow.json").read_text())
    with TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.sqlite"
        with Ledger(DB) as live:
            live.backup(copy)
        with Ledger(copy) as db:
            rebuild(db, FOLDER / "raw", model, now(), prefix)
            print(json.dumps(compare(db, model, now(), prefix, lock), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
