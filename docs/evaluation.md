# Check the whole engine

[Engine guide](unified.md) · [Seasons](seasons.md) · [Trajectories](trajectories.md) · [Can the grading fail](benchmark.md) · [Research held to an order](study.md) · [Harness](../src/statseye/engine/evaluate.py) · [Manifests](../src/statseye/engine/manifest.py) · [Tests](../tests/test_engine_evaluate.py)

```bash
python -m statseye.engine.evaluate
```

One run, about a minute, with no data and no network. `--quick` takes smaller samples and wider allowances. `--area` runs one part, and `--out` writes every check as JSON. The exit code is 1 if anything failed.

| Area | What is checked |
|---|---|
| Identity | Four invented seasons and three invented games give the numbers frozen in [`frozen.json`](../src/statseye/engine/frozen.json). Batches, workers, extending a run and [bringing one up to date](timeline.md) change nothing |
| Coherence | Title chances add up to 1, each game's branches give back the chance before it, and a season made again from its actions alone has the same table and champion |
| Integrity | Each invented season passes [`problems`](seasons.md#check-a-season-of-your-own): legal endings, the same seasons however drawn, paths that meet their condition, honest errors |
| Accuracy | Sampled chances against the same season worked out in every way it can go |
| Calibration | Of things given a chance of a third in 400 invented seasons, about a third happened |
| Coverage | 95% intervals of a chance, and of a difference, hold the exact answer 95% of the time, and wins fall evenly across their forecasts |
| Faults | Forecasts of every level [spoiled on purpose](benchmark.md) are found out, and sound ones are not |
| Data | The local archives are the bytes that were pinned |
| Timing, resources | Seconds and memory on this machine. Reported, never passed or failed |

**This tests the machinery, not the forecasts.** Every season in it is invented and its true chances are known. An engine given wrong chances for real teams would pass. Whether forecasts are right about real seasons is a research question, and the [decision record](../research/decisions.md) holds it closed until the E1 review.

A check that cannot fail is worth nothing, so calibration is also run on chances made too sure on purpose. The run fails unless those are caught.

## Frozen answers

`frozen.json` holds the ID and a digest of every number of each pinned run. A change to the sampler, the rules or a policy moves them. If the change was meant, write them again and say why in the commit:

```python
import json
from statseye.engine.evaluate import FROZEN, pins

FROZEN.write_text(json.dumps(pins(), indent=1) + "\n")
```

They were made on an Apple Silicon Mac. Other processors have not been tried. One that rounds the last digit another way could move them.

## Pinned archives

```bash
python -m statseye.engine.evaluate --area data --manifest manifests/archives.json
```

[`manifests/archives.json`](../manifests/archives.json) pins the finished archives the tests read: NBA tables and plays, two NFL seasons, soccer events and tennis points. It holds names, sizes and digests, and none of the data. An archive that is not on this machine is reported as not here, which is not a failure. A file that is missing from one, added to it or changed is.

The source has published the five NBA `team_game_logs` files again. `nba-import` takes them, as [the package lists them](engine.md). This check still says they have changed, and so it fails on an archive downloaded since: older results were worked out from the first files, and whether the new ones give the same was not looked at.

Files a collector still adds to are left out. `python -m tools.archive_manifest --write` pins the archives again.

## From a possession to the champion

```bash
python examples/possession_to_title.py
python examples/possession_to_title.py --archive
```

The second starts from Cleveland at Oklahoma City on 22 February 2026, with nine minutes left, and needs the local NBA archive. Each goes from a game's recorded actions to the audited table, the title chances, what winning that game is worth, what the next possession is worth, and one whole season told possession by possession and checked from its actions.

On the real season one possession moves the title chance by less than the direct comparison can see in 100,000 seasons. So the run also works it out through the winner: the change in the chance of the game, times what winning the game is worth. That leaves out only what a margin may do in a tie-break, and its error is several times smaller.

How possessions go is supplied and the same for both sides. The figures show how the parts fit together and are no forecast of that game.
