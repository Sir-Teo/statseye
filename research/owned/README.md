# How often what was told of a season came true, on 93 real seasons

December 25, 2026 · [Plan](plan.md) · [Results](results.json) · [Code](evaluate.py) · [Hashes of the files](sources.sha256) · [Your own league](../../docs/own.md) · [Decision](../decisions.md)

**By the rule set beforehand no question got the word "reliable" over all sports. Over the six sports with enough seasons, the forecasts were on average nearer to what came than both plain guesses at every question and every moment asked, clearly so for points, the top quarter and single games.** The plan, the code and the hashes of the data were pushed at `4629c3f` before any season was scored. The count was made once, no season was refused, and nothing was repaired and counted again. It belongs to the package as it was at `4629c3f`, and counting again needs that commit.

This is of 13 leagues in seven sports. **For your own league it was never measured.**

## What was asked

Each season went through [the season application](../../docs/own.md) as somebody's own file would, when a tenth, a quarter, half, three quarters and nine tenths of its games had been played, with every later score taken out. Beside it stand two plain guesses that begin at the same table: **alike**, every side is as good as every other, and **carried**, every side goes on as it did. On neutral ground "alike" gives both sides the same chance, which the plan did not say. That makes it the harder guess to beat. For single games the squared differences over home win, level and away win are added and halved, so a game that cannot end level scores as a plain yes or no.

## Over six sports, 91 seasons

Lower scores are nearer. "Nearer in" is the seasons in which the forecast was nearer than both guesses. The differences have 95% intervals, and below nothing the forecast is nearer. Handball has two seasons and is not in these lines.

### How many points each side ends with

The score is a share of all points a side could win.

| Gone | Word | Nearer in | Forecast | Less alike | Less carried | 80% ranges stated, held |
|---|---|---:|---:|---|---|---|
| 10% | Cannot be told yet | 87 of 91 | .0595 | −.0213 [−.0237, −.0189] | −.1000 [−.1056, −.0942] | 83%, 83% |
| 25% | Cannot be told yet | 87 of 91 | .0494 | −.0195 [−.0222, −.0170] | −.0339 [−.0372, −.0304] | 84%, 84% |
| 50% | Cannot be told yet | 82 of 91 | .0365 | −.0134 [−.0154, −.0115] | −.0092 [−.0110, −.0074] | 85%, 83% |
| 75% | Cannot be told yet | 69 of 91 | .0223 | −.0061 [−.0070, −.0052] | −.0020 [−.0025, −.0016] | 87%, 88% |
| 90% | Cannot be told yet | 67 of 91 | .0116 | −.0024 [−.0030, −.0019] | −.0012 [−.0015, −.0009] | 92%, 92% |

At half of the season that is 20% nearer than the better of the two guesses, and 8 to 9% later on. Ranges state over 80% because points come in whole numbers.

### Who ends in the top quarter, and who wins the next games

| | Gone | Word | Nearer in | Forecast | Less alike | Less carried |
|---|---|---|---:|---:|---|---|
| Top quarter | 10% | Cannot be told yet | 74 of 91 | .1341 | −.0272 [−.0341, −.0201] | −.0802 [−.0933, −.0665] |
| | 25% | Cannot be told yet | 67 of 91 | .1077 | −.0171 [−.0226, −.0116] | −.0297 [−.0380, −.0214] |
| | 50% | Cannot be told yet | 46 of 91 | .0799 | −.0079 [−.0116, −.0046] | −.0104 [−.0155, −.0056] |
| | 75% | Cannot be told yet | 47 of 91 | .0492 | −.0028 [−.0053, −.0004] | −.0040 [−.0073, −.0009] |
| | 90% | Cannot be told yet | 48 of 86 | .0269 | −.0026 [−.0045, −.0008] | −.0029 [−.0052, −.0006] |
| Games until the next look | 10% | Cannot be told yet | 76 of 91 | .2518 | −.0180 [−.0217, −.0141] | −.0348 [−.0407, −.0292] |
| | 25% | Cannot be told yet | 69 of 91 | .2490 | −.0209 [−.0247, −.0163] | −.0144 [−.0171, −.0118] |
| | 50% | Cannot be told yet | 77 of 91 | .2471 | −.0224 [−.0260, −.0189] | −.0102 [−.0130, −.0071] |
| | 75% | Cannot be told yet | 73 of 91 | .2414 | −.0265 [−.0304, −.0226] | −.0085 [−.0113, −.0055] |
| | 90% | Cannot be told yet | 65 of 91 | .2388 | −.0303 [−.0366, −.0242] | −.0110 [−.0148, −.0071] |

### Who ends first, and who ends last

| | Gone | Word | Nearer in | Forecast | Less alike | Less carried |
|---|---|---|---:|---:|---|---|
| First | 10% | No better than a plain guess | 34 of 91 | .0342 | −.0049 [−.0076, −.0022] | −.0230 [−.0293, −.0166] |
| | 25% | No better than a plain guess | 29 of 91 | .0310 | −.0040 [−.0064, −.0015] | −.0176 [−.0237, −.0119] |
| | 50% | No better than a plain guess | 34 of 91 | .0255 | −.0023 [−.0043, −.0003] | −.0079 [−.0124, −.0034] |
| | 75% | No better than a plain guess | 27 of 88 | .0149 | −.0011 [−.0023, +.0001] | −.0017 [−.0039, +.0005] |
| | 90% | No better than a plain guess | 31 of 76 | .0115 | −.0002 [−.0015, +.0012] | −.0007 [−.0023, +.0009] |
| Last | 10% | No better than a plain guess | 36 of 91 | .0367 | −.0033 [−.0062, −.0004] | −.0254 [−.0325, −.0182] |
| | 25% | No better than a plain guess | 25 of 91 | .0308 | −.0041 [−.0071, −.0010] | −.0115 [−.0176, −.0059] |
| | 50% | No better than a plain guess | 25 of 91 | .0257 | −.0011 [−.0035, +.0015] | −.0057 [−.0092, −.0024] |
| | 75% | No better than a plain guess | 16 of 91 | .0153 | −.0004 [−.0018, +.0010] | −.0007 [−.0022, +.0008] |
| | 90% | No better than a plain guess | 27 of 77 | .0148 | −.0011 [−.0021, −.0000] | −.0012 [−.0034, +.0004] |

Where fewer seasons stand, all three ways already held the question settled in the others.

## How to read the words

The rule asks for "nearer in every season", and that is a great deal of 91. The plan said before the count that most answers would end as "cannot be told yet", and that even a forecaster who knows how good every side is would get "no better than a plain guess" for first and last, since one season has only one side that ends first. So the words were to be expected, and they stay as they came. The average differences beside them were set down in the plan as well.

Taken together:

- **Points, the top quarter and single games:** nearer on average than both guesses at every moment, each time with the whole interval on one side. For points and the top quarter the gain is large early in the season, and small once most of the table is settled. From half of the season on the top quarter was nearer than both guesses in only about half of the seasons. For single games the gain is small all along, 3 to 7% nearer than the better guess.
- **First and last:** clearly nearer on average until half of the season is gone for first, and until a quarter for last. After that no gain over both guesses can be shown.
- **Sureness:** over all sports the ranges held what they stated, within 2 points. The chances for the top quarter and for single games were nowhere too sure by more than the 5% the rule allows. **The chances to end last were too sure** at a tenth, half and nine tenths of the season: 6%, 13% and 30% further off than if each had been right. The word they got does not say so.

## Sport by sport

How many points each side ends with, at half of the season:

| Sport | Seasons | Nearer in | Less alike | Less carried | Stated, held |
|---|---:|---:|---|---|---|
| American football | 10 | 9 | −.0100 [−.0142, −.0060] | −.0129 [−.0209, −.0044] | 89%, 87% |
| Basketball | 20 | 18 | −.0239 [−.0282, −.0196] | −.0072 [−.0094, −.0051] | 85%, 80% |
| Ice hockey, to 1999 | 10 | 8 | −.0084 [−.0124, −.0049] | −.0038 [−.0062, −.0014] | 82%, 85% |
| Baseball | 7 | 7 | −.0058 [−.0088, −.0031] | −.0050 [−.0066, −.0037] | 83%, 82% |
| Australian football | 10 | 9 | −.0196 [−.0286, −.0114] | −.0187 [−.0234, −.0140] | 88%, 84% |
| Soccer | 34 | 31 | −.0128 [−.0152, −.0104] | −.0078 [−.0107, −.0049] | 83%, 83% |
| Handball | 2 | 2 | −.0331 | −.0065 | 84%, 89% |

- **Nine lines of a sport were reliable by the rule,** all of them of points: basketball at 10% and 90%, ice hockey at 25% and 75%, baseball at 25% and 50%, Australian football at 10% and 25%, American football at 75%. With this many lines some may be so by luck.
- **The ranges were somewhat too sure in American football early in the season** (86% stated, 79% held at a tenth) **and in basketball at half of it** (85% and 80%). In baseball they were too wide early on (82% and 94%).
- **One line was clearly worse than a plain guess:** who ends first in American football with a tenth of the season gone, .0315 beside .0295 for all sides alike. There are 150 lines of sports with an interval, so one such is no surprise.
- **In 25 of all 174 lines the forecast was on average further off than one of the guesses.** 18 of them are of first and last, one is of the top quarter in Australian football, and six are of handball. For the top quarter handball was further off at four of five moments. It has two seasons, so that tells little either way. With it as a seventh sport the forecast would not have been nearer on average at every question and moment.
- **In basketball the chances for the top quarter were too sure at every moment,** by 5 to 24%.
- **No sport was on average further off** than either guess for points or for single games, at any moment.
- **The one league nobody here had read before,** the NHL to 1999, agrees for points and single games: nearer on average than both guesses at all five moments. For the top quarter a gain over both is clear only at a tenth of the season, and at half it was nearer in 2 of 10 seasons. For first and last it was on average further off than a guess in 5 of 10 lines, none of them clearly. It is one league.

`python -m research.owned.evaluate show --leagues` prints every line, those of each league too.

## What this does not show

- Nothing of a league that is not here. Nearly all of these are top divisions of professional sport, with two whole seasons in the file before the one asked about.
- Nearly all of them were read by studies here before, and the filter's usual start was tuned on some. The plan lists which. So this is a count of how it does and not a test on leagues it has never met, but for the one.
- No play-offs, no champion, and no rule of a league for sides that are level. The first of a table of all is not what the NFL, NBA, WNBA, NHL or MLB hand out.
- Nothing of prices, or of any other model.
- Nothing of a question with something put in, such as "what if they win on Saturday".
- The days of games to come are those they were played on in the end.

## What follows

No forecast changes. The application goes on to say "Never measured" of a file of your own, since that is still true of your league. By the owner's decision the Reliability part now shows the lines over all sports beside it, good and bad, from [others.py](others.py). It puts them in a table and not in the sentences of the plan, with the same words and numbers.
