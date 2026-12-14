"""Convert winner-first records to outcome-independent competitor order."""

import csv
import hashlib
import json
from datetime import timedelta
from pathlib import Path
from statistics import NormalDist
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from statseye import Scope
from statseye.core import digest, instant
from statseye.online import Key, Question, Resolution
from statseye.strength import Rules

from .data import HERE, ROOT, check, verify

REV = "df8e02c8d56a4fbe05e025870b824d1623bc778d"
BASE = f"https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/resolve/{REV}/"
RULE = Rules(1.0)
TOURS = ("atp", "wta")


def download():
    expected = json.loads((HERE / "tour.json").read_text())
    output = {}
    ROOT.mkdir(parents=True, exist_ok=True)
    for tour in TOURS:
        for year in (2025, 2026):
            name = f"{tour}_matches_{year}.csv"
            path = ROOT / name
            if not path.exists():
                with TemporaryDirectory(dir=ROOT) as temp:
                    item = Path(temp) / name
                    with urlopen(BASE + name, timeout=40) as r:
                        item.write_bytes(r.read(12 << 20))
                    check(item.read_bytes().startswith(b"tourney_id,"), "unexpected format")
                    verify(item, expected[name])
                    path.hardlink_to(item)
            verify(path, expected[name])
            output[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / "tour.json").write_text(json.dumps(output, sort_keys=True, indent=2) + "\n")


def order(event, first, second):
    check(first and second and first != second and event, "missing identity")
    return sorted([first, second], key=lambda k: digest(event + "|" + k))


def prepare(row, tour, year, reverse=False):
    event = row["match_id"]
    winner = row["winner_id"]
    players = order(event, winner, row["loser_id"])
    if reverse:
        players.reverse()
    home = winner == players[0]
    tip = instant(row["start_time_utc"])
    key = Key(Scope("tennis", tour, str(year)), event, "winner-30m")
    question = Question(
        key,
        tip - timedelta(minutes=30),
        RULE.classes,
        dict(participants=players, neutral=True),
        ordered=True,
    )

    def price(field):
        v = row["winner_" + field + "_prob"]
        if not v:
            return None
        p = float(v)
        check(0 < p < 1, "invalid probabilities")
        return p if home else 1 - p

    close = price("close")
    minutes = float(row["minutes"] or 0)
    check(minutes >= 0, "negative duration")
    release = tip + timedelta(minutes=max(720, minutes))
    if "W/O" in row["score"].upper():
        result = Resolution(key, release, None, 1)
    else:
        expected = NormalDist().inv_cdf(close) if close is not None else None
        result = Resolution(
            key,
            release,
            "home" if home else "away",
            1,
            dict(margin=1 if home else -1, expected_margin=expected),
        )
    return question, result, price("open"), close, "RET" in row["score"].upper()


def read(tour, reverse=False):
    pin = json.loads((HERE / "tour.json").read_text())
    rows = []
    for year in (2025, 2026):
        name = f"{tour}_matches_{year}.csv"
        path = ROOT / name
        verify(path, pin[name])
        with path.open(encoding="utf8") as f:
            rows.extend(prepare(row, tour, year, reverse) for row in csv.DictReader(f))
    rows.sort(key=lambda row: row[0].at)
    check(len({q.key.event for q, *_ in rows}) == len(rows), "duplicate tennis match")
    check(
        all(
            a[0].key.scope.season <= b[0].key.scope.season
            for a, b in zip(rows, rows[1:], strict=False)
        ),
        "season overlap",
    )
    return rows


if __name__ == "__main__":
    download()
