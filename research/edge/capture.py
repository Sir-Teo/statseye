"""Read-only supplemental capture. Separate from the E1 services and their ledgers."""

import argparse
import gzip
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.request import urlopen

from research.race.models import LIVE
from statseye.exchange import BASE, SERIES
from statseye.nba_feeds import ET, Catalog

ROOT = Path(".data/edge")
RAW = ROOT / "raw"


def read_db(path=LIVE):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def epoch(value):
    return datetime.fromisoformat(value).timestamp()


def schedule(db):
    result = {}
    for event, body in db.execute(
        "SELECT event,body FROM facts WHERE kind='schedule' AND source='nba-observed-v1' ORDER BY batch,revision"
    ):
        r = json.loads(body)
        if r["withdrawn"]:
            result.pop(event, None)
        else:
            result[event] = r["value"]
    return result


def endpoints(s, codes):
    tip = datetime.fromisoformat(s["starts_at"]).astimezone(ET)
    home, away = [codes[k] for k in s["participants"]]
    tag = f"{tip:%y%b%d}{away}{home}".upper()
    slug = f"nba-{away}-{home}-{tip:%Y-%m-%d}".lower()
    return {
        "winner": BASE + "?event_ticker=KXNBAGAME-" + tag,
        "props": "https://gamma-api.polymarket.com/events?slug=" + slug,
    }


def capture(event, kind, url):
    started = time.time()
    record = dict(event=event, kind=kind, url=url, start=started)
    try:
        with urlopen(url, timeout=8) as resp:
            raw = resp.read(12 << 20)
            record.update(
                received=time.time(), source=parsedate_to_datetime(resp.headers["Date"]).timestamp()
            )
        json.loads(raw)
        key = hashlib.sha256(raw).hexdigest()
        dest = RAW / (key + ".gz")
        if not dest.exists():
            temp = dest.with_suffix(".tmp")
            temp.write_bytes(gzip.compress(raw, compresslevel=2, mtime=0))
            temp.replace(dest)
        record["sha"] = key
    except (OSError, ValueError, TypeError) as err:
        record["error"] = str(err)
    with (ROOT / "requests.jsonl").open("a") as f:
        print(json.dumps(record), file=f)
    print(datetime.now(UTC).isoformat(), event, kind, record.get("error", "ok"), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--until", type=epoch)
    args = p.parse_args()
    RAW.mkdir(exist_ok=True, parents=True)
    catalog = Catalog(Path(".data/nba"), 2027)
    codes = {v: k for k, v in catalog.teams.items()}
    for series in SERIES:
        capture(series, "fee", BASE.rsplit("/", 1)[0] + "/series/" + series)
    while True:
        start = time.time()
        with closing(read_db()) as db:
            games = schedule(db)
        for event, s in games.items():
            if s["status"] == "scheduled" and 0 < epoch(s["starts_at"]) - time.time() <= 10800:
                for k, url in endpoints(s, codes).items():
                    capture(event, k, url)
        if not args.until or start + 60 >= args.until:
            break
        time.sleep(max(1, start + 60 - time.time()))


if __name__ == "__main__":
    main()
