"""Offline NBA regular-season archive adapter and a streaming form example."""

from __future__ import annotations

import hashlib
import tempfile
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from importlib.resources import files
from itertools import groupby
from pathlib import Path
from urllib.request import urlopen

from .core import Fact, Scope, canonical, digest, instant, stamp
from .ledger import Ledger, Receipt
from .replay import Deadline

SOURCE = "nba-archive-v1"
TABLES = ("schedule", "team_game_logs", "player_game_logs", "injury_report", "betting_lines")
STANDARD_GAMES = 30 * 82 // 2
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
STATS = "min pts reb ast fg3m fgm fga fg3a ftm fta oreb dreb tov stl blk pf plus_minus".split()
_STATUS = {"Out", "Doubtful", "Questionable", "Probable", "Available"}


def scope(year: int) -> Scope:
    return Scope("basketball", "nba", str(year))


def _sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def archive_files(
    folder: Path, year: int, download: bool = False, *, manifest: Path | None = None
) -> dict:
    """Fetch only known, hash-pinned completed seasons. Never overwrite a user's cache."""
    if manifest is not None and download:
        raise ValueError("partial imports require local files")
    expected = manifest if manifest is not None else files("statseye").joinpath("nba.sha256")
    pins = {}
    for line in expected.read_text().splitlines():
        sha, name = line.split()
        if name in pins:
            raise ValueError(f"duplicate manifest entry for {name}")
        pins[name] = sha
    # Files the source has published again since, each looked over by hand. The first stay good.
    held = {name: {sha} for name, sha in pins.items()}
    again = files("statseye").joinpath("nba-reissued.sha256")
    if manifest is None and again.is_file():
        for line in again.read_text().splitlines():
            sha, name = line.split()
            held[name].add(sha)
    metadata = {}
    for table in TABLES:
        name = f"{table}-{year}.parquet"
        if name not in pins:
            raise ValueError(f"no pinned NBA file {name}")
        path = folder / name
        source = "espn" if table == "betting_lines" else "stats"
        url = (
            f"https://basketball-data.billmill.org/nba/{source}/{table}/season={year}/data.parquet"
        )
        if download and not path.exists():
            folder.mkdir(exist_ok=True, parents=True)
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                candidate = Path(tmp) / name
                with urlopen(url, timeout=45) as stream, candidate.open("wb") as out:
                    while chunk := stream.read(1 << 20):
                        out.write(chunk)
                        if out.tell() > 128 << 20:
                            raise ValueError("NBA file exceeds 128 MiB")
                if _sha(candidate) not in held[name]:
                    raise ValueError(f"upstream checksum changed for {name}")
                try:
                    path.hardlink_to(candidate)
                except FileExistsError:
                    pass
        if not path.is_file():
            raise ValueError(f"missing {path}, provide archive files or use --download")
        if (sha := _sha(path)) not in held[name]:
            raise ValueError(f"checksum failed for {name}")
        metadata[table] = {"name": name, "sha256": sha, "url": url}
    return metadata


def _records(db, folder, table, year):
    """Sorted reader. Epoch conversion avoids an implicit machine-local timezone."""
    cursor = db.cursor()
    try:
        cursor.read_parquet(str(folder / f"{table}-{year}.parquet")).create_view("data")
        select = "*"
        order = "game_id"
        if table == "schedule":
            select = (
                "game_id,season,home_team_id,away_team_id,neutral_site,epoch_us(start_time) tip"
            )
        elif table == "injury_report":
            select = "* exclude(report_time,game_date),epoch_us(report_time) published"
            order += ",published,team_id,player_id"
        elif table == "betting_lines":
            order += ",provider_id"
        else:
            order += ",team_id"
            if table == "player_game_logs":
                order += ",player_id"
        cursor.execute(f"SELECT {select} FROM data WHERE game_id LIKE '002%' ORDER BY {order}")
        names = [col[0] for col in cursor.description]
        while batch := cursor.fetchmany(256):
            for row in batch:
                item = dict(zip(names, row, strict=True))
                if item["season"] != year:
                    raise ValueError("unexpected season")
                yield item
    finally:
        cursor.close()


def _groups(rows):
    for key, group in groupby(rows, lambda r: r["game_id"]):
        yield key, list(group)


def _box(teams, players, participants):
    by_team = {}
    for row in teams:
        t = row["team_id"]
        if t in by_team or {t, row["opp_team_id"]} != set(participants):
            raise ValueError("unexpected team pairing")
        by_team[t] = {k: row[k] for k in STATS}
    if set(by_team) != set(participants):
        raise ValueError("incomplete team box")
    by_player = {}
    for row in players:
        p, t = row["player_id"], row["team_id"]
        if not p or p in by_player or {t, row["opp_team_id"]} != set(participants):
            raise ValueError("unexpected player or team")
        by_player[p] = {"team_id": t, **{k: row[k] for k in STATS}}
    for line in [*by_team.values(), *by_player.values()]:
        if (
            any(line[k] < 0 for k in STATS if k != "plus_minus")
            or line["fgm"] > line["fga"]
            or line["fg3m"] > line["fg3a"]
            or line["ftm"] > line["fta"]
            or line["pts"] != 2 * line["fgm"] + line["fg3m"] + line["ftm"]
        ):
            raise ValueError("inconsistent scoring line")
    for t, stats in by_team.items():
        lines = [v for v in by_player.values() if v["team_id"] == t]
        if sum(v["pts"] for v in lines) != stats["pts"]:
            raise ValueError("player and team points disagree")
        if abs(sum(v["min"] for v in lines) - 5 * stats["min"]) > 0.05:
            raise ValueError("player and team minutes disagree")
    a, b = map(by_team.__getitem__, participants)
    if (
        a["pts"] == b["pts"]
        or a["pts"] - b["pts"] != a["plus_minus"]
        or b["plus_minus"] != -a["plus_minus"]
    ):
        raise ValueError("invalid final margin")
    return {"teams": by_team, "players": by_player}


def _game(year, g, rows, through=None):
    if len(rows["schedule"]) != 1:
        raise ValueError("missing or duplicate schedule")
    s = rows["schedule"][0]
    ids = [s["home_team_id"], s["away_team_id"]]
    start = EPOCH + timedelta(microseconds=s["tip"])
    final = start + timedelta(hours=12)
    if through is not None and start - timedelta(hours=48) > through:
        return
    base = dict(scope=scope(year), source=SOURCE, event_id=g, effective_at=start)
    # Retrospective schedule status and score text must never enter a pregame row.
    yield Fact(
        **base,
        kind="schedule",
        basis="estimated",
        revision=1,
        ready_at=start - timedelta(hours=48),
        value={
            "starts_at": stamp(start),
            "status": "scheduled",
            "participants": ids,
            "neutral": s["neutral_site"],
        },
    )
    for ts, group in groupby(rows["injury_report"], lambda r: r["published"]):
        published = EPOCH + timedelta(microseconds=ts)
        if through is not None and published > through:
            continue
        if published >= start:
            raise ValueError("report is not pregame")
        entries = {}
        for r in group:
            p = r["player_id"]
            if not p or p in entries or r["team_id"] not in ids or r["status"] not in _STATUS:
                raise ValueError("invalid injury report")
            entries[p] = {k: r[k] for k in ("team_id", "status", "reason", "detail")}
        # The observation replaces the entire previous game report, not just the names present.
        yield Fact(
            **base,
            kind="availability",
            basis="reported",
            revision=ts,
            published_at=published,
            value={"players": entries},
        )
    if through is not None and final > through:
        return
    yield Fact(
        **base,
        kind="result",
        basis="estimated",
        revision=1,
        ready_at=final,
        value=_box(rows["team_game_logs"], rows["player_game_logs"], ids),
    )
    for row in rows["betting_lines"]:
        if [row["home_team_id"], row["away_team_id"]] != ids:
            raise ValueError("price sides disagree with schedule")
        # Neither label establishes a precise historical quote time.
        yield Fact(
            **base,
            kind="price_archive",
            basis="estimated",
            revision=1,
            subject=row["provider_id"],
            ready_at=final,
            value={k: v for k, v in row.items() if k.startswith(("open_", "close_"))},
        )


def season_size(value):
    if type(value) is not int or value < 1:
        raise ValueError("expected a positive season game count")
    return value


def _season(db, folder, year, through=None, *, expected_games=STANDARD_GAMES):
    season_size(expected_games)
    groups = {t: iter(_groups(_records(db, folder, t, year))) for t in TABLES}
    pending = {t: next(reader, None) for t, reader in groups.items()}
    count = 0
    while any(pending.values()):
        game = min(row[0] for row in pending.values() if row)
        data = {t: [] for t in TABLES}
        for t, r in pending.items():
            if r and r[0] == game:
                data[t] = r[1]
                pending[t] = next(groups[t], None)
        try:
            yield from _game(year, game, data, through)
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"NBA {year} {game}: {exc}") from exc
        count += 1
    if count != expected_games:
        raise ValueError(f"expected {expected_games} regular-season games, found {count}")


def import_season(
    ledger: Ledger,
    folder: Path,
    year: int,
    *,
    download: bool = False,
    expected_games: int = STANDARD_GAMES,
    partial_through: datetime | None = None,
    manifest: Path | None = None,
) -> Receipt:
    season_size(expected_games)
    if (partial_through is None) != (manifest is None):
        raise ValueError("partial imports require both --partial-through and --manifest")
    if partial_through is not None:
        partial_through = instant(partial_through)
        if not 1 < year <= 9999 or not datetime(
            year - 1, 7, 1, tzinfo=UTC
        ) < partial_through <= datetime(year, 7, 1, tzinfo=UTC):
            raise ValueError("cutoff outside NBA season")
    try:
        import duckdb
    except ImportError as exc:
        raise ValueError("install statseye[nba] to read Parquet") from exc
    meta = archive_files(folder, year, download, manifest=manifest)
    with closing(duckdb.connect(config={"threads": 1, "memory_limit": "256MB"})) as db:
        return ledger.append(
            _season(db, folder, year, partial_through, expected_games=expected_games),
            provenance={
                "adapter": SOURCE,
                "season": year,
                "inputs": meta,
                "expected_games": expected_games,
                "partial_through": stamp(partial_through) if partial_through else None,
                "release_hours": {"schedule": -48, "result": 12, "price_archive": 12},
            },
        )


def form_rows(stream: Iterator[Fact | Deadline], window: int = 10) -> Iterator[dict]:
    """Example online reducer. Apply corrections by replacing the event before computing form."""
    if window < 1:
        raise ValueError("window must be positive")
    history = defaultdict(dict)
    membership = {}
    for item in stream:
        if isinstance(item, Fact):
            if item.kind == "result" and item.source == SOURCE:
                for team in membership.pop(item.event_id, ()):
                    history[team].pop(item.event_id)
                if not item.withdrawn:
                    teams = item.data["teams"]
                    membership[item.event_id] = tuple(teams)
                    for team, line in teams.items():
                        history[team][item.event_id] = (
                            item.effective_at,
                            line["plus_minus"],
                            item.revision,
                        )
            continue
        snap = item.snapshot
        current = {f.kind: f for f in snap.facts if f.source == SOURCE}
        schedule = current["schedule"].data
        report = current.get("availability")
        players = report.data["players"] if report else {}
        form = {}
        for team in schedule["participants"]:
            recent = sorted(history[team].items(), key=lambda x: (x[1][0], x[0]))[-window:]
            listed = {p: v["status"] for p, v in players.items() if v["team_id"] == team}
            form[team] = {
                "last_games": [g for g, _ in recent],
                "result_revisions": [v[2] for _, v in recent],
                "mean_margin": sum(x[1] for _, x in recent) / len(recent) if recent else None,
                "listed": listed,
                "coverage": "listed" if listed else "unknown",
            }
        state = snap.to_dict()
        yield {
            **state,
            "feature_id": digest(canonical(["nba-form-v1", state["snapshot_id"], window, form])),
            "lead_seconds": int(item.lead.total_seconds()),
            "window": window,
            "form": form,
        }
