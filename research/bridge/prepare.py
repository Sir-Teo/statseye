"""Preselect markets for the one-slate paper trial."""

import json

from research.arena.data import checksum, require
from research.frontier.archive import Fetch

from .meta import HERE, ROOT, save
from .slate import arrange, calendar, markets


def prepare():
    fetch = Fetch()
    fetch.folder = ROOT / "setup"
    fetch.folder.mkdir(exist_ok=True)
    games = calendar(False)
    for event, g in games.items():
        spec = markets(g, fetch, False)
        keys = arrange(spec)
        require(all(spec[k]["opened"] < g["tip"] - 85 * 60 for k in keys), "not yet open")
        g["contracts"] = [
            dict(key=k, level=spec[k]["level"], reverse=spec[k]["reverse"]) for k in keys
        ]
        print(event, len(keys), flush=True)
    pin = json.loads((HERE / "extra.json").read_text())
    require(checksum(HERE / "frozen.json") == pin["model"], "model drift")
    save(
        "slate",
        dict(
            games=games, source=fetch.hashes, model=pin["model"], pilot=checksum(HERE / "pilot.md")
        ),
    )


if __name__ == "__main__":
    prepare()
