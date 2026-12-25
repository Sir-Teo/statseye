"""Where a season ends: the table, what is proved of it, and the postseason.

    from statseye.engine.season.horizons import future

    f = future(app, cutoff="2026-04-01T17:00:00Z", draws=4_000, seed=42)
    f.table()         # each team's final record, each place's chance, and what is proved
    f.postseason()    # each round: who reaches it, who meets whom, and how each tie goes

Both are read from the forecast's own simulated seasons, the ones every
other answer of its selection is read from. What is proved is not read
from them. It is worked out from every way the games left can go, with
no chance in it, and so it never disagrees with them: a place proved is
one every season gives, and a place proved out of reach is one none
does. Where a tie-break alone would settle it, it stays open.
"""

from collections import Counter
from math import fsum

from ..future import Unsupported
from .bracket import Seed

UNAVAILABLE, SUPPORTED = "unavailable", "supported"
RANGE = (0.05, 0.95)
"""The final record's range holds the middle 90% of the seasons."""
MOST = 4
"""The pairs listed for each tie, the likeliest first."""
CERTAIN, IMPOSSIBLE, OPEN = "certain", "impossible", "open"


def table(f) -> dict:
    """Each team's final record and places, by group, the likeliest first, and what is proved."""
    body = {"status": UNAVAILABLE, "why": None, "unit": None, "simulation": None,
            "groups": [], "outcomes": {}, "unresolved": None}  # fmt: skip
    world = f.world
    refused = world.refused or world.clash
    if refused:
        return body | {"why": f"no season was simulated: {refused}"}
    rules = world.season.competition
    if rules.ranking is None:
        return body | {"why": "it has no table: the draw alone decides who goes on"}
    future = f.future
    season = future.season
    unit = "points" if rules.points is not None else "wins"
    outcomes = _outcomes(future)
    proved = f.app._once(("proved", f.place.key, season.id), lambda: _proofs(season, outcomes))
    left = Counter(t for x in season.remaining for t in x.sides)
    groups: dict[str, list] = {}
    for row in future.standings():
        team, group = row["team"], row["group"]
        look = future.team(team)
        count = look.points if unit == "points" else look.wins
        mean = future.mean(count)
        low, high = count.quantiles(RANGE)
        seeds = look.seed_distribution() if future._placed(team) else {}
        told = {}
        for name, _, lo, hi in outcomes[group]:
            # What the competition names is asked as every other page asks it.
            if name in rules.places:
                asked = look.finishes(name)
            else:
                asked = (look.seed >= lo) & (look.seed <= hi)
            try:
                chance = future.estimate(asked)
                said = {"chance": chance.probability, "error": chance.standard_error}
            except Unsupported as why:
                said = {"chance": None, "error": None, "why": str(why)}
            told[name] = said | proved[team][name]
        groups.setdefault(group, []).append({
            "team": team, "name": row["name"],
            "now": {k: row[k] for k in ("won", "drew", "lost", "given") if k in row},
            "left": left[team],
            "final": {"mean": mean.value, "error": mean.standard_error, "low": low,
                      "high": high},
            "seed": {"mean": row.get("seed"), "chances": seeds},
            "outcomes": told,
        })  # fmt: skip
    named = {g: [{"name": n, "label": label,
                  "places": list(rules.places[n]) if n in rules.places else [lo, hi]}
                 for n, label, lo, hi in rows]
             for g, rows in outcomes.items()}  # fmt: skip
    return body | {
        "status": SUPPORTED, "unit": unit, "simulation": future.id,
        "groups": [{"group": g, "teams": rows} for g, rows in groups.items()],
        "outcomes": named, "unresolved": _open(future),
    }  # fmt: skip


def _open(future) -> float:
    """The share of seasons a tie leaves without a place for somebody."""
    held = future._held
    if "tied" not in held:
        return 0.0
    return float(future._share[held["tied"].any(1)].sum())


def _outcomes(future) -> dict[str, list[tuple]]:
    """What finishing in some places of a group means: what the competition names, then the
    first place and the places the bracket takes. Each is a run of places, from one to another,
    but for a named one that is not, whose first and last are None.
    """
    rules, plan = future.competition, future.plan
    bracket, found = plan.bracket, {}
    for group, members in rules.groups(rules.ranking.level).items():
        rows: list[tuple] = []
        for name, at in rules.places.items():
            lo, hi = min(at), max(at)
            run = list(at) == list(range(lo, hi + 1))
            rows.append((name, name.replace("_", " "), lo if run else None, hi if run else None))
        rows.append(("first", "first place", 1, 1))
        if bracket is not None:
            used = sorted(plan.used.get(group, ()))
            field = [s.place for t in bracket.ties if t.round == bracket.field
                     for s in (t.a, t.b) if isinstance(s, Seed) and s.group == group]  # fmt: skip
            if field:
                rows.append(("direct", "a place in the field by its seed", 1, max(field)))
            if used:
                rows.append(("postseason", "a place in the postseason", 1, max(used)))
        kept, seen = [], set()
        for row in rows:
            if row[2] is None or (row[2:] not in seen and row[3] <= len(members)):
                seen.add(row[2:])
                kept.append(row)
        found[group] = kept
    return found


def _proofs(season, outcomes) -> dict[str, dict[str, dict]]:
    """For each team and each outcome of its group: proved, proved out of reach, or open."""
    from .proof import certain

    rules = season.competition
    found = {}
    for group, members in rules.groups(rules.ranking.level).items():
        n = len(members)
        for team in members:
            claims: dict[int, object] = {}

            def claim(k: int, team=team, claims=claims, n=n):
                if k <= 0 or k >= n:
                    return None  # Nobody finishes in none of the places, and everybody in all.
                if k not in claims:
                    try:
                        claims[k] = certain(season, team, k)
                    except Unsupported as why:
                        claims[k] = str(why)
                return claims[k]

            found[team] = {
                name: _proved(claim(hi), claim(lo - 1), lo, hi, n) if lo is not None
                else {"proof": None, "proof_why": "its places are not one run of places, so "
                      "nothing is proved of it", "guarantee": None, "best": None}
                for name, _, lo, hi in outcomes[group]
            }  # fmt: skip
    return found


def _proved(top, above, lo: int, hi: int, n: int) -> dict:
    """What is proved of finishing from place ``lo`` to ``hi``: in the first ``hi`` places, and
    not in the first ``lo - 1``."""
    for said in (top, above):
        if isinstance(said, str):
            return {"proof": None, "proof_why": said, "guarantee": None, "best": None}
    inside = "clinched" if hi >= n else top.status
    before = "eliminated" if lo <= 1 else above.status
    if inside == "clinched" and before == "eliminated":
        status = CERTAIN
    elif inside == "eliminated" or before == "clinched":
        status = IMPOSSIBLE
    else:
        status = OPEN
    first = lo == 1 and top is not None
    return {"proof": status, "proof_why": None,
            "guarantee": top.guarantee if first else None,
            "best": top.best if first else None}  # fmt: skip


def postseason(f) -> dict:
    """Each round of the bracket: who reaches it, who meets whom in each tie and how it goes."""
    body = {"status": UNAVAILABLE, "why": None, "simulation": None, "field": None,
            "rounds": [], "champion": [], "unresolved": None}  # fmt: skip
    world = f.world
    refused = world.refused or world.clash
    if refused:
        return body | {"why": f"no season was simulated: {refused}"}
    if world.season.competition.bracket is None:
        return body | {"why": "this competition has no knockout rounds. Its table decides it"}
    future = f.future
    if future.unresolved >= 1:
        return body | {"why": "a tie leaves the bracket open in every season"}
    bracket, ids = future.bracket, future.plan.teams
    rounds = []
    for r in bracket.rounds:
        reach = _chances(future, ids, lambda t, r=r: future.team(t).reaches(r))
        ties = [_so_far(future, x) for x in future.pairings(r, MOST)]
        played = [x for x in ties if not x["bye"]]
        rounds.append({
            "round": r, "field": r == bracket.field, "reach": reach,
            "teams": fsum(x["chance"] for x in reach), "ties": ties,
            "lengths": future.series_lengths(r) if played else {},
        })  # fmt: skip
    champion = _chances(future, ids, lambda t: future.team(t).champion)
    return body | {"status": SUPPORTED, "simulation": future.id, "field": bracket.field,
                   "rounds": rounds, "champion": champion,
                   "unresolved": future.unresolved}  # fmt: skip


def _chances(future, ids, event) -> list[dict]:
    """Each team's chance of something, the likeliest first, leaving out those with none."""
    found = []
    for t in ids:
        told = future.estimate(event(t))
        if told.probability > 0:
            found.append({"team": t, "chance": told.probability, "error": told.standard_error})
    return sorted(found, key=lambda x: (-x["chance"], x["team"]))


def _so_far(future, tie: dict) -> dict:
    """A tie whose pair is known in every season, with the games of it already played."""
    tie = tie | {"so_far": None}
    pairs = tie["pairs"]
    if tie["bye"] or len(pairs) != 1 or pairs[0]["chance"] < 1:
        return tie
    a, b = pairs[0]["a"], pairs[0]["b"]
    rule = future.bracket.tie(tie["tie"])
    at = future.plan.at
    won = {a: 0, b: 0}
    under = 0
    for g, (id, home, way) in future.plan.played.get((rule.stage, frozenset((a, b))), {}).items():
        status = future.season.fixture(id).status
        if status == "in_progress" and id not in future.plan.forced:
            under += 1
            continue
        if status not in ("settled", "in_progress") and g - min(won.values()) >= rule.needed:
            continue  # Put in, and one side may have won the tie in the games before it.
        winner = home if way == 1.0 else (at[a] if home == at[b] else at[b])
        won[a if winner == at[a] else b] += 1
    return tie | {"so_far": {"a": won[a], "b": won[b], "under_way": under}}
