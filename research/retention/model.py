"""W151. Forecast a receipt once per series and prices for both sides of each ticker."""

from collections import defaultdict
from dataclasses import asdict
from heapq import heappop, heappush

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.linked.data import interval
from statseye.core import canonical, digest, instant
from statseye.nba_feeds import ET
from statseye.observation import ObservationModel

from .archive import records
from .books import HERE, ROOT, SEC

PRIMARY = ("joint", "direct", "pooled", "constant")
SECONDARY = ("activity", "static", "global")
PAIRS = [("joint", x) for x in PRIMARY[1:]] + [("activity", x) for x in SECONDARY[1:]]


def context(q, lead, side):
    group = (str(lead % 30), str(int(q["age"] > 60)))
    band = min(4, int(5 * q["ask"][side] + 1e-9))
    prior = "unseen" if not q["prior"] else "move" if q["moved"] else "same"
    return group, (f"{side}/{q['stat']}/{band}", prior)


def project(model, lines, lead, cut):
    return [[asdict(model.forecast(*context(q, lead, s), at=cut)) for s in (0, 1)] for q in lines]


def grade(model, row, labels):
    deadline = instant(row["deadline"])
    lead = row["lead"]
    cut = deadline - 15 * SEC
    release = deadline + 390 * SEC
    groups = defaultdict(list)
    seen = set()
    errors = defaultdict(float)
    quotes = visible = matches = 0
    observed = {}
    for q, pair, y in zip(row["lines"], row["predictions"], labels["outcomes"], strict=True):
        key = q["key"]
        require(key == y["key"] and key not in seen and len(pair) == 2, "unpaired target")
        seen.add(key)
        series = key.split("-")[0]
        present = labels["books"].get(series, {}).get("valid", False)
        require(
            present == (y["status"] in ("absent_ticker", "observed"))
            and (y["ask"] is not None) == (y["status"] == "observed"),
            "inconsistent label",
        )
        for s, p in enumerate(pair):
            gate, path = context(q, lead, s)
            pred = p["coverage"][-1]
            conditional = p["conditional"][-1]
            success = y["ask"] is not None and y["ask"][s] <= q["ask"][s] + 1e-9
            values = dict(
                joint=pred * conditional,
                direct=p["direct"][-1],
                pooled=p["coverage"][0] * conditional,
                constant=1.0,
            )
            if present:
                values.update(activity=conditional, static=p["conditional"][1])
                values["global"] = p["conditional"][0]
            quotes += 1
            visible += int(present)
            matches += int(success)
            for k, v in values.items():
                errors[k] += (v - success) ** 2
            info = (gate, present, pred, p["coverage"][0])
            require(observed.setdefault(series, info) == info, "inconsistent coverage prediction")
            groups[series].append((path, success if present else None))
    for series, questions in sorted(groups.items()):
        gate, present, pred, base = observed[series]
        errors["coverage"] += (pred - present) ** 2
        errors["base"] += (base - present) ** 2
        model.observe(gate, questions, observed=present, issued_at=cut, available_at=release)
    return dict(
        event=row["event"],
        lead=lead,
        day=(deadline + lead * 60 * SEC).astimezone(ET).date().isoformat(),
        series=len(groups),
        refreshed=sum(int(v[1]) for v in observed.values()),
        quotes=quotes,
        visible=visible,
        matches=matches,
        errors=dict(errors),
    )


def aggregate(rows):
    days = sorted({r["day"] for r in rows if r["quotes"]})
    games = sorted({r["event"] for r in rows if r["quotes"]})
    result = dict(days=len(days), games=len(games), blocks=len(rows))
    result.update(
        {
            k: sum(r[k] for r in rows)
            for k in ("series", "refreshed", "quotes", "visible", "matches")
        }
    )
    if not games:
        return result
    scores = {}
    by_game = {}
    for methods, den in (
        (PRIMARY, "quotes"),
        (SECONDARY, "visible"),
        (("coverage", "base"), "series"),
    ):
        if not result[den]:
            continue
        for k in methods:
            scores[k] = sum(r["errors"].get(k, 0) for r in rows) / result[den]
            grouped = defaultdict(lambda: [0.0, 0])
            for r in rows:
                if r[den]:
                    grouped[r["event"]][0] += r["errors"][k]
                    grouped[r["event"]][1] += r[den]
            by_game[k] = sum(a / n for a, n in grouped.values()) / len(grouped)
    return dict(result, brier=scores, equal_game=by_game)


def comparisons(rows):
    days, index = np.unique([r["day"] for r in rows], return_inverse=True)
    n = len(days)
    draws = np.random.default_rng(20261214).multinomial(n, np.full(n, 1 / n), size=20000)
    result = {}
    for a, b in PAIRS:
        count = "quotes" if a == "joint" else "visible"
        totals = draws @ np.bincount(index, weights=[r[count] for r in rows])
        if not (totals > 0).all():
            return None
        delta = [r["errors"].get(a, 0) - r["errors"].get(b, 0) for r in rows]
        result[b] = interval((draws @ np.bincount(index, weights=delta)) / totals, len(PAIRS))
    return result


def initialize(source):
    model = ObservationModel()
    trace = []
    pending = []
    outputs = []

    def resolve():
        _, _, row, y = heappop(pending)
        outputs.append(grade(model, row, y))

    for r in sorted(source, key=lambda v: (v["deadline"], v["event"])):
        deadline = instant(r["deadline"])
        cut = deadline - 15 * SEC
        while pending and pending[0][0] <= cut:
            resolve()
        x = {k: r[k] for k in ("lines", "lead", "event", "deadline")}
        x["predictions"] = project(model, x["lines"], x["lead"], cut)
        trace.append(digest(canonical(x)))
        heappush(pending, (deadline + 390 * SEC, x["event"], x, r))
    while pending:
        resolve()
    return model, outputs, trace


def run():
    rows = records()
    _, stats, trace = initialize(rows)
    summary = aggregate(stats)
    require(summary["quotes"] == 2 * sum(len(v["lines"]) for v in rows), "lost sides")
    write(
        ROOT / "seed.json",
        dict(
            source=checksum(HERE / "local.json"),
            plan=checksum(HERE / "pilot.md"),
            summary=summary,
            trace=trace,
            by_lead={
                str(k): aggregate([v for v in stats if v["lead"] == k])
                for k in sorted({v["lead"] for v in stats})
            },
        ),
    )
    print(summary)


if __name__ == "__main__":
    run()
