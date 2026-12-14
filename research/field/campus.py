"""W330. Freeze a second competition from separate schedule and play files."""

import os
import time
from urllib.request import urlopen

from research.arena.data import checksum, require
from research.combinations.source import write

from .data import HERE, ROOT

DESIGN = "102ae50750a66c394bed83ea4e0c4ea621d69fdd0cdcb705c1646196f68ce823"
SOURCE = "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/espn_cfb_"
YEARS = range(2017, 2027)
DIR = ROOT / "college"


def run():
    require(checksum(HERE / "college.md") == DESIGN, "transfer plan changed")
    DIR.mkdir(exist_ok=True, parents=True)
    pins = {}
    for year in YEARS:
        for label, prefix in (("calendar_", "schedules/cfb_schedule_"), ("", "pbp/play_by_play_")):
            name = label + str(year) + ".parquet"
            path = DIR / name
            if not path.exists():
                require(os.environ.get("STATSEYE_OFFLINE") != "1", "missing " + name)
                for attempt in range(4):
                    try:
                        with urlopen(SOURCE + prefix + str(year) + ".parquet", timeout=60) as f:
                            raw = f.read(150 << 20)
                        require(raw[:4] == raw[-4:] == b"PAR1", "not parquet")
                        break
                    except (OSError, ValueError):
                        if attempt == 3:
                            raise
                        time.sleep(2**attempt)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(raw)
                tmp.replace(path)
                time.sleep(0.35)
            pins[name] = checksum(path)
            print(name, path.stat().st_size, flush=True)
    write(ROOT / "campus.json", dict(design=DESIGN, files=pins))


if __name__ == "__main__":
    run()
