"""W483–487. Transfer depth survival forecasts across days without same-window feedback."""

import argparse
import json
import time
from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from statistics import fmean

import numpy as np

from research.arena.data import checksum, require
from research.execution.depth_check import PIN
from statseye.journal import Journal
from statseye_lab.depth import PRICE, UNITS, Book
from statseye_lab.stages import categorical_replay

from . import collect as c
from .archive import snapshots
from .grade import SIZES
from .verify import observe

PLAN = "af171b6d67387e6b4f0a946449199f0d258e63642bf50a591f10a4121414f0e8"
NAMES = ("global", "price", "size", "imbalance")


@dataclass(frozen=True, slots=True)
class Case:
    event: str
    slot: int
    issued: float
    released: float
    gap: float | None
    context: tuple[int, int, int]
    observed: bool
    survived: bool


def features(book, side, size):
    own, other = (book.yes, book.no)[side][0], (book.no, book.yes)[side][0]
    return (
        5 * own.price // PRICE,
        bisect_right((1.25, 2, 5, 10, 50), own.quantity / (size * UNITS)),
        bisect_right((0.5, 2), own.quantity / other.quantity),
    )


def examples(cases, event, slot, issued, released, at, books, later):
    for key, book in books.items():
        if not isinstance(book, Book) or book.yes[0].price + book.no[0].price > PRICE + 100:
            continue
        check = later.get(key)
        observed = isinstance(check, Book)
        for side, ladder in enumerate((book.yes, book.no)):
            for size in SIZES:
                if ladder[0].quantity < size * UNITS:
                    continue
                context = features(book, side, size)
                ok = observed and check.walk(side, size, ladder[0].price).full
                cases[size].append(
                    Case(
                        event,
                        slot,
                        issued,
                        released,
                        at - issued if observed else None,
                        context,
                        observed,
                        ok,
                    )
                )


def historical(cases):
    tape = []
    for row, raw in snapshots():
        books = {}
        for key, d in raw.items():
            if key.startswith("KXNBAGAME-"):
                continue
            require(
                key.startswith(("KXNBA3PT-", "KXNBAPTS-", "KXNBAREB-", "KXNBAAST-", "KXNBAPRA-")),
                "unknown prop",
            )
            b = Book.from_bids(d["yes_dollars"], d["no_dollars"])
            require(b.two_sided, "archive drift")
            books[key] = b
        tape.append((row, books))
    for i, (row, books) in enumerate(tape):
        t = row["received"]
        if not 0 <= t - row["source"] <= 8 or t + 50 >= row["tip"]:
            continue
        later, at = {}, None
        for nxt, data in tape[i + 1 :]:
            if nxt["event"] == row["event"] and nxt["start"] > t + 20:
                if t + 20 < nxt["source"] <= nxt["received"] < t + 50:
                    later, at = data, nxt["received"]
                break
        examples(cases, row["event"], -1, t, t + 50, at, books, later)


def live(cases, n):
    with Journal(c.DB, c.identity(), read_only=True) as db:
        log = c.Inventory(db)
    now = time.time()
    require(0 < n <= (c.END - c.START) // 60 and c.START + 60 * n + 48 <= now, "unreleased prefix")
    # The original audit also waits for the five-minute price label. This task
    # only consumes two snapshots, so read exactly the designated parent slots.
    calendar = c.slate()
    missing = Counter()
    pins = []
    with closing(c.Decisions(calendar["pregame"])) as feed:
        for slot in range(n):
            row = c.pregame(feed, calendar, slot)
            if not row:
                missing["no_forecast"] += 1
                pins.append(None)
                continue
            k = row["key"]
            if k not in log.issues:
                missing["no_capture"] += 1
                pins.append([row["parent"], None])
                continue
            require(log.issues[k] == row, "origin drift")
            pin = [row["parent"]]
            for h in (2, 40):
                key = c.request_spec(row, h)["key"]
                pin.append(c.digest(c.canonical([log.attempts.get(key), log.responses.get(key)])))
            pins.append(pin)
            _, initial, t = observe(row, 2, log, now)
            _, later, at = observe(row, 40, log, now)
            release = row["finished"] + 48
            eligible = {}
            for r in row["lines"]:
                v = initial[r["key"]]
                if not isinstance(v, Book):
                    missing[v] += 1
                elif r["expires"] <= release:
                    missing["expires"] += 1
                elif v.yes[0].price + v.no[0].price > PRICE + 100:
                    missing["wide"] += 1
                else:
                    eligible[r["key"]] = v
            examples(cases, row["event"], slot, t, release, at, eligible, later)
    return dict(slots=n, trial=c.identity(), evidence=c.digest(c.canonical(pins)), excluded=missing)


def predictions(rows, frozen=False):
    x = np.array([r.context for r in rows])
    t = np.array([r.issued for r in rows])
    ready = np.array([np.inf if frozen and r.slot >= 0 else r.released for r in rows])
    y = np.array([int(r.survived) for r in rows])
    p = categorical_replay(x, t, ready, y, classes=2, strength=50)[:, :, 1]
    return y, p


def metrics(rows, y, p, ix):
    ix = np.flatnonzero(ix)
    if not len(ix):
        return {"n": 0}
    y, p = y[ix], p[ix]
    groups = defaultdict(list)
    gaps = []
    for j, i in enumerate(ix):
        groups[rows[i].event].append(j)
        if rows[i].observed:
            gaps.append(rows[i].gap)
    brier = (p - y[:, None]) ** 2
    loss = -np.log(np.where(y[:, None], p, 1 - p))
    delta = brier[:, 2] - brier[:, 1]
    by_event = {k: float(delta[v].mean()) for k, v in groups.items()}
    return dict(
        n=len(ix),
        observed=len(gaps),
        mean_gap=fmean(gaps) if gaps else None,
        survived=int(y.sum()),
        certain_brier=float(1 - y.mean()),
        brier=dict(zip(NAMES, brier.mean(axis=0).tolist(), strict=True)),
        log_loss=dict(zip(NAMES, loss.mean(axis=0).tolist(), strict=True)),
        event_delta=by_event,
        equal_event_delta=fmean(by_event.values()),
    )


def report(rows):
    slot = np.array([r.slot for r in rows])
    observed = np.array([r.observed for r in rows])
    result = {}
    for mode in ("rolling", "frozen"):
        y, p = predictions(rows, mode == "frozen")
        result[mode] = {}
        for key, mask in (
            ("archive", slot < 0),
            ("diagnostic", (slot >= 0) & (slot < 11)),
            ("evaluation", slot >= 11),
        ):
            if (key == "archive" and mode == "frozen") or not mask.any():
                continue
            result[mode][key] = dict(
                joint=metrics(rows, y, p, mask), conditional=metrics(rows, y, p, mask & observed)
            )
    return result


def run(n=0):
    require(checksum(c.HERE / "transfer.md") == PLAN, "transfer plan drift")
    cases = defaultdict(list)
    historical(cases)
    source = live(cases, n) if n else None
    return dict(plan=PLAN, archive=PIN, source=source, results={k: report(cases[k]) for k in SIZES})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--slots", type=int, default=0)
    print(json.dumps(run(parser.parse_args().slots), sort_keys=True, indent=2, allow_nan=False))
