# W594 · Games nothing here has seen

December 22, 2026. Written after new files were downloaded and their coverage was counted, and before any forecast of them. Committed locally on a branch before any score. It is not pushed.

W593 said no untouched past games were left. That was true only of the files on hand. Two public sources have more.

## Part one: six soccer leagues

The Netherlands, Portugal, Belgium, Turkey, Greece and Scotland, 2019–20 to 2025–26, from football-data.co.uk, with line-ups and values from the files of W593. No model or setting in this repository has read a result, price or line-up of theirs.

Nothing is tuned. The shipped settings are run as they are: `soccer`, and `soccer-lineups`. Both were fitted to Germany, England and France. 2019–20 only warms the filter up, and 2020–21 to 2025–26 count. Turkish matches of 2023 awarded without being played have no closing price and are left out.

- **Primary:** log loss with line-ups less without, all six leagues together, whole weeks resampled, 95%.
- **Also reported whatever they say:** each league, the earlier model, the closing price, and the share captured, with the class frequencies of W591 as the plain forecast.
- Games without line-ups in the files (late rounds in Greece, Belgium and Scotland, 804 of 11,958 in all) still count, and run on the team parts alone.
- A league that gets worse is named. No setting changes because of what comes out.

[fourth.py](fourth.py) scores it once.

**Result:** [results4.json](results4.json). The first run stopped on repeated match names before any score. They were named by date, that was committed, and the count was then made once.

## Part two: tour tennis from 2007

Two public files give the day, both rankings, one bookmaker's odds and the score of ATP and WTA tour matches ([atp](https://huggingface.co/datasets/groundhog2107/atp_tennis), marked MIT; [wta](https://huggingface.co/datasets/Nevoreuven/tennis-betting-odds-model), with no licence given). They are joined to the archive of W593 by both rankings of a match in the same weeks. Research use only. None are in the repository.

**The day only.** The files have no hours. A forecast is made as the day begins, and knows only results of earlier days. The archive's other matches count 15 or 22 days after their tournament starts, as repaired in W593, and the same guard refuses a rating that holds a match's own result.

**A harder price.** The bookmaker's margin is taken out by a power, which was sharper than a plain split on 2007–16 (.5531 against .5538 for men, .5685 against .5691 for women). It is one bookmaker's last recorded price and not the average close of W591.

| Years | Use |
|---|---|
| 2007–10 | Warm-up. The every-level rating's own settings are fitted on results before 2011 |
| 2011–16, 29,281 matches | Tuning |
| 2017 to March 2025 | **Sealed.** Scored once, from the settings frozen before |

What was seen before: in W593 the every-level rating was once fitted on results of 2021 to March 2025. Those settings are not used here. No forecast of these years was ever compared with a price or tuned on. That such a rating helps was learned on 2025–26.

**Candidates**, against an equal search with nothing added (`old-again`): ranking points, the every-level rating, share of games and points won, height, left hand, hours played, and `statseye.recall`: past meetings, form of the last 14 and 60 days, matches lately, and a lay-off. The last came from a look at what the filter missed on 2011–16. In the same look at the NBA, NFL and soccer it found nothing of use, so it is meant for sports of one against one.

**Rule.** A candidate is frozen if it improves the tuning objective by .001 over the equal search, in both halves of 2011–16. **Primary:** its log loss less that of the shipped tennis settings on the sealed years, both tours together, whole weeks resampled, 95%. Also reported whatever they say: each tour, each year, the equal search, the earlier model and the price. [fifth.py](fifth.py) scores it once.

**Chosen on 2011–16, before the freeze.** The first searches gave .57106 with nothing added and .56803 with everything (`old-all`). Two ideas were then added from what was left: past prices in `recall`, measured against the filter's own forecasts, and matches played on the surface. Both sides were searched again from where they had stopped: .57090 (`old-again2`) against **.56767** (`old-priced`), better in both halves. `old-priced` is frozen, and `old-again2` is the equal search it is compared with. Taking one thing out at a time from `old-all`, the rating from every level was worth .0009, points won .0006, and past meetings .0002. Most else was worth nothing by itself. `Skill(forget=400)` sets aside players unseen for 400 days, for speed, at a cost of .00003.
