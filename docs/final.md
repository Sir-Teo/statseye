# Where a season ends

[Every horizon from one place](horizons.md) · [Tomorrow](tomorrow.md) · [Seasons](seasons.md) · [The application](application.md) · [Module](../src/statseye/engine/season/final.py) · [Tests](../tests/test_engine_season_final.py)

The season and the postseason were answered one question at a time, and the most complete answers the engine had were not shown anywhere: each team's chance of each place, who meets whom in each tie, how long a series lasts, and what is certain whatever happens. This gathers them, for every team at once, from the same simulated seasons as every other answer of a selection.

```python
from statseye.engine.season.horizons import future

f = future(app, cutoff="2026-04-01T17:00:00Z", draws=4_000, seed=42)
f.table()        # each team's final record and places, and what is proved of them
f.postseason()   # each round: who reaches it, who meets whom in each tie, and how it goes
```

Here `app` holds the NBA season of 2025–26 from the local archive, as in [Every horizon from one place](horizons.md). The same answers are printed by

```bash
python -m statseye.engine.season app --nba 2026 --view final --select '{"cutoff": "2026-04-01T17:00:00Z", "draws": 4000}'
```

They are served at `/api/final?s=SELECTION` and shown on the application's **Ahead** page, below the week. The tests hold the Python answer, the API's, the command's and another application's to be the same.

## The table

`f.table()` has one row for each team, by group and then by the wins or points it is expected to end with. Each row says:

- **Now**: its record so far.
- **Left**: the games of the table it has still to play. A result that was put in is still counted here.
- **Final**: the mean of its final wins, or of its points in a table that goes by them, with its sampling error, and the range that holds the middle 90% of the seasons. No more than 5% of them end below the range, and no more than 5% above it.
- **Seed**: its chance of each place in its group.
- **Outcomes**: for each run of places, its chance in the seasons and what is proved of it.

The runs of places are what the competition names, such as the champion and the relegated places of a league, then first place. Where there is a bracket, two more come from it: the places that put a team straight into the round that makes up the field, and every place the bracket takes, play-in included. In the NBA those are places 1 to 6 and 1 to 10 of each conference. A named run that is the same as one of these is said once, by its name.

A chance is over the seasons in which the team has a place. Teams level on everything the rules look at have none in that season, and `unresolved` is the share of such seasons.

## What is proved

A chance of one in the seasons is not a proof. Each outcome is also worked out by [`season.certain`](seasons.md#ranking-and-certainty), from every way the games left can go, with no chance in it:

| `proof` | Means |
|---|---|
| `certain` | It finishes in those places, whatever happens |
| `impossible` | It cannot finish in them, whatever happens |
| `open` | Neither, or only a tie-break would settle it |
| `None` | Nothing is worked out, and `proof_why` says why |

For a run that starts at first place, `guarantee` is the fewest final wins that make it certain, and `best` is what the team ends with if it wins every game left.

A proof never disagrees with the seasons. Every season gives a team a place proved to be its own, and none gives it one proved out of reach. The tests check this at every stage of the invented league and on the NBA season in January and in April. They also check each guarantee: in every simulated season in which the team gets that many wins, it has the place.

Nothing is proved:

- in a table by points with more than 12 games left. Every way they can go is too many to count, and `proof_why` says so;
- of a named run whose places are not one after another;
- where who plays a game left is not yet known.

A result put in by a scenario is not used by the proof, which looks at every way that game can go. It can only say less, never something false.

## The postseason

`f.postseason()` has one entry for each round of the bracket, in order:

- **reach**: each team's chance of playing in it, the likeliest first. A team with none is left out. Their sum is how many teams play in the round.
- **ties**: each tie of the round, with the pairs likeliest to meet in it. For each pair: how often it meets there, with its sampling error; how often the side listed first wins the tie when it does; and how many games it takes them, with the chance of each number. `other` is how often a pair not listed meets there. A tie with a bye lists the one side that goes through.
- **so_far**: for a tie whose pair is known in every season, the games of it already played, and how many are under way.
- **lengths**: how many games a tie of the round takes.

`champion` is each team's chance of the title. A season that a tie leaves open is not counted, and `unresolved` says how many there are.

A pair is the one the season's own `matchup` tells. Two teams can meet in one tie of a round or another, never in two, so their chances in each tie add up to the chance they meet in that round.

## One future

The table, the postseason, the day, the week and every chance on every page are read from the same simulated seasons. The champion in the postseason is the one `f.team(team).champion` asks about, and a place in the table is the one `f.team(team).seed` gives. `table()["simulation"]` and `postseason()["simulation"]` name those seasons, and are the same as the forecast's.

## An example

The NBA season of 2025–26, as known on 1 April 2026 at 17:00 UTC, with 4,000 seasons and seed 42, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells. Every result here is an estimate made after the season, from the archive as it stood then. The West:

| Team | Now | Left | Final wins, middle 90% | First place | Places 1 to 6 | Places 1 to 10 |
|---|---|---:|---|---|---|---|
| OKC | 60–16 | 6 | 64.1 (62 to 66) | 76.8%. 65 wins make it certain | 100%, proved | 100%, proved |
| SAS | 57–18 | 7 | 62.4 (60 to 64) | 23.3% | 100%, proved | 100%, proved |
| LAL | 50–26 | 6 | 53.7 (52 to 55) | 0%, proved out of reach | 100%, proved | 100%, proved |
| DEN | 48–28 | 6 | 51.3 (50 to 53) | 0%, proved out of reach | 100%. 49 wins make it certain | 100%, proved |
| HOU | 46–29 | 7 | 50.9 (49 to 53) | 0%, proved out of reach | >99.9%. 49 wins make it certain | 100%, proved |
| MIN | 46–29 | 7 | 49.7 (48 to 52) | 0%, proved out of reach | 99.6%. 49 wins make it certain | 100%, proved |
| PHX | 42–34 | 6 | 44.9 (43 to 47) | 0%, proved out of reach | 0.5% | 100%, proved |
| LAC | 39–37 | 6 | 42.5 (41 to 44) | 0%, proved out of reach | 0%, proved out of reach | 100%, proved |

Of the outcomes the seasons put at exactly 0% or 100% that day, 77 in both conferences, 74 are proved. Denver is one of the other three: it is in the first six in every one of the 4,000 seasons, but a way the games can go leaves it seventh until it has 49 wins.

By 25 April the table was over, and all 90 outcomes were proved. The first round was under way:

| Tie | So far | First named wins it | Games, on average |
|---|---|---:|---:|
| East 1–8, DET v ORL | 1–1 | 74.5% | 6.0 |
| East 4–5, CLE v TOR | 2–1 | 61.2% | 6.2 |
| East 3–6, NYK v ATL | 1–2 | 37.4% | 6.2 |
| West 1–8, OKC v PHX | 2–0 | 98.6% | 4.7 |
| West 4–5, LAL v HOU | 3–0 | 94.4% | 4.9 |
| West 3–6, DEN v MIN | 1–2 | 41.2% | 6.2 |

Oklahoma City's chance of the title was 36.1% ± 0.8%, San Antonio's 23.4%, Boston's 17.5% and Detroit's 14%. None of these is graded here against what happened.

## How long it takes

On the same archive, with its simulated seasons already made and the full test suite running on the same machine:

| Step | Seconds |
|---|---:|
| The table, the first time for a season as known: 90 proofs in April | 0.18 to 0.41 |
| The table again, its proofs kept | 0.01 to 0.02 |
| The postseason | 0.01 |

The proofs are kept for each season as known, whatever the draws or the seed.

## What is not claimed

- No chance here is graded against what happened, and none is a claim about how good the seasons are. This page changes none of the provider's chances for a game.
- A proof is about the table as the rules declared here order it. Where a tie-break alone would decide, nothing is proved. A rule the engine does not hold, such as a coin toss or a play-off for a place, is not counted.
- `open` does not mean the seasons are unsure. A team can be at 100% in every season and still be open, as Denver was.
- The pairs listed for a tie are the likeliest four. The rest are counted together in `other`, never left out.
- A team's range is of the simulated seasons. It is not an interval around a true number of wins, and it does not widen for anything the provider did not say.
