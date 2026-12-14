"""Read-only pregame handoff and in-game receipt selection."""

import gzip
import hashlib
import json
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.intermission import plays, receipts
from research.matchups import pilot as matchup
from research.possessions import pilot as earlier
from research.race.evaluate import facts
from research.race.project import Engine
from research.realtime.acquire import identity
from research.visibility import ledger, project
from statseye.core import canonical, digest, instant

from .export import FREEZE


def fixtures(db, scope, mapping):
    path = receipts.source.TRIAL
    require(
        checksum(path) == "83bf2a4302217a550754f39749b33d1113035c6af62b7927b8a6c2ddf05b543c",
        "changed fixtures",
    )
    slate = json.loads(path.read_text())["rows"]
    at = datetime.fromtimestamp(json.loads(path.read_text())["at"], UTC)
    games, _ = facts(db.view(scope), at)
    output = {}
    for event, g in games.items():
        espn = g.data.get("espn_id")
        if espn not in slate:
            continue
        r = slate[espn]
        teams = [mapping.teams[r[k]] for k in ("home", "away")]
        require(
            event.startswith("002")
            and teams == g.data["participants"]
            and instant(g.data["starts_at"]).timestamp() == r["tip"]
            and espn not in output,
            "schedule conflict",
        )
        output[espn] = dict(r, event=event, espn=espn, teams=teams)
    require(output.keys() == slate.keys(), "incomplete schedule")
    return output


class Sources:
    def __init__(self, stack):
        self.db = stack.enter_context(Reader())
        self.engine = Engine()
        self.mapping = plays.names("")
        self.rows = fixtures(self.db, self.engine.scope, self.mapping)
        self.config = matchup.setup(self.db, self.engine)
        v = self.config["versions"]
        self.trial = matchup.identity(self.config)
        self.stores = tuple(
            stack.enter_context(closing(s))
            for s in (
                Decisions(v["source"]),
                ledger.ReadOnly(earlier.PARENT, v["W11"]),
                ledger.ReadOnly(earlier.LEDGER, self.config["parent"]),
                ledger.ReadOnly(matchup.LEDGER, self.trial),
            )
        )
        self.parents = {}

    def parent(self, game):
        event = game["event"]
        if event in self.parents:
            return self.parents[event]
        tip = datetime.fromtimestamp(game["tip"], UTC)
        deadline = tip - timedelta(minutes=30)
        schedules, labels = facts(self.db.view(self.engine.scope), deadline)
        s = schedules[event]
        require(
            s.data["espn_id"] == game["espn"]
            and instant(s.data["starts_at"]) == tip
            and s.data["participants"] == game["teams"]
            and s.data["status"] == "scheduled"
            and event not in labels,
            "pregame schedule drift",
        )
        match = matchup.chain(self.stores[:3], s, self.engine.model, deadline)
        last = self.stores[3].select(event, tip, deadline)
        if not match or not last:
            return None
        e1, w11, w17 = match
        matchup.verify(last, w17, self.trial, deadline)
        require(instant(last["cutoff"]).timestamp() >= FREEZE, "early parent")
        ids, d = project.state(self.db, self.engine, self.config, e1, w11)
        require(set(ids) == last["players"].keys(), "pregame roster drift")
        minutes = {str(p): float(v) for p, v in zip(ids, d["mu"][:, 0], strict=True)}
        self.parents[event] = dict(
            hash=digest(canonical(last)),
            finished=last["finished"],
            watermark=last["watermark"],
            players=last["players"],
            minutes=minutes,
        )
        return self.parents[event]


@dataclass(frozen=True)
class Mark:
    seq: int
    start: float
    at: float
    server: str | None
    sha: str
    body: dict | None

    def pin(self):
        return dict(seq=self.seq, start=self.start, at=self.at, server=self.server, sha=self.sha)

    def fresh_price(self, t):
        if not self.body or not self.server or not t - 45 <= self.at < t:
            return False
        try:
            dt = parsedate_to_datetime(self.server)
            return dt.tzinfo is not None and t - 45 <= dt.timestamp() <= self.at
        except (TypeError, ValueError, OverflowError):
            return False


def verify_game(body, game):
    h = body["header"]
    require(
        h["id"] == game["espn"]
        and identity(h) == {k: game[k] for k in ("home", "away")}
        and instant(datetime.fromisoformat(h["competitions"][0]["date"])).timestamp()
        == game["tip"],
        "different ESPN fixture",
    )


class Tracker:
    """Keep the first period-end receipt and the last marks before a fixed cutoff."""

    def __init__(self, game):
        self.game = game
        self.first = self.play = self.price = None
        self.cut = None
        self.miss = None
        self.latest = 0

    def accept(self, mark, book):
        if self.miss or (self.cut is not None and mark.at >= self.cut):
            return
        require(
            mark.at >= self.latest
            and mark.at >= mark.start
            and receipts.active(self.game, mark.start),
            "receipt clock",
        )
        self.latest = mark.at
        if book:
            self.price = mark
            return
        self.play = mark
        if mark.body is None:
            return
        verify_game(mark.body, self.game)
        if receipts.resume(mark.body):
            self.miss = "resumed"
            return
        if self.first is None and receipts.prefix(mark.body):
            self.first = mark
            self.cut = (int((mark.at + 5) // 60) + 3) * 60

    def visible(self, at):
        return self.cut is not None and self.cut <= at <= self.cut + 15

    def state(self, at):
        if self.miss:
            return self.miss
        if self.cut is None:
            return "no marker" if at >= self.game["tip"] + 6000 else "waiting"
        if at < self.cut:
            return "observing"
        if not self.play.body or self.play.at < self.cut - 45:
            return "missing current play"
        snap = receipts.prefix(self.play.body)
        if not snap or snap[-1].get("id") != receipts.prefix(self.first.body)[-1].get("id"):
            return "period end changed"
        return "ready" if self.visible(at) else "late"

    def pins(self):
        return dict(
            first=self.first.pin(),
            play=self.play.pin(),
            price=self.price.pin() if self.price else None,
        )


class Stream:
    def __init__(self, rows):
        self.games = {k: Tracker(r) for k, r in rows.items()}
        self.endpoints = {receipts.url(r): k for k, r in rows.items()}
        self.seq = self.last = 0

    def read(self, db, through=None):
        limit = (1 << 63) - 1 if through is None else through
        query = "SELECT id,source,url,start,received,server,sha,body,error FROM receipts WHERE id>? AND id<=? ORDER BY id"
        for seq, key, endpoint, start, at, server, sha, blob, error in db.execute(
            query, (self.seq, limit)
        ):
            require(seq == self.seq + 1 and at >= self.last, "receipt order")
            book = key == "prices"
            espn = self.endpoints[endpoint] if book else key
            require(
                book or endpoint == receipts.source.ESPN + "summary?event=" + espn, "different feed"
            )
            tracker = self.games[espn]
            raw = gzip.decompress(blob)
            require(hashlib.sha256(raw).hexdigest() == sha, "altered receipt")
            if not tracker.miss and (tracker.cut is None or at < tracker.cut):
                try:
                    tracker.accept(
                        Mark(seq, start, at, server, sha, None if error else json.loads(raw)), book
                    )
                except (ValueError, TypeError, IndexError, KeyError) as exc:
                    tracker.miss = "invalid input: " + str(exc)[:120]
            self.seq, self.last = seq, at
        if through is not None:
            require(self.seq == through, "missing receipt")
