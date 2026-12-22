# W593 · New information

December 21, 2026. Written after the new files were downloaded and their coverage was looked at, and before any forecast used them. Committed locally on a branch before any score. It is not pushed.

W592 ended on a plateau: what was left between the filter and the closing price looked like missing information. The owner approved three downloads, pinned in [extra.sha256](extra.sha256).

| Files | Used for | Known when | Licence |
|---|---|---|---|
| Tennis rankings, players, qualifying and lower-tour results, to June 2026 | How good a little-known player is | A ranking counts from the day after its date. A result counts from eight days after its tournament week starts, or later | CC BY-NC-SA, research only |
| NFL injury reports, 2009 to week 15 of 2026 | Who is out | The final report comes out a day or more before most games. Rows with a time after the cutoff are left out. 2025 and 2026 have no times | CC BY 4.0 |
| Soccer line-ups, to May 2026 | Who starts | About an hour before kick-off | CC0 |

## Candidates

1. **NFL:** players ruled out or doubtful, by position group, home less away.
2. **Tennis:** ranking points and rank as factors. Then results from lower tours.
3. **Soccer:** the eleven starters as parts of a side beside the team, as NBA players are.

Tuned on the W591 development games with the W591 objective. The current game's price is never read.

W592 showed that development gains up to .0005 did not repeat. A candidate therefore has to improve the development objective by **.001** over an equal search with nothing added, and improve it in both halves of the development period.

## Test

No untouched past games are left. The held-out games of W591 and W592 have been scored by earlier models, never by anything using these files, and they choose nothing here. What is kept is frozen and scored on them once, all together, as a **reused** hold-out:

- NFL from 2009, soccer in Italy and Spain 2022–26 and all five leagues 2020–21, WTA from April 2025, ATP from April to June 2025.
- For each sport, mean log loss less the shipped filter, with whole weeks resampled and intervals adjusted for the sports that are tested. A gain is claimed only for an interval wholly below zero, and is described as from a reused hold-out.

Only upcoming games can be a clean test. That needs a live feed of these inputs and is a decision of its own.
