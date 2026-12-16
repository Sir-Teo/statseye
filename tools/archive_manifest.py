"""Pin the finished archives the engine's checks read, so a change to one is seen.

    python -m tools.archive_manifest            # look at them against what was pinned
    python -m tools.archive_manifest --write    # pin them as they are now

Reads the files and writes only the manifest. Archives a collector still
adds to are left out.
"""

import sys
from pathlib import Path

from statseye.engine.manifest import Manifest, load, save

PATH = Path("manifests/archives.json")
NBA = ("schedule", "team_game_logs", "player_game_logs", "injury_report")
ARCHIVES = {
    "nba": dict(
        paths=[f".data/nba/{name}-{year}.parquet" for name in NBA for year in range(2022, 2027)],
        source="NBA schedules, box scores and injury reports, put together after the seasons",
        covers="The seasons ending in 2022 to 2026. The one under way is not pinned",
    ),
    "nba-plays": dict(
        paths=[".data/realtime/plays/*"],
        source="ESPN game summaries with their play lists, as saved",
        covers="Games of 2025-26 and of 2026-27 to December",
    ),
    "nfl-plays": dict(
        paths=[".data/field/2016.parquet", ".data/field/2025.parquet"],
        source="nflverse play-by-play",
        covers="The 2016 and 2025 seasons",
    ),
    "soccer-events": dict(
        paths=[".archives/soccer-match-event-dataset/*.json"],
        source="The public soccer match event data set of Pappalardo and others",
        covers="Five leagues of 2017-18, Euro 2016 and the World Cup of 2018",
    ),
    "tennis-points": dict(
        paths=[".archives/tennis_pointbypoint/*.csv"],
        source="Jeff Sackmann's tennis_pointbypoint",
        covers="Professional matches written point by point",
    ),
}  # fmt: skip


def main(argv) -> int:
    if "--write" in argv:
        made = [
            Manifest.of(name, ".", held["paths"], source=held["source"], covers=held["covers"])
            for name, held in ARCHIVES.items()
        ]
        PATH.parent.mkdir(exist_ok=True)
        save(made, PATH)
        for m in made:
            print(f"{m.name}: {sum(p.files for p in m.pins)} files · {m.id[:12]}")
        return 0
    bad = 0
    for name, held in load(PATH).items():
        wrong = held.verify(".")
        bad += bool(wrong)
        print(f"{name}: {'as pinned' if not wrong else '; '.join(wrong[:5])}")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
