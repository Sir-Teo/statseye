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

**What this does not show**

- Other sports, and other minutes than half-time, were not looked at.
- Chances near 15% came true a little more often than told (18.5%), and those near 85% less often (76%).
- It knows nothing of red cards, injuries, who has the ball or how the goals came.

```bash
python -m research.small.data fetch
python -m research.live.replay test
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. None of it is kept in this repository.
