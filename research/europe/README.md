# European cups told with the clubs' own leagues

A club plays four to ten games in a European cup and some forty at home. The Champions League, the Europa
League and the Conference League were forecast once from that cup alone and once with the other cups and up to
twelve national leagues. The model is unchanged: it was only given more to learn from.

The [plan](plan.md) was committed before the test half was scored, which was done once, on 2 January 2027.
**It met the rule in the plan**, so the site's Champions League and Europa League learn from the leagues too.

| 1,229 cup games of six seasons | Half Brier | Log loss | Favorite won |
|---|---:|---:|---:|
| That cup alone, as before | 0.28716 | 0.9658 | 53.6% |
| All three cups | 0.28464 | 0.9583 | 54.5% |
| **With the national leagues** | **0.28057** | **0.9486** | **56.3%** |

With the leagues less that cup alone: half Brier −0.0066 (95%: −0.0116 to −0.0009), log loss −0.0172
(−0.0321 to −0.0003). The [whole output](test.txt) has each cup.

**What this does not show**

- **The Champions League gained little**: 0.27273 against 0.27518 over 808 games. No interval was planned for it.
  Most of the gain is in the Europa League (0.29149 against 0.31337, 280 games).
- Against all three cups without leagues the gain is not clear: −0.0041 (−0.0083 to +0.0005).
- The upper ends of both planned intervals are close to zero.

## When the leagues are late

In January 2027 the source had scores of this season for only three of the twelve leagues. So the develop half
was scored again with this season's games of England, Germany and the Netherlands alone. This was thought of
after the test and uses games that had been looked at, so it shows only that the gain does not hang on the rest:
0.28151 against 0.29091 for that cup alone (−0.0094, −0.0139 to −0.0046), and 0.28034 with every league up to
date. See its [output](stale.txt).

```bash
python -m research.europe.data fetch
python -m research.europe.replay develop
```

Results are from [openfootball](https://github.com/openfootball), in the public domain. Club names were matched
by rule and by hand in [`data.py`](data.py).
