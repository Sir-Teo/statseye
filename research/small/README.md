# A better start for small leagues

A league that somebody types in starts with two results. There the default model, Quick, was weakest: it
took a draw for almost impossible until the first one came. [Starter](../../src/statseye/starter.py) now
settles its chances in leagues with fewer than 100 results.

The [plan](plan.md) was committed before anything was scored on the test half, which was then scored once, on
1 January 2027. **Starter met the rule in the plan**, so the app and the commands use it.

| Earlier results | Games | Quick, half Brier | Blend | Starter | Starter less Quick, 95% |
|---|---:|---:|---:|---:|---|
| 2–19 | 1,667 | 0.31534 | 0.30563 | **0.30235** | −0.0191 to −0.0080 |
| 20–99 | 4,835 | 0.28834 | 0.28594 | **0.28583** | −0.0036 to −0.0015 |
| All, the primary measure | 6,502 | 0.29527 | 0.29099 | **0.29007** | −0.0071 to −0.0036 |

Over all of them log loss fell from 1.0952 to 0.9662, and the likeliest outcome came true in 52.1% of games
instead of 51.4%. The [whole output](test.txt) has every figure.

**What this does not show**

- Starter is better than Blend with 2–19 results. With 20–99 the two cannot be told apart.
- Four in five of these leagues are soccer. Few are of sports without draws, and none is a group of friends.
- Nearly all the gain in log loss is from giving a draw a fair chance before the first one.
- It was tested only where a file tells who met whom and how it ended. Where there are odds, line-ups, other
  statistics or other competitions, or 100 results, Quick is left alone.

**The table of a season** goes by the same chances. This was not in the plan. Played out from 15% and 30% of the way
through, 306 times in all, the error of the final places (ranked probability score) fell by 0.0004 to 0.0009, one to two
standard errors, in both halves of the leagues.

```bash
python -m research.small.data fetch        # 784 league-seasons into .data/small
python -m research.small.replay test       # a minute and a half
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. None of it is kept in this repository.
Leagues go on being edited there, so a later download may give slightly other figures.
