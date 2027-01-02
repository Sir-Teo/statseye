# Who wins from here

[`statseye.midgame`](../../src/statseye/midgame.py) carries a forecast made before a game on from the score in the
middle of it. The [plan](plan.md) was committed before the test half was scored, which was done once, on
2 January 2027. **It met the rule in the plan**, so the app has a live mode.

| At half-time, 1,780 soccer games in 18 leagues | Half Brier | Log loss |
|---|---:|---:|
| The forecast before the game | 0.30512 | 1.0133 |
| How games usually end after the same lead | 0.25437 | 0.8709 |
| **Live** | **0.24861** | **0.8484** |

Live less the usual end: half Brier −0.0058 (95%: −0.0106 to −0.0010), log loss −0.0225 (−0.0442 to −0.0025).
The [whole output](test.txt) also compares what was told with what came, by chance and by lead.

## Other minutes and other sports

A [second plan](wider.md) was committed before its test half was scored. On the develop half the first version
was overconfident late in games. `chances`, which the app uses now, counts goals one by one and leaves more
room for luck. Half Brier over all stages of the test half:

| Sport | Games | Stages | Usual end | First version | **Now** | Now less usual end (98.75%) | Rule met |
|---|---:|---|---:|---:|---:|---|---|
| Soccer | 602 | 15, 30, 45, 60, 75 minutes | 0.2322 | 0.2272 | **0.2248** | −0.0074 (−0.0142 to −0.0010) | yes |
| NFL | 1,109 | after each of 3 quarters | 0.1776 | 0.1730 | **0.1710** | −0.0066 (−0.0114 to −0.0017) | yes |
| Handball | 590 | half-time | 0.1864 | 0.1753 | **0.1740** | −0.0125 (−0.0207 to −0.0042) | yes |
| Ice hockey | 342 | after each of 2 periods | 0.2390 | 0.2344 | **0.2335** | −0.0055 (−0.0130 to +0.0022) | no |

**Ice hockey was scored twice.** The first time it met the rule by far, as the score after each period of 372
DEL games of 2024/25 is entered as 0–0. Without that season it does not, and the app says so. The
[output](wider.txt) has both. The NFL's log loss was lower on average, 0.5308 against 0.5382, without a clear
interval.

**What this does not show**

- Basketball and every other sport were not looked at.
- At half-time in the first study, chances near 15% came true a little more often than told (18.5%), and those near 85% less often (76%).
- It knows nothing of red cards, injuries, who has the ball or how the goals came.

```bash
python -m research.small.data fetch
python -m research.live.replay test
python -m research.live.wider test    # wider.md says what to download first
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0, and nflverse, CC BY 4.0. None of it is kept in this repository.
