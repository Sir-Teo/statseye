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

- These are chances for 90 minutes. Who goes through is looked at below.
- **A source put right.** Up to 2023/24 it has final scores in the place of those after 90 minutes. Ties that went to
  extra time are scored as level. The cup of 2017/18 marks its level games in another way, and may still lack some.
- Leagues below the third division are not in the data. Their clubs share one strength until they have played.

## Who goes through after a level game

By a [second plan](through.md), level ties were carried on for half an hour by the live mode, with a lot only where
that is level too. On the 56 ties of the test half, scored once, the log loss was 0.6102 against 0.6931 for a
lot alone (−0.0830, 95%: −0.1360 to −0.0300). The better side went through in 37, and 33.1 were told. On the 43
of the develop half it was −0.0906. The app's soccer cups use it. Fifty ties are few, and penalties were not
looked at apart. Outputs: [develop](through-develop.txt), [test](through-test.txt).

```bash
python -m research.pokal.replay fetch
python -m research.pokal.replay develop
```
