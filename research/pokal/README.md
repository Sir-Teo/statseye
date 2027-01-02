# The German Cup told with the clubs' leagues

The DFB-Pokal was forecast once from the cup alone, and once with the first three German leagues and the
division of each club. The model is unchanged. The [plan](plan.md) was committed before the test half was
scored, which was done once, on 2 January 2027. **It met the rule in the plan**, so the app learns from the leagues.

| 252 cup games of four seasons | Half Brier | Log loss | Likeliest result came |
|---|---:|---:|---:|
| The cup alone | 0.29114 | 0.9858 | 53.2% |
| **With the leagues** | **0.26059** | **0.8925** | **60.3%** |

The difference is −0.0306 in half Brier (95%: −0.0461 to −0.0172) and −0.0933 in log loss (−0.1399 to −0.0510).
It was smaller on the [develop half](develop.txt), −0.0156, with an interval that reached zero. The truth may lie between
the two. The [whole output](test.txt) also splits games with and without a club from below the third division.

**What this does not show**

- **Who goes through.** These are chances for 90 minutes. Extra time and penalties were not looked at.
- **A source put right.** Up to 2023/24 it has final scores in the place of those after 90 minutes. Ties that went to
  extra time are scored as level. The cup of 2017/18 marks its level games in another way, and may still lack some.
- Leagues below the third division are not in the data. Their clubs share one strength until they have played.

```bash
python -m research.pokal.replay fetch
python -m research.pokal.replay develop
```
