# W591 · One tuned strength filter for every sport

December 21, 2026. Written before any candidate here was scored. It is not committed or pushed, so nothing outside this checkout proves the order. The owner asked on December 21 to improve prediction accuracy and to keep a foundation that serves any sport. That request reopens game-outcome research for this study only. E1, its journals, models, feeds and review date stay untouched, and no forecast shown to users changes by itself.

## Question

Can one sport-independent model beat the best stored forecasts of who wins, using only what was known 30 minutes before the start?

## Candidate

A linear-Gaussian filter over strengths. A side is a weighted set of named parts (a team, a player, a player on clay, a quarterback). A game adds named numeric factors (rest, absences). Strengths, the home edge and the value of each factor are all states, learned in time order from released results. A result can carry several measurements of the same gap: the margin, the closing line of that past game, and others such as shots. The current game's price is never an input.

Settings (noise, drift, carryover between seasons, newcomer prior, margin compression) are tuned per sport on development games only.

## Games

| Sport | Development: tuned and compared freely | Sealed: scored once, after the settings are frozen |
|---|---|---|
| NBA | 2022–26, scored 2024–26 | 2018–21 (2017 warms up), and the partial 2027 season |
| NFL | 2012–25, scored 2015–25 | 2001–11 (1999–2000 warm up), and finished 2026 games |
| Soccer | Germany, England, France, scored 2022–26 | Italy and Spain, scored 2022–26 |
| Tennis | ATP 2025–26, scored from July 2025 | WTA, scored from July 2025 |

Sealed means that no candidate here is scored on them, or tuned with them, before the freeze. Earlier studies scored other models on some of these games: the NBA seasons 2020, 2021 and 2027 in A1 and B1, Italy, Spain and WTA in W20–22. So they are held out for this model and are not unseen by the project. NFL 1999–2011 and 2026 were not found in any earlier game-outcome study.

Tuning minimises the mean of two log losses, against the outcome and against the closing probability. The second is a less noisy guide to the same thing. It is used on development games only.

## Endpoint

Mean log loss of the outcome, on the same games as each reference:

- NBA: the stored A1/B1 forecasts (control, filter, linear spread) where they exist, and W21 adaptive everywhere;
- NFL, soccer, tennis: W21 adaptive, the best cross-sport model so far.

Report the paired difference from W21 adaptive with a 95% interval from 4,000 resamples of whole weeks within competition and season, adjusted over the four sports. Report every sealed set, including any that got worse, and the closing price beside it. A gain is claimed for a sport only where its adjusted interval is below zero. Sealed scores are produced by one command, which refuses to run twice.

## Added on December 21, before the freeze and before any sealed game was scored

The owner asked for the most ambitious benchmark and for a foundation that serves any sport. Three things are added. Nothing above is changed.

1. **The closing price is the yardstick.** For each sport, *market knowledge captured* is (plain − model) / (plain − closing) in log loss. Plain is the frequency of each outcome over the development games, by class and league, and knows nobody's strength. 100% is as good as the close. The close sees later news than a forecast made 30 minutes earlier. For the NBA and NFL the closing chance is inferred from the spread.
2. **Zero-shot transfer.** For each sport, the settings are the geometric mean of the ones tuned on the *other* sports, in margin units. Only facts of the sport itself are given: its margin scale, whether a draw can happen and how often, and whether there is a home side. This is reported on development and sealed games. It asks what a new sport gets on its first day, with no tuning.
3. **The whole margin.** Besides who wins, score the predicted margin distribution by its continuous ranked probability score and by how often its central 80% range held. Tennis has no margin here beyond who won, so it is left out of this.

Design after development scores: NBA sides are built from the players expected on the floor. Rotations use injury reports published by the cutoff, past boxes, and preseason appearances for who is with which team. A finished game is learned from with the players who appeared, at their usual shares and not their actual minutes. NFL sides carry the listed starting quarterback, which is public well before the cutoff, though the archive records it afterwards.

## Chosen on development games, before the freeze

`nba-players`, `nfl-qb`, `soccer-shots` and `atp-age` in [tune.py](tune.py). WTA uses the ATP settings unchanged, apart from best-of-five matches it does not have. Tried and not taken: a home edge of each team's own, rest in soccer, rest and division games in the NFL, summaries of missing players in place of the players, and points won in tennis. The spread of the margin itself was set from development margins, because ranges at the spread that suits the winner held 74 to 76% where they said 80%.

Development scores are of games the settings were tuned on, so they flatter the model. Only the sealed scores are a test. When the sealed split was checked for its mechanics, counts of games and inputs were printed, and no forecast was compared with a result.
