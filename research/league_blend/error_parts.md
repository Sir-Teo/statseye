# Where Blend gains and loses on half Brier

Blend v19 had lower half Brier and log loss than both Quick and
Adaptive in every sport with season restarts. Carrying history across
seasons left three exceptions. In each one, the draw estimate helped
slightly, but the gap between the teams’ win probabilities cost more.

This replay uses the [eight-sport split](sports.md#reproduce) across
ten competitions. The [433-season archive](archive.md) covers a different
sample. Both use historical data that have figured in earlier studies.

## Three exceptions with continuous history

Each number is Blend minus the named control. Positive loss differences
favor the control. Positive pick differences favor Blend.

| Sport | Control | Games | Draw term | Win gap term | Half Brier | Log loss | Correct picks |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| American football | Quick | 2,895 | −0.0000003 | +0.0001847 | +0.0001845 | +0.0003903 | +2 |
| Soccer | Quick | 4,116 | −0.0000573 | +0.0001957 | +0.0001385 | +0.0002838 | +2 |
| Australian football | Adaptive | 1,359 | −0.0000001 | +0.0002137 | +0.0002137 | +0.0006364 | −4 |

In American football and soccer, Blend picked two more winners than
Quick even as both probability losses rose. Australian football is
the only case here where the same control beat Blend on all three
measures. The [rare draw trial](rare_draws.md) improved Australian
football draw probabilities but left the continuous half Brier slightly
higher. Increasing confidence in [handball favorites](handball_confidence.md)
also missed the decision rule. Neither trial changes v19.

## Pooled results

Each game has equal weight within its history. The two histories
overlap and score different numbers of early games.

| History | Games | Model | Draw term | Win gap term | Half Brier | Log loss | Correct |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Restart | 33,720 | Quick | 0.036556 | 0.214535 | 0.251091 | 0.774826 | 58.04% |
| Restart | 33,720 | Adaptive | 0.036457 | 0.215332 | 0.251789 | 0.776079 | 57.96% |
| Restart | 33,720 | Blend | 0.036274 | 0.213332 | 0.249605 | 0.761178 | 58.31% |
| Continuous | 34,043 | Quick | 0.036333 | 0.210269 | 0.246603 | 0.753939 | 59.30% |
| Continuous | 34,043 | Adaptive | 0.036349 | 0.211717 | 0.248065 | 0.757334 | 58.84% |
| Continuous | 34,043 | Blend | 0.036326 | 0.209691 | 0.246017 | 0.752648 | 59.30% |

With restarts, Blend gained 91 correct picks over Quick and 116 over
Adaptive. With continuous history, Blend tied Quick and gained 153.5
over Adaptive. Tied top choices share credit. Each control assigned zero
probability to 20 actual draws with restarts. Blend did so zero times.
With continuous history all three avoided that error. Log loss uses
natural logs and floors the observed probability at 10⁻⁹.

We drew 20,000 paired samples of the ten competitions with replacement,
keeping each competition’s games together. The middle 95% of half Brier
differences against Quick ranged from −0.002034 to −0.001102 with
restarts and from −0.001007 to −0.000203 with continuous history. For
correct picks the ranges were −0.07 to +0.64 and −0.17 to +0.26
percentage points respectively. Both pick intervals include zero.
These ranges describe sensitivity to the mix of competitions.

## How the split works

Let H, D and A be the probabilities of a home win, draw and away win.
Let T equal one for a draw and zero otherwise. Set s to +1 for a home
win, 0 for a draw and −1 for an away win.

```text
half Brier = 0.75 × (D − T)² + 0.25 × (H − A − s)²
```

The home and away forecast errors sum to the negative of the draw
error. Their difference is H − A − s. This gives an exact split before
rounding. H − A uses unconditional probabilities. Changing D alone while
holding conditional winner odds fixed also changes H − A for uneven
matchups. The terms tell us where the error appears, without identifying
which model adjustment would fix it.

## Reproduce

Follow the [local setup](sports.md#reproduce). The [replay](error_parts.py)
scores each date before learning its results. It checks the two terms
against every game score and verifies Blend against [v19](v19.csv) for
every sport and history. The command prints the paired intervals and
checks the [scores by model and sport](error_parts.csv).

```sh
python -m research.league_blend.error_parts --check --workers 5
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
