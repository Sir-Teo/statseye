"""Restore only the previously pinned soccer vintages to the local cache."""

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

HERE = Path(__file__).parent
ROOT = Path(".data/universal")


def sources():
    for line in (HERE.parent / "soccer.sha256").read_text().splitlines():
        sha, name = line.split()
        path = ROOT / name
        league, season = path.stem.split("-")
        yield sha, path, league, season


def fetch():
    for sha, path, league, season in sources():
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            url = f"https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"
            with TemporaryDirectory(dir=path.parent) as dest:
                item = Path(dest) / path.name
                with urlopen(url, timeout=30) as response:
                    item.write_bytes(response.read(4 << 20))
                if hashlib.sha256(item.read_bytes()).hexdigest() != sha:
                    raise ValueError(f"changed source {path}")
                path.hardlink_to(item)
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            raise ValueError(f"invalid cache {path}")
        print(path, flush=True)


if __name__ == "__main__":
    fetch()
