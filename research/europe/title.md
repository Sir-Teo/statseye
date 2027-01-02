# Plan: how far each side gets in a European cup

Written on 2 January 2027, before any of it was scored.

The app tells the games of the Champions League and the Europa League, but not who wins them. `europe_out` plays
the rest of the league phase, the play-offs and the bracket out, by the format that UEFA has had since 2024. Nothing in
it has a setting that could be fitted to these cups: strengths, their doubt and the half hour more are as elsewhere.

- **Cups.** Those with a league phase that are over: the Champions League of the seasons beginning in 2024 and 2025, and the
  Europa League of 2024. That of 2025 is not in the source. Each
  is told from what was known on 1 January, after six games of eight, with the clubs' leagues as in the
  [test before](README.md). That is where the app stands now.
- **Against.** The same with all sides as strong as each other. It knows the table and the format.
- **Measure.** Mean Brier score of 108 chances to reach the last 16. Later rounds are told too.
- **Rule.** The title chances are shown if this is lower than with all sides the same. Three cups are few, so nothing
  is claimed of how good the chance to win one is.
- **Once.** It is scored once, and its output kept.
