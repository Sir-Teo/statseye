# Held together

[Every horizon from one place](horizons.md) · [Where a season ends](final.md) · [Tomorrow](tomorrow.md) · [The application](application.md) · [Module](../src/statseye/engine/season/together.py) · [Tests](../tests/test_engine_season_together.py)

A forecast that gives a team its title chance, its games of the week and its place in the table from three separate calculations can say three things that cannot all be true. Here they come from one world: every answer of a selection is read from the same simulated seasons. A game the home side wins in one season is a win in that season's table, and the table sends that season's teams into its bracket.

That is a claim, so each selection checks it, in every simulated season, and says where its answers are kept apart on purpose.

```python
from statseye.engine.season.horizons import future

f = future(app, cutoff="2026-01-15T17:00:00Z", draws=4_000, seed=42)
f.together()    # each check, whether it holds, and what was looked at
```

The same is printed by `app --view together`, served at `/api/together?s=SELECTION` and shown at the foot of the **Ahead** page, under the heading "Held together". The tests hold the Python answer, the API's, the command's and another application's to be the same.

## What is looked at

| Check | Holds when |
|---|---|
| `wins` | In every season, each team's wins are its wins so far and the games left that it wins in that season, and the same for draws |
| `places` | In every season with no team level with another on everything the rules look at, each place of a group is one team's |
| `bracket` | In every season the bracket is played, each tie is played by whoever its table places and its earlier ties send, and won by one of the two |
| `games` | Each game left is won in the seasons about as often as its chance says: the largest gap, in standard errors, is no larger than chance alone would give one time in 1,000, for that many games |
| `next` | For each game under way, what may come next, weighted by its chance, adds up to the home side's chance now, and that is the chance the seasons play the game by |
| `players` | Never checked as one: the frozen per-game player forecasts are [apart from the seasons](players.md) |

Each check says `holds`, `does not hold`, `apart` or `not asked`, with what it looked at or why not. `holds` is false where any check does not hold. The checks are of the selection's own seasons: `Forecast.given` narrows them to some, and each of those is one of them.

- **Apart** is on purpose. Players come from another model, and nothing joins them to the seasons. A provider that draws each season's own strengths plays a game by the strengths drawn. Where it gives no law over all of them, as `Strengths` with an `error`, the `games` check is apart. With [the doubt about each team kept](seasons.md#keeping-the-doubt-about-each-team) a game's chance is over all of them, which is how often the seasons have it, so the check judges it as any other.
- **Not asked** has a reason: no table, no bracket, no game left, no game under way, no frozen forecasts given.

## Every check can fail

The checks would be worth nothing if they could not fail, so the tests break each part of a world on purpose and see that its check says so. They:

- give a team a win it did not have in one season, or a draw;
- put two teams in one place;
- send a team into a tie that its table did not send;
- give a tie to a team not in it;
- say a game is won one time in a hundred while the seasons play it as before;
- reverse a live chance the seasons play by.

## An example

The NBA season of 2025–26, as known on 15 January 2026 at 17:00 UTC, with 4,000 seasons and seed 42, rebuilt after the season from the archive, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team), which `--exact` tells:

| Check | Here | What was looked at |
|---|---|---|
| Wins | Holds | 4,000 seasons, 30 teams, 628 games left |
| Places | Holds | 4,000 seasons with no team level with another on everything the rules look at |
| Bracket | Holds | 4,000 seasons whose bracket no tie leaves open, 21 ties |
| Games | Holds | 628 games; the largest gap is 3.04 standard errors, and past 4.80 chance alone gives one time in 1,000 |
| Next | Not asked | No game is under way at this time |
| Players | Not asked | No frozen per-game player forecasts were given |

The archive holds no plays for games under way that evening, so the `next` check is shown on the invented league instead. With both semifinals' second games under way, the chance after each possible next possession, weighted by its chance, comes to 48.17% and 8.84% for the home sides. Those are their chances at that moment, and the chances the seasons play them by, to within 10⁻¹⁶.

Asked as of 01:30 UTC on 16 January, the archive refuses to simulate at all, because one game's start had passed with nothing heard of it. Nothing is checked then, and the reason is given.

## How long it takes

On the same archive, its seasons already made: 0.03 seconds for all the checks in January, with 628 games left, and 0.01 seconds in April.

## What is not claimed

- That the world holds together says nothing of whether it is right. No chance here is graded against what happened.
- The `games` check is a test of sampling, so a world that holds can, rarely, be told it does not, and a small fault can go unseen in it. The `wins`, `places`, `bracket` and `next` checks are exact.
- A team's place is checked to be one team's, not to be the place its rules give it. The [seasons' own tests](seasons.md) hold the ranking rules.
- Nothing joins a player to a game. Where the frozen player model and the seasons say different things of the same game, both are shown, as two models.
