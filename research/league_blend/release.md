# StatsEye 0.2.0 forecast results

[Current archive comparison](archive.md) · [How Blend works](README.md#how-earlier-results-enter-the-forecast) · [First appearances](../entrants/README.md) · [Reproduce the results](#reproduce-the-results)

**Blend helped most with limited history.** After 2–19 earlier league results, it reduced half Brier error by 2.71% relative to Quick and improved top picks from 50.38% to 52.00%. It had lower error in 27 of 30 competitions. With continuous history, the difference was small enough that the interval included zero.

## When did Blend help?

Half Brier is half the sum of squared probability errors for a home win, draw and away win. Lower scores are better. The last column gives a 95% interval for **Blend minus Quick**. Negative values favor Blend.

| History available | Games | Quick | Blend | Paired interval |
|---|---:|---:|---:|---:|
| 2–19 earlier results | 7,284 | 0.288232 | 0.280419 | −0.011970 to −0.004939 |
| 20–99 earlier results | 34,053 | 0.276085 | 0.274266 | −0.002396 to −0.001312 |
| 100 or more earlier results | 202,693 | 0.251499 | 0.251520 | −0.000123 to +0.000115 |
| All season restarts | 244,030 | 0.256026 | 0.255557 | −0.001079 to −0.000253 |
| After a large change in form | 53,342 | 0.245419 | 0.245639 | +0.000089 to +0.000362 |
| Continuous history | 245,707 | 0.252674 | 0.252574 | −0.000263 to +0.000028 |

The first three rows partition the season restarts. Each season starts from scratch and scoring begins after two results including a win. The form row is a subset. Continuous history reuses the same archives, carrying results across consecutive seasons within a source and scoring from 20 earlier results including a win. All games on a date share the same cutoff.

**Two short team histories.** On 17,381 games where both sides had fewer than five appearances since the restart, Quick averaged 0.284269 half Brier error and Blend 0.279038. Blend had lower error in 27 of 30 competitions. This additional breakdown uses the same season restarts and includes established teams in their opening games. The counts come from the history available before the forecast date. The [app comparison](../../src/statseye/gui/league.py) reports these games as `both_new` within each history range.

**Changing form.** Quick had lower error in 19 of 30 competitions after a large swing. Both teams needed 15 earlier appearances that season. For either team, the last five games had to differ from the preceding ten by at least 40 percentage points, counting a win as one, a draw as half and a loss as zero. A streak can happen by chance, so this comparison cannot tell us whether underlying strength changed.

**New teams.** In 217 additional first appearances against opponents with at least five previous games, Debut reduced half Brier error from 0.311489 to 0.310988 relative to Blend. It picked 102 winners to Blend’s 106. The paired interval ranged from −0.005757 to +0.004617. [Debut remains experimental](../entrants/README.md#recommendation).

## What the data cover

The [source readers](../entrants/sources.py) combine 246,598 regular-season results across 433 distinct league-seasons in 30 competitions.

| Archive | League-seasons | Results |
|---|---:|---:|
| [Original Blend comparison](README.md#comparison-protocol) | 213 | 153,418 |
| Additional NBA, ABA, NHL and NFL seasons | 122 | 58,221 |
| Additional European soccer seasons | 98 | 34,959 |

We matched division names and season years to avoid counting 22 shared soccer seasons twice. Those dates could still supply earlier training results within the continuous soccer history. Some seasons are incomplete. The NFL sample includes games through December 10, 2026. The comparison excludes postseason games, simulations and the 2026–27 NBA season.

Each game counts equally and tied favorites share credit. We resampled whole competitions 20,000 times, keeping both forecasts together. The intervals describe variation across these archives. Earlier results informed model development, so a prospective test still requires predictions saved before play.

## Reproduce the results

1. From the repository root, run `uv sync --locked`. Follow the [local archive setup and replay commands](../entrants/README.md#reproduce) with the [source registry and license notices](../owned/plan.md). Keep per-game records local.
2. In `.data/entrants/results/`, check `coverage.csv` for the season inventory, `whole_history.csv` for continuous scores and `summary.csv` and `intervals.csv` for debuts. Use the `extension` sample and `all` group for the 217 additional games.
3. To reproduce the table, keep the same shell and export the local `NBA`, `NFL` and `SOCCER` paths. The recipe below prints the game count, Quick and Blend scores, then the interval endpoints. It uses the [project scoring functions](report.py) and the private replay from step 1.

<details>
<summary>Run the season and recent form checks</summary>

```sh
export NBA NFL SOCCER
.venv/bin/python - <<'PY'
import json
import os
from collections import defaultdict, deque
from fractions import Fraction
from itertools import chain, groupby
from operator import itemgetter
from pathlib import Path

import numpy as np

from research.entrants.sources import america, original, soccer
from research.league_blend.report import clusters, scores
from statseye import adapt, any_sport
from research.league_blend.replay import ReleaseBlend as Blend

nba, nfl, football = (Path(os.environ[k]) for k in ("NBA", "NFL", "SOCCER"))
adapt.AHEAD = 1
results = defaultdict(list)


def changed(points):
    recent = list(points)
    return abs(sum(recent[10:]) / 5 - sum(recent[:10]) / 10) >= Fraction(2, 5)


def restart(rows, sport, league):
    model = Blend(sport=sport, promotion=sport in {"soccer", "handball"})
    form = defaultdict(lambda: deque(maxlen=15))
    by_date = itemgetter("date")
    for day, group in groupby(sorted(rows, key=by_date), key=by_date):
        fixtures = sorted(group, key=any_sport.day_order)
        games = [any_sport.day_game(day, r, i) for i, r in enumerate(fixtures)]
        today = defaultdict(list)
        n = model.prior
        for game in games:
            h, a = any_sport.names(game.contest)
            if n >= 2 and n > model.draws:
                y = 0 if game.margin > 0 else 2 if game.margin < 0 else 1
                row = league, model.components(game.contest), y
                results["all"].append(row)
                bucket = "2–19" if n < 20 else "20–99" if n < 100 else "100+"
                results[bucket].append(row)
                enough = len(form[h]) == len(form[a]) == 15
                if enough and (changed(form[h]) or changed(form[a])):
                    results["swing"].append(row)
            win = (game.margin > 0) - (game.margin < 0)
            today[h].append(1 + win)
            today[a].append(1 - win)
        model.learn_day(games)
        # Each appearance on a shared date receives the same average.
        for team, points in today.items():
            form[team].extend([Fraction(sum(points), 2 * len(points))] * len(points))


for history in chain(original(nba, nfl), america(nfl), soccer(football)):
    for year in sorted(history.years):
        rows = [r for r in history.rows if int(r["season"]) == year]
        restart(rows, history.sport, history.league)


def report(label, leagues, values):
    ci = next(
        c for c in clusters(values, leagues) if c["control"] == "quick" and c["measure"] == "brier"
    )
    print(label, len(values), values[:, [0, 2], 0].mean(axis=0), ci["low95"], ci["high95"])


for label, rows in results.items():
    leagues, p, y = map(np.asarray, zip(*rows, strict=True))
    report(label, leagues, scores(p, y))

# Keep each block's original game weight when resampling whole competitions.
with open(".data/entrants/private.jsonl") as records:
    blocks = [r for r in map(json.loads, records) if r["source"] != "synthetic" and r["games"]]
counts = [r["games"] for r in blocks]
report(
    "continuous",
    np.repeat([r["league"] for r in blocks], counts),
    np.repeat([r["means"] for r in blocks], counts, axis=0),
)
PY
```

</details>

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
