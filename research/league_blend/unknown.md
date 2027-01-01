# Draws when the sport is unknown

**Keep the change for Other with automatic draws.** It improved the
three probability scores in both histories. Every historical top pick
in the eight-sport comparison stayed the same, including ties.
The largest gains came in short histories, with weaker performance
on the first actual draw. Choose the named sport when it is available.

## Decision rule

Test only the **Other** sport setting with automatic draws in experimental
Blend. Use the [v9](openings.md) forecasts as the control. Leave the
explicit draw modes, named sports, Quick, Adaptive and the odds of the
two teams relative to one another unchanged. Every forecast uses only
earlier dates in that competition. Every first draw must have positive
probability.

Use the [generic comparison](sports.md#when-the-sport-is-unspecified),
including both tennis tours, with promotion disabled. Start scoring at
two earlier results including at least one decisive result. Compare
33,720 games with independent season restarts and 34,043 with continuous
history from the start of development. Require lower game-weighted
half Brier, log loss and binary Brier for the draw in each history,
with no decrease in correct picks across the eight sports combined
in either history. Share credit among tied favorites. Report every
sport separately, including losses. Reproduce the original aggregate
half Brier at six decimals.

Also require lower half Brier and log loss in the [simulated leagues](plan.md)
on seeds 600–647 and separately 1200–1391. Score from 20 earlier games
including a win. Report stable leagues, games in the first five appearances
after known shifts, first draws and top picks. Use no labels when fitting.
These simulations and archives have appeared in earlier research. No
retuning on these results. Treat all evidence as retrospective.

## Development and method

The generic starting rate of 10% with the weight of 32 games left too
much probability on draws in competitions with very few ties. We used
the development seasons in [the existing splits](sports.py) and simulated
seeds 0–47 to compare faster decay before the first draw, weaker prior
weights, and mixtures of two or three starting rates. Two rates helped
on aggregate but tended to overreact to the first draw. The third
component allows for sports with an intermediate draw rate. Both hockey
and handball still lost ground on development restarts.

Use three equally likely beta distributions for the draw rate. Their
means are 0.5%, 10% and 25%, each with the weight of 80 results. For
component a in {0.4, 8, 20}, after d draws in n results its posterior
mean is (a + d) / (80 + n). Weight those means by the evidence for
each component, proportional to

    B(a + d, 80 − a + n − d) / B(a, 80 − a)

where B is the beta function. Apply the same matchup adjustment and
the same gradual handoff to Quick and Adaptive as before. This approach
can reduce the chance of a tie without driving it to zero, even when
the league starts with a long run of decisive results.

## Evaluation with sport labels withheld

Lower scores are better for all three measures. Half Brier covers all
three outcomes. Draw Brier measures only whether the game ended level.
Log loss floors the realized probability at one in a billion for scoring.
The two histories overlap.

| History | Games | Half Brier, v9 → v10 | Log loss, v9 → v10 | Draw Brier, v9 → v10 | Correct picks in both |
|---|---:|---:|---:|---:|---:|
| Restart | 33,720 | 0.2507922 → 0.2506144 | 0.7696550 → 0.7649608 | 0.0488568 → 0.0486174 | 58.01% |
| Continuous | 34,043 | 0.2464904 → 0.2464901 | 0.7539019 → 0.7537139 | 0.0484338 → 0.0484336 | 59.25% |

With season restarts, half Brier fell from 0.274277 to 0.273028 in
the 905 games with 2–19 earlier results and from 0.264331 to 0.263362
in the 3,823 games with 20–99 earlier results. After 100 results, it
fell from 0.248274 to 0.248234. All continuous evaluation games already
had at least 100 earlier results.

**First draws were harder to predict.** In the 19,667 restart games
without an earlier tie, draw Brier fell from 0.001211 to 0.001034. Among
the 20 that actually ended level, log loss rose from 2.943 to 4.164.
All received a positive probability of a draw. The second comparison
selects games by their result. Use all eligible games to judge the
forecast. There were no first draws in the continuous evaluation.

The table shows changes in losses multiplied by one million. Positive
values indicate higher error. The sport labels are used only here for
grouping. [Individual scores](v10-generic.csv) retain the same sport
order as the [named benchmark](v9.csv).

| Sport | Restart Δ half Brier | Restart Δ log loss | Continuous Δ half Brier | Continuous Δ log loss |
|---|---:|---:|---:|---:|
| American football | −471.7 | −14,700.6 | +1.5 | +364.9 |
| Australian football | −481.5 | −8,204.5 | −3.5 | −53.6 |
| Baseball | −35.4 | −4,745.9 | +0.1 | −314.8 |
| Basketball | −149.1 | −7,620.2 | −0.4 | −297.6 |
| Handball | +51.9 | +1,770.0 | −2.9 | −14.2 |
| Ice hockey | +134.6 | +693.9 | ≈0 | ≈0 |
| Soccer | −901.3 | −4,252.8 | −0.3 | −1.2 |
| Tennis | −73.8 | −4,354.3 | −0.8 | −654.3 |

Resampling whole sports 20,000 times gave paired 95% intervals for the
half Brier change of −0.000465 to +0.000004 with restarts and −0.00000093
to +0.00000016 with continuous history. Both include zero. The log loss
intervals were −0.007948 to −0.001956 and −0.000391 to +0.000031.
These intervals reflect the mix of eight sports. They cannot establish
performance on a new sport. In particular, half Brier was still lower
using [named sports](openings.md) in each pooled comparison.

## Simulated leagues

The two evaluation sets had lower losses overall, with one fewer correct
pick in each. Four forecasts changed their top choice on seeds 600–647
and nine on seeds 1200–1391. The benefit was concentrated in the first
100 results.
The largest set had a paired 95% interval of −0.000379 to −0.000255
for half Brier, resampling whole seeds. These simulations share the
same assumptions about draw frequency.

| Seeds | Games | Half Brier, v9 → v10 | Log loss, v9 → v10 | Change in correct picks |
|---|---:|---:|---:|---:|
| 0–47, development | 16,128 | 0.279313 → 0.279052 | 0.947469 → 0.945597 | −1 |
| 600–647 | 16,128 | 0.279645 → 0.279317 | 0.949170 → 0.947195 | −1 |
| 1200–1391 | 64,512 | 0.280760 → 0.280444 | 0.951617 → 0.949589 | −1 |

The change helped in stable leagues but **both losses rose after abrupt
strength changes**. The table isolates the first five games of a team
after the simulated shift. Simulation labels are used only to score the
predictions. Just one first draw occurred after scoring began across
these simulations, in seeds 600–647. Log loss on it rose from 2.854 to
4.394. Most first draws had already happened during training.

| Seeds | Stable games | Stable half Brier | Games after a shift | Half Brier after a shift | Log loss after a shift |
|---|---:|---:|---:|---:|---:|
| 0–47 | 8,064 | 0.280413 → 0.280177 | 427 | 0.275548 → 0.275973 | 0.934657 → 0.936317 |
| 600–647 | 8,064 | 0.282996 → 0.282695 | 431 | 0.283978 → 0.284227 | 0.962373 → 0.963319 |
| 1200–1391 | 32,256 | 0.284812 → 0.284468 | 1,726 | 0.271309 → 0.271779 | 0.922506 → 0.924025 |

## Wider historical comparison

As an additional diagnostic, use the [original 213 seasons](plan.md)
from 13 competitions, setting the sport to Other and disabling promotion.
The opening groups restart each season. The two longer histories score
after 20 prior results including a win. All four rows use overlapping
archives, including development games.

| History | Games | Half Brier, v9 → v10 | Log loss, v9 → v10 | Change in correct picks |
|---|---:|---:|---:|---:|
| 2–19 prior results | 3,562 | 0.276424 → 0.274415 | 0.884834 → 0.862897 | 0 |
| 20–99 prior results | 16,822 | 0.266999 → 0.265872 | 0.849523 → 0.832298 | −3 |
| Two seasons | 150,712 | 0.248476 → 0.248376 | 0.758988 → 0.755959 | −2 |
| Continuous | 153,053 | 0.247083 → 0.247063 | 0.753001 → 0.752524 | −2 |

With continuous history, both scores improved in 11 of 13 competitions
when counted separately by metric. The paired interval for half Brier
was −0.000057 to −0.000008. Excluding MLB, half Brier still fell from
0.248743 to 0.248715. All 45 first draws in the two opening groups had
positive probability, but their average log loss rose from 2.710 to 3.581.

## Reproduce

Use the [local setup](sports.md#reproduce) and [213-season inputs](README.md#reproduce-the-comparison).
Run the [paired checks](unknown.py) and the [standard benchmark](sports.py)
from the project root. The named sports reuse the v9 snapshot. The
historical comparisons hold the same date back for both forecasts,
verify Quick and Adaptive, check the conditional odds and require
positive probabilities for all outcomes in Other with automatic draws.

```sh
python -m research.league_blend.unknown --check --workers 4
python -m research.league_blend.unknown --archive --workers 4
python -m research.league_blend.sports --version v10 --generic --by-league --check --workers 4
python -m research.league_blend.sports --version v10 --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
