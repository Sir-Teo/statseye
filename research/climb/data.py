"""One plain record per game for every sport. Sealed games need an explicit key to load."""

import csv
from dataclasses import dataclass, field
from datetime import datetime
from math import log
from pathlib import Path
from statistics import NormalDist
from zoneinfo import ZoneInfo

import numpy as np

from research.arena.data import load as arena
from research.universal import data as universal
from research.universal import tour
from statseye.learn import GAME_KEYS, ROLE

ROOT = Path(".data")
KEY = "score-once"
"""What a caller passes to read sealed games. Only ``score.py`` does."""
norm = NormalDist()


@dataclass(slots=True)
class Match:
    event: str
    league: str
    season: int
    tip: float
    ready: float
    home: list
    away: list
    neutral: bool
    margin: float
    line: float
    close: tuple | None
    factors: dict = field(default_factory=dict)
    measures: dict = field(default_factory=dict)
    """Other sizes of the same gap, home less away, known with the result."""
    long: bool = False
    """A longer contest, in which the stronger side shows more."""
    then: tuple | None = None
    """The sides and factors as the finished game showed them, to learn from."""

    load: tuple = ()
    late: bool = False
    """A playoff game."""

    @property
    def cut(self):
        return self.tip - 1800


def _edges(rows):
    """Let every side have a home edge of its own, beside the one all share."""
    for m in rows:
        if not m.neutral:
            m.home.append((m.home[0][0], "edge", 1.0))
    return rows


def unlock(sealed, key):
    if sealed and key != KEY:
        raise PermissionError("these games are sealed until the settings are frozen")


def _rest(rows, cap):
    """Days since each side's last game in the season, capped, home less away."""
    last = {}
    for m in rows:
        gaps = []
        for side in (m.home, m.away):
            who = side[0][0]
            before = last.get((m.season, who))
            gaps.append(cap if before is None else min(cap, (m.tip - before) / 86400))
            last[m.season, who] = m.tip
        m.factors["rest"] = (gaps[0] - gaps[1]) / cap
    return rows


def nba(sealed=False, key=None):
    unlock(sealed, key)
    names = ("older", "nba") if sealed else ("nba",)
    out = []
    for name in names:
        d = arena(ROOT / "arena", name)
        g = {k: d["gx"][:, i] for i, k in enumerate(GAME_KEYS)}
        col = {k: d["px"][:, ROLE.index(k)] for k in ("out", "doubtful", "questionable",
                                                      "role_min", "home", "fraction")}
        lost = {}
        for i in np.flatnonzero((col["out"] + col["doubtful"] + col["questionable"]) > 0):
            share = col["out"][i] + 0.75 * col["doubtful"][i] + 0.5 * col["questionable"][i]
            lost.setdefault(int(d["pg"][i]), []).append(
                (str(d["pids"][i]), share * col["role_min"][i] / 36, bool(col["home"][i])))
        for i in range(len(d["event"])):
            year = int(d["year"][i])
            if not sealed and year == 2027:
                continue
            if not np.isfinite(d["margin"][i]):
                continue
            m = Match(str(d["event"][i]), "nba", year, d["cut"][i] + 1800, d["ready"][i],
                      [(str(d["home"][i]), "team", 1.0)], [(str(d["away"][i]), "team", 1.0)],
                      d["bonus"][i] == 0, float(d["margin"][i]), float(d["spread"][i]),
                      None if np.isnan(d["spread"][i]) else _two(d["spread"][i] / 13))
            m.factors = {
                "back_to_back": g["back_to_back"][i], "short_rest": g["short_rest"][i],
                "lost_points": g["lost_points"][i] / 10, "lost_minutes": g["lost_minutes"][i] / 100,
                "largest_loss": g["largest_loss"][i] / 10,
            }
            for who, share, at_home in lost.get(i, ()):
                (m.home if at_home else m.away).append((f"out:{who}", "absent", -share))
            out.append(m)
    return _spent(_record(_edges(sorted(out, key=lambda m: (m.tip, m.event)))))


def _spent(rows):
    """Late in a season: a side with little left to play for, and one that still has."""
    held = {}
    for m in rows:
        late, good = [], []
        for side in (m.home, m.away):
            won, n = 5.0, 10.0
            played = 0
            for ready, w in held.get((m.season, side[0][0]), ()):
                if ready <= m.cut:
                    won, n, played = won + w, n + 1, played + 1
            how = max(0.0, min(1.0, (played - 45) / 30))
            late.append(how * max(0.0, 0.45 - won / n) / 0.1)
            good.append(how * max(0.0, won / n - 0.5) / 0.1)
        m.factors["spent"], m.factors["chasing"] = late[0] - late[1], good[0] - good[1]
        for side, w in ((m.home, m.margin > 0), (m.away, m.margin < 0)):
            held.setdefault((m.season, side[0][0]), []).append((m.ready, float(w)))
    return rows


def _two(mu):
    p = min(1 - 1e-9, max(1e-9, norm.cdf(mu)))
    return (1 - p, p)


def nfl(sealed=False, key=None, playoffs=False):
    unlock(sealed or playoffs, key)
    moved = {"OAK": "LV", "STL": "LA", "SD": "LAC"}
    out = []
    with (ROOT / "nfl.csv").open() as rows:
        for r in csv.DictReader(rows):
            year = int(r["season"])
            if (r["game_type"] != "REG" and not playoffs) or not r["home_score"]:
                continue
            if not sealed and not 2012 <= year <= 2025:
                continue
            at = datetime.strptime(r["gameday"] + " " + (r["gametime"] or "13:00"),
                                   "%Y-%m-%d %H:%M").replace(
                                       tzinfo=ZoneInfo("America/New_York")).timestamp()
            h, a = (moved.get(r[k], r[k]) for k in ("home_team", "away_team"))
            line = float(r["spread_line"])
            m = Match(r["game_id"], "nfl", year, at, at + 43200,
                      [(h, "team", 1.0), ("qb:" + r["home_qb_id"], "qb", 1.0)],
                      [(a, "team", 1.0), ("qb:" + r["away_qb_id"], "qb", 1.0)],
                      r["location"] == "Neutral", float(r["result"]), line,
                      universal.RULES["nfl"].probabilities(line / 14))
            m.factors = {"rest": (min(14, float(r["home_rest"])) - min(14, float(r["away_rest"]))) / 7,
                         "division": float(r["div_game"] or 0) * (not m.neutral)}
            m.load = (r["home_coach"], r["away_coach"])
            m.late = r["game_type"] != "REG"
            out.append(m)
    return _starters(_edges(sorted(out, key=lambda m: (m.tip, m.event))))


def _starters(rows):
    """A quarterback who did not start the team's last game of the season, a coach's first
    season's worth of games, and a week off before this one. All are public before the start."""
    last, coached = {}, {}
    for m in rows:
        found = []
        for side, coach in zip((m.home, m.away), m.load, strict=True):
            team, qb = side[0][0], side[1][0]
            before = last.get(team)
            same = before is not None and before[0] == m.season
            found.append((float(same and before[1] != qb), float(coached.get(coach, 0) < 16),
                          float(same and m.tip - before[2] > 12 * 86400)))
            last[team] = (m.season, qb, m.tip)
        for coach in m.load:
            coached[coach] = coached.get(coach, 0) + 1
        for name, h, a in zip(("switched", "coach", "bye"), *found, strict=True):
            m.factors[name] = h - a
    return rows


def _record(rows):
    """Each side's share of games won this season less a half, held back while few are played,
    and how its last game went. Only results out by the cutoff count."""
    done = sorted(rows, key=lambda m: (m.ready, m.event))
    won, last, cursor = {}, {}, 0
    for m in rows:
        while cursor < len(done) and done[cursor].ready <= m.cut:
            r = done[cursor]
            for side, margin in ((r.home, r.margin), (r.away, -r.margin)):
                w = won.setdefault((side[0][0], r.season), [0, 0])
                w[0] += margin > 0
                w[1] += 1
                last[side[0][0], r.season] = float(np.tanh(margin / 15))
            cursor += 1
        rec = [won.get((side[0][0], m.season), (0, 0)) for side in (m.home, m.away)]
        rec = [(w - n / 2) / (n + 5) for w, n in rec]
        m.factors["record"] = rec[0] - rec[1]
        prev = [last.get((side[0][0], m.season), 0.0) for side in (m.home, m.away)]
        m.factors["last"] = prev[0] - prev[1]
    return rows


MORE = ("N1", "P1", "B1", "T1", "G1", "SC0")  # W594: leagues that no model here had seen.


def soccer(league, sealed=False, key=None):
    unlock(sealed or league in ("I1", "SP1", *MORE), key)
    out = []
    files = [(path, season) for _, path, div, season in universal.sources() if div == league]
    if league in MORE:
        files = [(p, p.stem.split("-")[1])
                 for p in sorted((ROOT / "extra/leagues").glob(f"{league}-*.csv"))]
    for path, season in files:
        with path.open(encoding="utf-8-sig", errors="replace") as rows:
            for r in csv.DictReader(rows):
                if r.get("FTR") not in ("H", "D", "A"):
                    continue
                if league in MORE and not r.get("AvgCH"):  # Awarded without being played.
                    continue
                at = datetime.strptime(r["Date"] + " " + r["Time"], "%d/%m/%Y %H:%M").replace(
                    tzinfo=ZoneInfo("Europe/London")).timestamp()
                raw = [1 / float(r["AvgC" + k]) for k in "ADH"]
                close = tuple(v / sum(raw) for v in raw)
                h, a = r["HomeTeam"], r["AwayTeam"]
                line = 1.65 * norm.inv_cdf(close[2] + close[1] / 2)
                m = Match(f"{season}-{h}-{a}", league, 2000 + int(season[-2:]), at, at + 43200,
                          [(h, "team", 1.0)], [(a, "team", 1.0)], False,
                          float(r["FTHG"]) - float(r["FTAG"]), line, close)
                if league in MORE:  # Some clubs host the same guest twice in a season.
                    m.event += f"-{r['Date']}"
                if all(r.get("Avg" + k) for k in "ADH"):
                    raw = [1 / float(r["Avg" + k]) for k in "ADH"]
                    m.measures["open"] = norm.inv_cdf((raw[2] + raw[1] / 2) / sum(raw))
                for name, (x, y) in {"shots": ("HS", "AS"), "target": ("HST", "AST")}.items():
                    if r.get(x) and r.get(y):
                        m.measures[name] = float(r[x]) - float(r[y])
                out.append(m)
    return _record(_edges(_rest(sorted(out, key=lambda m: (m.tip, m.event)), 7)))


def tennis(league, sealed=False, key=None):
    unlock(sealed or league == "wta", key)
    out = []
    for year in (2025, 2026):
        with (universal.ROOT / f"{league}_matches_{year}.csv").open(encoding="utf8") as rows:
            for r in csv.DictReader(rows):
                q, res, opening, close, retired = tour.prepare(r, league, year)
                if res.outcome is None:
                    continue
                first, second = q.data["participants"]
                won = first == r["winner_id"]
                at = q.at.timestamp() + 1800
                surface = r["surface"].lower() or "hard"
                parts = [[(p, "team", 1.0), (f"{p}:{surface}", "surface", 1.0)]
                         for p in (first, second)]
                m = Match(q.key.event, league, year, at, res.at.timestamp(), *parts, True,
                          1.0 if won else -1.0,
                          np.nan if close is None else norm.inv_cdf(close),
                          None if close is None else (1 - close, close))
                sv = [float(r[k] or 0) for k in ("w_svpt", "w_1stWon", "w_2ndWon",
                                                 "l_svpt", "l_1stWon", "l_2ndWon")]
                total = sv[0] + sv[3]
                if total > 20 and not retired:
                    taken = sv[1] + sv[2] + sv[3] - sv[4] - sv[5]
                    m.measures["points"] = (1 if won else -1) * (2 * taken / total - 1) * 10
                if opening is not None:
                    m.measures["open"] = norm.inv_cdf(opening)
                m.long = r["best_of"] == "5"
                ages = [float(r[k] or 26) for k in ("winner_age", "loser_age")]
                ages = ages if won else ages[::-1]
                m.factors["youth"] = (max(0, 24 - ages[0]) - max(0, 24 - ages[1])) / 4
                m.factors["older"] = (max(0, ages[0] - 31) - max(0, ages[1] - 31)) / 4
                m.season = 2025  # A tour has no off-season to reset at.
                m.load = (float(r["minutes"] or 90), (r["loser_id"] if retired else None))
                lands = [r["winner_country"], r["loser_country"]]
                lands = lands if won else lands[::-1]
                here = HOST.get(r["tourney_name"])
                m.factors["host"] = float(lands[0] == here) - float(lands[1] == here)
                for side, land in zip((m.home, m.away), lands, strict=True):
                    side.append((land, "pool", 1.0))
                out.append(m)
    return _condition(_rest(sorted(out, key=lambda m: (m.tip, m.event)), 14))


HOSTS = {
    "Australia": "Australian Open,Brisbane,Adelaide,Hobart",
    "France": "French Open,Paris,Montpellier,Marseille,Metz,Lyon,Strasbourg,Rouen",
    "United Kingdom": "Wimbledon,London,Eastbourne,Nottingham",
    "USA": "US Open,Indian Wells,Miami,Cincinnati,Winston-Salem,Washington,Dallas,Delray Beach,"
           "Houston,US Open - WIC,Austin,Charleston,Cleveland,Memphis",
    "Spain": "Madrid,Barcelona,Mallorca", "Italy": "Rome,Finals - Turin",
    "China": "Shanghai,Beijing,Chengdu,Hangzhou,Guangzhou,Jiujiang,Ningbo,Wuhan",
    "Canada": "Toronto,Montreal", "Netherlands": "Rotterdam,Hertogenbosch",
    "Brazil": "Rio de Janeiro,Sao Paulo", "Mexico": "Acapulco,Los Cabos,Guadalajara,Merida,Monterrey",
    "Germany": "Munich,Hamburg,Halle,Stuttgart,Bad Homburg,Berlin", "Japan": "Tokyo,Osaka",
    "Austria": "Vienna,Kitzbuhel,Linz", "Switzerland": "Basel,Geneva,Gstaad",
    "Hong Kong": "Hong Kong", "New Zealand": "Auckland", "Argentina": "Buenos Aires",
    "Chile": "Santiago", "Romania": "Bucharest,Cluj-Napoca,Iasi", "Morocco": "Marrakech,Rabat",
    "Sweden": "Bastad,Stockholm", "Croatia": "Umag", "Kazakhstan": "Almaty",
    "Belgium": "Brussels", "Greece": "Athens", "Portugal": "Estoril", "Colombia": "Bogota",
    "India": "Chennai", "Czech Republic": "Livesport Prague Open,Ostrava", "Qatar": "Doha",
    "South Korea": "Seoul", "Singapore": "Singapore",
}
HOST = {name: country for country, names in HOSTS.items() for name in names.split(",")}


def _condition(rows):
    """Hours played over the last days, and a last match given up, home less away.

    Only matches whose results were out by the cutoff count.
    """
    past = {}
    for m in rows:
        tired, hurt, busy, new = [], [], [], []
        for side in (m.home, m.away):
            known = [x for x in past.get(side[0][0], ()) if x[0] <= m.cut]
            tired.append(sum(x[2] / 60 * 0.6 ** ((m.tip - x[1]) / 86400) for x in known[-8:]))
            last = known[-1] if known else None
            hurt.append(float(last is not None and last[3] and m.tip - last[1] < 45 * 86400))
            busy.append(log(1 + sum(m.tip - x[1] < 90 * 86400 for x in known)))
            new.append(float(len(known) < 5))
        m.factors["busy"] = busy[0] - busy[1]
        m.factors["new"] = new[0] - new[1]
        m.factors["tired"] = (tired[0] - tired[1]) / 2
        m.factors["hurt"] = hurt[0] - hurt[1]
        for side in (m.home, m.away):
            who = side[0][0]
            past.setdefault(who, []).append((m.ready, m.tip, m.load[0], m.load[1] == who))
    return rows


def development():
    return {"nba": nba(), "nfl": nfl(), **{k: soccer(k) for k in ("D1", "E0", "F1")},
            "atp": tennis("atp")}


HALF = datetime(2025, 7, 1).timestamp()


def scored(m, league, sealed=False):
    """Whether a game counts. The others only warm the filter up, or belong to the other set."""
    if league in ("atp-old", "wta-old"):  # Tuned on 2011 to 2016. See decades.py.
        return 1293840000 <= m.tip < 1483228800
    if league in ("atp", "wta"):
        return m.tip >= HALF
    if league == "nfl":
        return m.season == 2026 or 2001 <= m.season <= 2011 if sealed else 2015 <= m.season <= 2025
    if league == "nba":
        return m.season == 2027 or 2018 <= m.season <= 2021 if sealed else 2024 <= m.season <= 2026
    return m.season >= 2022


def outcome(m, classes):
    """Position of what came, away to home."""
    if classes == 2:
        return int(m.margin > 0)
    return 1 + int(np.sign(m.margin))


def logloss(p, y):
    return -log(max(1e-12, p[y]))
