# W206 · Should team scores revise a key appearance forecast?

Exploratory follow-up to W202 and W204 using the same W199 panel. At
T−15 select one player per team by maximizing q(1−q) times the squared
conditional point mean. This estimates uncertainty in expected scoring
from that player's participation. Do not select on realized participation.

Compare the W202 role update, W202 team anchor, and an alternative that
holds the selected player's appearance at q. Mix the two conditional
laws at weights q and 1−q, retaining the W70 team score target and the
W202 role forecasts in each branch. This isolates the appearance update.
The separate W204 intervention changes roles and the score law as well.

Primary metric is unconditional selected-player point RPS. Also compare
appearance Brier, team-wide player RPS and other players' RPS. Report
the two seasons separately. Use paired 20,000 game and week bootstraps
with simultaneous 95% intervals per sample and metric. Keep the incumbent
unless the fixed version beats the team anchor under both resampling
schemes in both seasons. Verify expected total and fixed probability,
including endpoint inputs. Do not use prices or change the live trials.
