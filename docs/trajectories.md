# From the next action to the champion

[Engine guide](unified.md) · [Seasons](seasons.md) · [From a possession to the title, runnable](../examples/possession_to_title.py) · [Possessions and other units](units.md) · [Trajectories](../src/statseye/engine/trajectory.py) · [Stories](../src/statseye/engine/season/story.py) · [Tests](../tests/test_engine_trajectory.py)

A policy says what may come next in a game and with what chance. The runtime draws one, the sport's rules check it, and it asks again until the rules say the game is over.

```python
from statseye.engine.rules import BASKETBALL_RULES
from statseye.engine.trajectory import Attack, Possessions, play

policy = Possessions(Attack(two=0.38, three=0.12, lost=0.13), Attack(two=0.36, three=0.12, lost=0.14))
told = play(BASKETBALL_RULES, policy, event, actions=recorded, seed=7)

told.state.home, told.state.away      # a final score the rules allow
told.units().rates()                  # the same possessions code as for a real game
told.replay() == told.state           # worked out again from the actions alone
policy.law(told.begun).wins()         # the exact chance from where it stood
```

`recorded` is a game's actions so far. Leave it out to play a whole game.

| Policy | One step | Exact law | Left out |
|---|---|---|---|
| `Possessions` | A try at scoring, a rebound, or who opens a period | Every final margin | Fouls, free throws, timeouts, playing for the last shot |
| `Minutes` | The next goal, or the end of a half | Every final score | Extra time, goals in added time |
| `Points` | One point in tennis | Who wins | Any change in a player during the match |

**The numbers in a policy are supplied.** None is fitted to results, so a policy shows what follows from its numbers and nothing about a real team. Subclass `Policy` to write another.

## What is guaranteed

- **Only legal actions.** A choice the rules do not allow is an error. It is never dropped, and its chance is never given to the others.
- **An end.** A policy that goes on for ever is stopped with an error. No unfinished game is returned as finished.
- **The same game every time.** Each step takes one random number named by the seed, the event, the draw and the step.
- **Never mistaken for history.** Made-up actions carry `simulated` in `groups` and have no time of arrival. A ledger refuses them.

`policy.law(state)` is worked out exactly, with no sampling. At every step its chances equal the average over what may come next, which the tests check to 12 decimals.

## A whole season, action by action

```python
from statseye.engine.season import synthetic
from statseye.engine.season.story import Attacks, stakes, tell

season = synthetic.four()
attacks = Attacks({team: Attack(0.37, 0.12, 0.13) for team in season.competition.ids}, home=0.015)
future = season.simulate(2_000, provider=attacks)

path = future.path(future.first_draw(future.team("corran").champion))
story = tell(path)
story.game("final | game 3").units().level("possession")
story.check()       # []
```

A path says who won each game and by how much. `tell` plays out every one of those games. It draws whole games from the policy until one ends that way. For a score too rare to wait for, it draws each step given that score, by the exact chance of still reaching it. Both give the policy's own distribution given the result, and `guided` says which was used.

`story.check()` then forgets the path. It reads each result off the actions and has the competition's own rules make the table, the bracket and the champion, with a provider that refuses to decide any game. An empty list means they agree.

`recorded={fixture: actions}` goes on from a game under way. The actions must be of that fixture, and it must be under way in the season.

`story.coherent` is true when the season's chances are the policies' own, for every margin or score the season tells apart and from where each game stood. With another provider the season says who won, and the policy only how it may have gone. The soccer league example is such a case: its provider counts goals as Poisson, and the policy allows one goal a minute.

## What one possession does to the title

```python
from statseye.engine.trajectory import prospects

policy = attacks.policy(matchup)
now = policy.begin(BASKETBALL_RULES, recorded)
endings = {"now": policy.law(now), **{p.label: p.law for p in prospects(BASKETBALL_RULES, policy, now)}}

for stake in stakes(season, fixture, endings, lambda f: f.team("corran").champion, provider=attacks):
    print(stake.name, stake.wins, stake.probability, stake.change.delta, stake.change.standard_error)
```

`prospects` lists what may come next, how likely each is, and how the game ends after it. `stakes` plays the rest of the season on from each, with the same luck in every other game. Weighted by their chances, the title chances after each add up to the title chance now.

A game under way needs the season to list it as `in_progress`. With one possession the change in a title chance is small, so give enough `draws` for `standard_error` to be smaller still, or `exact=True` when few games are left.
