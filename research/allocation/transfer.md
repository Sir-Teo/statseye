# W163–164 · How much of this survives without late reports?

After W161, lock the simple decreasing flexibility 0.15 + (1−z)²
for transfer. This is an exploratory follow-up on previously inspected
NBA seasons. The NFL raw CSVs have only been checked for coverage,
schema and joins. No results have been scored yet.

## W163 · Isolate the NBA allocation effect

Use T−30, T−15 and T−5 participation and W12 conditional minutes.
Compare allocation toward the W157 learned covered total with no
allocation at the *same time*. Relative five-stat distribution score
against W12 (three tests), squared minutes error including zeros
(three tests), primary and individual seasons. Also show regulars,
teammate changes and teams already listing a candidate at T−30 to
test dependence on the arrival of first listings. Stress with +48 h
label lag at T−30. Keep earlier estimates and gates unchanged.

## W164 · NFL offensive and defensive snaps

Use nflverse regular-season game logs and scheduled starts in Eastern
time, seasons 2018–25, through 2021 for warmup, then four complete
seasons for evaluation. Assume the full snap table for a game arrives
48 hours after kickoff. Also repeat with 96 hours. Predict 30 minutes
before kickoff. Use the last six released games for that team in
the same season, requiring at least three. Name only players who
had a positive count on the relevant unit in this window. New players
remain outside the candidate set. Report the resulting workload
coverage. No active roster, starting status, actual play total, same
game data or market prices enter. Missing from a released game means
zero. Offense and defense fit separately.

Weight past games with a two-game half-life. Forecast participation
by weighted frequency, conditional snaps by weighted mean among
appearances. Use a 100-snap modeling cap, also for z. Compare to
last game, equal weighting over the window and three constraints.
Use 11 times 65 for a fixed target, or use the same weekly ridge
as W157 with comparable pregame volume and availability summaries,
clipping the predicted number of covered snaps to 440–990. Use
decreasing flexibility for both targets and test increasing weight
proportional to conditional volume as a third arm with learned
target. Report any capacity shortfalls. Contrast the three constraints
against the weighted baseline on each unit in one six-test family
using the same game-week resampling across units. Keep teams together.
Report per-player squared and absolute errors, high-volume players
(50+ conditional), team squared errors, and separate season results.
Perturb future snap records, verify earlier forecasts are identical.
No promotion on pooled metrics if improvement reverses by season.
