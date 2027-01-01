# How close were the NBA picks that changed in v34?

The [season record adjustment](basketball_standings.md) reduced both
probability losses in the 2023–26 NBA replay but picked fewer winners.
**Every new favorite in those games had less than a 53.5% chance of
winning.** The errors on the changed picks increased both losses. When
the favorite stayed the same, better estimates outweighed those errors.

| NBA seasons ending | History | Games | Changed favorites | Correct among changes, v33 → v34 | Expected correct at v34 | Highest new favorite |
|---|---|---:|---:|---:|---:|---:|
| 2017–22 | Restart | 7,046 | 50 | 21 → 29 | 25.26 | 52.38% |
| 2017–22 | Continuous | 7,056 | 45 | 13 → 32 | 22.80 | 52.38% |
| 2023–26 | Restart | 4,912 | 40 | 23 → 17 | 20.24 | 53.47% |
| 2023–26 | Continuous | 4,920 | 25 | 17 → 8 | 12.66 | 52.10% |

Expected correct sums the probabilities assigned to the new favorites
on the games where the favorite changed. With continuous history,
the average new favorite had a 50.67% chance in development and 50.62%
in evaluation. The model gave the new favorites almost the same
chances, yet they won 32 of 45 games in the first period and eight of
25 in the second. The small number of changes and the use of the first
period to develop the rule make the observed win rates hard to generalize.
These numbers alone cannot establish why any team lost.

## Contributions to the change in probability error

For each group, sum the changes in error across its games and divide by
all games in the row's history. Adding the two columns for each metric
recovers the full change from v33 to v34 up to rounding. Negative values
mean lower error.

| NBA 2023–26 | Half Brier, changed | Half Brier, same | Log loss, changed | Log loss, same |
|---|---:|---:|---:|---:|
| Restart | +0.0000013 | −0.0002168 | +0.0000025 | −0.0005495 |
| Continuous | +0.0000159 | −0.0002058 | +0.0000318 | −0.0005193 |

## Reproduction

The [paired replay](standings_picks.py) uses the same [local inputs](README.md)
and scoring cutoffs as v34 and checks its evaluation rows against the
[original comparison](basketball_standings.csv). It starts in 2017,
withholds each complete date and excludes the 2026–27 NBA. The histories
overlap. This [breakdown](standings_picks.csv) is retrospective.

```sh
python -m research.league_blend.standings_picks --check
```
