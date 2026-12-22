"""W636: the same on sports and leagues never used, and only where the past gives more than a hint of help.

    python -m research.climb.further counts    # games and sides, and nothing of who won
    python -m research.climb.further freeze
    python -m research.climb.further score     # once
    python -m research.climb.further verify
    python -m research.climb.further shipped   # that ``fit(past, about=...)`` gives the same forecasts
"""

import json
import re
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import joined
from .newcomers import ROOT, _game, _tidy
from .relations import resampled, told

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen34.json", HERE / "results38.json"
NEED = 1.0
SIZES = (100, 200, 400, 1000, 2500)
SPORTS = {
    "rugby union, European cups": ("cups",),
    "rugby union, four leagues": ("premiership", "celtic", "top14", "pro-d2"),
    "English one-day cricket cup": ("rlc",),
    "New Zealand cricket, two forms": ("pks", "ssm"),
    "Austrian football cup": ("cup",),
    "Austrian football, two leagues": ("bundesliga", "second"),
    "South American football cups": ("copal", "copas"),
    "South American football, two leagues": ("argentina", "brazil"),
}
FORMS = {
    "English one-day cricket cup": dict(rlc="domesticcricket/rlc_male", ntb="cricket/ntb_male", cch="multiday/cch_male"),
    "New Zealand cricket, two forms": dict(pks="domesticcricket/pks_male", ssm="domesticcricket/ssm_male"),
}
ALIKE = {"Otago Volts": "Otago", "Auckland Aces": "Auckland", "Central Stags": "Central Districts",
         "Wellington Firebirds": "Wellington", "Montpellier Herault": "Montpellier", "Llanelli Scarlets": "Scarlets",
         "Newport Gwent Dragons": "Dragons RFC", "Hartpury University": "Hartpury", "Nottingham Rugby": "Nottingham",
         "( 1 BP) Jersey Reds": "Jersey Reds", "Ealing Trailfinders ( 1 BP)": "Ealing Trailfinders"}
joined.ALIKE.update(ALIKE)
# Football clubs that one file names otherwise than another.
CLUBS = {new: old for old, some in {
    "Argentinos Juniors": "AA Argentinos Juniors", "Boca Juniors": "CA Boca Juniors", "Huracán": "CA Huracán",
    "Central Córdoba SdE": "CA Central Córdoba", "Lanús": "CA Lanús", "Patronato de Paraná": "CA Patronato",
    "Platense": "CA Platense", "River Plate": "CA River Plate", "Rosario Central": "CA Rosario Central",
    "San Lorenzo": "CA San Lorenzo de Almagro", "Talleres de Córdoba": "CA Talleres", "Vélez Sarsfield": "CA Vélez Sarsfield",
    "Godoy Cruz": "CD Godoy Cruz Antonio Tomba", "Independiente Rivadavia": "CS Independiente Rivadavia",
    "Estudiantes": "Estudiantes de La Plata", "Atlético Goianiense": "AC Goianiense", "América Mineiro": "América MG",
    "Bahia BA": "EC Bahia", "Botafogo RJ": "Botafogo FR", "Atlético Mineiro": "CA Mineiro",
    "Athletico Paranaense": "CA Paranaense", "Red Bull Bragantino": "RB Bragantino|CA Bragantino", "Flamengo RJ": "CR Flamengo",
    "Vasco da Gama RJ": "CR Vasco da Gama", "Ceará CE": "Ceará SC", "Chapecoense": "Chapecoense AF", "Remo PA": "Clube do Remo",
    "Corinthians SP": "SC Corinthians Paulista", "Coritiba PR": "Coritiba FBC", "Criciúma SC": "Criciúma EC",
    "Cruzeiro": "Cruzeiro EC", "Cuiabá MT": "Cuiabá EC", "Juventude RS": "EC Juventude", "Vitória BA": "EC Vitória",
    "Fluminense RJ": "Fluminense FC", "Fortaleza CE": "Fortaleza EC", "Goiás GO": "Goiás EC", "Grêmio Porto Alegre": "Grêmio FBPA",
    "Internacional": "SC Internacional", "Mirassol SP": "Mirassol FC", "Sport Recife PE": "SC Recife", "Palmeiras": "SE Palmeiras",
    "Atlético Bucaramanga": "CA Bucaramanga", "LDU Quito": "LDU de Quito", "RB Salzburg": "FC Salzburg",
    "FC Blau Weiß Linz": "Blau-Weiß Linz",
}.items() for new in some.split("|")}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def rugby():
    out, of, member, seen = [], {}, {}, set()
    for path in sorted((ROOT / "rugby").glob("*.json")):
        k, year = re.fullmatch(r"(.*?)-(\d{4}).*", path.stem).groups()
        if k not in ("euro-champions", "euro-challenge", "championship", *SPORTS["rugby union, four leagues"]):
            continue
        body = json.loads(path.read_text())
        if isinstance(body, dict):  # Told by column.
            body = [{c: body[c].get(i) for c in body} for i in body["home"]]
        for r in body:
            h, a = (ALIKE.get(r[x]["team"], r[x]["team"]) for x in ("home", "away"))
            p = [r[x].get("score") for x in ("home", "away")]
            when = r.get("date")
            if "TBC" in (h, a) or not h or not a or None in p or not when:
                continue
            if isinstance(when, int | float):
                when = datetime.fromtimestamp(when / 1000, UTC).isoformat()
            at = datetime.fromisoformat(when[:10]).replace(tzinfo=UTC).timestamp()
            if (at, h, a) in seen or at > datetime(2026, 12, 20, tzinfo=UTC).timestamp() or not sum(map(float, p)):
                continue
            seen.add((at, h, a))
            g = _game(f"{k} {when[:10]} {h} {a}", at, year, h, a, False, float(p[0]) - float(p[1]))
            out.append(g)
            of[g.contest.event] = ["cups" if k.startswith("euro") else k, k]
            if not k.startswith("euro"):
                for t in (h, a):
                    member["team:" + t, year] = k
    return out, of, member


def _club(name):
    name, land = re.fullmatch(r"(.*?)( \([A-Z]{3}\))?", name.strip()).groups()
    return CLUBS.get(name, name) + (land or "")


def text(path):
    """Games of a Football.TXT file: date, sides, and goals before any shoot-out."""
    span = day = None
    for line in path.read_text(encoding="utf8").splitlines():
        if m := re.match(r"# Date\s+\w+ \w+ \d+(?: (\d{4}))? - \w+ (\w+) (\d+) (\d{4})", line):
            end = datetime(int(m[4]), MONTHS.index(m[2]) + 1, int(m[3]), tzinfo=UTC)
            span = int(m[1] or m[4]), end
            continue
        if not span:  # A file that does not say which days it spans is left out.
            continue
        if m := re.match(r"\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) (\w{3}) (\d{1,2})(?: (\d{4}))?\s*$", line):
            # The year is often left out, and rounds are not in order: it is the last that the file spans.
            days = [datetime(y, MONTHS.index(m[1]) + 1, int(m[2]), tzinfo=UTC)
                    for y in ([int(m[3])] if m[3] else range(span[0], span[1].year + 1))
                    if (m[1], m[2]) != ("Feb", "29") or y % 4 == 0]
            day = max([d for d in days if d <= span[1]] or days[:1]).timestamp()
            continue
        if day is None or line.startswith(("#", "=", "▪")):
            continue
        line = re.sub(r"^\s*(\d{1,2}[:.]\d{2})?\s*", "", line)
        goals = r"(?:\d+-\d+ pen\.? )?(\d+)-(\d+)(?: a\.e\.t\.?)?(?: \([^)]*\))?"
        m = re.match(rf"(.+?)\s+v (.+?)\s{{2,}}{goals}\s*(?:\[.*)?$", line) or None
        if m:
            yield day, _club(m[1]), _club(m[2]), int(m[3]) - int(m[4])
        elif m := re.match(rf"(.+?)\s{{2,}}{goals}\s{{2,}}(.+?)\s*(?:\[.*)?$", line):
            yield day, _club(m[1]), _club(m[4]), int(m[2]) - int(m[3])


def austria():
    out, of, member = [], {}, {}
    names = {"1-bundesliga": "bundesliga", "2-liga1": "second", "2-liga2": "second", "cup": "cup"}
    for path in sorted((ROOT / "openfootball/austria").glob("*/*.txt")):
        k = names.get(path.stem) or ("third" if path.stem.startswith("3-") else None)
        if k:
            season = path.parent.name[:4]
            for i, (at, h, a, margin) in enumerate(text(path)):
                g = _game(f"{season} {path.stem} {i}", at, season, h, a, False, margin)
                out.append(g)
                of[g.contest.event] = [k]
                if k != "cup":
                    member["team:" + h, season] = member["team:" + a, season] = k
    return out, of, member


LANDS = dict(argentina="ARG", brazil="BRA", colombia="COL", ecuador="ECU", paraguay="PAR")


def south():
    out, of, member = [], {}, {}
    for path in sorted((ROOT / "openfootball/south-america").glob("*/*.txt")):
        land, k = LANDS.get(path.parent.name), path.stem.split("_")[1]
        for i, (at, h, a, margin) in enumerate(text(path)):
            season = str(datetime.fromtimestamp(at, UTC).year)
            if land:
                h, a = f"{h} ({land})", f"{a} ({land})"
            g = _game(f"{path.stem} {i}", at, season, h, a, False, margin)
            out.append(g)
            of[g.contest.event] = [{"ar1": "argentina", "br1": "brazil"}.get(k, k)]
            for t in (h, a):  # A cup tells the land of each side.
                member["team:" + t, season] = t[-4:-1]
    return out, of, member


@lru_cache(2)
def pool(sport):
    if "rugby" in sport:
        out, of, member = rugby()
    elif "Austrian" in sport:
        out, of, member = austria()
    elif "South American" in sport:
        out, of, member = south()
    else:
        out, of, member = [], {}, {}
        for k, path in FORMS[sport].items():
            for g in joined._nations(path):
                out.append(g)
                of[g.contest.event] = [k]
    return _tidy(out), of, member


joined.pool = pool


def jobs():
    out = []
    for sport, some in SPORTS.items():
        games, of, _ = pool(sport)
        for k in some:
            n = sum(k in of[g.contest.event] for g in games)
            for size in SIZES:
                after = min(1000, max(400, size))
                if "cricket" in sport and n < size + after:
                    after = max(100, min(after, n - size))
                room = n - size - after
                if room >= 0:
                    many = min(3, 1 + room // after)
                    out += [(sport, size, int(room * i / max(1, many - 1)), after, k) for i in range(many)]
    return out


def one(job):
    job, (old, _, new), week, more = joined.one(job)
    more["won"] = more["before"][0] - more["before"][1]
    return job, [old, new if more["won"] > NEED else old, new], week, more


def shipped(job):
    """What was scored beside what ``statseye.adapt.fit`` now does. Where no other competition was on in a window
    it leaves the competition's own games as they are, and W636 still looked for a home edge."""
    from dataclasses import replace

    from statseye.adapt import fit, replay, surprise

    _, (old, pick, _), week, more = one(job)
    sport, size, start, after, k = job
    games, of, member = pool(sport)
    at = [i for i, g in enumerate(games) if k in of[g.contest.event]][start:start + size + after]
    out = []
    for g in games[at[0]:at[-1] + 1]:
        c, names = g.contest, of[g.contest.event]
        c = replace(c, where=k if k in names else names[0])
        if member:
            c = replace(c, **{x: {**side, "league:" + member.get((next(iter(side)), c.season), "none"): 1.0}
                              for x, side in (("home", c.home), ("away", c.away))})
        out.append(g._replace(contest=c))
    cut = at[size] - at[0]
    while out[cut - 1].contest.at == out[cut].contest.at:
        cut -= 1
    found = fit(out[:cut], about=k)
    now = np.array([surprise(g, f) for g, f in replay(out, found.settings)[0]])[-len(pick):]
    others = any(k not in of[g.contest.event] for g in games[at[0]:at[-1] + 1][:cut])
    return job, [old, now], week, float(np.abs(now - pick).max()), others


def measure():
    with ProcessPoolExecutor(17) as ran:
        got = list(ran.map(one, sorted(jobs(), key=lambda j: (-j[1], j[0]))))
    got.sort(key=lambda r: (list(SPORTS).index(r[0][0]), r[0][1], r[0][4], r[0][2]))
    body = {}
    for name, new, sizes in (("all", 1, SIZES), ("under 1000", 1, SIZES[:3]), ("1000 and more", 1, SIZES[3:]),
                             ("without the choice", 2, SIZES)):
        by = {k: resampled([r[:3] for r in got if r[0][0] == k], new, 0, sizes, seed=636) for k in SPORTS
              if any(r[0][0] == k and r[0][1] in sizes for r in got)}
        body[name] = {k: told(*v) for k, v in by.items()} | {"mean": told(
            np.mean([v[0] for v in by.values()]), np.mean([v[1] for v in by.values()], axis=0))}
    body["used"] = {k: float(np.mean([r[3]["won"] > NEED for r in got if r[0][0] == k])) for k in SPORTS}
    body["counted"] = {k: sum(len(r[2]) for r in got if r[0][0] == k) for k in SPORTS}
    return body, [(r[0], r[3]["seconds"], r[3]["pool"]) for r in got]


if __name__ == "__main__":
    if sys.argv[1] == "counts":
        for sport, some in SPORTS.items():
            games, of, member = pool(sport)
            day = [datetime.fromtimestamp(g.contest.at, UTC).date().isoformat() for g in (games[0], games[-1])]
            c = Counter(of[g.contest.event][0] for g in games)
            print(sport, len(games), *day, dict(c), "places", sorted(set(member.values()))[:12])
            for k in some:
                asked = {t for g in games if k in of[g.contest.event] for t in (*g.contest.home, *g.contest.away)}
                else_ = {t for g in games if k not in of[g.contest.event] for t in (*g.contest.home, *g.contest.away)}
                print("  ", k, "sides", len(asked), "met elsewhere", len(asked & else_), [j[1] for j in jobs() if j[4] == k])
        print(len(jobs()), "windows, counted", sum(j[3] for j in jobs()))
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        FROZEN.write_text(json.dumps(dict(need=NEED, windows=[list(j) for j in jobs()])) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these histories were already scored for W636")
        assert json.loads(FROZEN.read_text()) == dict(need=NEED, windows=[list(j) for j in jobs()])
        body, took = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name)
            for k, v in r.items():
                print("  ", k, (round(v["delta"], 5), [round(x, 5) for x in v["interval"]])
                      if isinstance(v, dict) and "delta" in v else v)
        print("longest", max(took, key=lambda t: t[1]))
    elif sys.argv[1] == "shipped":
        with ProcessPoolExecutor(17) as ran:
            got = list(ran.map(shipped, jobs()))
        print("windows", len(got), "alike to 1e-9", sum(r[3] < 1e-9 for r in got))
        print("others", [(*r[0], round(r[3], 5), "others were on" if r[4] else "no other was on") for r in got if r[3] >= 1e-9])
        by = [resampled([r[:3] for r in got if r[0][0] == k], 1, 0, SIZES, seed=636) for k in SPORTS]
        for k, v in zip(SPORTS, by, strict=True):
            print("  ", k, round(v[0], 5))
        mean = told(np.mean([v[0] for v in by]), np.mean([v[1] for v in by], axis=0))
        print("mean as shipped", round(mean["delta"], 5), [round(x, 5) for x in mean["interval"]])
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()[0]))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W636 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W636 count is not reproduced")
