"""Pinned source adapters. No odds or final scores are placed in prediction inputs."""

import csv
import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from statistics import NormalDist
from zoneinfo import ZoneInfo

import duckdb

from statseye import Scope
from statseye.online import Key, Question, Resolution
from statseye.strength import Rules

from .fetch import HERE, ROOT, sources

NBA = "nba"
NFL = "nfl"
SOCCER = ("D1", "E0", "F1", "I1", "SP1")
RULES = {
    NBA: Rules(13, 2),
    NFL: Rules(14, 2, 0.005),
    **{k: Rules(1.65, 0.3, 0.325) for k in SOCCER},
}
FIRST = {NBA: 2025, NFL: 2021, **dict.fromkeys(SOCCER, 2024)}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


@dataclass(frozen=True, slots=True)
class Game:
    key: Key
    tip: datetime
    home: str
    away: str
    neutral: bool
    margin: int
    expected: float | None
    closing: tuple | None
    priced: bool

    def question(self):
        return Question(
            self.key,
            self.tip - timedelta(minutes=30),
            RULES[self.key.scope.competition].classes,
            dict(participants=[self.home, self.away], neutral=self.neutral),
            ordered=True,
        )

    def result(self, delay=0, hide=False, stress=None):
        at = self.tip + timedelta(hours=12 + delay)
        margin = self.margin
        line = None if hide else self.expected
        if stress is not None and at > stress:
            margin = -margin if margin else 1
            line = None if line is None else -line + 1
        label = "home" if margin > 0 else "away" if margin < 0 else "draw"
        return Resolution(self.key, at, label, 1, dict(margin=margin, expected_margin=line))


def verify(path, sha):
    check(hashlib.sha256(path.read_bytes()).hexdigest() == sha, f"source drift {path}")


def football():
    path = ROOT.parent / "nfl.csv"
    pin = next(
        row.split()[0]
        for row in (HERE.parent / "trials.sha256").read_text().splitlines()
        if row.endswith("  nfl.csv")
    )
    verify(path, pin)
    aliases = {"OAK": "LV", "STL": "LA", "SD": "LAC"}
    with path.open() as rows:
        for row in csv.DictReader(rows):
            year = row["season"]
            if row["game_type"] != "REG" or not 2012 <= int(year) <= 2025:
                continue
            tip = (
                datetime.strptime(row["gameday"] + " " + row["gametime"], "%Y-%m-%d %H:%M")
                .replace(tzinfo=ZoneInfo("America/New_York"))
                .astimezone(UTC)
            )
            margin = int(row["home_score"]) - int(row["away_score"])
            check(
                margin == int(row["result"]) and row["location"] in ("Home", "Neutral"),
                "football scores or venue",
            )
            teams = [aliases.get(row[k], row[k]) for k in ("home_team", "away_team")]
            line = float(row["spread_line"])
            key = Key(Scope("american-football", NFL, year), row["game_id"], "winner-30m")
            yield Game(
                key,
                tip,
                *teams,
                row["location"] == "Neutral",
                margin,
                line,
                RULES[NFL].probabilities(line / 14),
                bool(row["home_moneyline"] and row["away_moneyline"]),
            )


def basketball():
    tables = {}
    for pair in (HERE.parents[1] / "src/statseye/nba.sha256").read_text().splitlines():
        sha, name = pair.split()
        table = name.split("-")[0]
        if table in ("team_game_logs", "schedule", "betting_lines"):
            path = ROOT.parent / "nba" / name
            verify(path, sha)
            tables.setdefault(table, []).append(str(path))
    with duckdb.connect(config={"threads": 1}) as db:
        for k, files in tables.items():
            db.read_parquet(files, union_by_name=True).create_view(k)
        games = db.sql("""
        select s.season,s.game_id,epoch(s.start_time),s.home_team_id,s.away_team_id,
            coalesce(s.neutral_site,false),h.plus_minus,h.pts-a.pts,-b.close_spread,
            o.close_home_moneyline is not null and o.close_away_moneyline is not null
        from schedule s join team_game_logs h on s.game_id=h.game_id and s.home_team_id=h.team_id
        join team_game_logs a on s.game_id=a.game_id and s.away_team_id=a.team_id
        left join betting_lines b on s.game_id=b.game_id and b.provider_id='odds_api_consensus'
        left join betting_lines o on s.game_id=o.game_id and o.provider_id='100'
        where s.game_id like '002%' order by 3,2
        """).fetchall()
        for year, event, ts, h, a, neutral, margin, diff, line, priced in games:
            check(margin == diff and margin != 0, "basketball score")
            close = RULES[NBA].probabilities(line / 13) if line is not None else None
            yield Game(
                Key(Scope("basketball", NBA, str(year)), event, "winner-30m"),
                datetime.fromtimestamp(ts, UTC),
                str(h),
                str(a),
                neutral,
                int(margin),
                line,
                close,
                priced,
            )


def soccer():
    for sha, path, league, season in sources():
        verify(path, sha)
        year = str(2000 + int(season[-2:]))
        with path.open(encoding="utf-8-sig", errors="replace") as rows:
            for row in csv.DictReader(rows):
                if row.get("FTR") not in ("H", "D", "A"):
                    continue
                h, a = row["HomeTeam"], row["AwayTeam"]
                tip = (
                    datetime.strptime(row["Date"] + " " + row["Time"], "%d/%m/%Y %H:%M")
                    .replace(tzinfo=ZoneInfo("Europe/London"))
                    .astimezone(UTC)
                )
                margin = int(row["FTHG"]) - int(row["FTAG"])
                check(
                    row["Div"] == league
                    and "�" not in h + a
                    and row["FTR"] == ("H" if margin > 0 else "A" if margin < 0 else "D"),
                    "soccer team or score",
                )
                raw = [1 / float(row["AvgC" + k]) for k in "ADH"]
                check(all(0 < v < 1 for v in raw), "bad soccer price")
                close = tuple(v / sum(raw) for v in raw)
                line = RULES[league].scale * NormalDist().inv_cdf(close[2] + close[1] / 2)
                event = f"{season}-{h}-{a}"
                yield Game(
                    Key(Scope("soccer", league, year), event, "winner-30m"),
                    tip,
                    h,
                    a,
                    False,
                    margin,
                    line,
                    close,
                    True,
                )


def load():
    records = {k: [] for k in RULES}
    for source in (basketball, football, soccer):
        for row in source():
            records[row.key.scope.competition].append(row)
    for rows in records.values():
        rows.sort(key=lambda r: (r.tip, r.key))
        check(len(rows) == len({r.key for r in rows}) and rows, "empty or duplicate event")
        check(all(r.home != r.away for r in rows), "identical sides")
        check(
            all(
                x.key.scope.season <= y.key.scope.season
                for x, y in zip(rows, rows[1:], strict=False)
            ),
            "overlapping seasons",
        )
    check(
        len(records[NBA]) == 6150
        and len(records[NFL]) == 3663
        and sum(len(records[k]) for k in SOCCER) == 12459,
        "archive coverage",
    )
    return records


if __name__ == "__main__":
    for k, d in load().items():
        print(k, len(d), d[0].tip, d[-1].tip)
