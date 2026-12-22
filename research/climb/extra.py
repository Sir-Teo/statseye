"""W593: join injuries, rankings and line-ups to games, using only what was public by the cutoff."""

import csv
import re
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from math import log

import duckdb

from . import data

ROOT = data.ROOT / "extra"
GROUPS = {"line": "T,G,C,OT,OG,OL", "receivers": "WR,TE", "backs": "RB,FB,HB",
          "front": "DE,DT,NT,DL,LB,ILB,OLB,MLB", "secondary": "CB,S,FS,SS,DB,SAF"}
GROUP = {p: g for g, names in GROUPS.items() for p in names.split(",")}
TEAMS = {"OAK": "LV", "STL": "LA", "SD": "LAC", "LAR": "LA"}


def injuries(rows):
    """How many of each side's players are ruled out, home less away, by group."""
    with duckdb.connect() as db:
        found = db.sql(f"""select season, week, team, position, gsis_id,
            epoch(date_modified) from read_parquet('{ROOT}/nfl/*.parquet', union_by_name=true)
            where report_status in ('Out','Doubtful')""").fetchall()
        snaps = db.sql(f"""select s.game_id, s.team, p.gsis_id, s.position,
            greatest(s.offense_pct, s.defense_pct) from
            read_parquet('{ROOT}/snaps/snap_counts_*.parquet', union_by_name=true) s
            join '{ROOT}/snaps/players.parquet' p on p.pfr_id = s.pfr_player_id
            where s.season > 2012""").fetchall()
    played = defaultdict(dict)
    throwers = {who for _, _, who, position, _ in snaps if position == "QB"}
    for game, team, who, _, part in snaps:
        played[game, TEAMS.get(team, team)][who] = float(part or 0)
    out, late, lost = defaultdict(Counter), 0, defaultdict(Counter)
    known = {(s, w) for s, w, *_ in found}
    by = defaultdict(list)
    for season, week, team, position, who, at in found:
        by[season, week, TEAMS.get(team, team)].append((GROUP.get(position), at, who))
    usual, waiting = defaultdict(dict), []
    for m in rows:
        season, week = (int(x) for x in m.event.split("_")[:2])
        while waiting and waiting[0][0] <= m.cut:  # Snaps count once that game's result is out.
            _, team, there, hurt = waiting.pop(0)
            held = usual[team]
            for who in {*held, *there} - hurt:  # Someone ruled out keeps their usual share.
                held[who] = 0.7 * held.get(who, there.get(who, 0.0)) + 0.3 * there.get(who, 0.0)
        ruled = {side[0][0]: {who for _, _, who in by.get((season, week, side[0][0]), ())}
                 for side in (m.home, m.away)}
        expected = []
        for side in (m.home, m.away):  # Everybody but the quarterback, who has a part already.
            team = side[0][0]
            there = {w: x for w, x in usual[team].items()
                     if x > 0.35 and w not in ruled[team] and w not in throwers}
            total = sum(there.values())
            expected.append([("p:" + w, "player", x / total) for w, x in there.items()]
                            if total > 8 else [])
        for side, sign in ((m.home, 1), (m.away, -1)):
            for group, at, who in by.get((season, week, side[0][0]), ()):
                # 2009 has one import date and 2025 on have none. Both are final reports.
                if at is not None and season > 2009 and at > m.cut:
                    late += 1
                elif group:
                    out[m.event][group] += sign
                    lost[m.event][group] += sign * usual[side[0][0]].get(who, 0.0)
        for group in GROUPS:
            m.factors["out_" + group] = float(out[m.event][group])
            m.factors["lost_" + group] = float(lost[m.event][group])
        if all(expected):
            m.home += expected[0]
            m.away += expected[1]
        for team, hurt in ruled.items():
            if there := played.get((m.event, team)):
                waiting.append((m.ready, team, there, hurt))
    return dict(games=len(rows), covered=sum(
        tuple(int(x) for x in m.event.split("_")[:2]) in known for m in rows), late=late)


def _plain(text):
    text = re.sub("['’`]", "", text)
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z ]", " ", text).split()


def _day(stamp):
    return datetime.strptime(str(stamp), "%Y%m%d").replace(tzinfo=UTC).timestamp()


def people(tour):
    """Ranking histories by the archive's player, and the names they go by."""
    history, names = defaultdict(list), defaultdict(list)
    for part in ("rankings_20s", "rankings_current"):
        with (ROOT / f"tennis/{tour}_{part}.csv").open() as rows:
            for r in csv.DictReader(rows):
                if r["ranking_date"] >= "20220101":
                    history[r["player"]].append(
                        (_day(r["ranking_date"]) + 86400, int(r["rank"]), int(r["points"] or 0)))
    with (ROOT / f"tennis/{tour}_players.csv").open(encoding="utf8") as rows:
        for r in csv.DictReader(rows):
            if r["player_id"] in history:
                born = r["dob"][:4]
                names[r["player_id"]] = (_plain(r["name_first"]), _plain(r["name_last"]),
                                         r["ioc"], int(born) if born.isdigit() else None)
    return {k: sorted(set(v)) for k, v in history.items()}, names


def matched(tour):
    """The feed's players, 'Carreno-Busta P.', as the archive's. Ambiguous names are left out."""
    history, names = people(tour)
    index = defaultdict(list)
    for who, (first, last, ioc, born) in names.items():
        if first and last:
            for cut in {" ".join(last), last[0], last[-1], " ".join([*first[1:], *last])}:
                index[cut].append((who, first, last, ioc, born))
    seen = {}
    for year in (2025, 2026):
        with (data.universal.ROOT / f"{tour}_matches_{year}.csv").open(encoding="utf8") as rows:
            for r in csv.DictReader(rows):
                for s in ("winner", "loser"):
                    old = seen.get(r[s + "_id"], (None, None, None))
                    age = float(r[s + "_age"]) if r[s + "_age"] else None
                    seen[r[s + "_id"]] = (r[s + "_name"], r[s + "_ioc"] or old[1],
                                          year - age if age else old[2])
    found, unsure = {}, []
    for who, (name, ioc, born) in seen.items():
        words = _plain(name)
        initials = [w for w in words if len(w) == 1] or [words[-1][:1]]
        last = " ".join(w for w in words if len(w) > 1)
        some = {c[0]: c for c in index.get(last, ())}
        some = [c for c in some.values() if c[1][0][0] == initials[0]]
        if len(some) > 1 and ioc:
            some = [c for c in some if c[3] == ioc] or some
        if len(some) > 1 and born:
            some = [c for c in some if c[4] and abs(c[4] - born) < 1.6] or some
        if len(some) > 1:  # The one with a ranking in these years, by best points.
            best = sorted(some, key=lambda c: -max(p for *_, p in history[c[0]]))
            a, b = (max(p for *_, p in history[c[0]]) for c in best[:2])
            some = best[:1] if a > 5 * (b + 1) else some
        if len(some) == 1:
            found[who] = some[0][0]
        else:
            unsure.append(name)
    return found, history, unsure


def rankings(rows, tour):
    """Each side's ranking points and best points of two years, in logs, home less away."""
    ids, history, unsure = matched(tour)
    held = 0
    for m in rows:
        sides = []
        for side in (m.home, m.away):
            past = history.get(ids.get(side[0][0]), [])
            i = bisect_left(past, (m.cut,))
            now = past[i - 1] if i else None
            if now and m.cut - now[0] > 250 * 86400:
                now = None
            held += now is not None
            peak = max((p for at, _, p in past[:i] if m.cut - at < 730 * 86400), default=0)
            sides.append((log(10 + (now[2] if now else 0)), log(10 + peak), float(now is None)))
        for name, h, a in zip(("points", "peak", "unranked"), *sides, strict=True):
            m.factors[name] = h - a
    from .lower import attach

    attach(rows, tour, ids)
    return dict(sides=2 * len(rows), ranked=held, unmatched=len(unsure), names=unsure[:25])


def lineups(rows, league):
    """The eleven who start for each side, as parts of it."""
    code = {"D1": "L1", "E0": "GB1", "F1": "FR1", "I1": "IT1", "SP1": "ES1",
            "N1": "NL1", "P1": "PO1", "B1": "BE1", "T1": "TR1", "G1": "GR1", "SC0": "SC1"}[league]
    with duckdb.connect() as db:
        games = db.sql(f"""select game_id, date::varchar, home_club_id, away_club_id,
            home_club_goals, away_club_goals from read_csv_auto('{ROOT}/soccer/games.csv.gz')
            where competition_id='{code}' and season>=2019""").fetchall()
        starts = db.sql(f"""select l.game_id, l.club_id, l.player_id, l.position
            from read_csv_auto('{ROOT}/soccer/game_lineups.csv.gz') l
            join read_csv_auto('{ROOT}/soccer/games.csv.gz') g using (game_id)
            where g.competition_id='{code}' and g.season>=2019
            and l.type='starting_lineup'""").fetchall()
        busy = defaultdict(set)  # Days on which each club played, in any competition.
        for at, h, a in db.sql(f"""select epoch(date::timestamp), home_club_id, away_club_id
            from read_csv_auto('{ROOT}/soccer/games.csv.gz') where season>=2018""").fetchall():
            busy[h].add(at)
            busy[a].add(at)
        busy = {k: sorted(v) for k, v in busy.items()}
        worth = defaultdict(list)
        for who, at, value in db.sql(f"""select player_id, epoch(date::timestamp),
            market_value_in_eur from read_csv_auto('{ROOT}/values/player_valuations.csv.gz')
            where market_value_in_eur > 0 order by 1, 2""").fetchall():
            worth[str(who)].append((at + 86400, float(value)))
    # Clubs are matched by which pairs share dates and scores most often.
    day = lambda at: datetime.fromtimestamp(at, UTC).date().isoformat()  # noqa: E731
    by = defaultdict(list)
    for g in games:
        by[g[1]].append(g)
    votes = Counter()
    for m in rows:
        for g in by[day(m.tip)]:
            if g[4] is not None and g[4] - g[5] == m.margin:
                votes[m.home[0][0], g[2]] += 1
                votes[m.away[0][0], g[3]] += 1
    club, used = {}, set()
    for (name, other), _ in votes.most_common():
        if name not in club and other not in used:
            club[name] = other
            used.add(other)
    eleven = defaultdict(list)
    for game, team, who, _ in starts:
        eleven[game, team].append(str(who))
    where = {(g[1], g[2], g[3]): g for g in games}
    joined = wrong = 0
    for m in rows:
        h, a = club.get(m.home[0][0]), club.get(m.away[0][0])
        near = [datetime.fromtimestamp(m.tip, UTC).date() + timedelta(days=d) for d in (0, -1, 1)]
        g = next((where[d.isoformat(), h, a] for d in near if (d.isoformat(), h, a) in where), None)
        if g is None:
            continue
        rest = []
        for t in (h, a):
            i = bisect_left(busy[t], (m.tip - 1.2 * 86400))
            rest.append(min(8.0, (m.tip - busy[t][i - 1]) / 86400) if i else 8.0)
        m.factors["fresh"] = (rest[0] - rest[1]) / 4
        wrong += g[4] - g[5] != m.margin
        sides = [eleven.get((g[0], t), []) for t in (h, a)]
        if all(len(s) == 11 for s in sides):
            joined += 1
            sums = []
            for who in sides:
                held = [worth[p][i - 1][1] for p in who
                        if (i := bisect_left(worth[p], (m.cut,)))]
                sums.append(log(sum(held) / len(held)) if len(held) > 5 else None)
            if None not in sums:
                m.factors["worth"] = sums[0] - sums[1]
            for side, who in zip((m.home, m.away), sides, strict=True):
                side.extend(("p:" + p, "player", 1 / 11) for p in who)
    return dict(games=len(rows), joined=joined, clubs=len(club), scores_differ=wrong)


def enrich(rows, league):
    if league == "nfl":
        return injuries(rows)
    if league in ("atp", "wta"):
        return rankings(rows, league)
    if league in ("D1", "E0", "F1", "I1", "SP1", *data.MORE):
        return lineups(rows, league)
    return {}


