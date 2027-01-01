# Ice hockey before the first draw

## Decision rule

Keep the [earlier NHL comparison](hockey.md) and its rejected trials
intact. Test one change against v23 for **Ice hockey with automatic
draws**. Use the same no-draw threshold, taper and floor but divide
the released probability equally between the teams. This preserves
the difference between the teams’ win probabilities. Conditional win
odds can change. Skip first appearances and keep Quick, Adaptive,
rating updates, explicit draw settings and other sports unchanged.

Use pinned regular-season results, grouped by complete date and
regular season start year. Start after two earlier results including
a win. Score each game equally and split credit for tied favorites.
Use development seasons 1950–69, 1980–91 and 2005–09. The evaluation
periods have been studied before. Keep the rule fixed after evaluation.

Under both season restarts and continuous history require the following.

* Lower half Brier, natural log loss and squared draw error in 2010–15
  with continuous history starting in 2005.
* No increase in any of these losses in 1992–98 with history from
  1980, or in the pooled 1970–79 and 1999–2003 transfer sample.
  Start each transfer period with an empty history.
* Identical favorites, including ties, and unchanged home minus away
  probability on every fixture. Keep positive probability on a late
  first draw. Report 1917–49 separately as a stress test.

## Calculation

Let N count results before today, and H, D and A be the original home,
draw and away probabilities. Apply only after more than 60 results,
all decisive, with previous results for both teams.

```text
D′ = D × (0.1 + 0.9 × 0.5^((N − 60) / 10))
H′ = H + (D − D′) / 2
A′ = A + (D − D′) / 2
```

The [half Brier decomposition](error_parts.md#how-the-split-works)
separates the draw term from the squared error of H − A. The latter
stays fixed. On a decisive game half Brier falls by
0.75 × (D² − D′²). The realized winner receives more probability,
so log loss also falls. An unexpected draw makes all three losses
worse. Its additional log loss is bounded by ln(10). Once the model
learns that date, the adjustment stops.

## Development

The earlier trial kept the conditional odds fixed. When D fell, it
gave more of the difference to the favorite. In 2010–15 that increased
continuous half Brier slightly despite the absence of draws. That
observation motivated this separate trial. The evaluation games have
already informed the design. We used the previous taper without
searching for new thresholds.

The new rule changed no forecasts in 1950–69 or 1980–91. In 2005–09
it affected 5,829 of 6,124 restart forecasts and 6,085 of 6,135
continuous forecasts. No affected game ended level. With restarts
half Brier fell from 0.242730 to 0.242649 and log loss from 0.689636
to 0.682545. With continuous history half Brier fell from 0.241147
to 0.241129 and log loss from 0.678299 to 0.675995.

## Evaluation

**Adopt v24 for experimental Ice hockey with automatic draws.**
All three probability losses fell in the modern benchmark. Every
favorite stayed the same. Under season restarts, the summed draw
probabilities fell from 81.5 expected draws to 31.9. With continuous
history they fell from 2.88 to 0.29. No games ended level. The histories
overlap and the continuous half Brier improvement was very small.

| NHL 2010–15 | Games | Affected | Half Brier, v23 → v24 | Log loss, v23 → v24 | Squared draw error, v23 → v24 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 6,838 | 6,488 | 0.244503507 → 0.244415596 | 0.693659 → 0.686255 | 0.000374827 → 0.000257612 |
| Continuous | 6,870 | 6,870 | 0.242247537 → 0.242247400 | 0.677733 → 0.677355 | 0.000000184 → 0.000000002 |

Both half Brier and log loss fell in every modern season in both
histories. Resampling six whole seasons 20,000 times with the two
forecasts paired gave middle 95% intervals of −0.008121 to −0.007093
for the change in restart log loss and −0.000447 to −0.000314 with
continuous history. The intervals reflect these six seasons alone.

The rule made no changes in the primary 1992–98 sample (6,982 restart
and 7,029 continuous games), or in the transfer blocks (12,738 restart
and 12,801 continuous games). The [eight-sport scores](v23.csv) therefore
remain unchanged. The [433-season archive](archive.md#what-changed-in-v24)
also covers games from the modern period.

### What happens when the first draw comes late?

In 1917–49 there were no changes with restarts. With continuous history,
the rule affected 131 of 5,055 games. The only affected draw received
0.154% probability, down from 1.536%, adding 2.302 to that game's log
loss. Over all games, half Brier fell from 0.282789 to 0.282783 and
log loss fell from 0.946589 to 0.946574. The paired season intervals
for both changes included zero.

The automatic rule cannot distinguish a competition that requires a
winner from a file that happens to omit ties. When the rules are known,
choose [Draws allowed or No draws](../../docs/gui.md#adaptive-league)
to match the recorded results. Neither explicit setting has changed.

## Reproduce

Use the [pinned NHL inputs](sports.md#reproduce) and the [source
registry](../owned/plan.md#licences). The [replay](hockey_split.py)
checks the [coverage and scores](hockey_split.csv) against the
[previous control](density.csv). It compares the implementation
with an independent transformation of v23 within 10⁻¹² on each
outcome and checks the draw contribution to half Brier game by game.

```sh
python -m research.league_blend.hockey_split --development --workers 4
python -m research.league_blend.hockey_split --check --workers 4
python -m research.league_blend.sports --version v24 --check --workers 4
python -m research.league_blend.sports --version v24 --generic --check --workers 4
```
