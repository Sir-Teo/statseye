"""Fetch only archived NBA rotation and player status tables. Never replace a cache."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from research.arena.data import checksum, require

HERE = Path(__file__).parent
ROOT = Path(".data/stints")
YEARS = tuple(range(2022, 2028))
TABLES = ("game_rotations", "player_game_status")
BASE = "https://basketball-data.billmill.org/nba/stats"


def save(name, value):
    (ROOT / (name + ".json")).write_text(
        json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def file(table, year):
    return ROOT / f"{table}-{year}.parquet"


def fetch(download=False):
    ROOT.mkdir(parents=True, exist_ok=True)
    manifest = HERE / "sources.json"
    ref = json.loads(manifest.read_text()) if manifest.exists() else {}
    files = {}
    for year in YEARS:
        for table in TABLES:
            target = file(table, year)
            url = f"{BASE}/{table}/season={year}/data.parquet"
            if not target.exists() and download:
                with TemporaryDirectory(dir=ROOT) as folder:
                    tmp = Path(folder) / target.name
                    with urlopen(url, timeout=30) as src, tmp.open("wb") as f:
                        while chunk := src.read(1 << 20):
                            f.write(chunk)
                            require(f.tell() <= 64 << 20, "size")
                    if ref:
                        require(checksum(tmp) == ref[target.name]["sha"], "archive changed")
                    target.hardlink_to(tmp)
            files[target.name] = dict(url=url, sha=checksum(target), size=target.stat().st_size)
    require(files == ref or (not ref and download), "rotation source drift")
    save("sources", files)
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    print(len(fetch(parser.parse_args().download)))
