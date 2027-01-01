# Plan: Blend v7 against v56 on games not yet played

Written on 1 January 2027, before the first round was saved.

- **Models.** v7 is `RecordBlend` in `research/league_blend/replay.py`. v56 is `Blend` in the
  package. Both learn from the same results. Each round
  records a hash of their code, and of their predictions on an invented league. Rounds are scored
  together only if those predictions are the same.
- **Games.** Every fixture dated after the day of saving (UTC), from results on earlier dates only.
  The earliest saved forecast of a game counts. Games moved to another date stay unscored.
- **Settings.** Automatic draws and no promotion. NFL history starts in 2015.
- **Left out.** The 2026–27 NBA season, which is reserved by the [decision record](../decisions.md).
- **Measure.** Mean half Brier of v56 minus v7, per sport, with a 95% interval from resampling whole
  dates 20,000 times. Log loss is reported beside it. Each sport is reported, whatever it shows.
- **Review.** Once, on 1 January 2028. Reports before then are interim and decide nothing.
- **Decision, per sport.** Keep v56 if the whole interval for half Brier is below zero and mean log
  loss is lower too. Otherwise go back to v7, because it is simpler. A sport with no scored games
  also goes back to v7.

With several sports, one may pass by luck. Read a single pass with that in mind.
