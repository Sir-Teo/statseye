# W612 · The closing price as a teacher

December 22, 2026. Written after tuning and before any held-out game was scored with these settings.

## The idea

Who won says little about how good a forecast was, and a closing price says far more. The settings of the NBA, NFL, soccer and tennis were chosen by both. Those of ice hockey and baseball were chosen by results alone, for want of prices. Prices are on hand for 1,896 hockey games of 2025-26 and 2026-27 and 2,391 baseball games of 2025, from a source licensed CC BY 4.0. The filter still never sees the price of the game it forecasts. Nothing new is told to it: only its settings change.

## What tuning showed

Two searches from the shipped settings, equal in length: one told by results, and one by results and by the distance to the closing price.

| | Loss on who won, tuning seasons | Distance to the closing price, never told a price | The same, told past prices |
|---|---:|---:|---:|
| Hockey, shipped | .67088 | .00270 | .00152 |
| Hockey, by results | .67081 | .00310 | .00150 |
| Hockey, by prices too | .67123 | .00198 | .00129 |
| Baseball, shipped | .67449 | .00489 | .00176 |
| Baseball, by results | .67431 | .00513 | .00176 |
| Baseball, by prices too | .67412 | .00294 | .00163 |

The distance is the loss on the closing chance above the least there can be. It was made small on these very games, so it says nothing yet about others.

## The test, once for each sport

Loss on who won, with no price told to the filter.

1. **Baseball, 1981 to 1994**, about 28,000 games after a season to warm up. No model here has scored them.
2. **Ice hockey, the seasons ending 2020 to 2025**, about 7,200 games. Their results were scored in W604 and in part in W611, so they are held out from tuning and not unseen.

**A sport's new settings ship only if the new less the shipped has a 97.5% interval, over whole weeks, wholly below zero.** That allows for two sports. The equal search by results is shown beside them, to tell the teacher from the extra searching.

## What to hold against it

- Baseball of 1981 to 1994 was another game: starters stayed longer, and there were fewer strikeouts. Settings taught by 2025 may not suit it. A failure there would not prove them worse today, and they would still not ship.
- Baseball of 2026 is looked at as well, and does not decide. It was scored once before, in W603.
