# W616 · A sport that finds its own settings

December 22, 2026. Written after the design was chosen on development games and before it was run on any held-out history.

## The idea

Every setting so far was chosen by hand for one sport. A foundation for any sport should find them itself, from the past games of whoever uses it. `statseye.adapt.fit` replays a history, each game forecast from what was out before it, and looks for the settings that would have done best. Straying from the start costs as much as a normal prior on the change in logs. There is no chance in the search.

## The design, on development games

Six histories (NBA, NFL, soccer in Germany, England and France, men's tennis), sides and scores only, no odds. Each started from numbers tuned on the *other* sports. Settings were fitted on the first quarter, half or three quarters and counted on the rest: 18 trials.

- Judged by who won, with a spread of 1 for the change in logs and no further check: −.0020 on average, better in 14 of 18, worst +.0056.
- Holding back the latest third as a check: −.0009, for it often refuses a real gain. Worst the same.
- Judging by margins as well did harm in tennis, where a margin is only a win.

So the first is the default. The check stays as a choice, and is looked at beside it. **Tennis was worse in two of three trials**, and is in the test for that reason.

## The test, once

The first third of each history finds the settings. The other two thirds are counted, by the loss on who won, against the start left as it is. The filter goes on learning strengths from every game in both.

| Sport | Histories | Start |
|---|---|---|
| Ice hockey | 2009-10 to 2026-27 | `untuned(2.5, odds=False)` |
| Baseball | 1960 to 1994 | `untuned(4.4, odds=False)` |
| Soccer | eight leagues from 2019-20, each by itself | shared numbers of W614 without soccer |
| NBA | 2016-17 to 2020-21 | shared numbers without the NBA |
| NFL | 1999 to 2011 | shared numbers without the NFL |
| Tennis | men and women, 2007 to March 2025, each by itself | shared numbers without tennis |

**It ships only if** the change averaged over the six sports, each counting alike, has a 95% interval over whole weeks wholly below zero, **and** no sport has one wholly above zero.

These games were scored before with other settings. None had a part in the design here.

No test history shares a game with the design ones. The first season of the NBA only finds settings and is not counted.
