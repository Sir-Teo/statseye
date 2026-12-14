"""Normalize dated, three-way odds from the Football-Data fixture and result CSVs."""

import csv
import hashlib
import io
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from statseye import Scope
from statseye.core import canonical, digest, identifier, instant, stamp
from statseye.prospective import Update, now

from .teams import PROVIDERS

SCOPE = Scope("soccer", "football-data", "2027")
SOURCE = "football-data-uk"
GROUPS = frozenset(
    "B1 D1 D2 E0 E1 E2 E3 EC F1 F2 G1 I1 I2 N1 P1 SC0 SC1 SC2 SC3 SP1 SP2 T1".split()
)
TRAIN = frozenset("D1 E0 F1 I1 SP1".split())
BASE = "https://football-data.co.uk/"
FIXTURES = "fixtures.csv"
RESULTS = "mmz4281/2627/Latest_Results.csv"
START = instant("2026-12-14T00:00:00Z")
END = instant("2027-01-05T00:00:00Z")
STOP = instant("2027-01-12T00:00:00Z")
LEAD = timedelta(minutes=30)
LONDON = ZoneInfo("Europe/London")


@dataclass(frozen=True)
class Batch:
    file: str
    body: bytes
    received: datetime
    modified: datetime
    server: datetime

    @property
    def sha(self):
        return hashlib.sha256(self.body).hexdigest()

    def metadata(self):
        return dict(
            file=self.file,
            received=stamp(self.received),
            modified=stamp(self.modified),
            server=stamp(self.server),
            sha=self.sha,
        )


def download(file, folder):
    if file not in {FIXTURES, RESULTS} | {f"mmz4281/2627/{k}.csv" for k in GROUPS}:
        raise ValueError("unknown feed")
    with urlopen(BASE + file, timeout=25) as r:
        data = r.read(4 << 20)
        when = now()
        if r.geturl() != BASE + file or not data or len(data) >= 4 << 20:
            raise ValueError("unexpected response")
        batch = Batch(
            file,
            data,
            when,
            instant(parsedate_to_datetime(r.headers["Last-Modified"])),
            instant(parsedate_to_datetime(r.headers["Date"])),
        )
    if (
        batch.modified > when
        or batch.modified > batch.server
        or batch.server > when + timedelta(minutes=1)
    ):
        raise ValueError("response clock mismatch")
    folder.mkdir(exist_ok=True, parents=True)
    raw = folder / (batch.sha + ".csv")
    if not raw.exists():
        with raw.open("xb") as f:
            f.write(data)
    if data != raw.read_bytes():
        raise ValueError("snapshot drift")
    return batch


def odds(r, prefix):
    try:
        values = [float(r.get(prefix + k) or "") for k in "ADH"]
    except ValueError:
        return None
    return values if all(math.isfinite(v) and v > 1 for v in values) else None


def identity(row):
    league = identifier(row["Div"])
    home, away = identifier(row["HomeTeam"]), identifier(row["AwayTeam"])
    if league not in GROUPS or home == away:
        raise ValueError("unknown teams or league")
    local = datetime.strptime(row["Date"] + " " + row["Time"], "%d/%m/%Y %H:%M").replace(
        tzinfo=LONDON
    )
    if local.replace(fold=1).utcoffset() != local.utcoffset():
        raise ValueError("ambiguous kickoff")
    event = digest(canonical([league, local.date().isoformat(), home, away]))
    return event, dict(league=league, home=home, away=away, starts_at=stamp(local.astimezone(UTC)))


def updates(batch):
    fixtures = batch.file == FIXTURES
    reader = csv.DictReader(io.StringIO(batch.body.decode("utf-8-sig")))
    fields = reader.fieldnames or []
    required = {
        "Div",
        "Date",
        "Time",
        "HomeTeam",
        "AwayTeam",
        "AvgA",
        "AvgD",
        "AvgH",
        "AvgCA",
        "AvgCD",
        "AvgCH",
    }
    if not fixtures:
        required |= {"FTHG", "FTAG", "FTR"}
    if not required <= set(fields) or len(fields) != len(set(fields)):
        raise ValueError("unexpected headers")
    counts = {}
    seen = set()
    out = []

    def count(k):
        counts[k] = counts.get(k, 0) + 1

    for row in reader:
        if not row.get("Div"):
            continue
        count("rows")
        try:
            if None in row:
                raise ValueError("extra columns")
            event, info = identity(row)
        except (ValueError, TypeError):
            count("invalid")
            continue
        if event in seen:
            raise ValueError("duplicate fixture")
        seen.add(event)
        tip = instant(info["starts_at"])
        avg = odds(row, "Avg")
        if fixtures:
            if not START <= tip < END or tip - batch.received < LEAD:
                count("outside")
                continue
            if any(
                v
                for k, v in row.items()
                if k in ("FTHG", "FTAG", "FTR", "HTHG", "HTAG", "HTR")
                or k.endswith(("CH", "CA", "CD", "C>2.5", "C<2.5", "CAHH", "CAHA", "AHCh"))
            ):
                count("contaminated")
                continue
            if avg is None:
                count("no_average")
                continue
            sources = {k: v for k in ("Avg", *PROVIDERS) if (v := odds(row, k)) is not None}
            out.extend(
                [
                    Update(
                        event,
                        "schedule",
                        dict(info, status="scheduled", participants=[info["home"], info["away"]]),
                        published=batch.modified,
                    ),
                    Update(
                        event,
                        "panel",
                        dict(info, odds=sources),
                        published=batch.modified,
                        effective=tip,
                    ),
                ]
            )
            count("eligible")
        else:
            if not START - timedelta(days=7) <= tip < END or tip + timedelta(hours=2) > min(
                batch.received, batch.modified
            ):
                count("outside")
                continue
            try:
                h, a = int(row["FTHG"]), int(row["FTAG"])
                if min(h, a) < 0 or row["FTR"] != "ADH"[1 + (h > a) - (h < a)]:
                    raise ValueError("inconsistent score")
            except (ValueError, TypeError):
                count("ungraded")
                continue
            out.append(
                Update(
                    event,
                    "result",
                    dict(info, hg=h, ag=a, early=avg, close=odds(row, "AvgC")),
                    published=batch.modified,
                    effective=tip,
                )
            )
            count("final")
    if not seen:
        raise ValueError("empty feed")
    return out, counts
