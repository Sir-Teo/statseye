"""Invented files to try the page with. Every side, name and score is made up here.

    csv_of("league")          # the text of the file, as it can be downloaded

Any random draws use fixed seeds, so the files stay the same. The page opens them as
it opens any other file, and what it says of them is what the commands say of the same file.
"""

import csv
import io
import random
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from importlib.resources import files
from math import exp
from pathlib import Path

TOWNS = ("Aldermoor", "Brackwell", "Cindervale", "Dunmarrow", "Eastquay", "Fennick",
         "Gullhaven", "Hollowmere")  # fmt: skip
CLUBS = ("Amberley Vale", "Birchmoor", "Coldwater", "Dray Bridge", "Elmsworth", "Foxholt",
         "Greywick", "Harbourne End", "Inkpen Road", "Juniper Hill")  # fmt: skip
RIDERS = ("Ada Finch", "Bram Holt", "Cleo Marsh", "Dov Lark", "Esme Thorn", "Finn Rook",
          "Greta Vale", "Hugo Pike", "Iris Wren", "Jonah Sedge", "Kit Alder", "Lena Moss",
          "Milo Crane", "Nell Briar")  # fmt: skip
CREWS = ("Copper", "Slate", "Fern", "Dusk", "Chalk", "Moor", "Tide")
PLAYERS = ("Ari Brindlewick", "Bea Cindermere", "Caz Fallowden", "Dara Elmwick",
           "Eli Mosswater", "Flo Quillmere", "Gus Westfern", "Hazel Dellbrook")  # fmt: skip
ARCHERS = ("Asha Wells", "Ben Rill", "Chloe Lake", "Dani Birch",
           "Ed Vale", "Faye Brook", "Gabriel Fox", "Hana Heath")  # fmt: skip
SWIMMERS = ("Ana Flint", "Bella May", "Cora North", "Dina Grove",
            "Eve Peak", "Fran Holt", "Gina Fern", "Holly Wren")  # fmt: skip
CLIMBERS = ("Ava Vale", "Bea Linden", "Cleo Moss", "Dara Ash", "Emma Rill", "Fern Stone")
GOLFERS = ("Alix Reed", "Blair Dean", "Cara Hill", "Dev Marsh",
           "Eden Gale", "Flo Hart", "Gus Lane", "Hope Penn")  # fmt: skip
RUNNERS = ("Alba Rye", "Bo Lake", "Cora Pike", "Dax Bell", "Evie Ash", "Finn Gale",
           "Gia Beck", "Hugo Reed", "Izzy Ford", "Jules Pine", "Kai Dune")  # fmt: skip


def league() -> Iterator[dict]:
    """Three seasons of eight sides with high scores, where nothing ends level."""
    rng, first = random.Random(11), date(2023, 10, 3)
    good = {name: rng.gauss(0, 9) for name in TOWNS}
    pairs = [(a, b) for a in TOWNS for b in TOWNS if a != b]
    for year in range(3):
        good = {name: 0.8 * x + rng.gauss(0, 3) for name, x in good.items()}
        day = first + timedelta(days=364 * year)
        for _ in range(3):
            rng.shuffle(pairs)
            for i in range(0, len(pairs), 2):
                for home, away in pairs[i : i + 2]:
                    pace, gap = rng.gauss(158, 11), good[home] - good[away] + 2.5
                    gap = round(gap + rng.gauss(0, 10.5)) or rng.choice((-1, 1))
                    ours = round((pace + gap) / 2)
                    yield dict(date=str(day),
                               season=f"{first.year + year}-{first.year + year - 1999}",
                               home=home, away=away, home_score=ours,
                               away_score=ours - gap)  # fmt: skip
                day += timedelta(days=2)


def _count(rng: random.Random, mean: float) -> int:
    """How many goals, where so many are to be expected."""
    n, left = 0, rng.random()
    while left > exp(-mean):
        n, left = n + 1, left * rng.random()
    return n


def season() -> Iterator[dict]:
    """Two seasons of ten clubs with few goals and many draws, and half of a third."""
    rng = random.Random(23)
    good = {name: rng.gauss(0, 0.32) for name in CLUBS}
    for year in range(3):
        good = {name: 0.85 * x + rng.gauss(0, 0.12) for name, x in good.items()}
        for i, (home, away) in enumerate(_rounds(rng)):
            day, over = date(2023 + year, 8, 19) + timedelta(days=7 * (i // 5)), year < 2 or i < 50
            gap = good[home] - good[away]
            goals = _count(rng, 1.5 * exp(gap)), _count(rng, 1.15 * exp(-gap))
            yield dict(date=str(day), season=f"{2023 + year}-{24 + year}", home=home, away=away,
                       home_score=goals[0] if over else "",
                       away_score=goals[1] if over else "")  # fmt: skip


def _rounds(rng: random.Random, names: tuple[str, ...] = CLUBS) -> Iterator[tuple[str, str]]:
    """Each pair in both orders, in rounds in which everybody plays once."""
    sides = list(names)
    rng.shuffle(sides)
    fixed, others, n = sides[0], sides[1:], len(sides)
    for back in range(2):
        for r in range(n - 1):
            row = [fixed, *others[r:], *others[:r]]
            for i in range(n // 2):
                pair = row[i], row[n - 1 - i]
                yield pair if (r + i + back) % 2 else pair[::-1]


def singles() -> Iterator[dict]:
    """Eight singles players meet four times each. Only the winner is recorded."""
    rng, first = random.Random(47), date(2025, 2, 1)
    good = {name: rng.gauss(0, 1) for name in PLAYERS}
    matches = (pair for _ in range(2) for pair in _rounds(rng, PLAYERS))
    for i, (home, away) in enumerate(matches):
        day = first + timedelta(weeks=i // (len(PLAYERS) // 2))
        won = int(rng.random() < 1 / (1 + exp(good[away] - good[home])))
        yield dict(date=str(day), home=home, away=away, home_score=won, away_score=1 - won,
                   neutral="1", decided="1")  # fmt: skip


def futsal() -> Iterator[dict]:
    """A fifth club joins for a ten-game Saturday. Keep only wins, draws and losses."""
    rng, first = random.Random(14), datetime(2025, 1, 11, 12)
    clubs = {name[0]: name for name in ("Ashwick", "Briar", "Cinder", "Dunrow", "Eastfen")}
    goals = dict(A=2.8, B=2.4, C=2.0, D=1.5, E=2.2)
    regular = ["AB CD", "AC DB", "DA BC"]
    five = ["AB CD", "EA BC", "DE AC", "BD CE", "DA EB"]

    def return_games(days):
        return [" ".join(pair[::-1] for pair in day.split()) for day in days]

    # All ten pairs play on one afternoon, then meet again over five weeks.
    schedule = (regular + return_games(regular)) * 2 + [" ".join(five)] + return_games(five)
    for week, day in enumerate(schedule):
        for slot, (a, b) in enumerate(day.split()):
            when = first + timedelta(weeks=week, minutes=25 * slot)
            x, y = _count(rng, goals[a]), _count(rng, goals[b])
            yield dict(
                date=when.isoformat(timespec="minutes"),
                home=clubs[a],
                away=clubs[b],
                home_score=int(x > y),
                away_score=int(y > x),
                neutral="1",
            )


def climbing() -> Iterator[dict]:
    """Six climbers in weekly head-to-head races, including falls and a final round to come."""
    rng, first = random.Random(38), date(2025, 1, 11)
    pace = {name: rng.uniform(7.0, 8.2) for name in CLIMBERS}
    matches = (pair for _ in range(2) for pair in _rounds(rng, CLIMBERS))
    for i, (home, away) in enumerate(matches):
        a = b = ""
        if i < 57:
            a, b = (f"{rng.gauss(pace[n], 0.46):.3f}" for n in (home, away))
            if rng.random() < 0.12:
                if rng.randrange(2):
                    a = "DNF"
                else:
                    b = "DNF"
        yield dict(
            date=str(first + timedelta(weeks=i // 3)),
            home=home,
            away=away,
            home_elapsed=a,
            away_elapsed=b,
            neutral="1",
        )


def races() -> Iterator[dict]:
    """Sixty races of fourteen in seven crews, on ovals and roads, and two to come."""
    rng, first = random.Random(37), date(2024, 3, 2)
    crew = {name: CREWS[i // 2] for i, name in enumerate(RIDERS)}
    fast = {name: rng.gauss(0, 0.9) for name in (*RIDERS, *CREWS)}
    kind = {(name, on): rng.gauss(0, 0.35) for name in RIDERS for on in ("oval", "road")}
    for i in range(62):
        on = ("oval", "road", "road")[i % 3]
        run = {n: fast[n] + 0.6 * fast[crew[n]] + kind[n, on] + rng.gauss(0, 1.3) for n in RIDERS}
        done = [n for n in sorted(run, key=run.get, reverse=True) if rng.random() < 0.9]
        for n in RIDERS:
            place = "" if i >= 60 else done.index(n) + 1 if n in done else "DNF"
            yield dict(date=str(first + timedelta(days=9 * i)), race=f"Race {i + 1}", name=n,
                       place=place, crew=crew[n], on=on)  # fmt: skip


def archery() -> Iterator[dict]:
    """A weekly 72-arrow ranking round. Tied totals share a place."""
    rng, first = random.Random(23), date(2025, 3, 1)
    skill = {name: rng.gauss(8.6, 0.16) for name in ARCHERS}
    for i in range(31):
        for name, mean in skill.items():
            total = sum(min(10, max(0, round(rng.gauss(mean, 1.1)))) for _ in range(72))
            yield dict(
                date=str(first + timedelta(weeks=i)),
                race=f"Round {i + 1}",
                name=name,
                high_score=total if i < 30 else "",
            )


def swimming() -> Iterator[dict]:
    """The same swimmers can enter two finals at a meet. Each stroke has its own history."""
    rng, first = random.Random(32), date(2025, 1, 4)
    strokes = {"100 m backstroke": 66, "100 m freestyle": 59}
    pace = {
        stroke: {name: rng.gauss(mean, 1.1) for name in SWIMMERS}
        for stroke, mean in strokes.items()
    }
    for i in range(25):
        for stroke, entrants in pace.items():
            if stroke == "100 m backstroke" and i < 4:
                continue
            for name, mean in entrants.items():
                minutes, hundredths = divmod(round(100 * rng.gauss(mean, 0.9)), 6000)
                yield dict(
                    date=str(first + timedelta(weeks=i)),
                    race=f"Meet {i + 1}",
                    competition=stroke,
                    name=name,
                    elapsed=f"{minutes}:{hundredths / 100:05.2f}" if i < 24 else "",
                )


def golf() -> Iterator[dict]:
    """The club plays nine holes each Saturday. Equal stroke totals share a place."""
    first = date(2025, 4, 5)
    players = {name[0]: name for name in GOLFERS}
    cards = (
        ("ABCD", (40, 44, 43, 47)),
        ("ABCD", (43, 41, 46, 42)),
        ("ABCD", (39, 40, 42, 46)),
        ("ABCD", (42, 43, 41, 45)),
        ("ABCD", (40, 42, 42, 47)),
        ("ABCD", (43, 41, 45, 44)),
        ("ABCD", (38, 43, 40, 46)),
        ("ABCD", (42, 44, 43, 41)),
        ("ABCD", (41, 40, 44, 46)),
        ("ABCD", (39, 41, 42, 44)),
        # Four newcomers start on equal terms. Only Eden shares first both weeks.
        ("EFGH", (40, 40, 43, 45)),
        ("EFGH", (41, 43, 41, 46)),
        ("ABEF", (39, 42, 41, 43)),
        ("CDGH", (44, 48, 42, 46)),
        ("ACEG", (41, 42, 39, 43)),
        ("BDFH", (40, 43, 44, 45)),
        ("BCFG", (41, 43, 40, 45)),
        ("ADEH", (38, 44, 40, 43)),
        ("ABEG", ("", "", "", "")),
    )
    for i, (group, strokes) in enumerate(cards):
        for initial, score in zip(group, strokes, strict=True):
            yield dict(
                date=str(first + timedelta(weeks=i)),
                race=f"Round {i + 1}",
                name=players[initial],
                low_score=score,
            )


def running() -> Iterator[dict]:
    """A Saturday 5 km series. New runners join the regulars after ten weeks."""
    first = date(2025, 8, 2)
    runners = {name[0]: name for name in RUNNERS}
    meets = (
        ("ABCDEF", "20:21 19:58 21:04 22:15 21:25 23:41"),
        ("ABCDEF", "19:54 20:04 20:44 22:02 21:37 22:58"),
        ("ABCDEF", "20:48 20:35 21:19 22:33 21:54 23:45"),
        ("ABCDEF", "20:16 20:24 20:09 21:46 21:08 22:49"),
        ("ABCDEF", "19:49 19:55 20:31 21:53 20:55 23:02"),
        ("ABCDEF", "20:06 19:51 20:49 22:10 21:13 22:42"),
        ("ABCDEF", "20:09 20:38 20:27 21:18 21:46 23:13"),
        ("ABCDEF", "19:56 19:53 20:19 21:51 20:32 22:03"),
        ("ABCDEF", "20:39 20:21 20:57 22:00 20:55 23:18"),
        ("ABCDEF", "19:47 19:56 20:21 21:18 20:49 22:24"),
        ("ABCDEFG", "20:32 20:21 21:14 22:03 21:08 22:52 20:33"),
        ("ABCEFG", "20:19 20:12 20:45 21:10 22:07 20:04"),
        # Hugo shares first with Alba on his first visit.
        ("ABCDEGH", "19:48 20:04 20:26 21:09 20:55 20:13 19:48"),
        ("ABDEFGH", "20:18 20:24 21:52 20:49 22:24 20:35 20:07"),
        ("ABCDEFHI", "20:04 20:17 20:35 21:06 20:56 22:40 20:09 19:51"),
        ("ABCDEHI", "19:56 20:28 20:52 21:25 21:01 20:17 20:06"),
        ("ABCDFIJ", "20:13 20:02 20:20 21:44 22:26 20:24 DNF"),
        ("ABCDEIJ", "20:23 20:06 20:49 21:42 21:22 19:59 21:14"),
        ("ABCEGIJK", ""),
    )
    for week, (group, times) in enumerate(meets, 1):
        results = times.split() if times else [""] * len(group)
        for initial, elapsed in zip(group, results, strict=True):
            yield dict(
                date=str(first + timedelta(weeks=week - 1)),
                race=f"5 km · Week {week}",
                name=runners[initial],
                elapsed=elapsed,
            )


SAMPLES = {
    "league": ("A league", "Pick any two of eight teams after three seasons.", league),
    "season": ("Half a season", "Ten clubs chase the title with 40 games left.", season),
    "races": ("Races", "Fourteen riders, 60 races complete and two to go.", races),
    "singles": ("Singles", "Eight tennis players, with only the winners recorded.", singles),
    "archery": ("Archery", "Rank eight archers by total score over 72 arrows.", archery),
    "swimming": ("Swimming", "Compare eight swimmers in backstroke and freestyle.", swimming),
    "climbing": ("Speed climbing", "Six climbers race in pairs. A fall means a loss.", climbing),
    "golf": ("Golf", "Four play nine holes. A tie for lowest score stands.", golf),
    "running": ("Cross-country", "New runners join a weekly 5 km race.", running),
    "futsal": ("Futsal", "Five clubs, ten games. Wins, draws and losses only.", futsal),
}  # fmt: skip
"""Each with its name and what it holds."""


def written(rows) -> str:
    """Rows as the text of a file."""
    rows, out = list(rows), io.StringIO()
    file = csv.DictWriter(out, list(rows[0]), lineterminator="\r\n")
    file.writeheader()
    file.writerows(rows)
    return out.getvalue()


def csv_of(name: str) -> str:
    return written(SAMPLES[name][2]())


__all__ = [
    "SAMPLES", "archery", "climbing", "csv_of", "golf", "league", "races", "running", "season", "singles",
    "swimming", "written",
]  # fmt: skip


def practice() -> dict[str, str]:
    """Read the same two fictional CSVs in an installed wheel or a source checkout."""
    base = files(__package__) / "practice"
    if not base.is_dir():
        # Editable installs use the original examples beside src/.
        base = Path(__file__).resolve().parents[3] / "examples"
    return {
        "fixtures": (base / "adaptive.csv").read_text("utf-8"),
        "results": (base / "adaptive-results.csv").read_text("utf-8"),
    }
