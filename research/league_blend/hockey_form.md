# Do hockey forecasts overreact to recent surprises?

## Decision rule

Compare a single change to [v31](v31.csv) using the [hockey schedule
benchmark](density.md). Score regular seasons by start year, from two
earlier results including a win. Learn only after a complete date.
Require lower game-weighted half Brier and natural log loss in 1992–98
(continuous history from 1980) and separately on the pooled 1970–79 and
1999–2003 games, with fresh histories for each transfer period. Require
both gains with season restarts and with continuous history. Also require
no net loss of correct picks across main and transfer games combined
under either history, sharing credit among joint favorites.

Report 2010–15 separately (history from 2005), check 1917–49 as a stress
test and inspect games [after swings](swing.md). These historical games
have appeared in earlier studies. Keep the rule fixed on evaluation.

## Development

On 1950–69, 1980–91 and 2005–09, compare season records, venue, previous
matchup probabilities, raw and capped margins, and results relative to
forecasts over several windows and decay rates. A small correction
against recent surprises reduced both losses in all three periods under
both histories. Selection makes these gains optimistic.

Use the [basketball surprise measure](surprises.md) on games eligible
for forecasts. Divide the home margin by half the league's earlier root
mean square margin, clip to ±1 and subtract the v31 home win probability
minus its away win probability. Include the existing rest adjustment.
Record the negative of that error for the visitor. Keep 85% of the
previous season-to-date total per game and add the day's errors together.
Start each season at zero. Once both teams have a total, add 0.01 times
the away total minus 0.01 times the home total to the decisive home win
log odds, bounded to ±0.20. Keep draw probabilities, controls and v31
updates unchanged.

## Results

**Keep v31.** In the main sample, half Brier improved in five of seven
seasons under each history. In the transfer sample with restarts, half
Brier improved in five of 15 seasons and log loss in four. The largest
setback came in the 1970s. Across main and transfer games combined,
the trial lost 18 correct picks with restarts and gained five with
continuous history.

| NHL seasons | History | Games | Half Brier, v31 → trial | Log loss, v31 → trial | Favorites changed | Net correct picks |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.2896922 → 0.2896175 | 0.9599991 → 0.9598009 | 87 | −1 |
| 1992–98 | Continuous | 7,029 | 0.2878408 → 0.2878072 | 0.9553996 → 0.9553231 | 86 | +1 |
| 1970–79 | Restart | 6,687 | 0.2742372 → 0.2743112 | 0.9308113 → 0.9310132 | 59 | −8 |
| 1970–79 | Continuous | 6,735 | 0.2697092 → 0.2697097 | 0.9174653 → 0.9174409 | 38 | +2 |
| 1999–2003 | Restart | 6,051 | 0.2897518 → 0.2897218 | 0.9594227 → 0.9593058 | 71 | −9 |
| 1999–2003 | Continuous | 6,066 | 0.2879850 → 0.2879517 | 0.9550671 → 0.9549546 | 61 | +2 |
| Pooled transfer | Restart | 12,738 | 0.2816072 → 0.2816318 | 0.9444027 → 0.9444532 | 130 | −17 |
| Pooled transfer | Continuous | 12,801 | 0.2783695 → 0.2783540 | 0.9352837 → 0.9352175 | 99 | +4 |
| 2010–15 | Restart | 6,838 | 0.2444156 → 0.2443357 | 0.6862555 → 0.6860910 | 117 | +1 |
| 2010–15 | Continuous | 6,870 | 0.2422474 → 0.2422484 | 0.6773549 → 0.6773665 | 144 | +22 |
| 1917–49 | Restart | 4,974 | 0.2845151 → 0.2845680 | 0.9489597 → 0.9491000 | 53 | +9 |
| 1917–49 | Continuous | 5,055 | 0.2826737 → 0.2826631 | 0.9453849 → 0.9453573 | 50 | +1 |

Paired 95% intervals from 20,000 whole-season resamples include zero
for both probability changes on the main and transfer samples under
each history. On the 2,315 transfer games after a swing, both losses
fell under both histories, but correct picks fell by one with restarts
and two with continuous history. The modern continuous comparison
gained 22 picks while both probability losses rose slightly.

### Would a smaller correction pass?

No uniform reduction fixes the transfer result with restarts. The
[mean derivatives](hockey_form.csv) at v31 are positive for half Brier
(+0.00000773) and log loss (+0.00000732) when mixing the two forecasts.
Both losses are convex on this segment. When scaling the final log-odds
shift directly, log loss is also convex with fixed draw probabilities,
and its initial derivative is positive (+0.00000647). The [calculation](paired.py)
checks that realized probabilities stay above the scoring floor.

## Reproduction

Run from the repository root with the [pinned inputs](sports.py).
The [replay](hockey_form.py) checks both controls, the draw probability,
the adjustment bound, and the [aggregate results](hockey_form.csv).

```sh
python -m research.league_blend.hockey_form --development
python -m research.league_blend.hockey_form --check
```
