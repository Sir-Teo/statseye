"""W480–482. Read-only depth audit against original, frozen model decisions."""

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from dataclasses import dataclass
from statistics import fmean, median

from research.arena.data import require
from statseye.core import canonical
from statseye.execution import PaperCosts
from statseye.journal import Journal
from statseye_lab.depth import PRICE, UNITS, Book, price_ticks

from . import collect as c
from .verify import observe, origins

COSTS = PaperCosts()
SIZES = 1, 10, 100


def flexible(probability):
    """Highest W471 price tick retaining a one-cent modeled surplus."""
    low, high = 0, PRICE
    while high - low > 1:
        mid = (low + high) // 2
        if COSTS.debit(mid / PRICE) <= probability - 0.01 + 1e-10:
            low = mid
        else:
            high = mid
    return low


@dataclass(frozen=True, slots=True)
class Intent:
    key: str
    side: int
    ask: int
    limit: int
    mid: float


def intents(issue):
    groups = defaultdict(list)
    chosen = {}
    for r in issue["lines"]:
        key = r["key"]
        yes, no = map(price_ticks, r["asks"])
        mid = (PRICE + yes - no) / (2 * PRICE)
        for side, ask in enumerate((yes, no)):
            groups["both"].append(Intent(key, side, ask, ask, 1 - mid if side else mid))
        for name, p in r["forecasts"].items():
            if abs(p - mid) <= 1e-12:
                continue
            side = int(p < mid)
            offer = groups["both"][-2 + side]
            groups[name].append(offer)
            estimate = 1 - p if side else p
            surplus = estimate - COSTS.debit(offer.ask / PRICE)
            idx = name, r["pid"]
            if surplus >= 0.01 - 1e-10 and (idx not in chosen or (-surplus, key) < chosen[idx][:2]):
                chosen[idx] = (-surplus, key, offer, estimate)
    for (name, _), (_, k, offer, p) in chosen.items():
        groups[name + "_selected"].append(offer)
        limit = flexible(p)
        require(limit >= offer.ask, "inconsistent limit")
        groups[name + "_flex"].append(Intent(k, offer.side, offer.ask, limit, offer.mid))
    return groups


def average(values):
    return round(fmean(values), 8) if values else None


class Stats:
    def __init__(self):
        self.n = self.pending = self.observed = self.worse = 0
        self.sizes = {s: Counter() for s in SIZES}
        self.move, self.debit, self.mark, self.visible = [], [], [], []
        self.paired, self.unavailable = [], []

    def add(self, order, book, later):
        self.n += 1
        if book == "pending":
            self.pending += 1
            return
        if not isinstance(book, Book):
            return
        self.observed += 1
        side = order.side
        best = (book.yes, book.no)[side][0]
        self.visible.append(best.quantity / UNITS)
        self.worse += best.price > order.limit
        self.move.append((best.price - order.ask) / PRICE)
        for size, counts in self.sizes.items():
            sweep = book.walk(side, size, order.limit)
            counts["full"] += int(sweep.full)
            counts["partial"] += int(0 < sweep.quantity < sweep.requested)
            counts["quantity"] += sweep.quantity
            counts["notional"] += sweep.notional
            if size == 1:
                unit = sweep
        if unit.full:
            cost = COSTS.debit(unit.mean)
            self.debit.append(cost - COSTS.debit(order.ask / PRICE))
        if isinstance(later, Book):
            mid = (PRICE + later.yes[0].price - later.no[0].price) / (2 * PRICE)
            mark = 1 - mid if side else mid
            if unit.full:
                self.mark.append(mark - cost)
                self.paired.append(mark - order.mid)
            else:
                self.unavailable.append(mark - order.mid)

    def report(self):
        sizes = {}
        for size, d in self.sizes.items():
            qty = d["quantity"]
            sizes[size] = dict(
                full=d["full"],
                partial=d["partial"],
                quantity=qty / UNITS,
                vwap=round(d["notional"] / qty / PRICE, 8) if qty else None,
            )
        return dict(
            total=self.n,
            pending=self.pending,
            due=self.n - self.pending,
            observed=self.observed,
            missing=self.n - self.pending - self.observed,
            worse_than_limit=self.worse,
            mean_ask_change=average(self.move),
            median_best_size=median(self.visible) if self.visible else None,
            sizes=sizes,
            mean_unit_cost_change=average(self.debit),
            paired_full=len(self.mark),
            mean_later_mid_minus_debit=average(self.mark),
            mean_move_full=average(self.paired),
            paired_short=len(self.unavailable),
            mean_move_short=average(self.unavailable),
        )


def summarize(rows, contexts, log, now):
    batches, lines = defaultdict(Counter), defaultdict(Counter)
    stats = defaultdict(lambda: defaultdict(Stats))
    times, life = defaultdict(list), defaultdict(list)
    keys, events = set(), set()
    count = 0
    for issue in rows:
        events.add(issue["event"])
        phase = issue["phase"]
        groups = intents(issue)
        count += len(issue["lines"])
        keys.update(r["key"] for r in issue["lines"])
        snapshots = {}
        for h in c.DELAYS:
            state, results, at = observe(issue, h, log, now, contexts.get(issue["key"]))
            batches[h][state] += 1
            snapshots[h] = results
            requested = set(c.request_spec(issue, h)["keys"])
            for r in issue["lines"]:
                item = results[r["key"]]
                lines[h][item if isinstance(item, str) else "confirmed"] += 1
                if at is not None and r["expires"] is not None and r["key"] in requested:
                    life[h].append(r["expires"] - at)
            if at is not None:
                times[h].append(at - issue["finished"])
        for h, results in snapshots.items():
            if h == 300 and phase == "pregame":
                continue
            for group, orders in groups.items():
                for order in orders:
                    future = snapshots[300][order.key] if h < 300 else None
                    stats[h][group].add(order, results[order.key], future)
    report = {}
    for h in c.DELAYS:
        report[h] = dict(
            batches=batches[h],
            lines=lines[h],
            latency_samples=len(times[h]),
            mean_latency_s=average(times[h]),
            max_latency_s=round(max(times[h]), 6) if times[h] else None,
            mean_remaining_s=average(life[h]),
            groups={k: v.report() for k, v in stats[h].items()},
        )
    return dict(
        issues=len(rows), events=sorted(events), lines=count, unique=len(keys), delays=report
    )


def audit(slots=None):
    calendar = c.slate()
    version = c.identity()
    with Journal(c.DB, version, read_only=True) as db:
        log = c.Inventory(db)
    now = time.time()
    issues, contexts, gaps = origins(log, calendar, now, slots)
    pin = hashlib.sha256()
    for k, row in sorted(issues.items()):
        pin.update(canonical([row, k in log.issues]).encode())
        for h in c.DELAYS:
            key = c.request_spec(row, h)["key"]
            pin.update(canonical([log.attempts.get(key), log.responses.get(key)]).encode())
    result = dict(
        trial=version,
        evidence=pin.hexdigest(),
        slots=slots,
        no_forecast=gaps,
        missed_captures=sorted(
            k
            for k, row in issues.items()
            if k not in log.issues
            and now >= row["finished"] + 308 + (45 if row["phase"] == "halftime" else 0)
        ),
    )
    if slots is None:
        result.update(head=log.head, at=now)
    for phase in ["pregame"] if slots else ["pregame", "halftime"]:
        rows = [v for v in issues.values() if v["phase"] == phase]
        result[phase] = summarize(rows, contexts, log, now)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--slots", type=int, help="replay a fully elapsed pregame prefix")
    args = parser.parse_args()
    print(json.dumps(audit(args.slots), sort_keys=True, indent=2, allow_nan=False))
