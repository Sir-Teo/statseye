# Seasons

A `Season` is a competition as it stood at one instant: what was settled, what was left to play and what was unclear.
Everything about the rest of the season is asked of one.

```python
from statseye.engine import Engine
from statseye.engine.season import Feed
from statseye.engine.season.nba import nba, stage

engine = Engine()
engine.register_season(nba(2027), [Feed(view, "nba-archive-v1", stage=stage)], identity=registry)
season = engine.season("nba", "2027", as_of="2026-12-13T17:00:00Z")
print(season.audit())
print(season.standings())
```

`view` is a pinned ledger view and `registry` an identity registry, pinned as it stands when the season is registered.

## What a competition is

A `Competition` declares one season of one competition as data: the teams and their groups, how many games each owes, whether a game may be drawn, what a result is worth, the ranking rules and the bracket.
Two seasons whose rules differ are two declarations with two versions.
`competition.capabilities()` says which parts are declared. A part that is not is refused by name.

## What a snapshot does with its sources

Feeds are read in order of preference.
Each game appears once, under the ID its preferred source gives it, and keeps that ID when its date changes.

| Status | Meaning |
|---|---|
| `settled` | It has a result, and every source that gives one agrees |
| `in_progress` | Under way at the cutoff |
| `upcoming` | Listed, with both sides known |
| `postponed` | Put off. It has no new date yet, and is still owed |
| `canceled` | Called off for good. No longer owed |
| `conditional` | A side is not known yet, or it is played only if needed |
| `unresolved` | The sources conflict, or do not say enough. Its notes say why |

Two sources' games are one only where the identity registry says so.
A listing with the sides the other way round is turned, and noted.
A source's team the registry cannot place leaves the sides unknown: a result from that source alone settles nothing.
Two unlinked games of one pair within 18 hours may be one game, so both are unresolved.

`season.audit()` compares the fixtures with what each team owes and lists the gaps.
Games that count for nobody, such as the NBA cup final, are kept apart from the standings.
`audit.blocks` says why a projection would be refused. No fixture is made up to fill a gap.

## What was known when

Only what had arrived by the cutoff is read, so `season.id` does not change when more is learned later.
The ID covers every fixture, roster, rule and the cutoff. Watermarks and source pins are in `season.origin`, outside it.
A fact stored late about an earlier time does change a fresh reading. The earlier watermark gives the earlier answer again.

Each remaining fixture also says how it is known to have been scheduled by then.
`audit.prospective` is true only if every one was `recorded` or `reported` at the time.
The archive reader below gives `archive`, because its file was put together after the games:

```python
from statseye.engine.season.nba import archive

season = archive(".data/nba", 2026, as_of="2026-01-15T17:00:00Z")
season.audit().prospective   # False
```

## Standings

`season.standings()` orders the table by the competition's rules and keeps every step.
`standings.explain(team)` gives the criteria that decided a place, the figures they used and who stayed level.
A tie no criterion breaks is reported as a tie. Nothing here draws lots, and a team's name never matters.

The NBA criteria are those printed under the league's standings (paragraphs L.2.a to L.2.c), read on 2026-12-16.
The pages for 2021-22 to 2026-27 carry the same text, which shows today's rules and does not prove each past season's.
As a check, the places computed from results alone were compared with the postseasons of 2022 to 2026.
Every play-in and first-round pairing, and its host, matches in all five seasons. That covers places 1 to 10 in each conference.
Places 11 to 15 decide no game, so there is nothing local to check them against.

| Case | What happens |
|---|---|
| A tie for a division lead | Broken first, and used only to say who leads |
| Some of several tied teams separate | Those left start again from the first criterion |
| No games to compare by a criterion | It does not apply, and the next is tried |
| A margin is needed and a score is missing | The tie stands, marked unknown |
