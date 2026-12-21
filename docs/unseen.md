# What nobody here has looked at, and a test on it (v3.2, a plan)

[What the doubt did for the NBA](matched.md) · [Which seasons are here](coverage.md) · [Decision record](../research/decisions.md#december-21-2026--the-freeze-is-narrowed-to-e1) · [The code](../src/statseye/engine/season/unseen.py) · [Tests](../tests/test_engine_season_unseen.py)

**This is a plan. No result it is about has been read.** It waits for two things: that it is published, and that the owner decides to open the results. The code refuses to read them before that.

## What is on this machine

"Looked at" means that some study here has forecast, scored or fitted on the games. It was found by going through the code, saved results, logs and history for each file.

| | Seasons | Looked at |
|---|---|---|
| **NFL** | **1999 to 2009** | **No.** They are in the file of games, and every study that opens it begins later |
| NFL | 2010 and 2011 | Yes, play by play |
| NFL | 2012 to 2025, and 2026 to December 10 | Yes, game by game. Ranges of a season's wins were never counted |
| NBA | 2016–17 to 2021–22 | Yes, game by game |
| NBA | 2022–23 to 2025–26 | Yes, also as whole seasons |
| NBA | 2026–27 | Closed for E1 |
| Soccer | Five leagues of 2017–18 | Yes, as whole seasons |
| Soccer | 22 divisions, 2019–20 to 2026–27 | Yes, match by match |
| Soccer | World Cup 2018, Euro 2016 | Yes, play by play |
| Tennis | Points of 2010 to 2015, tour matches to 2026 | Yes |
| College football | The seasons the NFL model was tried on | Yes |
| Hockey | Part of December 2026 | Yes. It is no whole season |

So one set is left: eleven NFL seasons. They serve once. After this test, a new one takes seasons that are not here yet, and fetching them is a decision of its own.

**They are unseen by the studies, not unknown.** How these seasons ended is public, and whoever writes a plan may remember some of it. So no number in this plan is new.

## The question

Over four NBA seasons a forecast was nearer when each team's strength was drawn once for a whole season, from the rating filter's own doubt about it. Nearly all of the gain came from all games of a team sharing that doubt. Those seasons had been looked at before.

**Does it hold in another sport, on seasons no study has read?**

## What is set side by side

| | |
|---|---|
| `as rated` | each strength is taken as the filter rates it |
| `apart` | the doubt is in the chance of each game, and each game is played by itself |
| `shared` | each strength is drawn once for a season, from the same doubt |
| `alike` | every team is as good as every other. It is told beside the rest and decides nothing |

All read the same random numbers. The rating rule is the one [the repository has for the NFL](../research/universal/plan.md), written down on December 14 for the seasons from 2012: a margin spreads by 14 points, home is worth 2, and a game ends level within 0.07 points. The filter is the one the NBA has, and nothing is fitted.

## What is counted

- **The seasons:** 2000 to 2009, ten of them. 1999 only starts the ratings.
- **When it is asked:** before the first game of each of the 17 weeks. Only games of earlier weeks are known.
- **What is asked:** how many games each team will have won in the regular season, a tie as half of one. That is 5,406 ranges.
- **The measure:** the ranked score in games, as before. Lower is nearer. The ranges of a season are averaged, and a season is one observation.

| | What is compared |
|---|---|
| the doubt | `as rated` less `shared` |
| that it is shared | `apart` less `shared` |

**The rule.** For each comparison, a 95% t-interval is taken over the ten seasons.

- Sharing the doubt *helped* if **both** intervals are above nothing.
- It *hurt* if the first is below nothing.
- Anything else *cannot be told*.

Both have to pass, so nothing is allowed for there being two. One that passes alone is told and is not the result.

**The luck of drawing.** The result is of 4,000 seasons drawn with seed 42. If seed 43, 44 or 45 gives another verdict, it cannot be told.

Told beside it: how often the 80% ranges held, each season by itself, and the four parts of a season.

**What is left out:** nothing. If the file is not the one named here, a season is not whole, or a score does not give its result, nothing is counted.

## Can this rule tell?

It was tried on 100 invented studies in each of five worlds. They use the real schedule with invented results.

| The teams are | Helped | Cannot be told | Hurt | What the doubt did | What sharing did |
|---|---|---|---|---|---|
| as far apart as the filter takes them to be | 94% | 6% | 0% | +0.015 | +0.014 |
| three quarters as far | 44% | 56% | 0% | +0.012 | +0.007 |
| half as far | 4% | 96% | 0% | +0.009 | +0.000 |
| all alike | 0% | 100% | 0% | +0.005 | −0.008 |
| as far, but their strengths are told outright | 0% | 11% | 89% | −0.014 | −0.011 |

- **It rarely finds what is not there.** Where sharing makes no difference it said "helped" in 4 of 100.
- **It can miss what is there.** That happens if NFL teams are closer together than the filter takes them to be. "Cannot be told" would then be no evidence against it.
- **What it can find is small.** A team plays 16 games and not 82, so the gain to expect is about 0.015 games of 0.93. For the NBA it was 0.15 of 2.6.

These trials drew 1,000 seasons with one seed. Other rules were tried on them before this one was fixed. Nearer in nine seasons of ten was right 60% of the time in the first world, so it was dropped.

**What I expect,** written down so that it can be seen to be wrong: it helped, by 0.01 to 0.02 games, and mostly in the first half of a season.

## What it takes to run

1. This page and the code are pushed. The commit is named in the result.
2. The owner's decision, in a file that names this plan: `0c7a3e8ff0cc28af4e642f5b2b8bb70f10847cf1de64c4d56f13e08034186dea`.

That name covers the plan, the schedule and the code of the module. If any of them changes it is another plan. The run is also refused if any code or this page differs from what was pushed. That the results were opened is written down before they are read.

```bash
python -m statseye.engine.season.unseen --plan
python -m statseye.engine.season.unseen --worlds 100
python -m statseye.engine.season.unseen --decision FILE --published COMMIT --into .archives/unseen-v3.2
```

## What follows from it

| The verdict | What it would mean |
|---|---|
| Helped | It held in two sports, once on unseen seasons. A strength with one doubt for all of a team's games is then the base for the other sports |
| Cannot be told | The NBA's result stands as development, and the base is not settled |
| Hurt | It does not carry over as it is. The size of the doubt has to be learned for each sport before anything is built on it |

Whatever it is, no forecast that anybody sees is changed by it.

## What will not be claimed

- That it holds in every sport, or in the NFL of today, which plays 17 games.
- That the doubt is of the right size. No other size is tried.
- Anything of who wins a game, the playoffs or the title.
- Anything against a price. The file has none for how many games a team wins.
- That the schedule was known just so. The file has it as it was played in the end, with games that were moved in 2001, 2005 and 2008. That is the same for all four ways.
