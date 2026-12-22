# W636 · All of a side's games, on sports and leagues never used

December 22, 2026. Written before any history below was fitted or scored. Only games, sides, dates and names were looked at.

W635 learned a competition from all its sides' games, not only its own. It was better by .0172 [.0145, .0197] on eight groups, and by .030 to .049 in three cups. It broke one of its three conditions: county cricket was worse by .0020 [.0003, .0038]. So it was not built in.

In county cricket the choice had taken the other form's games on hints of a point or so of log loss in all, over some hundred past games. That is what luck gives.

## The change

**Other competitions are learned from only if on past games they would have been better by more than 1 in summed log loss.** W635 asked only for better. Nothing else is changed. On the games of W635 and of its design, all used by now, in ten-thousandths:

| Needs more than | 0 | **1** | 2 | 4 |
|---|---:|---:|---:|---:|
| FA Cup | −490 | **−434** | −434 | −407 |
| English League Cup | −369 | **−325** | −307 | −256 |
| European Cup | −305 | **−260** | −260 | −201 |
| English divisions | −8 | **−2** | −0 | −1 |
| Men's cricket between nations | −56 | **−38** | −26 | −9 |
| Women's cricket between nations | −135 | **−136** | −130 | −124 |
| College volleyball | −30 | **−27** | −11 | −6 |
| County cricket | +20 | **+5** | +3 | +0 |
| Transfermarkt's cups | −169 | **−166** | −153 | −131 |
| Transfermarkt's leagues | +5 | **+2** | +1 | +0 |

## The test, once

| | Games asked about | Learned from beside them |
|---|---:|---|
| Rugby union: Champions and Challenge Cup | 2,508 | five leagues |
| Rugby union: England, Celtic, France's two, apart | 9,388 | each other and the cups |
| English one-day cricket cup | 840 | county T20 and Championship |
| New Zealand cricket: Plunket Shield, Super Smash | 609 | the other form |
| Austrian football cup | 937 | three levels of league |
| Austrian football: first and second league, apart | 6,020 | each other and the cup |
| South American football: Libertadores, Sudamericana | 3,650 | leagues of five countries, the other cup |
| South American football: Argentina, Brazil, apart | 5,751 | the cups, Brazil's second level |

No game asked about was ever used here, and rugby union never as a sport. Of those learned from, only county T20 and the Championship were. The leagues are there to show harm.

Rugby is from transientlunatic/rugby-data, which states no licence: for this private test only, and not passed on. Football is openfootball's (CC0), cricket is Cricsheet's (ODC-By). Clubs that one file names otherwise than another were matched by hand. A shoot-out does not count, and extra time does. The league or country of a side is known before the season. English women's cricket was left out, as no competition has enough games.

Windows, means and weeks as in W635.

**It is built into `fit` only if** all three hold, beside `fit` as it is on the competition's own games:

1. the mean change has a 95% interval wholly below zero;
2. no group has one wholly above zero;
3. no group is worse by .002 or more on windows under 1,000 games.
