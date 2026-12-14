"""Terminal summary of the live, verified paper observations."""

import json
import time
from datetime import datetime

from statseye.nba_feeds import ET

from . import collect as c
from .grade import SIZES, audit


def clock(t):
    return datetime.fromtimestamp(t, ET).strftime("%b %d %H:%M:%S ET")


def display(report, status):
    t = report["at"]
    if status.get("trial") != report["trial"]:
        raise ValueError("different recorder")
    if status["completed"]:
        state = "closed"
    elif status["error"]:
        state = "error " + status["error"]
    elif not 0 <= t - status["at"] < 90:
        state = "stale"
    else:
        state = "current"
    yield f"StatsEye   {clock(t)}   recorder {state}   last heartbeat {clock(status['at'])}"
    yield (
        f"Scheduled slots without forecast {len(report['no_forecast'])}   "
        f"missed captures {len(report['missed_captures'])}   "
        f"request errors {status['failures']}"
    )
    for phase in ("pregame", "halftime"):
        data = report[phase]
        yield ""
        yield (
            f"{phase.title()}   {data['issues']} issues   {len(data['events'])} games   "
            f"{data['lines']} tight lines   {data['unique']} distinct contracts"
        )
        if not data["issues"]:
            continue
        yield "Target  Mean lag   Model           Due  Pending  Missing  Full 1  Full 10  Full 100  Paired  Mark ¢"
        arms = c.ARMS if phase == "pregame" else ("quarter",)
        for h, row in data["delays"].items():
            if phase == "pregame" and h == 300:
                lines = row["lines"]
                yield (
                    f"300s    Price label only   {lines.get('confirmed', 0)} confirmed   "
                    f"{lines.get('pending', 0)} pending"
                )
                continue
            lag = row["mean_latency_s"]
            latency = "-" if lag is None else f"{lag:.2f}s"
            for arm in ("both", *arms):
                key = "both" if arm == "both" else arm + "_selected"
                d = row["groups"].get(key)
                if not d:
                    continue
                price = d["mean_later_mid_minus_debit"]
                mark = "-" if price is None else f"{price * 100:+.2f}"
                full = [d["sizes"][size]["full"] for size in SIZES]
                yield (
                    f"{h:>4}s  {latency:>8}   {arm:14} {d['due']:>5}  {d['pending']:>7}  "
                    f"{d['missing']:>7}  {full[0]:>6}  {full[1]:>7}  {full[2]:>8}  "
                    f"{d['paired_full']:>6}  {mark:>6}"
                )
    yield ""
    yield "Both counts both sides. Model rows use one selected side per player per issue."
    yield "Full uses displayed quantity at the original limit. Missing is included in Due."
    yield "Mark is the later midpoint minus modeled debit on paired single units. No orders or payouts."


def main():
    status = json.loads((c.DIR / "status.json").read_text())
    report = audit()
    if time.time() - report["at"] > 90:
        raise RuntimeError("slow audit, refresh required")
    print("\n".join(display(report, status)))


if __name__ == "__main__":
    main()
