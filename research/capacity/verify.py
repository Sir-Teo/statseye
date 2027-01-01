"""Read-only replay of the forecast, request reservation, response and phase evidence."""

import base64
import hashlib
from contextlib import ExitStack, closing
from email.utils import parsedate_to_datetime

from research.arena.data import require
from research.edge.live import Decisions
from research.halftime import persistence, pilot
from research.halftime.inputs import verify_game
from research.intermission import receipts
from statseye.core import canonical, parse_json
from statseye.journal import Journal
from statseye_lab.depth import Book

from . import collect as c


def confirm(context, received):
    row, game, plays = context
    play = persistence.first_after(plays, received)
    if play is None or play.at >= received + 45:
        return "missing confirmation"
    if not play.body or play.at < play.start:
        return "failed confirmation"
    pin = row["pins"]["first"]
    original = next((m for m in plays if m.seq == pin["seq"]), None)
    require(original is not None and original.pin() == pin, "lost marker")
    try:
        for mark in plays:
            if row["cut"] <= mark.at <= play.at and mark.body:
                verify_game(mark.body, game)
                if receipts.resume(mark.body):
                    return "resumed"
        marker = receipts.prefix(original.body)[-1].get("id")
        end = receipts.prefix(play.body)
        if not marker or not end or end[-1].get("id") != marker:
            return "changed period end"
    except (TypeError, KeyError, ValueError, IndexError):
        return "invalid play"
    return "confirmed"


def decode(raw, keys):
    data = parse_json(raw)
    if not isinstance(data, dict) or not isinstance(data.get("orderbooks"), list):
        raise ValueError("invalid response")
    out = {}
    for item in data["orderbooks"]:
        key = item["ticker"]
        require(key in keys and key not in out, "unexpected or duplicate ticker")
        try:
            d = item["orderbook_fp"]
            book = Book.from_bids(d["yes_dollars"], d["no_dollars"])
            out[key] = book if book.two_sided else "one sided"
        except (ValueError, KeyError, TypeError):
            out[key] = "invalid book"
    return out


def read_batch(spec, attempt, response, context):
    target = spec["target"]
    if attempt is None:
        return "missed", {}
    at = attempt["at"]
    expected = (
        "expired or empty" if not spec["keys"] else "late" if at >= target + 5 else "reserved"
    )
    require(at >= int(target) + 1.05 and attempt["state"] == expected, "invalid reservation")
    if expected != "reserved":
        return expected, {}
    if response is None:
        return "incomplete", {}
    if "error" in response:
        return "error", {}
    raw = base64.b64decode(response["body"], validate=True)
    require(hashlib.sha256(raw).hexdigest() == response["sha"], "body drift")
    start, end = response["start"], response["received"]
    if not (at <= start < target + 5 and start <= end < target + 8):
        return "late receipt", {}
    try:
        t = parsedate_to_datetime(response["server"])
        if t.tzinfo is None or not target < t.timestamp() <= end:
            return "stale", {}
    except (TypeError, ValueError, OverflowError, OSError):
        return "invalid date", {}
    if context is not None:
        state = confirm(context, end)
        if state != "confirmed":
            return state, {}
    try:
        return "confirmed", decode(raw, set(spec["keys"]))
    except (TypeError, KeyError, ValueError, RecursionError):
        return "invalid batch", {}


def observe(issue, delay, log, now, context=None):
    phase = issue["phase"]
    spec = c.request_spec(issue, delay)
    key, target = spec["key"], spec["target"]
    response = log.responses.get(key)
    if now < target + 8 + (45 if phase == "halftime" else 0):
        return "pending", dict.fromkeys((r["key"] for r in issue["lines"]), "pending"), None
    require((context is None) == (phase == "pregame"), "missing phase evidence")
    state, data = read_batch(spec, log.attempts.get(key), response, context)
    end = response["received"] if response and "error" not in response else None
    result = {}
    for j, r in enumerate(issue["lines"]):
        k, expires = r["key"], r["expires"]
        if j >= 100:
            result[k] = "unrequested"
        elif expires is not None and delay != 300 and expires <= max(target, end or target):
            result[k] = "expired"
        elif state == "confirmed":
            result[k] = data.get(k, "absent")
        else:
            result[k] = state
    return state, result, end


def origins(log, calendar, now, slots=None):
    """Include missed captures. No substitution with a later forecast in the same minute."""
    last = (c.END - c.START) // 60
    if slots is not None:
        require(0 < slots <= last and c.START + slots * 60 + 308 <= now, "incomplete prefix")
    issues, contexts, gaps = {}, {}, []
    with closing(Decisions(calendar["pregame"])) as feed:
        for s in range(slots if slots is not None else last):
            start = c.START + 60 * s
            if start > now:
                break
            row = c.pregame(feed, calendar, s)
            if row is not None:
                issues[row["key"]] = row
            elif now >= start + 60:
                gaps.append(s)
    if slots is None:
        with ExitStack() as stack:
            parent = stack.enter_context(Journal(pilot.DEST, calendar["halftime"], read_only=True))
            entries = list(parent.replay())
            if entries:
                worker = pilot.Worker(stack, False)
                require(worker.trial == calendar["halftime"], "wrong halftime trial")
                for entry in entries:
                    row = c.halftime(entry, calendar)
                    k = row["key"]
                    issues[k] = row
                    game = worker.sources.rows[entry.payload["espn"]]
                    plays, _ = persistence.stream(worker.receipts, game)
                    contexts[k] = (entry.payload, game, plays)
    for k, row in log.issues.items():
        if slots is not None and (
            row["phase"] != "pregame" or row["finished"] >= c.START + slots * 60
        ):
            continue
        require(k in issues and canonical(issues[k]) == canonical(row), "changed origin")
    return issues, contexts, gaps
