# The German leagues told together: no gain

A promoted club has no past in its new league, though all of its last season is known one division below. So each
of the three German leagues was forecast alone and together with the other two and the cup, as in the study of
the [German Cup](../pokal/README.md). On the develop half, the seasons beginning in 2018, 2020, 2022 and 2024:

| Games | | Alone | Together | Difference in half Brier (95%) |
|---|---:|---:|---:|---|
| All | 3,727 | 0.31449 | 0.31460 | +0.0001 (−0.0004 to +0.0007) |
| With a side new since two seasons | 1,148 | 0.31632 | 0.31709 | +0.0008 (−0.0009 to +0.0030) |
| August to October | 1,030 | 0.31746 | 0.31835 | +0.0009 (−0.0007 to +0.0027) |

**Nothing was gained, also where it was hoped for most.** So nothing is changed, no plan was made, and the other
half was not scored. What helps in a cup, where clubs of several leagues meet and each plays little, does not
help in a league, where each plays 34 games and more. The [whole output](develop.txt) has each league.

```bash
python -m research.pokal.replay fetch
python -m research.pyramid.replay develop
```
