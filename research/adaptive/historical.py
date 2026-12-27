"""Compare the two scores-only methods on pinned openfootball files.

    python -m research.adaptive.historical --fetch
    python -m research.adaptive.historical --validation --fetch

Omit --fetch when running again with the same local scores.
"""

import argparse
import hashlib
from collections import Counter, defaultdict
from itertools import groupby
from urllib.request import urlopen

from research.owned import data

from .simulation import compare, report, summary

DEVELOPMENT = {"en.1": range(2018, 2024, 2), "de.1": range(2018, 2024, 2)}
VALIDATION = {
    "en.1": range(2010, 2018, 2),
    "de.1": range(2010, 2018, 2),
    "fr.1": range(2014, 2024, 2),
    "nl.1": range(2018, 2024, 2),
}


def season(code, year, fetch):
    hashes = {
        name: digest
        for digest, name in (line.split() for line in data.SOURCES.read_text().splitlines())
    }
    for name, url in data._open(code)(year).items():
        path = data.root() / name
        if not path.exists() and fetch:
            with urlopen(url, timeout=30) as response:
                content = response.read()
            if hashlib.sha256(content).hexdigest() != hashes[name]:
                raise ValueError(f"Source changed for {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        if hashlib.sha256(path.read_bytes()).hexdigest() != hashes[name]:
            raise ValueError(f"Wrong source file {name}")
    return data._football(code)(year)


def returning(first, second):
    """Use prior dates in season two to identify returning sides' first five games."""
    seen = {row[t] for row in first for t in ("home", "away")}
    played, labels = Counter(), set()
    for date, games in groupby(sorted(second, key=lambda r: r["date"]), key=lambda r: r["date"]):
        teams = [row[t] for row in games for t in ("home", "away")]
        labels.update((date, t) for t in teams if t in seen and played[t] < 5)
        played.update(teams)
    return labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--validation", action="store_true")
    parser.add_argument("--ordinary", action="store_true", help="Ablation without promotion")
    args = parser.parse_args()
    print("Scheduled leagues" if args.ordinary else "Promotion leagues")
    groups = defaultdict(list)
    for code, years in (VALIDATION if args.validation else DEVELOPMENT).items():
        for year in years:
            first, second = (season(code, y, args.fetch) for y in (year, year + 1))
            result = compare(
                first + second,
                returning(first, second),
                historical=True,
                promotion=not args.ordinary,
            )
            print(code, year, len(result["all"]), summary([result["all"]], 0), flush=True)
            for name, pairs in result.items():
                groups[name].append(pairs)
    report(groups)


if __name__ == "__main__":
    main()
