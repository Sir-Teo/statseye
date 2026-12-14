# W70 · Pregame risk of NBA overtime

Follow-up after W66 failed. Source duration values inspected before the
study to validate units. Use W66 games, margins, T−30 totals and timing.
Infer an overtime label from both teams' game log duration, measured in
minutes. Check consistency and proximity to 48 + 5n. Never use duration
as a feature of the game being forecast.

Forecast two total residual distributions, pooled over prior regular
season results by overtime status. Use 100 prior games without overtime
with mean residual −1 and SD 17, and ten overtime games with mean +20
and SD 20. Fit expanding first and second moments on total forecast errors.
Fit the chance of overtime conditional on absolute margin grouped into
1–3, 4–6, 7–9, 10–12, 13–15, 16+ points. Give each group 50 prior games
at 5%. The mixture integrates over every possible margin. The forecast
may never see the actual group until scoring. Preserve W55 margin mass.

Compare to W66 base and a two-component mixture with the same residual
distributions and a constant expanding league-wide OT chance (100 prior
games at 5%). Measure joint exact log loss and total RPS against both,
plus OT Brier against the league chance. Five simultaneous intervals
using the W66 design on full seasons. Partial season is diagnostic.
Also show accuracy at archived closing thresholds after issue and
how predicted OT probabilities vary with forecast favorite strength.
Delay all new feedback by 48 hours as a sensitivity. Change unreleased
outcomes and audit earlier model parameters.
