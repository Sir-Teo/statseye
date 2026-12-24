# Forecasting the rest of a game

[Research report](../research/endgame/README.md) · [NumPy implementation](../src/statseye/finish.py)

Use one `Finish` model per competition and decision point, such as
basketball with 60 seconds left in regulation or soccer at halftime.
The inputs are a signed lead and the two increments in score between
that point and the end of the segment. The model fits a joint probability
table. All cells use integer, nonnegative increments.

```python
import numpy as np
from statseye.finish import Finish

model = Finish(limit=12, cap=4, prior=20, reflect=True)
# Synthetic earlier games. Release each row only when its result is known.
model.update(lead=[1, 2, -1], first=[0, 3, 2], second=[1, 1, 0])

# First team leads by two now.
joint = model.joint([2])[0]
delta, total, direct = model.distributions([2])
final_margin = 2 + np.arange(-12, 13)
ahead = delta[0, final_margin > 0].sum()
tied = delta[0, final_margin == 0].sum()
behind = delta[0, final_margin < 0].sum()
print(ahead, tied, behind)
```

- `limit` bounds added points per side. Out-of-range training outcomes
  raise an error. Choose enough support before observing the test period.
  The table uses memory proportional to `(2*cap+1)*(limit+1)**2`.
- `cap` pools all larger leads of the same sign. The actual lead still
  determines the final margin. `prior` is a positive number of pooled
  games added to each conditional estimate. The pooled distribution
  includes half an observation spread across the entire table.
- With reflection each game contributes half weight in each orientation.
  Disable this when the first side has a distinct role, such as a home
  advantage. Pass `conditional=False` for the pooled distribution.
- For each query, `joint` returns a table indexed by first and second
  increments. In `distributions`, change in lead starts at `-limit`,
  combined scoring starts at zero and the final array estimates a tie
  directly from the lead bucket. Prefer the tie implied by the margin
  distribution for consistency. The direct estimate can differ after
  pooling large leads.

`tilted(table, first, second)` gives the table of sides that score that many
times as much. The engine uses it to let [strength count after the
start](unified.md#who-plays-after-the-start).

The caller owns result release times and deduplication. Replay from
the last clean state after corrections. Training on earlier completed
games, then issuing forecasts before the next updates, reproduces the
[weekly experiment](../research/endgame/clock.py).

## Try NBA scenarios locally

With the pinned [research caches](../research/endgame/README.md#replay),
run these commands from the repository root.

```sh
python -m research.endgame.explorer
python -m research.paths.scenario 0022600112 --set 1629029=0 \
  --draws 16384 --historical-finish --html .data/endgame/utah-example.html
```

Open `.data/endgame/explorer.html` for a standalone calculator. Its
369 combinations cover the last 120, 60 or 30 seconds with leads from
−20 to +20 and the last completed possession by either team or unknown.
The output stops at regulation. The team ahead percentage excludes
overtime wins. The export is a historical estimate frozen December 14,
2026. It needs no server and makes no network requests.

The second command creates a separate pregame injury scenario report
at a new path. It learns only from scores released before that game's
weekly cutoff. The switch replaces the last two minutes with earlier
scoring sequences selected by simulated lead. The sequence can contain
unequal possession counts. The trace's paired count includes only the
smaller of the two added possession counts. Omit the switch for the
[original simulator](paths.md). Both are research models.
