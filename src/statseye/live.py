"""Single-writer polling service. Run from the workspace with python -m statseye.live."""

import argparse
import gzip
import hashlib
import os
import time
from datetime import timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from . import exchange
from .core import canonical, instant, parse_json, stamp
from .ledger import Ledger
from .live_nba import Predictor
from .nba import scope
from .nba_feeds import ET, SOURCE, Catalog, final, injuries, lineups, pdf_rows, scoreboard
from .prospective import Update, capture, decide, grade, movements, now, verify_forecasts
from .rotation_trial import Trial

ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"
LIMIT = 8 * 1024 * 1024


def fetch(url):
    with urlopen(url, timeout=8) as r:
        body = r.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("oversized response")
        return body, instant(parsedate_to_datetime(r.headers["Date"]))


def publish(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(canonical(data) + "\n")
    os.replace(tmp, path)


def reports(db, scope, model, at, trial=None):
    view = db.view(scope)
    scores = {
        str(m): grade(
            view, at, source=SOURCE, model=model, lead=m * 60, book_score=exchange.comparison
        )
        for m in [90, 30, 5]
    }
    if trial:
        for m, summary in scores.items():
            paired = grade(view, at, source=SOURCE, model=trial, lead=int(m) * 60)
            summary["lineup_trial"] = dict(
                model=trial,
                n=len(paired["graded"]),
                metrics={k: v for k, v in paired["metrics"].items() if k.endswith("/minutes_mae")},
            )
    return scores


def box(data, catalog, event, schedule):
    yield final(data, catalog, event, schedule)
    for book in data.get("pickcenter", []):
        if str(book["provider"]["id"]) == "100" and type(book.get("spread")) in (float, int):
            yield Update(
                event,
                "price_archive",
                dict(close_spread=book["spread"]),
                "100",
                effective=instant(schedule["starts_at"]),
            )


class Service:
    def __init__(
        self, db, root, catalog, model, *, request=fetch, clock=now, with_exchange=False, trial=None
    ):
        self.db, self.root, self.catalog, self.model = db, root, catalog, model
        self.scope = model.scope
        self.request, self.clock = request, clock
        self.trial = trial
        self.with_exchange = with_exchange
        self.market_status = {}
        self.due = {}
        self.published_lineup = None
        db._db.execute(
            "CREATE INDEX IF NOT EXISTS live_kind ON facts(scope,kind,event,source,subject,available)"
        )

        self.raw = root / "raw"
        self.raw.mkdir(parents=True, exist_ok=True)

    def store(self, payload):
        sha = hashlib.sha256(payload).hexdigest()
        path = self.raw / (sha + ".gz")
        if not path.exists():
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(payload, compresslevel=2))
            os.replace(tmp, path)
        return sha

    def collect_books(self, games):
        at = self.clock()
        if self.due.get("exchange", at) > at:
            return
        self.due["exchange"] = at + timedelta(seconds=115)

        last = None

        def get(endpoint):
            nonlocal last
            if last is not None and self.request is fetch:
                time.sleep(max(0, last + 0.35 - time.monotonic()))
            last = time.monotonic()
            raw, published = self.request(endpoint)
            return raw, published, self.clock()

        # A server throttle applies to the entire series sweep. Do not
        # launch other requests before observing the preceding response.
        attempted = set()
        for k in exchange.SERIES:
            attempted.add(k)
            meta = {"series": k, "requested_at": stamp(at)}
            try:
                pages = exchange.retrieve(k, get)
                received = max(p[4] for p in pages)
                meta["pages"] = [
                    dict(
                        url=p[0],
                        sha256=self.store(p[1]),
                        response_at=stamp(p[2]),
                        received_at=stamp(p[4]),
                    )
                    for p in pages
                ]
                updates, counts = exchange.snapshots(k, pages, self.catalog, games, received)
                meta.update(counts)
                result = capture(
                    self.db,
                    self.scope,
                    exchange.EXCHANGE,
                    updates,
                    received=received,
                    clock=self.clock,
                    provenance=meta,
                )
                meta.update(inserted=result.inserted, watermark=result.watermark)
                self.count += result.inserted
                self.market_status[k] = dict(received=stamp(received), **counts)
            except Exception as exc:
                meta["error"] = f"{type(exc).__name__}: {exc}"[:300]
                if isinstance(exc, HTTPError) and exc.code == 429:
                    retry = (exc.headers or {}).get("Retry-After", "")
                    try:
                        until = self.clock() + timedelta(seconds=int(retry))
                    except (TypeError, ValueError, OverflowError):
                        try:
                            until = instant(parsedate_to_datetime(retry))
                        except (TypeError, ValueError, OverflowError):
                            until = self.clock() + timedelta(minutes=3)
                    self.due["exchange"] = max(self.due["exchange"], until)
                    meta["retry_at"] = stamp(self.due["exchange"])
                self.errors.append(meta)
                self.market_status[k] = {"error": meta["error"]}
            self.log.append(meta)
            if "retry_at" in meta:
                for other in exchange.SERIES:
                    if other not in attempted:
                        self.market_status[other] = {
                            "skipped": "rate limit",
                            "retry_at": meta["retry_at"],
                        }
                break

    def collect(self, url, adapter, *, period=0, binary=False, lineup_day=None):
        at = self.clock()
        if url in self.due and self.due[url] > at:
            return
        meta = {"url": url, "requested_at": stamp(at)}
        try:
            payload, published = self.request(url)
            received = self.clock()
            meta.update(
                sha256=self.store(payload),
                received_at=stamp(received),
                response_at=stamp(published),
            )
            if not binary:
                if not 0 <= (received - published).total_seconds() <= 150:
                    raise ValueError("stale or future HTTP response")
            if lineup_day is not None:
                rejected = []
                updates = list(
                    lineups(
                        parse_json(payload.decode()),
                        self.catalog,
                        lineup_day,
                        on_error=rejected.append,
                    )
                )
                self.published_lineup = lineup_day
                if rejected:
                    meta["quarantined"] = rejected
                    self.errors.append(dict(url=url, quarantined=rejected))
            else:
                updates = list(
                    adapter(payload if binary else parse_json(payload.decode()), published)
                )
            unresolved = [
                v["name"]
                for u in updates
                if u.kind == "availability"
                for v in u.value["unresolved"]
            ]
            if unresolved:
                self.errors.append(dict(url=url, unresolved=unresolved))
            result = capture(
                self.db,
                self.scope,
                SOURCE,
                updates,
                received=received,
                clock=self.clock,
                provenance=meta,
            )
            meta.update(inserted=result.inserted, watermark=result.watermark)
            self.due[url] = received + timedelta(seconds=period)
            self.count += result.inserted
        except Exception as exc:
            early = at.astimezone(ET)
            if (
                lineup_day is not None
                and lineup_day != self.published_lineup
                and early.hour < 6
                and isinstance(exc, HTTPError)
                and exc.code in (403, 404)
            ):
                # Keep the response in the audit log. Resume normal polling by 06:00 ET.
                self.due[url] = min(
                    at + timedelta(minutes=15),
                    early.replace(hour=6, minute=0, second=0, microsecond=0),
                )
                meta.update(waiting_for_publication=exc.code, retry_at=stamp(self.due[url]))
            else:
                meta["error"] = f"{type(exc).__name__}: {exc}"[:400]
                self.errors.append(meta)
                self.due[url] = at + timedelta(seconds=60)
        self.log.append(meta)

    def cycle(self):
        self.errors, self.log, self.count = [], [], 0
        at = self.clock()
        last = self.root / "status.json"
        previous = instant(parse_json(last.read_text())["finished"]) if last.exists() else None
        self.due = {url: t for url, t in self.due.items() if t > at}
        year = self.model.year
        today = at.astimezone(ET).date()
        # Revisit the previous Eastern day for games running beyond midnight and corrections.
        for offset in (0, 1):
            day = str(today - timedelta(days=offset))
            self.collect(
                ESPN + "scoreboard?dates=" + day.replace("-", ""),
                lambda d, t, day=day: scoreboard(d, self.catalog, day, t, year),
                period=300 if offset else 0,
            )
        schedules = {
            f.event_id: f.data
            for f in self.db.view(self.scope).at(self.clock(), kind="schedule")
            if f.source == SOURCE
        }
        open_games = {
            k: v
            for k, v in schedules.items()
            if v["status"] == "scheduled" and instant(v["starts_at"]) > at
        }
        if open_games:
            self.collect(
                f"https://stats.nba.com/js/data/leaders/00_daily_lineups_{today:%Y%m%d}.json",
                None,
                lineup_day=str(today),
            )
            time_et = (at - timedelta(seconds=60)).astimezone(ET)
            rounded = time_et.replace(minute=time_et.minute // 15 * 15, second=0, microsecond=0)
            self.collect(
                f"https://ak-static.cms.nba.com/referee/injury/Injury-Report_{rounded:%Y-%m-%d_%I_%M%p}.pdf",
                lambda body, t: injuries(
                    pdf_rows(body, rounded), self.catalog, str(today), rounded
                ),
                period=1800,
                binary=True,
            )
        for key, s in schedules.items():
            if (
                s["status"] == "final"
                and key not in self.model.archived
                and at - instant(s["starts_at"]) < timedelta(days=2)
            ):
                self.collect(
                    ESPN + "summary?event=" + s["espn_id"],
                    lambda d, t, k=key, s=s: box(d, self.catalog, k, s),
                    period=3600,
                )
        closed = {
            f.event_id
            for f in self.db.view(self.scope).at(self.clock(), kind="lineup")
            if f.source == SOURCE and f.data["game_status"] in (2, 3)
        }
        eligible = {event: s for event, s in open_games.items() if event not in closed}
        if self.with_exchange and eligible:
            self.collect_books(eligible)
        written = []
        self.model.prepare(self.db.view(self.scope), self.clock())
        for event, s in open_games.items():
            if event in closed:
                continue
            try:
                remaining = (instant(s["starts_at"]) - self.clock()).total_seconds()
                near = any(0 <= remaining - m * 60 <= 180 for m in [90, 30, 5])

                if decide(
                    self.db,
                    self.scope,
                    event,
                    SOURCE,
                    self.model.model,
                    self.model,
                    state_id=self.model.state_id,
                    clock=self.clock,
                    refresh=55 if near else 900,
                ):
                    written.append(event)
                if near and self.trial:
                    decide(
                        self.db,
                        self.scope,
                        event,
                        SOURCE,
                        self.trial.model,
                        self.trial,
                        state_id=self.trial.state_id,
                        clock=self.clock,
                        refresh=55,
                    )
            except Exception as error:
                self.errors.append(dict(event=event, error=str(error)))
        finished = self.clock()
        state = dict(
            started=stamp(at),
            seconds_since_previous_poll=(at - previous).total_seconds() if previous else None,
            finished=stamp(finished),
            model=self.model.model,
            year=year,
            inserted=self.count,
            forecasts=written,
            errors=self.errors,
            watermark=self.db.watermark,
            history=self.model.state.count,
            trial=self.trial.model if self.trial else None,
            open_games=len(eligible),
            exchange=self.market_status if eligible else {},
        )
        with (self.root / f"polls-{today}.jsonl").open("a") as f:
            f.write(canonical({**state, "requests": self.log}) + "\n")
        publish(self.root / "status.json", state)
        return state


def run(service, interval, *, sleep=time.sleep):
    last = None
    while True:
        start = time.monotonic()
        status = service.cycle()
        if not interval or status["errors"]:
            print(canonical(status), flush=True)
        at = service.clock()
        if not last or at - last >= timedelta(minutes=10):
            publish(
                service.root / "evaluation.json",
                reports(
                    service.db,
                    service.scope,
                    service.model.model,
                    at,
                    service.trial.model if service.trial else None,
                ),
            )
            last = at
        if not interval:
            return int(bool(status["errors"]))
        if (at.year, at.month) >= (service.model.year, 7):
            return 0
        sleep(max(1, interval - (time.monotonic() - start)))


def load_predictor(args):
    archive = args.archive or args.root / "archive.sqlite"
    if not archive.is_file():
        raise ValueError("missing warm-up database, specify --archive")
    through = args.through
    if through is None:
        from .nba import SOURCE as archive_source

        year = parse_json(args.model.read_text())["target"]
        with Ledger(archive) as db:
            cutoffs = {
                instant(p["partial_through"])
                for b in db.batches()
                if (p := b["provenance"]).get("adapter") == archive_source
                and p.get("season") == year
                and p.get("partial_through")
            }
        if len(cutoffs) != 1:
            raise ValueError("missing or ambiguous archive cutoff, specify --through")
        through = cutoffs.pop()
    return Predictor(archive, args.model, through, args.shadow)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("once", "run", "grade", "status", "history", "audit", "games", "props")
    )
    parser.add_argument("--root", type=Path, default=Path(".data/live"))
    parser.add_argument("--catalog", type=Path, default=Path(".data/nba"))
    parser.add_argument(
        "--archive", type=Path, help="warm-up database, default ROOT/archive.sqlite"
    )
    parser.add_argument("--model", type=Path, default=Path(".data/models/nba-2027.json"))
    parser.add_argument("--shadow", type=Path)
    parser.add_argument("--trial", type=Path)
    parser.add_argument(
        "--exchange", action="store_true", help="sample public Kalshi NBA thresholds"
    )
    parser.add_argument(
        "--through", help="warm-up cutoff, defaults to archive partial import provenance"
    )
    parser.add_argument("--interval", type=int, default=60)
    parser.add_argument("--event", help="event ID for history or audit")
    args = parser.parse_args(argv)
    if args.action in ("status", "grade", "games", "history", "audit", "props"):
        state = parse_json((args.root / "status.json").read_text())
        if args.action == "status":
            print(canonical(state))
            return 0
        league = scope(state["year"])
        if not (args.root / "observations.sqlite").is_file():
            raise ValueError("missing live ledger")
        with Ledger(args.root / "observations.sqlite") as db:
            at = now()
            if args.action == "grade":
                state = reports(db, league, state["model"], at, state.get("trial"))
            elif args.action == "history":
                if not args.event:
                    parser.error("history requires --event")
                for f in movements(db.view(league), args.event, at):
                    print(canonical(f.to_dict()))
                return 0
            elif args.action == "audit":
                model = load_predictor(args)
                count = verify_forecasts(db, model, at, args.event)
                if not count:
                    raise ValueError("no matching forecasts, check model and shadow settings")
                state = {"verified": count, "model": model.model}
                if args.trial:
                    state["trial_verified"] = verify_forecasts(
                        db, Trial(model, args.trial), at, args.event
                    )
            elif args.action == "props":
                result = []
                for f in db.view(league).at(at, kind="prediction"):
                    if f.subject != state["model"] or args.event and f.event_id != args.event:
                        continue
                    for stat, book in f.data["output"].get("books", {}).items():
                        if instant(book["expires_at"]) <= at:
                            continue
                        for key in sorted(exchange.central(book["quotes"])):
                            pid, line, yes, no, p = book["quotes"][key]
                            result.append(
                                dict(
                                    event=f.event_id,
                                    generated=stamp(f.available_at),
                                    player=pid,
                                    ticker=key,
                                    stat=stat,
                                    line=line,
                                    over=p,
                                    reference=yes / (yes + no),
                                    expires_at=book["expires_at"],
                                )
                            )
                state = result
            elif args.action == "games":
                view = db.view(league)
                active = {
                    s.event_id: s.data
                    for s in view.at(at, kind="schedule")
                    if s.source == SOURCE
                    and s.data["status"] == "scheduled"
                    and instant(s.data["starts_at"]) > at
                }
                for event, g in active.items():
                    for f in view.snapshot(event, at).facts:
                        if f.kind == "prediction" and f.subject == state["model"]:
                            g.update(
                                generated=stamp(f.available_at),
                                probabilities=f.data["output"]["probabilities"],
                                candidates=len(f.data["output"]["players"]),
                            )
                state = active
        print(canonical(state))
        return 0
    if args.interval < 30:
        parser.error("interval must be at least 30 seconds")
    if args.action == "run" and now() >= instant(
        str(parse_json(args.model.read_text())["target"]) + "-07-01T00:00:00Z"
    ):
        return 0
    args.root.mkdir(parents=True, exist_ok=True)
    import fcntl

    with (args.root / "collector.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        model = load_predictor(args)
        catalog = Catalog(args.catalog, model.year)
        with Ledger(args.root / "observations.sqlite") as db:
            return run(
                Service(
                    db,
                    args.root,
                    catalog,
                    model,
                    with_exchange=args.exchange,
                    trial=Trial(model, args.trial) if args.trial else None,
                ),
                args.interval if args.action == "run" else 0,
            )


if __name__ == "__main__":
    raise SystemExit(main())
