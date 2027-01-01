# Opponent strength over a year of tennis

## Decision rule

Compare the following fixed adjustment with [v5](draws.md) using the same
[paired replays](sports.py). Use 2025 ATP and WTA matches for development
and 2026 for evaluation. Test both a fresh season and a continuous history
from 2025. Require lower game-weighted half Brier and log loss for tennis
across both tours in each history. Review each tour and changes in top picks,
including any losses. Keep the other seven sports, draw probabilities and
both input models unchanged. Use no further tuning on the evaluation games.

For each returning player in a neutral match, sum the Elo ratings of earlier
opponents at the time they were faced in the last 365 days. Divide by the
number of such matches plus two, equivalent to including two average opponents.
Add a quarter of the difference between players to v5 decisive log odds,
bounded to ±0.25. Use only earlier dates, taking the same pre-date snapshot
for all matches on one day. Ratings are the ones already used in [v4](schedule.md)
for opponents in the last ten days. The longer window overlaps that signal.
Competition, court surface, odds and later opponent results are excluded.
Both players must have at least one earlier appearance in the file.

Development included trials with player Elo, iteratively refitted opponent
ratings, appearance counts, opponents from the last 12 matches, and records
of wins and losses separately. The longer record at the time of play reduced
both losses on each tour in 2025 and gained eleven picks combined. A year
limits stale observations when carrying history forward. The 2025 development
set cannot establish the effect of crossing a season boundary. These archives
have been used in earlier work. This is a retrospective test.

## Evaluation results

**Both losses fell on both tours under both standard histories.** The
continuous ATP log loss gain was very small and nine fewer ATP favourites
won there. WTA accounted for most of the improvement in probability scores.
Tied picks split credit. These two histories contain many of the same games.

| History | Sample | Games | Half Brier, v5 → v6 | Log loss, v5 → v6 | Change in correct picks |
|---|---|---:|---:|---:|---:|
| Season restarts | ATP | 2,808 | 0.228171 → 0.228063 | 0.648089 → 0.647964 | +1 |
| | WTA | 2,702 | 0.219819 → 0.219304 | 0.628420 → 0.627221 | +9 |
| | **Tennis** | **5,510** | **0.224075 → 0.223768** | **0.638444 → 0.637792** | **+10** |
| | All eight sports | 33,720 | 0.249764 → 0.249714 | 0.761580 → 0.761473 | +10 |
| Continuous | ATP | 2,810 | 0.220337 → 0.220240 | 0.630954 → 0.630935 | −9 |
| | WTA | 2,705 | 0.213756 → 0.213389 | 0.614571 → 0.613629 | +5 |
| | **Tennis** | **5,515** | **0.217110 → 0.216880** | **0.622919 → 0.622446** | **−4** |
| | All eight sports | 34,043 | 0.246121 → 0.246083 | 0.752893 → 0.752816 | −4 |

Across all sports, pick accuracy changed from 58.293% to 58.323% with
season restarts and from 59.310% to 59.299% with continuous history.
Resampling the eight sports gives intervals reaching zero for every metric
because only tennis changed. The [v5](v5.csv) and [v6](v6.csv) snapshots
retain the seven other sports' scores and coverage.

### Dependence on calendar weeks and reporting delays

After the comparison, I checked sensitivity to the particular weeks in
the 2026 archive. For each history the [diagnostic replay](opponents.py)
resamples the 49 Monday–Sunday UTC weeks 20,000 times, keeping both
forecasts, both tours and all games in each sampled week together.
Paired 95% intervals for the change in tennis half Brier were −0.000574
to −0.000040 with restarts and −0.000728 to +0.000288 with continuous
history. Both intervals for log loss and both for pick accuracy included
zero. Players and tournaments recur across weeks, so this calculation
cannot establish a dependable future improvement.

The standard replay learns after the entire UTC start date, assuming
results are available the following date. The diagnostic also delays each
result until three calendar dates after the match date. This leaves at
least two full dates between an observed match and its use. It is a
sensitivity check on availability, not an estimate of actual release times.

| Delayed history | Games | Half Brier, v5 → v6 | Log loss, v5 → v6 | Δ picks |
|---|---:|---:|---:|---:|
| Season restarts | 5,484 | 0.224982 → 0.224800 | 0.640566 → 0.640250 | +3 |
| Continuous | 5,515 | 0.218072 → 0.218016 | 0.625024 → 0.625089 | −9 |

With delayed results the continuous log loss advantage disappears. All
delayed intervals include zero. A delayed restart has fewer eligible games
because the initial two results take longer to arrive.

## Reproduce

Use the [same local files](sports.md#reproduce), including the [pinned
tour files](../universal/tour.json). Matches are ordered independently of
the winner, walkovers are excluded and retirements with results are
included. Prior histories include only team IDs, earlier results, season,
date and neutral status. No source match records are exported.

```sh
python -m research.league_blend.sports --version v5 --check --workers 4
python -m research.league_blend.sports --version v6 --development --by-league --workers 4
python -m research.league_blend.sports --version v6 --check --by-league --workers 4
python -m research.league_blend.opponents --workers 4
```

The main replay and the delay diagnostic independently fit both versions.
The diagnostic also checks that Quick, Adaptive and debut forecasts match.
The [confidence comparison](confidence.md) uses the same delay procedure. The [handball and Australian
football trials](strength.md) failed their gates and were excluded.
