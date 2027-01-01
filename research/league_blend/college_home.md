# College football after an all-home start

## Decision rule

Compare one fixed rule against v31, whose college forecast dates to
[v18](college_mix.md). Use the [college football benchmark](football.md)
with the [pinned calendars](../field/campus.json). Develop on 2017–23.
Evaluate on 2024–26 through December 10, 2026 UTC, including available
postseason games. Start scoring after two earlier results including a
win. Withhold each Eastern date as a unit. Compare season restarts and
continuous history from 2017. These historical games have appeared in
earlier studies. Do not tune on the evaluation games.

Require lower game-weighted half Brier and natural log loss in both
histories. Report changes in the number of correct picks with shared
credit for joint favorites, individual seasons and the affected games.
Keep Quick, Adaptive, draw probabilities, all rating updates, first
appearances, neutral fixtures and other sports unchanged.

## Calculation

Use a non-neutral game only when both teams have already played this
season. If one team played every earlier game this season at home on
a non-neutral field, subtract 0.25 from final home win log odds conditional
on a decisive outcome. If both did, subtract 0.40 in total. A team that
has played at a neutral venue does not qualify. The reduction applies
to today's home team even when it was the visitor that previously
played only at home.

## Development

We compared earlier venues, opponent records, game counts, margins,
forecast confidence and several sizes of adjustment. In the 617
eligible games, the hosts won 56.4%. The model gave them 66.8% on
average with season restarts and 63.3% with continuous history.
In every development season and both histories the mean home forecast
exceeded the actual win rate on these games. The existing schedule
adjustment gives extra credit to the host early in the season.
The order of venues may help distinguish different kinds of early
matchups. Scores alone cannot establish why teams play at home.

The selected change reduced half Brier in all seven seasons under
both histories. Log loss fell in all seven with restarts and six with
continuous history. It gained one correct pick with restarts and five
with continuous history. Selection makes these gains optimistic.

## Results

**Adopt v32 for experimental college football Blend.** Half Brier and
log loss fell in both pooled comparisons. The pick result depended on
history. With continuous history, v32 gained four correct picks. With
season restarts, it lost three. Both losses rose in 2025 under both
histories. The two replays cover many of the same games and should be
read separately.

| Season | History | Games | Half Brier, v31 → v32 | Log loss, v31 → v32 | Favorites changed | Net correct picks |
|---|---|---:|---:|---:|---:|---:|
| All | Restart | 2,823 | 0.182414 → 0.181738 | 0.543294 → 0.541569 | 37 | −3 |
| 2024 | Restart | 961 | 0.186028 → 0.184429 | 0.551605 → 0.547641 | 8 | +2 |
| 2025 | Restart | 953 | 0.173958 → 0.174203 | 0.521810 → 0.522628 | 19 | −3 |
| 2026 (partial) | Restart | 909 | 0.187459 → 0.186792 | 0.557032 → 0.555008 | 10 | −2 |
| All | Continuous | 2,840 | 0.163678 → 0.163304 | 0.487510 → 0.486872 | 26 | +4 |
| 2024 | Continuous | 965 | 0.168215 → 0.167213 | 0.496435 → 0.494082 | 8 | +2 |
| 2025 | Continuous | 958 | 0.158778 → 0.159189 | 0.475959 → 0.477122 | 10 | −4 |
| 2026 (partial) | Continuous | 917 | 0.164021 → 0.163487 | 0.490184 → 0.489471 | 8 | +6 |

### What changed in the 325 affected games

Home teams won 202 of these games (62.2%). With restarts, the mean
home win probability fell from 68.3% to 62.6%. With continuous history
it fell from 65.4% to 60.9%. Both estimates moved closer to the
observed rate. The continuous forecast went from too high to slightly
too low.

| History | Half Brier, v31 → v32 | Log loss, v31 → v32 | Correct picks, v31 → v32 |
|---|---:|---:|---:|
| Restart | 0.203880 → 0.198003 | 0.594711 → 0.579727 | 221 → 218 |
| Continuous | 0.154118 → 0.150849 | 0.467163 → 0.461590 | 245 → 249 |

On all games, the paired 95% interval for the half Brier change was
−0.001599 to +0.000245 with restarts and −0.001002 to +0.000411
with continuous history. The intervals for log loss and correct picks
also included zero. These 20,000 whole-season resamples describe
sensitivity to just three seasons. Future gains remain uncertain.

## Reproduction

Use the [pinned calendar setup](football.md#reproduce). The
[replay](college_home.py) independently counts games and non-neutral
home appearances and checks the [implementation](../../src/statseye/football_ratings.py)
on every scored fixture. It also checks the [v18 control](college_mix.csv)
and [v32 results](college_home.csv). College football has its own
benchmark outside the [eight-sport test](sports.md) and the
[433-season archive](archive.md).

```sh
python -m research.league_blend.college_home --development
python -m research.league_blend.college_home --check
python -m research.league_blend.sports --version v32 --check --workers 3
python -m research.league_blend.sports --version v32 --generic --check --workers 3
python -m research.league_blend.archive --version v32 --check --workers 5
```
